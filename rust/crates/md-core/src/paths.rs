use std::path::{Path, PathBuf};

pub const APP_USER_DATA_NAME: &str = "Media Downloader";

pub fn home_dir() -> PathBuf {
    std::env::var("USERPROFILE")
        .or_else(|_| std::env::var("HOME"))
        .map(PathBuf::from)
        .unwrap_or_else(|_| PathBuf::from("."))
}

pub fn user_data_dir() -> PathBuf {
    #[cfg(windows)]
    {
        let base = std::env::var("LOCALAPPDATA")
            .map(PathBuf::from)
            .unwrap_or_else(|_| home_dir().join("AppData").join("Local"));
        base.join(APP_USER_DATA_NAME)
    }
    #[cfg(target_os = "macos")]
    {
        home_dir()
            .join("Library")
            .join("Application Support")
            .join(APP_USER_DATA_NAME)
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        let base = std::env::var("XDG_DATA_HOME")
            .map(PathBuf::from)
            .unwrap_or_else(|_| home_dir().join(".local").join("share"));
        base.join(APP_USER_DATA_NAME)
    }
}

pub fn ensure_user_data_dir() -> std::io::Result<PathBuf> {
    let dir = user_data_dir();
    std::fs::create_dir_all(&dir)?;
    std::fs::create_dir_all(dir.join("ffmpeg"))?;
    std::fs::create_dir_all(dir.join("rembg_models"))?;
    std::fs::create_dir_all(dir.join("anika"))?;
    std::fs::create_dir_all(dir.join("yt-dlp"))?;
    Ok(dir)
}

pub fn anika_dir() -> PathBuf {
    user_data_dir().join("anika")
}

pub fn rembg_models_dir() -> PathBuf {
    user_data_dir().join("rembg_models")
}

pub fn ffmpeg_dir() -> PathBuf {
    user_data_dir().join("ffmpeg")
}

pub fn ytdlp_dir() -> PathBuf {
    user_data_dir().join("yt-dlp")
}

pub fn direct_history_path() -> PathBuf {
    user_data_dir().join("direct_download_history.json")
}

/// `UPDATE_CHECK_FILE` — timestamp of the last successful update check.
pub fn update_check_file() -> PathBuf {
    user_data_dir().join("last_update_check.txt")
}

/// `APP_UPDATE_DIR` — staging folder for downloaded app installers.
pub fn app_update_dir() -> PathBuf {
    user_data_dir().join("updates")
}

/// `LEGACY_REMBG_DIR` (`~/.u2net`).
pub fn legacy_rembg_dir() -> PathBuf {
    home_dir().join(".u2net")
}

/// `LEGACY_REMBG_NESTED_DIR` (`~/.rembg`).
pub fn legacy_rembg_nested_dir() -> PathBuf {
    home_dir().join(".rembg")
}

/// `LEGACY_ANIKA_DIR` (`~/.yamos_witch_mate`).
pub fn legacy_anika_dir() -> PathBuf {
    home_dir().join(".yamos_witch_mate")
}

/// Paths the Windows uninstaller removes (app data plus legacy caches).
pub fn uninstall_cleanup_paths() -> Vec<PathBuf> {
    let mut paths = vec![
        user_data_dir(),
        legacy_rembg_dir(),
        legacy_rembg_nested_dir(),
        legacy_anika_dir(),
        std::env::temp_dir().join("media_downloader_bg_remover_diagnostics.txt"),
    ];
    paths.dedup();
    paths
}

fn copy_if_absent(source: &Path, destination: &Path) {
    if source.is_file() && !destination.exists() {
        if let Some(parent) = destination.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let _ = std::fs::copy(source, destination);
    }
}

/// `_migrate_files` + `_migrate_nested_onnx` + `_migrate_tree` from
/// `shared/user_data_paths.py`: pull legacy model/Anika caches into the app dir.
pub fn migrate_legacy_caches() {
    let models = rembg_models_dir();
    let _ = std::fs::create_dir_all(&models);

    let has_onnx = std::fs::read_dir(&models)
        .map(|entries| {
            entries
                .flatten()
                .any(|entry| entry.path().extension().is_some_and(|ext| ext == "onnx"))
        })
        .unwrap_or(false);

    if !has_onnx {
        if let Ok(entries) = std::fs::read_dir(legacy_rembg_dir()) {
            for entry in entries.flatten() {
                let path = entry.path();
                if path.extension().is_some_and(|ext| ext == "onnx") {
                    if let Some(name) = path.file_name() {
                        copy_if_absent(&path, &models.join(name));
                    }
                }
            }
        }
    }

    // ~/.rembg/models/<name>/<name>.onnx -> flat app cache
    let nested = legacy_rembg_nested_dir().join("models");
    if let Ok(dirs) = std::fs::read_dir(&nested) {
        for dir in dirs.flatten() {
            let dir_path = dir.path();
            if !dir_path.is_dir() {
                continue;
            }
            if let Ok(files) = std::fs::read_dir(&dir_path) {
                for file in files.flatten() {
                    let path = file.path();
                    if path.extension().is_some_and(|ext| ext == "onnx") {
                        if let Some(name) = path.file_name() {
                            copy_if_absent(&path, &models.join(name));
                        }
                    }
                }
            }
        }
    }

    let anika = anika_dir();
    let _ = std::fs::create_dir_all(&anika);
    let anika_empty = std::fs::read_dir(&anika)
        .map(|mut entries| entries.next().is_none())
        .unwrap_or(true);
    if anika_empty {
        if let Ok(entries) = std::fs::read_dir(legacy_anika_dir()) {
            for entry in entries.flatten() {
                let path = entry.path();
                if let Some(name) = path.file_name() {
                    copy_if_absent(&path, &anika.join(name));
                }
            }
        }
    }
}

pub fn downloads_dir(folder_name: &str) -> PathBuf {
    home_dir().join("Downloads").join(folder_name)
}

pub fn project_root() -> PathBuf {
    let mut candidates = Vec::new();
    if let Ok(cwd) = std::env::current_dir() {
        candidates.push(cwd);
    }
    if let Ok(exe) = std::env::current_exe() {
        if let Some(parent) = exe.parent() {
            candidates.push(parent.to_path_buf());
        }
    }
    for start in candidates {
        let mut cursor = Some(start.as_path());
        while let Some(dir) = cursor {
            if dir.join("app_flags.json").is_file() {
                return dir.to_path_buf();
            }
            cursor = dir.parent();
        }
    }
    std::env::current_dir().unwrap_or_else(|_| PathBuf::from("."))
}

pub fn app_flags_path() -> PathBuf {
    project_root().join("app_flags.json")
}

/// Locate a bundled asset (`needyamin.jpg`, `needyamin.ico`, …).
///
/// Checks beside the executable (release layout) first, then the development
/// tree, mirroring `shared/resources.py::get_asset_path`.
pub fn asset_path(name: &str) -> Option<PathBuf> {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join(name));
            candidates.push(dir.join("assets").join(name));
        }
    }
    let root = project_root();
    candidates.push(root.join("assets").join(name));
    candidates.push(
        root.join("src")
            .join("desktop_tools")
            .join("app")
            .join("assets")
            .join(name),
    );
    candidates.push(root.join(name));
    candidates.into_iter().find(|path| path.is_file())
}

pub fn bundled_bin_dirs() -> Vec<PathBuf> {
    let mut dirs = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(parent) = exe.parent() {
            dirs.push(parent.to_path_buf());
            dirs.push(parent.join("bin"));
        }
    }
    dirs.push(project_root().join("rust").join("resources").join("bin"));
    dirs
}

pub fn bundled_tool_version(key: &str) -> Option<String> {
    for dir in bundled_bin_dirs() {
        let Ok(text) = std::fs::read_to_string(dir.join("tool_versions.json")) else {
            continue;
        };
        let Ok(value) = serde_json::from_str::<serde_json::Value>(&text) else {
            continue;
        };
        if let Some(tag) = value.get(key).and_then(serde_json::Value::as_str) {
            let tag = tag.trim();
            if !tag.is_empty() {
                return Some(tag.to_string());
            }
        }
    }
    None
}

pub fn exe_sibling(name: &str) -> PathBuf {
    let exe = std::env::current_exe().unwrap_or_else(|_| PathBuf::from(name));
    let file_name = if cfg!(windows) && !name.ends_with(".exe") {
        format!("{name}.exe")
    } else {
        name.to_string()
    };
    exe.parent()
        .unwrap_or_else(|| Path::new("."))
        .join(file_name)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn user_data_dir_uses_media_downloader_folder() {
        let dir = user_data_dir();
        assert!(dir.ends_with("Media Downloader"));
    }

    #[test]
    fn bundled_dirs_include_resources_bin() {
        assert!(bundled_bin_dirs()
            .iter()
            .any(|dir| dir.ends_with(Path::new("rust").join("resources").join("bin"))));
    }
}
