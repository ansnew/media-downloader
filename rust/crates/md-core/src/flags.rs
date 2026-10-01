use std::collections::BTreeMap;
use std::fs;
use std::path::Path;

use serde_json::{Map, Value};

use crate::paths::app_flags_path;

#[derive(Debug, Clone)]
pub struct AppFlags {
    pub debug_logging: bool,
    pub disabled_domains: Vec<String>,
    pub hotkeys: BTreeMap<String, String>,
    pub version: String,
    pub background_remover_version: String,
    pub download_root_dirname: String,
    pub screen_recorder_output_dirname: String,
    pub screenshot_dim_alpha: f32,
    pub github_repo: String,
    pub packaged_auto_update: bool,
    /// Polling / UI timing knobs (runtime_flags DEFAULT_APP_FLAGS).
    pub ui_queue_poll_ms: u64,
    pub clipboard_poll_ms_active: u64,
    pub clipboard_poll_ms_background: u64,
    pub clipboard_recent_limit: u64,
    pub progress_log_min_interval_ms: u64,
    pub progress_ui_min_interval_ms: u64,
    pub max_log_lines: usize,
    pub themes: BTreeMap<String, Value>,
    pub source_auto_pull: bool,
    pub source_auto_restart_after_pull: bool,
    pub source_remote: String,
    pub source_branch: String,
}

impl Default for AppFlags {
    fn default() -> Self {
        let mut hotkeys = BTreeMap::new();
        hotkeys.insert("converter".into(), "Ctrl+Shift+V".into());
        hotkeys.insert("background_remover".into(), "Ctrl+Shift+B".into());
        hotkeys.insert("screenshot".into(), "Ctrl+Shift+Y".into());
        hotkeys.insert("screen_recorder".into(), "Ctrl+Shift+R".into());
        hotkeys.insert("anika".into(), "Ctrl+Shift+A".into());
        hotkeys.insert("record_pause".into(), "Ctrl+Shift+P".into());
        hotkeys.insert("record_finish".into(), "Ctrl+Shift+S".into());
        let mut themes = BTreeMap::new();
        for name in [
            "media_downloader",
            "converter",
            "background_remover",
            "screenshot",
            "screen_recorder",
        ] {
            themes.insert(name.to_string(), Value::Object(Map::new()));
        }
        Self {
            debug_logging: false,
            disabled_domains: Vec::new(),
            hotkeys,
            version: "3.0.0".into(),
            background_remover_version: "1.0.0".into(),
            download_root_dirname: "AnsNewTech Downloads".into(),
            screen_recorder_output_dirname: "YScreenRecorder".into(),
            screenshot_dim_alpha: 0.42,
            github_repo: "needyamin/media-downloader".into(),
            packaged_auto_update: true,
            ui_queue_poll_ms: 150,
            clipboard_poll_ms_active: 1200,
            clipboard_poll_ms_background: 2500,
            clipboard_recent_limit: 10,
            progress_log_min_interval_ms: 1500,
            progress_ui_min_interval_ms: 250,
            max_log_lines: 400,
            themes,
            source_auto_pull: true,
            source_auto_restart_after_pull: false,
            source_remote: "origin".into(),
            source_branch: "auto".into(),
        }
    }
}

impl AppFlags {
    pub fn hotkey(&self, key: &str) -> String {
        if let Some(value) = self
            .hotkeys
            .get(key)
            .cloned()
            .filter(|value| !value.trim().is_empty())
        {
            return value;
        }
        // `HOTKEY_ANIKA` falls back to the legacy "yfun" key before the default.
        if key == "anika" {
            if let Some(legacy) = self
                .hotkeys
                .get("yfun")
                .cloned()
                .filter(|value| !value.trim().is_empty())
            {
                return legacy;
            }
        }
        AppFlags::default()
            .hotkeys
            .get(key)
            .cloned()
            .unwrap_or_default()
    }

    pub fn load() -> Self {
        Self::load_from(&app_flags_path())
    }

    pub fn load_from(path: &Path) -> Self {
        let Ok(text) = fs::read_to_string(path) else {
            return Self::default();
        };
        let Ok(value) = serde_json::from_str::<Value>(&text) else {
            return Self::default();
        };
        let Some(map) = value.as_object() else {
            return Self::default();
        };
        Self::from_map(map)
    }

    fn from_map(map: &Map<String, Value>) -> Self {
        let mut flags = Self::default();
        if let Some(value) = map.get("debug_logging").and_then(Value::as_bool) {
            flags.debug_logging = value;
        }
        if let Some(domains) = map.get("disabled_domains").and_then(Value::as_array) {
            flags.disabled_domains = domains
                .iter()
                .filter_map(|item| item.as_str().map(str::to_string))
                .collect();
        }
        if let Some(hotkeys) = map.get("hotkeys").and_then(Value::as_object) {
            for (key, value) in hotkeys {
                if let Some(text) = value.as_str() {
                    let trimmed = text.trim();
                    if !trimmed.is_empty() {
                        flags.hotkeys.insert(key.clone(), trimmed.to_string());
                    }
                }
            }
        }
        if let Some(versions) = map.get("versions").and_then(Value::as_object) {
            if let Some(version) = versions.get("media_downloader").and_then(Value::as_str) {
                if !version.trim().is_empty() {
                    flags.version = version.trim().to_string();
                }
            }
            if let Some(version) = versions.get("background_remover").and_then(Value::as_str) {
                if !version.trim().is_empty() {
                    flags.background_remover_version = version.trim().to_string();
                }
            }
        }
        if let Some(paths) = map.get("paths").and_then(Value::as_object) {
            if let Some(name) = paths.get("download_root_dirname").and_then(Value::as_str) {
                if !name.trim().is_empty() {
                    flags.download_root_dirname = name.trim().to_string();
                }
            }
            if let Some(name) = paths
                .get("screen_recorder_output_dirname")
                .and_then(Value::as_str)
            {
                if !name.trim().is_empty() {
                    flags.screen_recorder_output_dirname = name.trim().to_string();
                }
            }
        }
        if let Some(ui) = map.get("ui").and_then(Value::as_object) {
            if let Some(alpha) = ui.get("screenshot_dim_alpha").and_then(Value::as_f64) {
                flags.screenshot_dim_alpha = alpha as f32;
            }
        }
        if let Some(updates) = map.get("updates").and_then(Value::as_object) {
            if let Some(repo) = updates.get("github_repo").and_then(Value::as_str) {
                if !repo.trim().is_empty() {
                    flags.github_repo = repo.trim().to_string();
                }
            }
            if let Some(enabled) = updates.get("packaged_auto_update").and_then(Value::as_bool) {
                flags.packaged_auto_update = enabled;
            }
            if let Some(enabled) = updates.get("source_auto_pull").and_then(Value::as_bool) {
                flags.source_auto_pull = enabled;
            }
            if let Some(enabled) = updates
                .get("source_auto_restart_after_pull")
                .and_then(Value::as_bool)
            {
                flags.source_auto_restart_after_pull = enabled;
            }
            if let Some(remote) = updates.get("source_remote").and_then(Value::as_str) {
                if !remote.trim().is_empty() {
                    flags.source_remote = remote.trim().to_string();
                }
            }
            if let Some(branch) = updates.get("source_branch").and_then(Value::as_str) {
                if !branch.trim().is_empty() {
                    flags.source_branch = branch.trim().to_string();
                }
            }
        }
        if let Some(themes) = map.get("themes").and_then(Value::as_object) {
            for (key, value) in themes {
                if value.is_object() {
                    flags.themes.insert(key.clone(), value.clone());
                }
            }
        }
        flags.ui_queue_poll_ms = clamp_int(map.get("ui_queue_poll_ms"), 50, flags.ui_queue_poll_ms);
        flags.clipboard_poll_ms_active = clamp_int(
            map.get("clipboard_poll_ms_active"),
            250,
            flags.clipboard_poll_ms_active,
        );
        flags.clipboard_poll_ms_background = clamp_int(
            map.get("clipboard_poll_ms_background"),
            500,
            flags.clipboard_poll_ms_background,
        );
        flags.clipboard_recent_limit = clamp_int(
            map.get("clipboard_recent_limit"),
            1,
            flags.clipboard_recent_limit,
        );
        flags.progress_log_min_interval_ms = clamp_int(
            map.get("progress_log_min_interval_ms"),
            250,
            flags.progress_log_min_interval_ms,
        );
        flags.progress_ui_min_interval_ms = clamp_int(
            map.get("progress_ui_min_interval_ms"),
            100,
            flags.progress_ui_min_interval_ms,
        );
        flags.max_log_lines =
            clamp_int(map.get("max_log_lines"), 50, flags.max_log_lines as u64) as usize;
        flags
    }
}

/// `max(minimum, int(value))` with the current value as the fallback.
fn clamp_int(value: Option<&Value>, minimum: u64, fallback: u64) -> u64 {
    let raw = match value {
        Some(Value::Number(number)) => number.as_f64(),
        Some(Value::String(text)) => text.trim().parse::<f64>().ok(),
        _ => None,
    };
    match raw {
        Some(number) if number.is_finite() => std::cmp::max(minimum, number as u64),
        _ => fallback,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Write;

    #[test]
    fn loads_hotkeys_domains_and_version() {
        let dir = std::env::temp_dir().join(format!("md-flags-{}", std::process::id()));
        let _ = fs::create_dir_all(&dir);
        let path = dir.join("app_flags.json");
        let mut file = fs::File::create(&path).unwrap();
        write!(
            file,
            r#"{{
                "disabled_domains": ["youtubes.com"],
                "hotkeys": {{"converter": "Ctrl+Alt+V"}},
                "versions": {{"media_downloader": "9.9.9"}},
                "paths": {{"download_root_dirname": "My Downloads"}},
                "ui": {{"screenshot_dim_alpha": 0.5}},
                "updates": {{"github_repo": "example/repo", "packaged_auto_update": false}}
            }}"#
        )
        .unwrap();
        let flags = AppFlags::load_from(&path);
        assert_eq!(flags.disabled_domains, vec!["youtubes.com".to_string()]);
        assert_eq!(flags.hotkey("converter"), "Ctrl+Alt+V");
        assert_eq!(flags.hotkey("anika"), "Ctrl+Shift+A");
        assert_eq!(flags.version, "9.9.9");
        assert_eq!(flags.download_root_dirname, "My Downloads");
        assert!((flags.screenshot_dim_alpha - 0.5).abs() < f32::EPSILON);
        assert_eq!(flags.github_repo, "example/repo");
        assert!(!flags.packaged_auto_update);
        let _ = fs::remove_dir_all(dir);
    }
}
