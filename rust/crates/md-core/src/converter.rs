//! Faithful port of `src/desktop_tools/app/ui/converter_app.py`.
//!
//! Only the pure logic is ported here (command building, output naming,
//! progress parsing). The tkinter window lives in `md-app`.

use std::path::{Path, PathBuf};

/// `OUTPUT_EXTENSIONS` from the Python converter.
pub const OUTPUT_EXTENSIONS: [&str; 8] = [
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".ts", ".flv",
];

/// `QUALITY_OPTIONS` from the Python converter.
pub const QUALITY_OPTIONS: [&str; 3] = ["Fast copy", "Balanced", "High"];

/// Default output extension (`format_var` initial value).
pub const DEFAULT_OUTPUT_EXT: &str = ".mp4";

/// Default quality (`quality_var` initial value).
pub const DEFAULT_QUALITY: &str = "Balanced";

/// Mirror of Python's `PurePath.suffix` (lower-cased). Returns the trailing
/// `.ext` including the dot, or `""` when there is no suffix.
fn python_suffix_lower(path: &Path) -> String {
    let name = path
        .file_name()
        .and_then(|name| name.to_str())
        .unwrap_or("");
    match name.rfind('.') {
        Some(index) if index > 0 && index < name.len() - 1 => name[index..].to_ascii_lowercase(),
        _ => String::new(),
    }
}

/// Lexically resolve a path the way Python's non-strict `Path.resolve()` does:
/// make it absolute and collapse `.` / `..` without touching the filesystem.
fn lexical_absolute(path: &Path) -> PathBuf {
    let absolute = if path.is_absolute() {
        path.to_path_buf()
    } else {
        std::env::current_dir()
            .unwrap_or_else(|_| PathBuf::from("."))
            .join(path)
    };
    let mut normalized = PathBuf::new();
    for component in absolute.components() {
        match component {
            std::path::Component::CurDir => {}
            std::path::Component::ParentDir => {
                normalized.pop();
            }
            other => normalized.push(other.as_os_str()),
        }
    }
    normalized
}

/// `normalize_output_ext(value)` — coerce a user format choice to a supported
/// extension, defaulting to `.mp4`.
pub fn normalize_output_ext(value: &str) -> String {
    let mut ext = value.trim().to_ascii_lowercase();
    if ext.is_empty() {
        ext = DEFAULT_OUTPUT_EXT.to_string();
    }
    if !ext.starts_with('.') {
        ext = format!(".{ext}");
    }
    if OUTPUT_EXTENSIONS.contains(&ext.as_str()) {
        ext
    } else {
        DEFAULT_OUTPUT_EXT.to_string()
    }
}

/// `normalize_quality` — Python guards `quality_var` against unknown values and
/// falls back to `"Balanced"`.
pub fn normalize_quality(value: &str) -> &str {
    if QUALITY_OPTIONS.contains(&value) {
        value
    } else {
        DEFAULT_QUALITY
    }
}

/// `next_output_path(out_dir, input_path, ext)` — pick an output path that never
/// overwrites the source file and de-duplicates with `_1`, `_2`, … suffixes.
pub fn next_output_path(out_dir: &Path, input_path: &Path, ext: &str) -> PathBuf {
    let base = input_path
        .file_stem()
        .and_then(|stem| stem.to_str())
        .unwrap_or_default()
        .to_string();
    let mut candidate = out_dir.join(format!("{base}{ext}"));
    if lexical_absolute(&candidate) == lexical_absolute(input_path) {
        candidate = out_dir.join(format!("{base}_converted{ext}"));
    }
    let mut index = 1;
    while candidate.exists() {
        candidate = out_dir.join(format!("{base}_{index}{ext}"));
        index += 1;
    }
    candidate
}

/// `retry_quality` — the Python queue retries a failed `"Fast copy"` remux as a
/// `"Balanced"` re-encode. Other qualities are not retried.
pub fn retry_quality(quality: &str) -> Option<&'static str> {
    if quality == "Fast copy" {
        Some("Balanced")
    } else {
        None
    }
}

/// `build_convert_command(ffmpeg_path, input_path, output_path, quality)`.
pub fn build_convert_command(
    ffmpeg: &Path,
    input: &Path,
    output: &Path,
    quality: &str,
) -> Vec<String> {
    let mut cmd = vec![
        ffmpeg.display().to_string(),
        "-y".into(),
        "-hide_banner".into(),
        "-progress".into(),
        "pipe:1".into(),
        "-nostats".into(),
        "-i".into(),
        input.display().to_string(),
    ];
    let ext = python_suffix_lower(output);
    if quality == "Fast copy" {
        cmd.extend(["-c".into(), "copy".into()]);
        if matches!(ext.as_str(), ".mp4" | ".m4v" | ".mov") {
            cmd.extend(["-movflags".into(), "+faststart".into()]);
        }
    } else {
        let high = quality == "High";
        let audio = if high { "192k" } else { "128k" };
        if ext == ".webm" {
            let vp9_crf = if high { "30" } else { "34" };
            cmd.extend([
                "-c:v".into(),
                "libvpx-vp9".into(),
                "-b:v".into(),
                "0".into(),
                "-crf".into(),
                vp9_crf.into(),
                "-c:a".into(),
                "libopus".into(),
                "-b:a".into(),
                audio.into(),
            ]);
        } else {
            let crf = if high { "18" } else { "22" };
            let preset = if high { "medium" } else { "faster" };
            cmd.extend([
                "-c:v".into(),
                "libx264".into(),
                "-preset".into(),
                preset.into(),
                "-crf".into(),
                crf.into(),
                "-c:a".into(),
                "aac".into(),
                "-b:a".into(),
                audio.into(),
            ]);
            if matches!(ext.as_str(), ".mp4" | ".m4v" | ".mov") {
                cmd.extend(["-movflags".into(), "+faststart".into()]);
            }
        }
    }
    cmd.push(output.display().to_string());
    cmd
}

/// Parse a single `-progress pipe:1` line into elapsed seconds.
///
/// Matches Python's `_run_ffmpeg`, which only reads `out_time_ms=` (microseconds,
/// despite the name). `progress=end` is also surfaced as `+inf` so callers can
/// detect completion; Python never parses it explicitly.
pub fn parse_ffmpeg_progress(line: &str) -> Option<f64> {
    let (key, value) = line.trim().split_once('=')?;
    if key == "out_time_ms" {
        value
            .parse::<i64>()
            .ok()
            .map(|micros| micros as f64 / 1_000_000.0)
    } else if key == "progress" && value == "end" {
        Some(f64::INFINITY)
    } else {
        None
    }
}

/// `_get_duration` command: `ffprobe -v error -show_entries format=duration
/// -of default=noprint_wrappers=1:nokey=1 <path>`.
pub fn duration_command(ffprobe: &Path, input: &Path) -> Vec<String> {
    vec![
        ffprobe.display().to_string(),
        "-v".into(),
        "error".into(),
        "-show_entries".into(),
        "format=duration".into(),
        "-of".into(),
        "default=noprint_wrappers=1:nokey=1".into(),
        input.display().to_string(),
    ]
}

/// `_get_duration` — probe the container duration in seconds. Python returns
/// `None` when ffprobe is missing, fails, or prints something unparseable.
pub fn probe_duration(ffprobe: &Path, input: &Path) -> Option<f64> {
    if !ffprobe.is_file() {
        return None;
    }
    let mut command = std::process::Command::new(ffprobe);
    command
        .args(&duration_command(ffprobe, input)[1..])
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::null());
    crate::ffmpeg::no_window(&mut command);
    let output = command.output().ok()?;
    if !output.status.success() {
        return None;
    }
    String::from_utf8_lossy(&output.stdout)
        .trim()
        .parse::<f64>()
        .ok()
}

/// `_run_ffmpeg` percent calculation: `min(99.0, seconds / duration * 100)`,
/// only when a positive duration is known.
pub fn convert_progress_percent(line: &str, duration_sec: Option<f64>) -> Option<f64> {
    let (key, value) = line.trim().split_once('=')?;
    if key != "out_time_ms" {
        return None;
    }
    let seconds = value.parse::<i64>().ok()? as f64 / 1_000_000.0;
    let duration = duration_sec?;
    if duration <= 0.0 {
        return None;
    }
    Some(((seconds / duration) * 100.0).min(99.0))
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    fn unique_dir(tag: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!("md-converter-{}-{tag}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn convert(input: &str, output: &str, quality: &str) -> Vec<String> {
        build_convert_command(
            Path::new("ffmpeg"),
            Path::new(input),
            Path::new(output),
            quality,
        )
    }

    #[test]
    fn fast_copy_mp4_matches_python() {
        assert_eq!(
            convert("in.mkv", "out.mp4", "Fast copy"),
            vec![
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                "in.mkv",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                "out.mp4",
            ]
        );
    }

    #[test]
    fn fast_copy_non_mp4_family_omits_faststart() {
        assert_eq!(
            convert("in.mp4", "out.mkv", "Fast copy"),
            vec![
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                "in.mp4",
                "-c",
                "copy",
                "out.mkv",
            ]
        );
        assert_eq!(
            convert("in.mkv", "out.m4v", "Fast copy"),
            vec![
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                "in.mkv",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                "out.m4v",
            ]
        );
        assert_eq!(
            convert("in.mkv", "out.mov", "Fast copy"),
            vec![
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                "in.mkv",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                "out.mov",
            ]
        );
    }

    #[test]
    fn balanced_mp4_uses_crf_22_faster_aac_128() {
        assert_eq!(
            convert("in.mkv", "out.mp4", "Balanced"),
            vec![
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                "in.mkv",
                "-c:v",
                "libx264",
                "-preset",
                "faster",
                "-crf",
                "22",
                "-c:a",
                "aac",
                "-b:a",
                "128k",
                "-movflags",
                "+faststart",
                "out.mp4",
            ]
        );
    }

    #[test]
    fn high_mp4_uses_crf_18_medium_aac_192() {
        assert_eq!(
            convert("in.mkv", "out.mp4", "High"),
            vec![
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                "in.mkv",
                "-c:v",
                "libx264",
                "-preset",
                "medium",
                "-crf",
                "18",
                "-c:a",
                "aac",
                "-b:a",
                "192k",
                "-movflags",
                "+faststart",
                "out.mp4",
            ]
        );
    }

    #[test]
    fn balanced_webm_uses_vp9_opus() {
        assert_eq!(
            convert("in.mp4", "out.webm", "Balanced"),
            vec![
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                "in.mp4",
                "-c:v",
                "libvpx-vp9",
                "-b:v",
                "0",
                "-crf",
                "34",
                "-c:a",
                "libopus",
                "-b:a",
                "128k",
                "out.webm",
            ]
        );
    }

    #[test]
    fn high_webm_uses_vp9_crf_30() {
        assert_eq!(
            convert("in.mp4", "out.webm", "High"),
            vec![
                "ffmpeg",
                "-y",
                "-hide_banner",
                "-progress",
                "pipe:1",
                "-nostats",
                "-i",
                "in.mp4",
                "-c:v",
                "libvpx-vp9",
                "-b:v",
                "0",
                "-crf",
                "30",
                "-c:a",
                "libopus",
                "-b:a",
                "192k",
                "out.webm",
            ]
        );
    }

    #[test]
    fn balanced_mkv_has_no_faststart() {
        let cmd = convert("in.mp4", "out.mkv", "Balanced");
        assert!(!cmd.iter().any(|arg| arg == "+faststart"));
        assert!(cmd.windows(2).any(|pair| pair == ["-c:v", "libx264"]));
    }

    #[test]
    fn normalize_output_ext_matches_python() {
        assert_eq!(normalize_output_ext("mp4"), ".mp4");
        assert_eq!(normalize_output_ext("MP4"), ".mp4");
        assert_eq!(normalize_output_ext(" .MKV "), ".mkv");
        assert_eq!(normalize_output_ext("webm"), ".webm");
        assert_eq!(normalize_output_ext(""), ".mp4");
        assert_eq!(normalize_output_ext("xyz"), ".mp4");
        assert_eq!(normalize_output_ext("avi"), ".avi");
    }

    #[test]
    fn normalize_quality_matches_python() {
        assert_eq!(normalize_quality("High"), "High");
        assert_eq!(normalize_quality("Fast copy"), "Fast copy");
        assert_eq!(normalize_quality("nonsense"), "Balanced");
    }

    #[test]
    fn retry_quality_only_for_fast_copy() {
        assert_eq!(retry_quality("Fast copy"), Some("Balanced"));
        assert_eq!(retry_quality("Balanced"), None);
        assert_eq!(retry_quality("High"), None);
    }

    #[test]
    fn next_output_path_uses_input_stem() {
        let dir = unique_dir("stem");
        let output = next_output_path(&dir, &dir.join("clip.mkv"), ".mp4");
        assert_eq!(output, dir.join("clip.mp4"));
    }

    #[test]
    fn next_output_path_avoids_overwriting_source() {
        let dir = unique_dir("source");
        let source = dir.join("clip.mp4");
        fs::write(&source, b"x").unwrap();
        let output = next_output_path(&dir, &source, ".mp4");
        assert_eq!(output, dir.join("clip_converted.mp4"));
    }

    #[test]
    fn next_output_path_appends_index_on_collision() {
        let dir = unique_dir("collision");
        fs::write(dir.join("source.mp4"), b"x").unwrap();
        fs::write(dir.join("source_1.mp4"), b"x").unwrap();
        let output = next_output_path(&dir, &dir.join("source.mkv"), ".mp4");
        assert_eq!(output, dir.join("source_2.mp4"));
    }

    #[test]
    fn parse_progress_reads_out_time_ms() {
        assert_eq!(parse_ffmpeg_progress("out_time_ms=1500000"), Some(1.5));
        assert_eq!(parse_ffmpeg_progress("out_time_ms=notanumber"), None);
        assert_eq!(parse_ffmpeg_progress("frame=10"), None);
        assert_eq!(parse_ffmpeg_progress("progress=end"), Some(f64::INFINITY));
    }

    #[test]
    fn convert_progress_percent_clamps_to_99() {
        assert_eq!(
            convert_progress_percent("out_time_ms=5000000", Some(10.0)),
            Some(50.0)
        );
        assert_eq!(
            convert_progress_percent("out_time_ms=10000000", Some(10.0)),
            Some(99.0)
        );
        assert_eq!(convert_progress_percent("out_time_ms=1000000", None), None);
        assert_eq!(
            convert_progress_percent("out_time_ms=1000000", Some(0.0)),
            None
        );
        assert_eq!(convert_progress_percent("progress=end", Some(10.0)), None);
    }

    #[test]
    fn duration_command_matches_python_ffprobe_call() {
        assert_eq!(
            duration_command(Path::new("ffprobe"), Path::new("clip.mkv")),
            vec![
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                "clip.mkv",
            ]
        );
    }

    #[test]
    fn probe_duration_returns_none_without_ffprobe() {
        assert_eq!(
            probe_duration(Path::new("no-such-ffprobe"), Path::new("x")),
            None
        );
    }
}
