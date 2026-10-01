//! FFmpeg discovery, managed download and update.
//!
//! Ported from `src/desktop_tools/shared/ffmpeg.py` plus the progress helpers in
//! `src/desktop_tools/shared/dependency_progress.py` (`parse_progress_percent`).
//! The managed install lives in `<user data>/Media Downloader/ffmpeg`, exactly
//! like the Python app, and the metadata file keeps the same keys so settings
//! written by one app load in the other.

use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::Command;

use serde_json::{json, Value};

use crate::paths::{bundled_bin_dirs, ffmpeg_dir, home_dir};

pub const FFMPEG_WINGET_PACKAGE: &str = "Gyan.FFmpeg";
pub const FFMPEG_DOWNLOAD_PAGE: &str = "https://ffmpeg.org";

/// Same URL list (and order) as `shared/ffmpeg.py`.
pub const FFMPEG_DOWNLOAD_URLS: &[&str] = &[
    "https://github.com/BtbN/FFmpeg-Builds/releases/download/latest/ffmpeg-master-latest-win64-gpl.zip",
    "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip",
    "https://github.com/GyanD/codexffmpeg/releases/download/2023-10-08-git-10a3e7e0f8/ffmpeg-2023-10-08-git-10a3e7e0f8-essentials_build.zip",
];
pub const FFMPEG_RELEASE_API_URL: &str =
    "https://api.github.com/repos/BtbN/FFmpeg-Builds/releases/latest";

#[derive(Debug, Clone)]
pub struct FfmpegPair {
    pub ffmpeg: PathBuf,
    pub ffprobe: PathBuf,
    pub version_line: String,
}

fn exe_name(stem: &str) -> String {
    if cfg!(windows) {
        format!("{stem}.exe")
    } else {
        stem.to_string()
    }
}

fn expanduser(value: &str) -> PathBuf {
    let trimmed = value.trim();
    if trimmed == "~" {
        return home_dir();
    }
    for prefix in ["~/", "~\\"] {
        if let Some(rest) = trimmed.strip_prefix(prefix) {
            return home_dir().join(rest);
        }
    }
    PathBuf::from(trimmed)
}

/// `resolve_ffmpeg_pair` — accept a file or folder and produce ffmpeg + ffprobe.
pub fn resolve_ffmpeg_pair(ffmpeg_path: &Path, ffprobe_path: Option<&Path>) -> (PathBuf, PathBuf) {
    let mut path = ffmpeg_path.to_path_buf();
    if path.is_dir() {
        path = path.join(exe_name("ffmpeg"));
    }
    let probe = match ffprobe_path {
        Some(probe) => probe.to_path_buf(),
        None => path
            .parent()
            .unwrap_or(Path::new("."))
            .join(exe_name("ffprobe")),
    };
    (path, probe)
}

/// `get_managed_ffmpeg_dir` — the shared FFmpeg install directory.
pub fn managed_ffmpeg_dir() -> PathBuf {
    let dir = ffmpeg_dir();
    let _ = fs::create_dir_all(&dir);
    dir
}

/// `get_managed_ffmpeg_paths` — managed `ffmpeg` / `ffprobe` executables.
pub fn managed_ffmpeg_paths() -> (PathBuf, PathBuf) {
    let dir = managed_ffmpeg_dir();
    (dir.join(exe_name("ffmpeg")), dir.join(exe_name("ffprobe")))
}

/// `get_managed_ffmpeg_metadata_path`.
pub fn managed_ffmpeg_metadata_path() -> PathBuf {
    managed_ffmpeg_dir().join("ffmpeg_metadata.json")
}

pub fn load_managed_ffmpeg_metadata() -> Value {
    fs::read_to_string(managed_ffmpeg_metadata_path())
        .ok()
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_else(|| json!({}))
}

pub fn save_managed_ffmpeg_metadata(metadata: &Value) {
    let _ = fs::create_dir_all(managed_ffmpeg_dir());
    let _ = fs::write(
        managed_ffmpeg_metadata_path(),
        serde_json::to_string_pretty(metadata).unwrap_or_default(),
    );
}

/// `get_custom_ffmpeg_paths` — the user-selected override, if saved.
pub fn get_custom_ffmpeg_paths() -> (Option<PathBuf>, Option<PathBuf>) {
    let metadata = load_managed_ffmpeg_metadata();
    let ffmpeg_value = metadata
        .get("custom_ffmpeg_path")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_string();
    if ffmpeg_value.is_empty() {
        return (None, None);
    }
    let ffprobe_value = metadata
        .get("custom_ffprobe_path")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_string();
    let ffprobe = if ffprobe_value.is_empty() {
        None
    } else {
        Some(expanduser(&ffprobe_value))
    };
    let (ffmpeg, ffprobe) = resolve_ffmpeg_pair(&expanduser(&ffmpeg_value), ffprobe.as_deref());
    (Some(ffmpeg), Some(ffprobe))
}

/// `set_custom_ffmpeg_paths` — verify and persist a custom FFmpeg location.
pub fn set_custom_ffmpeg_paths(
    ffmpeg_path: &Path,
    ffprobe_path: Option<&Path>,
) -> Result<(PathBuf, PathBuf), String> {
    let (ffmpeg, ffprobe) = resolve_ffmpeg_pair(ffmpeg_path, ffprobe_path);
    if !verify_pair(&ffmpeg, &ffprobe) {
        return Err(format!(
            "That location does not contain working ffmpeg and ffprobe binaries.\n\n{}",
            install_help()
        ));
    }
    let mut metadata = load_managed_ffmpeg_metadata();
    if let Some(map) = metadata.as_object_mut() {
        map.insert(
            "custom_ffmpeg_path".into(),
            json!(ffmpeg.display().to_string()),
        );
        map.insert(
            "custom_ffprobe_path".into(),
            json!(ffprobe.display().to_string()),
        );
    }
    save_managed_ffmpeg_metadata(&metadata);
    record_managed_ffmpeg_state(&ffmpeg, &ffprobe, None);
    Ok((ffmpeg, ffprobe))
}

/// `clear_custom_ffmpeg_paths` — drop the override, return to auto-detection.
pub fn clear_custom_ffmpeg_paths() {
    let mut metadata = load_managed_ffmpeg_metadata();
    if let Some(map) = metadata.as_object_mut() {
        map.remove("custom_ffmpeg_path");
        map.remove("custom_ffprobe_path");
    }
    save_managed_ffmpeg_metadata(&metadata);
}

pub fn no_window(command: &mut Command) {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
}

/// `get_ffmpeg_version_line` — first `ffmpeg -version` line.
pub fn version_line(path: &Path) -> String {
    let mut command = Command::new(path);
    command.arg("-version");
    no_window(&mut command);
    let Ok(output) = command.output() else {
        return String::new();
    };
    if !output.status.success() {
        return String::new();
    }
    String::from_utf8_lossy(&output.stdout)
        .lines()
        .next()
        .unwrap_or("")
        .trim()
        .to_string()
}

/// `verify_ffmpeg_binaries` — both executables exist and run.
pub fn verify_pair(ffmpeg: &Path, ffprobe: &Path) -> bool {
    ffmpeg.is_file()
        && ffprobe.is_file()
        && !version_line(ffmpeg).is_empty()
        && !version_line(ffprobe).is_empty()
}

/// `record_managed_ffmpeg_state`.
pub fn record_managed_ffmpeg_state(ffmpeg: &Path, ffprobe: &Path, release_tag: Option<&str>) {
    let mut metadata = load_managed_ffmpeg_metadata();
    if let Some(map) = metadata.as_object_mut() {
        map.insert("ffmpeg_path".into(), json!(ffmpeg.display().to_string()));
        map.insert("ffprobe_path".into(), json!(ffprobe.display().to_string()));
        map.insert("version_line".into(), json!(version_line(ffmpeg)));
        map.insert(
            "updated_at".into(),
            json!(std::time::SystemTime::now()
                .duration_since(std::time::UNIX_EPOCH)
                .map(|d| d.as_secs())
                .unwrap_or(0)),
        );
        if let Some(tag) = release_tag {
            map.insert("release_tag".into(), json!(tag));
        }
    }
    save_managed_ffmpeg_metadata(&metadata);
}

/// `get_ffmpeg_install_help` — user-facing install instructions.
pub fn install_help() -> String {
    if cfg!(windows) {
        format!(
            "Install FFmpeg if needed:\n\n    Windows: winget install {FFMPEG_WINGET_PACKAGE}\n    Or download from {FFMPEG_DOWNLOAD_PAGE} and add bin to PATH"
        )
    } else {
        format!(
            "Install FFmpeg if needed:\n\n    Linux: sudo apt install ffmpeg\n    Or download from {FFMPEG_DOWNLOAD_PAGE} and add bin to PATH"
        )
    }
}

fn bundled_ffmpeg_paths() -> Vec<PathBuf> {
    bundled_bin_dirs()
        .into_iter()
        .map(|dir| dir.join(exe_name("ffmpeg")))
        .collect()
}

fn which(name: &str) -> Option<PathBuf> {
    let path_var = std::env::var_os("PATH")?;
    for dir in std::env::split_paths(&path_var) {
        let candidate = dir.join(exe_name(name));
        if candidate.is_file() {
            return Some(candidate);
        }
        if !cfg!(windows) {
            let plain = dir.join(name);
            if plain.is_file() {
                return Some(plain);
            }
        }
    }
    None
}

/// Candidate ffmpeg locations, in Python's search order (custom → managed →
/// extra → PATH → platform defaults). Bundled `resources/bin` dirs are included
/// as dev-time `extra_paths` equivalents.
pub fn candidate_ffmpeg_paths(extra_paths: &[PathBuf]) -> Vec<PathBuf> {
    let mut paths = Vec::new();
    if let (Some(ffmpeg), Some(_)) = get_custom_ffmpeg_paths() {
        paths.push(ffmpeg);
    }
    let (managed, _) = managed_ffmpeg_paths();
    paths.push(managed);
    paths.extend(extra_paths.iter().cloned());
    paths.extend(bundled_ffmpeg_paths());
    if let Some(found) = which("ffmpeg") {
        paths.push(found);
    }
    #[cfg(windows)]
    {
        if let Ok(program_files) = std::env::var("PROGRAMFILES") {
            paths.push(
                PathBuf::from(program_files)
                    .join("ffmpeg")
                    .join("bin")
                    .join("ffmpeg.exe"),
            );
        }
        if let Ok(local) = std::env::var("LOCALAPPDATA") {
            let local = PathBuf::from(local);
            paths.push(
                local
                    .join("Programs")
                    .join("ffmpeg")
                    .join("bin")
                    .join("ffmpeg.exe"),
            );
            paths.push(
                local
                    .join("Microsoft")
                    .join("WinGet")
                    .join("Links")
                    .join("ffmpeg.exe"),
            );
        }
    }
    #[cfg(not(windows))]
    {
        paths.push(PathBuf::from("/usr/bin/ffmpeg"));
        paths.push(PathBuf::from("/usr/local/bin/ffmpeg"));
    }
    paths
}

/// `find_existing_ffmpeg` — first working pair from the candidate list.
pub fn find_existing_ffmpeg(extra_paths: &[PathBuf]) -> Option<FfmpegPair> {
    for ffmpeg in candidate_ffmpeg_paths(extra_paths) {
        if !ffmpeg.is_file() {
            continue;
        }
        let ffprobe = ffmpeg
            .parent()
            .unwrap_or(Path::new("."))
            .join(exe_name("ffprobe"));
        if verify_pair(&ffmpeg, &ffprobe) {
            return Some(FfmpegPair {
                version_line: version_line(&ffmpeg),
                ffmpeg,
                ffprobe,
            });
        }
    }
    None
}

/// Backwards-compatible alias used by `md-app`.
pub fn find_ffmpeg() -> Option<FfmpegPair> {
    find_existing_ffmpeg(&[])
}

fn client() -> reqwest::blocking::Client {
    reqwest::blocking::Client::builder()
        .user_agent("media-downloader/rust")
        .timeout(std::time::Duration::from_secs(600))
        .build()
        .unwrap_or_else(|_| reqwest::blocking::Client::new())
}

/// `fetch_latest_ffmpeg_release_info` — GitHub release JSON, or `None`.
pub fn fetch_latest_ffmpeg_release_info() -> Option<Value> {
    let response = client()
        .get(FFMPEG_RELEASE_API_URL)
        .header("Accept", "application/vnd.github.v3+json")
        .header("User-Agent", "media-downloader/ffmpeg-updater")
        .send()
        .ok()?;
    if !response.status().is_success() {
        return None;
    }
    response.json::<Value>().ok()
}

/// `download_managed_ffmpeg` — download/extract FFmpeg into the managed dir.
pub fn download_managed_ffmpeg(progress: &mut dyn FnMut(String)) -> Result<FfmpegPair, String> {
    let ffmpeg_dir = managed_ffmpeg_dir();
    let (ffmpeg_path, ffprobe_path) = managed_ffmpeg_paths();
    if verify_pair(&ffmpeg_path, &ffprobe_path) {
        progress("FFmpeg is already installed and verified.".into());
        record_managed_ffmpeg_state(&ffmpeg_path, &ffprobe_path, None);
        return Ok(FfmpegPair {
            version_line: version_line(&ffmpeg_path),
            ffmpeg: ffmpeg_path,
            ffprobe: ffprobe_path,
        });
    }
    if !cfg!(windows) {
        progress(
            "Automatic FFmpeg download is currently only bundled for Windows builds. \
             Install both ffmpeg and ffprobe from your Linux package manager."
                .into(),
        );
        return Err(install_help());
    }
    let mut last_error = String::from("FFmpeg download failed");
    for url in FFMPEG_DOWNLOAD_URLS {
        progress(format!("Downloading FFmpeg into: {}", ffmpeg_dir.display()));
        progress(format!("Attempting to download FFmpeg from: {url}"));
        match download_one_zip(url, &ffmpeg_path, &ffprobe_path, progress) {
            Ok(pair) => return Ok(pair),
            Err(error) => {
                progress(format!("Error downloading FFmpeg from {url}: {error}"));
                last_error = error;
            }
        }
    }
    Err(last_error)
}

fn download_one_zip(
    url: &str,
    ffmpeg_path: &Path,
    ffprobe_path: &Path,
    progress: &mut dyn FnMut(String),
) -> Result<FfmpegPair, String> {
    let response = client().get(url).send().map_err(|err| err.to_string())?;
    if !response.status().is_success() {
        return Err(format!("FFmpeg download returned {}", response.status()));
    }
    let bytes = response.bytes().map_err(|err| err.to_string())?;
    let zip_path = managed_ffmpeg_dir().join("ffmpeg.zip");
    {
        let mut file = fs::File::create(&zip_path).map_err(|err| err.to_string())?;
        file.write_all(&bytes).map_err(|err| err.to_string())?;
    }
    progress("Extracting FFmpeg files...".into());
    let file = fs::File::open(&zip_path).map_err(|err| err.to_string())?;
    let mut archive = zip::ZipArchive::new(file).map_err(|err| err.to_string())?;
    let extract_root = managed_ffmpeg_dir().join("extract");
    let _ = fs::remove_dir_all(&extract_root);
    fs::create_dir_all(&extract_root).map_err(|err| err.to_string())?;
    archive
        .extract(&extract_root)
        .map_err(|err| err.to_string())?;
    let found_ffmpeg = find_named(&extract_root, "ffmpeg.exe");
    let found_probe = find_named(&extract_root, "ffprobe.exe");
    let (Some(found_ffmpeg), Some(found_probe)) = (found_ffmpeg, found_probe) else {
        return Err("The FFmpeg archive did not contain ffmpeg.exe and ffprobe.exe".into());
    };
    fs::copy(&found_ffmpeg, ffmpeg_path).map_err(|err| err.to_string())?;
    fs::copy(&found_probe, ffprobe_path).map_err(|err| err.to_string())?;
    let _ = fs::remove_file(&zip_path);
    let _ = fs::remove_dir_all(&extract_root);
    if !verify_pair(ffmpeg_path, ffprobe_path) {
        return Err("Downloaded FFmpeg did not run".into());
    }
    let pair = FfmpegPair {
        version_line: version_line(ffmpeg_path),
        ffmpeg: ffmpeg_path.to_path_buf(),
        ffprobe: ffprobe_path.to_path_buf(),
    };
    record_managed_ffmpeg_state(ffmpeg_path, ffprobe_path, None);
    Ok(pair)
}

fn find_named(root: &Path, name: &str) -> Option<PathBuf> {
    let mut stack = vec![root.to_path_buf()];
    while let Some(dir) = stack.pop() {
        let Ok(entries) = fs::read_dir(&dir) else {
            continue;
        };
        for entry in entries.flatten() {
            let path = entry.path();
            if path.is_dir() {
                stack.push(path);
            } else if path.file_name().and_then(|n| n.to_str()) == Some(name) {
                return Some(path);
            }
        }
    }
    None
}

/// `ensure_managed_ffmpeg` — return a working pair, downloading if required.
pub fn ensure_ffmpeg(progress: &mut dyn FnMut(String)) -> Result<FfmpegPair, String> {
    if let Some(pair) = find_existing_ffmpeg(&[]) {
        record_managed_ffmpeg_state(&pair.ffmpeg, &pair.ffprobe, None);
        return Ok(pair);
    }
    progress("FFmpeg not found.".into());
    progress(install_help());
    if cfg!(windows) {
        progress("Trying automatic download as a fallback...".into());
    } else {
        progress("Automatic download is not available on this platform.".into());
    }
    download_managed_ffmpeg(progress)
}

/// `update_managed_ffmpeg_if_needed` — ensure + background update when a newer
/// release appears (or `force`).
pub fn update_ffmpeg_if_needed(
    force: bool,
    progress: &mut dyn FnMut(String),
) -> Result<(FfmpegPair, bool), String> {
    let (custom_ffmpeg, custom_ffprobe) = get_custom_ffmpeg_paths();
    if let (Some(ffmpeg), Some(ffprobe)) = (&custom_ffmpeg, &custom_ffprobe) {
        if !force && verify_pair(ffmpeg, ffprobe) {
            progress(format!("Using custom FFmpeg path: {}", ffmpeg.display()));
            return Ok((
                FfmpegPair {
                    version_line: version_line(ffmpeg),
                    ffmpeg: ffmpeg.clone(),
                    ffprobe: ffprobe.clone(),
                },
                false,
            ));
        }
    }
    let pair = ensure_ffmpeg(progress)?;
    if custom_ffmpeg.is_some() {
        return Ok((pair, false));
    }
    if !cfg!(windows) {
        return Ok((pair, false));
    }
    let Some(release) = fetch_latest_ffmpeg_release_info() else {
        return Ok((pair, false));
    };
    let latest_tag = release
        .get("tag_name")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_string();
    if latest_tag.is_empty() {
        return Ok((pair, false));
    }
    let metadata = load_managed_ffmpeg_metadata();
    let installed_tag = metadata
        .get("release_tag")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_string();
    if installed_tag.is_empty() {
        if !force {
            record_managed_ffmpeg_state(&pair.ffmpeg, &pair.ffprobe, Some(&latest_tag));
            progress("Initialized FFmpeg release tracking for future background updates.".into());
            return Ok((pair, false));
        }
        progress("No tracked FFmpeg release found. Downloading the latest FFmpeg now...".into());
    }
    if installed_tag == latest_tag && !force {
        progress("FFmpeg is already up to date.".into());
        return Ok((pair, false));
    }
    if force {
        progress(format!(
            "Force installing/updating FFmpeg to release {latest_tag}..."
        ));
    } else {
        progress(format!(
            "Updating FFmpeg in background to release {latest_tag}..."
        ));
    }
    let mut updated = download_managed_ffmpeg(progress)?;
    record_managed_ffmpeg_state(&updated.ffmpeg, &updated.ffprobe, Some(&latest_tag));
    updated.version_line = version_line(&updated.ffmpeg);
    Ok((updated, true))
}

/// `install_ffmpeg_with_winget` — install via winget, then resolve.
pub fn install_ffmpeg_with_winget(progress: &mut dyn FnMut(String)) -> Result<FfmpegPair, String> {
    if !cfg!(windows) {
        return Err(install_help());
    }
    let Some(winget) = which("winget") else {
        return Err(format!(
            "winget is not available on this PC.\n\n{}",
            install_help()
        ));
    };
    progress(format!("Running: winget install {FFMPEG_WINGET_PACKAGE}"));
    let mut command = Command::new(winget);
    command.args([
        "install",
        "--id",
        FFMPEG_WINGET_PACKAGE,
        "-e",
        "--accept-package-agreements",
        "--accept-source-agreements",
    ]);
    no_window(&mut command);
    let Ok(result) = command.output() else {
        return Err(format!(
            "winget could not be started.\n\n{}",
            install_help()
        ));
    };
    let output = format!(
        "{}\n{}",
        String::from_utf8_lossy(&result.stdout),
        String::from_utf8_lossy(&result.stderr)
    )
    .trim()
    .to_string();
    if !output.is_empty() {
        let tail: String = output
            .chars()
            .rev()
            .take(800)
            .collect::<String>()
            .chars()
            .rev()
            .collect();
        progress(tail);
    }
    if let Some(pair) = find_existing_ffmpeg(&[]) {
        return Ok(pair);
    }
    let already_installed = output.to_ascii_lowercase().contains("already installed");
    if !result.status.success() && !already_installed {
        return Err(format!(
            "winget could not install FFmpeg (exit {}).\n\n{}",
            result.status.code().unwrap_or(-1),
            install_help()
        ));
    }
    Err(format!(
        "winget finished, but FFmpeg is not on PATH yet. Restart the app or choose the path manually.\n\n{}",
        install_help()
    ))
}

// ---------------------------------------------------------------------------
// Progress helpers (from `shared/dependency_progress.py`).
// ---------------------------------------------------------------------------

/// `parse_progress_percent` — a 0-100 value from an explicit percent or a
/// message such as `"Downloading FFmpeg... 42% (..)"` or an ffmpeg status line.
pub fn parse_progress_percent(message: Option<&str>, percent: Option<f64>) -> Option<f64> {
    if let Some(value) = percent {
        if value.is_finite() && (0.0..=100.0).contains(&value) {
            return Some(value);
        }
    }
    if let Some(message) = message {
        return find_percent(message);
    }
    None
}

/// Python `PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")` — first match.
fn find_percent(message: &str) -> Option<f64> {
    let bytes = message.as_bytes();
    let mut index = 0;
    while index < bytes.len() {
        if bytes[index].is_ascii_digit() {
            let start = index;
            while index < bytes.len() && bytes[index].is_ascii_digit() {
                index += 1;
            }
            if index < bytes.len()
                && bytes[index] == b'.'
                && index + 1 < bytes.len()
                && bytes[index + 1].is_ascii_digit()
            {
                index += 1;
                while index < bytes.len() && bytes[index].is_ascii_digit() {
                    index += 1;
                }
            }
            let mut cursor = index;
            while cursor < bytes.len() && (bytes[cursor] == b' ' || bytes[cursor] == b'\t') {
                cursor += 1;
            }
            if cursor < bytes.len() && bytes[cursor] == b'%' {
                if let Ok(value) = message[start..index].parse::<f64>() {
                    return Some(value);
                }
            }
            continue;
        }
        index += 1;
    }
    None
}

/// FFmpeg `-progress` output: `out_time_ms=<microseconds>`. Mirrors
/// `converter_app.py::_run_ffmpeg` (percent clamped to 99 while running).
pub fn parse_out_time_percent(line: &str, duration_secs: Option<f64>) -> Option<f64> {
    let value = line.trim().strip_prefix("out_time_ms=")?;
    let micros: i64 = value.trim().parse().ok()?;
    let duration = duration_secs?;
    if duration <= 0.0 {
        return None;
    }
    let seconds = micros as f64 / 1_000_000.0;
    Some(((seconds / duration) * 100.0).min(99.0))
}

/// Read at most `limit` bytes as lossy UTF-8 (small helper kept for callers).
pub fn read_to_string_limited(reader: impl Read, limit: usize) -> String {
    let mut buffer = Vec::new();
    let _ = reader.take(limit as u64).read_to_end(&mut buffer);
    String::from_utf8_lossy(&buffer).to_string()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn explicit_percent_wins_and_is_range_checked() {
        assert_eq!(parse_progress_percent(None, Some(42.5)), Some(42.5));
        assert_eq!(
            parse_progress_percent(Some("ignored 90%"), Some(10.0)),
            Some(10.0)
        );
        assert_eq!(parse_progress_percent(None, Some(120.0)), None);
        assert_eq!(parse_progress_percent(None, Some(-1.0)), None);
    }

    #[test]
    fn extracts_percent_from_ffmpeg_style_messages() {
        assert_eq!(
            parse_progress_percent(Some("Downloading FFmpeg... 42% (10/20 bytes)"), None),
            Some(42.0)
        );
        assert_eq!(
            parse_progress_percent(Some("Verifying… 7.5%"), None),
            Some(7.5)
        );
        assert_eq!(
            parse_progress_percent(Some("no percentage here"), None),
            None
        );
    }

    #[test]
    fn parses_ffmpeg_out_time_progress() {
        assert_eq!(
            parse_out_time_percent("out_time_ms=5000000", Some(10.0)),
            Some(50.0)
        );
        assert_eq!(
            parse_out_time_percent("out_time_ms=10000000", Some(10.0)),
            Some(99.0)
        );
        assert_eq!(parse_out_time_percent("out_time_ms=1000000", None), None);
        assert_eq!(parse_out_time_percent("frame=1", Some(10.0)), None);
    }

    #[test]
    fn install_help_mentions_winget_on_windows() {
        let help = install_help();
        if cfg!(windows) {
            assert!(help.contains("winget install Gyan.FFmpeg"));
        } else {
            assert!(help.contains("sudo apt install ffmpeg"));
        }
        assert!(help.contains(FFMPEG_DOWNLOAD_PAGE));
    }

    #[test]
    fn resolves_directory_to_ffmpeg_binary() {
        let dir = std::env::temp_dir();
        let (ffmpeg, ffprobe) = resolve_ffmpeg_pair(&dir, None);
        assert_eq!(
            ffmpeg.file_name().and_then(|n| n.to_str()),
            Some(exe_name("ffmpeg").as_str())
        );
        assert_eq!(
            ffprobe.file_name().and_then(|n| n.to_str()),
            Some(exe_name("ffprobe").as_str())
        );
    }

    #[test]
    fn resolves_explicit_ffprobe() {
        let (_, ffprobe) = resolve_ffmpeg_pair(
            Path::new("/tmp/ffmpeg"),
            Some(Path::new("/tmp/custom-probe")),
        );
        assert_eq!(ffprobe, PathBuf::from("/tmp/custom-probe"));
    }
}
