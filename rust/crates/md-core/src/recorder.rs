//! Faithful port of the pure logic in
//! `src/desktop_tools/app/ui/yscreenrecorder_app.py`.
//!
//! Region math, ffmpeg capture command construction, segment concatenation and
//! output naming all mirror the Python recorder. The overlay UI lives in `md-app`.

use std::path::{Path, PathBuf};

/// `RECORD_FRAME_THICKNESS`.
pub const RECORD_FRAME_THICKNESS: i32 = 6;

/// `inset_region_for_frame`'s `min_size`.
pub const MIN_REGION_SIZE: i32 = 16;

/// `SCREEN_RECORDER_OUTPUT_DIRNAME` (runtime default for the output folder name).
pub const OUTPUT_DIRNAME: &str = "YScreenRecorder";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct CaptureRegion {
    pub x: i32,
    pub y: i32,
    pub width: i32,
    pub height: i32,
}

/// Lexically resolve a path (absolute, `.`/`..` collapsed) without filesystem IO.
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

/// `inset_region_for_frame` — shrink the capture box so the colored frame sits
/// outside the recorded pixels. Returns the region unchanged when it is too
/// small, and always yields even dimensions (ffmpeg-friendly).
pub fn inset_region(region: CaptureRegion, thickness: i32) -> CaptureRegion {
    let mut width = region.width - 2 * thickness;
    let mut height = region.height - 2 * thickness;
    if width < MIN_REGION_SIZE || height < MIN_REGION_SIZE {
        return region;
    }
    if width % 2 != 0 {
        width -= 1;
    }
    if height % 2 != 0 {
        height -= 1;
    }
    CaptureRegion {
        x: region.x + thickness,
        y: region.y + thickness,
        width,
        height,
    }
}

/// `recording_frame_rects` — the four bars drawn around the recording area.
pub fn recording_frame_rects(region: CaptureRegion, thickness: i32) -> Vec<CaptureRegion> {
    let inner_h = (region.height - 2 * thickness).max(0);
    vec![
        CaptureRegion {
            x: region.x,
            y: region.y,
            width: region.width,
            height: thickness,
        },
        CaptureRegion {
            x: region.x,
            y: region.y + region.height - thickness,
            width: region.width,
            height: thickness,
        },
        CaptureRegion {
            x: region.x,
            y: region.y + thickness,
            width: thickness,
            height: inner_h,
        },
        CaptureRegion {
            x: region.x + region.width - thickness,
            y: region.y + thickness,
            width: thickness,
            height: inner_h,
        },
    ]
}

/// `_point` — clamp a canvas coordinate to the captured screen bounds.
pub fn clamp_point(x: i32, y: i32, screen_width: i32, screen_height: i32) -> (i32, i32) {
    (x.clamp(0, screen_width - 1), y.clamp(0, screen_height - 1))
}

/// `_normalize_box` — order two corners and reject selections below `minimum_size`.
pub fn normalize_box(
    start: (i32, i32),
    end: (i32, i32),
    minimum_size: i32,
) -> Option<(i32, i32, i32, i32)> {
    let x0 = start.0.min(end.0);
    let y0 = start.1.min(end.1);
    let x1 = start.0.max(end.0);
    let y1 = start.1.max(end.1);
    if x1 - x0 < minimum_size || y1 - y0 < minimum_size {
        return None;
    }
    Some((x0, y0, x1, y1))
}

/// `_normalized_region` — force even width/height, reject tiny selections.
pub fn normalize_region(region: CaptureRegion) -> Result<CaptureRegion, String> {
    let mut width = region.width;
    let mut height = region.height;
    if width % 2 != 0 {
        width -= 1;
    }
    if height % 2 != 0 {
        height -= 1;
    }
    if width < 2 || height < 2 {
        return Err("Selected area is too small to record.".into());
    }
    Ok(CaptureRegion {
        x: region.x,
        y: region.y,
        width,
        height,
    })
}

/// `_record_region` — translate the on-canvas selection into virtual-desktop
/// coordinates. `full` selects the whole virtual screen.
pub fn record_region(
    full: bool,
    selection: Option<(i32, i32, i32, i32)>,
    virtual_x: i32,
    virtual_y: i32,
    screen_width: i32,
    screen_height: i32,
) -> Option<CaptureRegion> {
    if full {
        return Some(CaptureRegion {
            x: virtual_x,
            y: virtual_y,
            width: screen_width,
            height: screen_height,
        });
    }
    let (x0, y0, x1, y1) = selection?;
    Some(CaptureRegion {
        x: virtual_x + x0,
        y: virtual_y + y0,
        width: x1 - x0,
        height: y1 - y0,
    })
}

/// `_build_capture_attempts` (Windows branch) — Desktop Duplication then GDI.
pub fn windows_capture_commands(
    ffmpeg: &Path,
    region: CaptureRegion,
    output: &Path,
) -> Vec<Vec<String>> {
    let common = vec![
        "-c:v".into(),
        "libx264".into(),
        "-preset".into(),
        "veryfast".into(),
        "-crf".into(),
        "23".into(),
        "-pix_fmt".into(),
        "yuv420p".into(),
        "-movflags".into(),
        "+faststart".into(),
        output.display().to_string(),
    ];
    let ddagrab = format!(
        "ddagrab=framerate=30:draw_mouse=1:video_size={}x{}:offset_x={}:offset_y={}",
        region.width, region.height, region.x, region.y
    );
    let mut desktop_duplication = vec![
        ffmpeg.display().to_string(),
        "-y".into(),
        "-f".into(),
        "lavfi".into(),
        "-i".into(),
        ddagrab,
        "-vf".into(),
        "hwdownload,format=bgra,format=yuv420p".into(),
    ];
    desktop_duplication.extend(common.clone());
    let mut gdigrab = vec![
        ffmpeg.display().to_string(),
        "-y".into(),
        "-f".into(),
        "gdigrab".into(),
        "-draw_mouse".into(),
        "1".into(),
        "-framerate".into(),
        "30".into(),
        "-offset_x".into(),
        region.x.to_string(),
        "-offset_y".into(),
        region.y.to_string(),
        "-video_size".into(),
        format!("{}x{}", region.width, region.height),
        "-i".into(),
        "desktop".into(),
    ];
    gdigrab.extend(common);
    vec![desktop_duplication, gdigrab]
}

/// `_build_capture_attempts` (Linux X11 branch).
pub fn linux_x11_command(
    ffmpeg: &Path,
    display: &str,
    region: CaptureRegion,
    output: &Path,
) -> Vec<String> {
    vec![
        ffmpeg.display().to_string(),
        "-y".into(),
        "-f".into(),
        "x11grab".into(),
        "-draw_mouse".into(),
        "1".into(),
        "-framerate".into(),
        "30".into(),
        "-video_size".into(),
        format!("{}x{}", region.width, region.height),
        "-i".into(),
        format!("{display}+{},{}", region.x, region.y),
        "-c:v".into(),
        "libx264".into(),
        "-preset".into(),
        "veryfast".into(),
        "-crf".into(),
        "23".into(),
        "-pix_fmt".into(),
        "yuv420p".into(),
        "-movflags".into(),
        "+faststart".into(),
        output.display().to_string(),
    ]
}

/// `_capture_with_linux_tools` — screenshot commands in Python's attempt order.
pub fn linux_screenshot_commands(output: &Path) -> Vec<Vec<String>> {
    let file = output.display().to_string();
    vec![
        vec!["grim".into(), file.clone()],
        vec!["gnome-screenshot".into(), "-f".into(), file.clone()],
        vec!["scrot".into(), "-o".into(), file.clone()],
        vec!["import".into(), "-window".into(), "root".into(), file],
    ]
}

/// `_write_concat_manifest` — absolute POSIX paths, one `file '...'` per segment.
pub fn concat_list(segment_paths: &[String]) -> String {
    let mut text = String::new();
    for path in segment_paths {
        let absolute = lexical_absolute(Path::new(path));
        let posix = absolute.to_string_lossy().replace('\\', "/");
        text.push_str(&format!("file '{posix}'\n"));
    }
    text
}

/// `_run_concat` — copy concat, then a libx264 re-encode fallback.
pub fn concat_commands(ffmpeg: &Path, manifest: &Path, output: &Path) -> Vec<Vec<String>> {
    let ffmpeg = ffmpeg.display().to_string();
    let manifest = manifest.display().to_string();
    let output = output.display().to_string();
    let copy = vec![
        ffmpeg.clone(),
        "-y".into(),
        "-f".into(),
        "concat".into(),
        "-safe".into(),
        "0".into(),
        "-i".into(),
        manifest.clone(),
        "-c".into(),
        "copy".into(),
        "-movflags".into(),
        "+faststart".into(),
        output.clone(),
    ];
    let reencode = vec![
        ffmpeg,
        "-y".into(),
        "-f".into(),
        "concat".into(),
        "-safe".into(),
        "0".into(),
        "-i".into(),
        manifest,
        "-c:v".into(),
        "libx264".into(),
        "-preset".into(),
        "veryfast".into(),
        "-crf".into(),
        "23".into(),
        "-pix_fmt".into(),
        "yuv420p".into(),
        "-movflags".into(),
        "+faststart".into(),
        output,
    ];
    vec![copy, reencode]
}

/// `_output_path` file name: `yscreenrecorder-<YYYYmmdd-HHMMSS>.mp4`.
pub fn recording_filename(stamp: &str) -> String {
    format!("yscreenrecorder-{stamp}.mp4")
}

/// `_segment_output_path` file name: `segment-<NNN>.mp4` (1-based).
pub fn segment_filename(index: usize) -> String {
    format!("segment-{index:03}.mp4")
}

/// `_session_output_dir` folder name: `ysr-session-<epoch millis>`.
pub fn session_dirname(millis: u64) -> String {
    format!("ysr-session-{millis}")
}

/// `_default_recording_dir` — the ordered candidate folders (writability is
/// checked by the caller).
pub fn recording_dir_candidates(preferred: Option<&Path>) -> Vec<PathBuf> {
    let home = crate::paths::home_dir();
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Some(preferred) = preferred {
        candidates.push(preferred.to_path_buf());
    }
    candidates.push(home.join("Videos").join(OUTPUT_DIRNAME));
    candidates.push(home.join("Downloads").join(OUTPUT_DIRNAME));
    candidates.push(crate::paths::user_data_dir().join(OUTPUT_DIRNAME));
    candidates.push(home.join(OUTPUT_DIRNAME));
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd.join(OUTPUT_DIRNAME));
    }
    candidates.push(std::env::temp_dir().join(OUTPUT_DIRNAME));

    let mut unique: Vec<PathBuf> = Vec::new();
    for candidate in candidates {
        if !unique.contains(&candidate) {
            unique.push(candidate);
        }
    }
    unique
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn inset_region_matches_python() {
        let region = CaptureRegion {
            x: 100,
            y: 100,
            width: 200,
            height: 100,
        };
        assert_eq!(
            inset_region(region, RECORD_FRAME_THICKNESS),
            CaptureRegion {
                x: 106,
                y: 106,
                width: 188,
                height: 88
            }
        );
    }

    #[test]
    fn inset_region_returns_original_when_too_small() {
        let region = CaptureRegion {
            x: 0,
            y: 0,
            width: 20,
            height: 20,
        };
        assert_eq!(inset_region(region, RECORD_FRAME_THICKNESS), region);
    }

    #[test]
    fn inset_region_forces_even_dimensions() {
        let region = CaptureRegion {
            x: 10,
            y: 10,
            width: 101,
            height: 51,
        };
        assert_eq!(
            inset_region(region, RECORD_FRAME_THICKNESS),
            CaptureRegion {
                x: 16,
                y: 16,
                width: 88,
                height: 38
            }
        );
    }

    #[test]
    fn frame_rects_match_python() {
        let region = CaptureRegion {
            x: 100,
            y: 200,
            width: 300,
            height: 150,
        };
        assert_eq!(
            recording_frame_rects(region, RECORD_FRAME_THICKNESS),
            vec![
                CaptureRegion {
                    x: 100,
                    y: 200,
                    width: 300,
                    height: 6
                },
                CaptureRegion {
                    x: 100,
                    y: 344,
                    width: 300,
                    height: 6
                },
                CaptureRegion {
                    x: 100,
                    y: 206,
                    width: 6,
                    height: 138
                },
                CaptureRegion {
                    x: 394,
                    y: 206,
                    width: 6,
                    height: 138
                },
            ]
        );
    }

    #[test]
    fn clamp_point_matches_python() {
        assert_eq!(clamp_point(500, 700, 640, 480), (500, 479));
        assert_eq!(clamp_point(-5, -5, 640, 480), (0, 0));
        assert_eq!(clamp_point(0, 0, 640, 480), (0, 0));
    }

    #[test]
    fn normalize_box_matches_python() {
        assert_eq!(
            normalize_box((10, 10), (110, 60), 12),
            Some((10, 10, 110, 60))
        );
        assert_eq!(
            normalize_box((110, 60), (10, 10), 12),
            Some((10, 10, 110, 60))
        );
        assert_eq!(normalize_box((10, 10), (15, 15), 12), None);
        assert_eq!(normalize_box((10, 10), (12, 12), 2), Some((10, 10, 12, 12)));
    }

    #[test]
    fn normalize_region_matches_python() {
        let region = normalize_region(CaptureRegion {
            x: 1,
            y: 2,
            width: 101,
            height: 51,
        })
        .unwrap();
        assert_eq!(
            region,
            CaptureRegion {
                x: 1,
                y: 2,
                width: 100,
                height: 50
            }
        );
        assert!(normalize_region(CaptureRegion {
            x: 0,
            y: 0,
            width: 1,
            height: 5
        })
        .is_err());
    }

    #[test]
    fn record_region_translates_selection() {
        let full = record_region(true, None, -1920, 0, 3840, 1080).unwrap();
        assert_eq!(
            full,
            CaptureRegion {
                x: -1920,
                y: 0,
                width: 3840,
                height: 1080
            }
        );
        let area = record_region(false, Some((10, 20, 110, 70)), 100, 50, 1920, 1080).unwrap();
        assert_eq!(
            area,
            CaptureRegion {
                x: 110,
                y: 70,
                width: 100,
                height: 50
            }
        );
        assert!(record_region(false, None, 0, 0, 1920, 1080).is_none());
    }

    #[test]
    fn windows_capture_commands_match_python() {
        let region = CaptureRegion {
            x: 10,
            y: 20,
            width: 640,
            height: 480,
        };
        let commands = windows_capture_commands(Path::new("ffmpeg"), region, Path::new("clip.mp4"));
        assert_eq!(commands.len(), 2);
        assert_eq!(
            commands[0],
            vec![
                "ffmpeg",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "ddagrab=framerate=30:draw_mouse=1:video_size=640x480:offset_x=10:offset_y=20",
                "-vf",
                "hwdownload,format=bgra,format=yuv420p",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "clip.mp4",
            ]
        );
        assert_eq!(
            commands[1],
            vec![
                "ffmpeg",
                "-y",
                "-f",
                "gdigrab",
                "-draw_mouse",
                "1",
                "-framerate",
                "30",
                "-offset_x",
                "10",
                "-offset_y",
                "20",
                "-video_size",
                "640x480",
                "-i",
                "desktop",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "clip.mp4",
            ]
        );
    }

    #[test]
    fn linux_x11_command_matches_python() {
        let region = CaptureRegion {
            x: 10,
            y: 20,
            width: 640,
            height: 480,
        };
        assert_eq!(
            linux_x11_command(Path::new("ffmpeg"), ":0", region, Path::new("clip.mp4")),
            vec![
                "ffmpeg",
                "-y",
                "-f",
                "x11grab",
                "-draw_mouse",
                "1",
                "-framerate",
                "30",
                "-video_size",
                "640x480",
                "-i",
                ":0+10,20",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "clip.mp4",
            ]
        );
    }

    #[test]
    fn linux_screenshot_commands_match_python() {
        let commands = linux_screenshot_commands(Path::new("/tmp/shot.png"));
        assert_eq!(
            commands,
            vec![
                vec!["grim", "/tmp/shot.png"],
                vec!["gnome-screenshot", "-f", "/tmp/shot.png"],
                vec!["scrot", "-o", "/tmp/shot.png"],
                vec!["import", "-window", "root", "/tmp/shot.png"],
            ]
        );
    }

    #[test]
    fn concat_list_uses_absolute_posix_paths() {
        let path = std::env::temp_dir().join("segment-001.mp4");
        let text = concat_list(&[path.display().to_string()]);
        let expected = path.to_string_lossy().replace('\\', "/");
        assert_eq!(text, format!("file '{expected}'\n"));
        assert!(!text.contains('\\'));

        let two = concat_list(&["a.mp4".into(), "b.mp4".into()]);
        assert_eq!(two.lines().count(), 2);
        assert!(two.ends_with('\n'));
    }

    #[test]
    fn concat_commands_match_python() {
        let commands = concat_commands(
            Path::new("ffmpeg"),
            Path::new("segments.txt"),
            Path::new("final.mp4"),
        );
        assert_eq!(
            commands[0],
            vec![
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                "segments.txt",
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                "final.mp4",
            ]
        );
        assert_eq!(
            commands[1],
            vec![
                "ffmpeg",
                "-y",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                "segments.txt",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-crf",
                "23",
                "-pix_fmt",
                "yuv420p",
                "-movflags",
                "+faststart",
                "final.mp4",
            ]
        );
    }

    #[test]
    fn output_naming_matches_python() {
        assert_eq!(
            recording_filename("20260101-120000"),
            "yscreenrecorder-20260101-120000.mp4"
        );
        assert_eq!(segment_filename(1), "segment-001.mp4");
        assert_eq!(segment_filename(12), "segment-012.mp4");
        assert_eq!(
            session_dirname(1_700_000_000_000),
            "ysr-session-1700000000000"
        );
    }

    #[test]
    fn recording_dir_candidates_match_python_order() {
        let candidates = recording_dir_candidates(None);
        assert!(candidates[0].ends_with(Path::new("Videos").join(OUTPUT_DIRNAME)));
        assert!(candidates[1].ends_with(Path::new("Downloads").join(OUTPUT_DIRNAME)));
        assert!(candidates.iter().any(|path| path.ends_with(OUTPUT_DIRNAME)));

        let preferred = std::env::temp_dir().join("my-recordings");
        let with_preferred = recording_dir_candidates(Some(&preferred));
        assert_eq!(with_preferred[0], preferred);
    }
}
