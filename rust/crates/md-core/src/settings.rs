//! Application settings persistence (WP1).
//!
//! Ported from `src/desktop_tools/app/media_download.py`:
//! `default_app_settings`, `normalize_bool`, `sanitize_max_files`,
//! `normalize_download_root`, `load_app_settings`, `collect_app_settings`,
//! `save_app_settings`, `apply_download_root`.
//!
//! The settings file is `<user data>/Media Downloader/settings.json`, the same
//! file the Python app reads and writes. A file written by either app must load
//! unchanged in the other.

use std::path::{Path, PathBuf};

use serde_json::{Map, Value};

use crate::paths::{home_dir, user_data_dir, APP_USER_DATA_NAME};

/// Root folder name for downloads (runtime_flags `DOWNLOAD_ROOT_DIRNAME`).
pub const DOWNLOAD_ROOT_DIRNAME: &str = "AnsNewTech Downloads";

pub const VALID_VIDEO_QUALITIES: [&str; 5] = ["best", "1080", "720", "480", "360"];
pub const VALID_AUDIO_QUALITIES: [&str; 5] = ["320", "256", "192", "128", "96"];
pub const VALID_FORMATS: [&str; 3] = ["mp4", "webm", "mkv"];

/// Persisted settings mirroring the Python `app_settings` dict.
#[derive(Debug, Clone, PartialEq)]
pub struct AppSettings {
    pub download_root: PathBuf,
    pub video_quality: String,
    pub audio_quality: String,
    pub format: String,
    pub download_playlist: bool,
    pub max_files: String,
}

impl Default for AppSettings {
    fn default() -> Self {
        Self {
            download_root: default_downloads_path(),
            video_quality: "best".into(),
            audio_quality: "320".into(),
            format: "mp4".into(),
            download_playlist: false,
            max_files: "100".into(),
        }
    }
}

/// `Path.home() / "Downloads" / DOWNLOAD_ROOT_DIRNAME`.
pub fn default_downloads_path() -> PathBuf {
    home_dir().join("Downloads").join(DOWNLOAD_ROOT_DIRNAME)
}

/// Path of the settings file inside the app data directory.
pub fn settings_file() -> PathBuf {
    user_data_dir().join("settings.json")
}

/// Reproduce Python's `str()` for the JSON scalar types used here.
fn py_str(value: &Value) -> String {
    match value {
        Value::Null => "None".into(),
        Value::Bool(true) => "True".into(),
        Value::Bool(false) => "False".into(),
        Value::Number(number) => {
            if let Some(int) = number.as_i64() {
                int.to_string()
            } else if let Some(uint) = number.as_u64() {
                uint.to_string()
            } else if let Some(float) = number.as_f64() {
                // Python prints 100.0 for integral floats, Rust prints "100".
                let text = float.to_string();
                if text.contains('.') || text.contains('e') || text.contains('E') {
                    text
                } else {
                    format!("{text}.0")
                }
            } else {
                number.to_string()
            }
        }
        Value::String(text) => text.clone(),
        other => other.to_string(),
    }
}

/// `normalize_bool`: bool passthrough, common strings, otherwise truthiness.
pub fn normalize_bool(value: &Value) -> bool {
    match value {
        Value::Bool(flag) => *flag,
        Value::String(text) => matches!(
            text.trim().to_ascii_lowercase().as_str(),
            "1" | "true" | "yes" | "on"
        ),
        Value::Null => false,
        Value::Number(number) => number.as_f64().map(|n| n != 0.0).unwrap_or(false),
        Value::Array(items) => !items.is_empty(),
        Value::Object(map) => !map.is_empty(),
    }
}

/// `sanitize_max_files`: `max(1, int(str(value).strip()))` or `"100"`.
pub fn sanitize_max_files(value: &Value) -> String {
    let text = py_str(value);
    match crate::pyint::py_int(text.trim()) {
        Some(number) => std::cmp::max(1, number).to_string(),
        None => "100".into(),
    }
}

/// Expand a leading `~` the way `pathlib.Path.expanduser()` does.
fn expanduser(path: &str) -> PathBuf {
    if let Some(rest) = path.strip_prefix('~') {
        let rest = rest.trim_start_matches(['/', '\\']);
        if rest.is_empty() {
            return home_dir();
        }
        return home_dir().join(rest);
    }
    PathBuf::from(path)
}

/// `normalize_download_root`: valid path, with the legacy rename rule.
pub fn normalize_download_root(value: &Value) -> PathBuf {
    let path = match value {
        Value::String(text) if !text.is_empty() => expanduser(text),
        _ => return default_downloads_path(),
    };
    if path.file_name().and_then(|name| name.to_str()) == Some("Yamin Downloader") {
        return path
            .parent()
            .map(|parent| parent.join(DOWNLOAD_ROOT_DIRNAME))
            .unwrap_or_else(default_downloads_path);
    }
    path
}

/// Load settings from an explicit file path (used by tests and callers).
pub fn load_from(path: &Path) -> AppSettings {
    let mut merged: Map<String, Value> = Map::new();
    merged.insert(
        "download_root".into(),
        Value::String(default_downloads_path().to_string_lossy().to_string()),
    );
    merged.insert("video_quality".into(), Value::String("best".into()));
    merged.insert("audio_quality".into(), Value::String("320".into()));
    merged.insert("format".into(), Value::String("mp4".into()));
    merged.insert("download_playlist".into(), Value::Bool(false));
    merged.insert("max_files".into(), Value::String("100".into()));

    if let Ok(text) = std::fs::read_to_string(path) {
        if let Ok(Value::Object(loaded)) = serde_json::from_str::<Value>(&text) {
            for (key, value) in loaded {
                merged.insert(key, value);
            }
        }
    }

    let previous_root = merged
        .get("download_root")
        .filter(|value| truthy(value))
        .map(py_str)
        .unwrap_or_default();
    let root = normalize_download_root(merged.get("download_root").unwrap_or(&Value::Null));
    let root_text = root.to_string_lossy().to_string();

    let video_quality = pick(merged.get("video_quality"), &VALID_VIDEO_QUALITIES, "best");
    let audio_quality = pick(merged.get("audio_quality"), &VALID_AUDIO_QUALITIES, "320");
    let format = pick(merged.get("format"), &VALID_FORMATS, "mp4");
    let download_playlist = normalize_bool(merged.get("download_playlist").unwrap_or(&Value::Null));
    let max_files = sanitize_max_files(merged.get("max_files").unwrap_or(&Value::Null));

    let settings = AppSettings {
        download_root: root,
        video_quality,
        audio_quality,
        format,
        download_playlist,
        max_files,
    };

    // Python rewrites the file when the normalized root differs from what was stored.
    if !previous_root.is_empty() && previous_root != root_text {
        let _ = save_to(path, &settings);
    }

    settings
}

/// Load settings from the default location.
pub fn load() -> AppSettings {
    load_from(&settings_file())
}

fn truthy(value: &Value) -> bool {
    match value {
        Value::Null => false,
        Value::Bool(flag) => *flag,
        Value::String(text) => !text.is_empty(),
        Value::Number(number) => number.as_f64().map(|n| n != 0.0).unwrap_or(false),
        Value::Array(items) => !items.is_empty(),
        Value::Object(map) => !map.is_empty(),
    }
}

fn pick(value: Option<&Value>, allowed: &[&str], fallback: &str) -> String {
    if let Some(Value::String(text)) = value {
        if allowed.contains(&text.as_str()) {
            return text.clone();
        }
    }
    fallback.to_string()
}

/// Serialize settings with the same key order Python writes.
pub fn to_value(settings: &AppSettings) -> Value {
    let mut map = Map::new();
    map.insert(
        "download_root".into(),
        Value::String(settings.download_root.to_string_lossy().to_string()),
    );
    map.insert(
        "video_quality".into(),
        Value::String(settings.video_quality.clone()),
    );
    map.insert(
        "audio_quality".into(),
        Value::String(settings.audio_quality.clone()),
    );
    map.insert("format".into(), Value::String(settings.format.clone()));
    map.insert(
        "download_playlist".into(),
        Value::Bool(settings.download_playlist),
    );
    map.insert(
        "max_files".into(),
        Value::String(settings.max_files.clone()),
    );
    Value::Object(map)
}

/// Persist settings to an explicit file, creating parent directories.
pub fn save_to(path: &Path, settings: &AppSettings) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let text = serde_json::to_string_pretty(&to_value(settings)).map_err(std::io::Error::other)?;
    std::fs::write(path, text)
}

/// Persist settings to the default location.
pub fn save(settings: &AppSettings) -> std::io::Result<()> {
    save_to(&settings_file(), settings)
}

/// Output subdirectories derived from the download root (video/audio/playlists/files).
#[derive(Debug, Clone, PartialEq)]
pub struct OutputDirs {
    pub root: PathBuf,
    pub video: PathBuf,
    pub audio: PathBuf,
    pub playlists: PathBuf,
    pub files: PathBuf,
}

/// `refresh_output_directories` + `verify_output_directories`: derive and create dirs.
pub fn output_dirs(root: &Path) -> OutputDirs {
    let dirs = OutputDirs {
        root: root.to_path_buf(),
        video: root.join("video"),
        audio: root.join("audio"),
        playlists: root.join("playlists"),
        files: root.join("files"),
    };
    for dir in [&dirs.video, &dirs.audio, &dirs.playlists, &dirs.files] {
        let _ = std::fs::create_dir_all(dir);
    }
    dirs
}

/// Convenience used by the hub header.
pub fn app_user_data_name() -> &'static str {
    APP_USER_DATA_NAME
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn defaults_match_python() {
        let settings = AppSettings::default();
        assert_eq!(settings.video_quality, "best");
        assert_eq!(settings.audio_quality, "320");
        assert_eq!(settings.format, "mp4");
        assert!(!settings.download_playlist);
        assert_eq!(settings.max_files, "100");
        assert!(settings.download_root.ends_with(DOWNLOAD_ROOT_DIRNAME));
    }

    #[test]
    fn normalize_bool_rules() {
        assert!(normalize_bool(&json!(true)));
        assert!(!normalize_bool(&json!(false)));
        assert!(normalize_bool(&json!("yes")));
        assert!(normalize_bool(&json!(" ON ")));
        assert!(normalize_bool(&json!("1")));
        assert!(!normalize_bool(&json!("no")));
        assert!(!normalize_bool(&json!(0)));
        assert!(normalize_bool(&json!(2)));
        assert!(!normalize_bool(&Value::Null));
    }

    #[test]
    fn sanitize_max_files_rules() {
        assert_eq!(sanitize_max_files(&json!("100")), "100");
        assert_eq!(sanitize_max_files(&json!(100)), "100");
        assert_eq!(sanitize_max_files(&json!(" 7 ")), "7");
        assert_eq!(sanitize_max_files(&json!(0)), "1");
        assert_eq!(sanitize_max_files(&json!(-5)), "1");
        assert_eq!(sanitize_max_files(&json!("abc")), "100");
        assert_eq!(sanitize_max_files(&json!(100.0)), "100");
        assert_eq!(sanitize_max_files(&Value::Null), "100");
    }

    #[test]
    fn legacy_root_is_renamed() {
        let normalized = normalize_download_root(&json!("/tmp/Yamin Downloader"));
        assert!(normalized.ends_with(DOWNLOAD_ROOT_DIRNAME));
    }

    #[test]
    fn invalid_values_fall_back_to_defaults() {
        let dir = std::env::temp_dir().join(format!("md-settings-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let path = dir.join("settings.json");
        std::fs::write(
            &path,
            r#"{"video_quality":"9999","audio_quality":"1","format":"avi","download_playlist":"yes","max_files":"x"}"#,
        )
        .unwrap();
        let settings = load_from(&path);
        assert_eq!(settings.video_quality, "best");
        assert_eq!(settings.audio_quality, "320");
        assert_eq!(settings.format, "mp4");
        assert!(settings.download_playlist);
        assert_eq!(settings.max_files, "100");
        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn round_trip_preserves_keys() {
        let dir = std::env::temp_dir().join(format!("md-settings-rt-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let path = dir.join("settings.json");
        let settings = AppSettings {
            download_root: dir.join("downloads"),
            video_quality: "720".into(),
            audio_quality: "128".into(),
            format: "mkv".into(),
            download_playlist: true,
            max_files: "5".into(),
        };
        save_to(&path, &settings).unwrap();
        let text = std::fs::read_to_string(&path).unwrap();
        for key in [
            "download_root",
            "video_quality",
            "audio_quality",
            "format",
            "download_playlist",
            "max_files",
        ] {
            assert!(text.contains(key), "missing key {key}");
        }
        let loaded = load_from(&path);
        assert_eq!(loaded, settings);
        let _ = std::fs::remove_dir_all(dir);
    }

    #[test]
    fn output_dirs_created() {
        let dir = std::env::temp_dir().join(format!("md-outdirs-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let dirs = output_dirs(&dir);
        assert!(dirs.video.is_dir());
        assert!(dirs.audio.is_dir());
        assert!(dirs.playlists.is_dir());
        assert!(dirs.files.is_dir());
        let _ = std::fs::remove_dir_all(dir);
    }
}
