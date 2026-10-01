//! Screenshot / capture support (WP5).
//!
//! Ported from `src/desktop_tools/shared/capture_support.py`: Linux session
//! detection, Linux capture/clipboard command selection, clipboard image
//! suffix rules, and `unique_png` naming used by the screenshot tool.

use std::path::{Path, PathBuf};

use image::RgbaImage;

/// Linux display server, mirroring `get_linux_session_type`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum SessionType {
    X11,
    Wayland,
}

/// `get_linux_session_type`: honour `XDG_SESSION_TYPE`, then `WAYLAND_DISPLAY`, then `DISPLAY`.
pub fn linux_session_type() -> Option<SessionType> {
    if !cfg!(target_os = "linux") {
        return None;
    }
    let explicit = std::env::var("XDG_SESSION_TYPE")
        .unwrap_or_default()
        .trim()
        .to_ascii_lowercase();
    match explicit.as_str() {
        "x11" => return Some(SessionType::X11),
        "wayland" => return Some(SessionType::Wayland),
        _ => {}
    }
    if std::env::var("WAYLAND_DISPLAY").is_ok() {
        return Some(SessionType::Wayland);
    }
    if std::env::var("DISPLAY").is_ok() {
        return Some(SessionType::X11);
    }
    None
}

pub fn is_linux_wayland() -> bool {
    linux_session_type() == Some(SessionType::Wayland)
}

pub fn is_linux_x11() -> bool {
    linux_session_type() == Some(SessionType::X11)
}

/// `get_linux_display_name`: the X11 `DISPLAY`, trimmed, or `None`.
pub fn linux_display_name() -> Option<String> {
    let display = std::env::var("DISPLAY").unwrap_or_default();
    let display = display.trim();
    if display.is_empty() {
        None
    } else {
        Some(display.to_string())
    }
}

/// Image file extensions accepted from a file-path clipboard payload.
pub const CLIPBOARD_IMAGE_SUFFIXES: [&str; 8] = [
    ".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".tif", ".tiff",
];

/// True when a clipboard file path looks like an image.
pub fn is_clipboard_image_path(path: &Path) -> bool {
    path.extension()
        .and_then(|ext| ext.to_str())
        .map(|ext| {
            let dotted = format!(".{}", ext.to_ascii_lowercase());
            CLIPBOARD_IMAGE_SUFFIXES.contains(&dotted.as_str())
        })
        .unwrap_or(false)
}

/// `unique_png`: append `-1`, `-2`, ... until the name is free.
pub fn unique_png(path: &Path) -> PathBuf {
    if !path.exists() {
        return path.to_path_buf();
    }
    let stem = path
        .file_stem()
        .and_then(|name| name.to_str())
        .unwrap_or("image");
    let parent = path.parent().unwrap_or_else(|| Path::new("."));
    for index in 1..1000 {
        let candidate = parent.join(format!("{stem}-{index}.png"));
        if !candidate.exists() {
            return candidate;
        }
    }
    path.to_path_buf()
}

/// Python's screenshot save name stamp: `YYYYmmdd-HHMMSS` in local time.
pub fn timestamp_stamp() -> String {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|value| value.as_secs() as i64)
        .unwrap_or(0);
    let (year, month, day, hour, minute, second) = civil_from_unix(now);
    format!("{year:04}{month:02}{day:02}-{hour:02}{minute:02}{second:02}")
}

/// Local-time calendar parts from a unix timestamp (no external crate needed).
fn civil_from_unix(seconds: i64) -> (i64, u32, u32, u32, u32, u32) {
    let tz_offset = local_utc_offset_seconds();
    let seconds = seconds + tz_offset;
    let days = seconds.div_euclid(86_400);
    let rem = seconds.rem_euclid(86_400);
    let hour = (rem / 3600) as u32;
    let minute = ((rem % 3600) / 60) as u32;
    let second = (rem % 60) as u32;
    // Howard Hinnant's civil-from-days algorithm.
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    let year = if m <= 2 { y + 1 } else { y };
    (year, m, d, hour, minute, second)
}

/// Best-effort local UTC offset in seconds (0 when it cannot be determined).
#[cfg(windows)]
fn local_utc_offset_seconds() -> i64 {
    use windows_sys::Win32::System::Time::{GetTimeZoneInformation, TIME_ZONE_INFORMATION};
    let mut info: TIME_ZONE_INFORMATION = unsafe { std::mem::zeroed() };
    let result = unsafe { GetTimeZoneInformation(&mut info) };
    if result == 0xFFFF_FFFF {
        return 0;
    }
    -((info.Bias as i64) * 60)
}

#[cfg(not(windows))]
fn local_utc_offset_seconds() -> i64 {
    0
}

/// Linux clipboard image read commands, in preference order.
pub fn linux_clipboard_read_commands() -> Vec<Vec<String>> {
    let mut commands = Vec::new();
    if is_linux_wayland() && which("wl-paste") {
        commands.push(vec!["wl-paste".into(), "--type".into(), "image/png".into()]);
    }
    if which("xclip") {
        commands.push(vec![
            "xclip".into(),
            "-selection".into(),
            "clipboard".into(),
            "-t".into(),
            "image/png".into(),
            "-o".into(),
        ]);
    }
    commands
}

/// Linux clipboard image write commands, in preference order.
pub fn linux_clipboard_write_commands() -> Vec<Vec<String>> {
    let mut commands = Vec::new();
    if is_linux_wayland() && which("wl-copy") {
        commands.push(vec!["wl-copy".into(), "--type".into(), "image/png".into()]);
    }
    if which("xclip") {
        commands.push(vec![
            "xclip".into(),
            "-selection".into(),
            "clipboard".into(),
            "-t".into(),
            "image/png".into(),
            "-i".into(),
        ]);
    }
    commands
}

/// Copy an RGBA image to the system clipboard.
pub fn copy_image_to_clipboard(image: &RgbaImage) -> Result<(), String> {
    let mut clipboard = arboard::Clipboard::new().map_err(|err| err.to_string())?;
    clipboard
        .set_image(arboard::ImageData {
            width: image.width() as usize,
            height: image.height() as usize,
            bytes: std::borrow::Cow::Owned(image.as_raw().clone()),
        })
        .map_err(|err| err.to_string())
}

fn which(program: &str) -> bool {
    let Some(paths) = std::env::var_os("PATH") else {
        return false;
    };
    std::env::split_paths(&paths).any(|dir| dir.join(program).is_file())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn unique_png_appends_index() {
        let dir = std::env::temp_dir().join(format!("md-png-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let base = dir.join("shot.png");
        std::fs::write(&base, b"x").unwrap();
        let second = unique_png(&base);
        assert_eq!(second.file_name().unwrap(), "shot-1.png");
        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn clipboard_suffix_detection() {
        assert!(is_clipboard_image_path(Path::new("C:/a/b.PNG")));
        assert!(is_clipboard_image_path(Path::new("/tmp/x.jpeg")));
        assert!(!is_clipboard_image_path(Path::new("/tmp/x.txt")));
    }
}
