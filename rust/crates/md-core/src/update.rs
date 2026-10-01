//! Python `media_download.py` update system, ported 1:1:
//! `fetch_latest_release_info`, `get_preferred_update_asset`,
//! `get_version_comparison_info`, `parse_version_parts`, `compare_versions`,
//! `should_check_for_updates`, `update_check_timestamp`,
//! `_last_update_check_label`, `get_app_update_dir`,
//! `download_and_install_update`, `build_background_update_script`,
//! `launch_background_update_installer`, `check_and_apply_source_git_update`
//! and its git helpers.

use serde_json::Value;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use crate::flags::AppFlags;
use crate::paths;

/// Python: `time_since_last_check >= 86400  # 24 hours in seconds`.
pub const UPDATE_CHECK_INTERVAL_SECS: f64 = 86400.0;

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct ReleaseAsset {
    pub name: String,
    pub url: String,
}

/// Python `_update_system_state["release_info"]` (the dict returned by
/// `fetch_latest_release_info`), reduced to the fields the UI and apply path read.
#[derive(Debug, Clone)]
pub struct ReleaseCheck {
    pub ok: bool,
    pub error: Option<String>,
    /// The full release JSON, kept like Python's `info["release"]`.
    pub release: Value,
    pub latest_version: String,
    pub current_version: String,
    pub is_newer: bool,
    pub comparison: String,
    pub release_url: String,
    /// `get_preferred_update_asset(release, require_installer=True)`.
    pub installer: Option<ReleaseAsset>,
}

impl ReleaseCheck {
    fn failed(error: String, release_url: String, current_version: &str) -> Self {
        Self {
            ok: false,
            error: Some(error),
            release: Value::Null,
            latest_version: String::new(),
            current_version: current_version.to_string(),
            is_newer: false,
            comparison: String::new(),
            release_url,
            installer: None,
        }
    }
}

/// `get_update_headers` semantics are inlined into the reqwest client's
/// `user_agent` plus the per-request `Accept` header below.
/// `parse_version_parts`: convert a version string like v1.2.3 into comparable
/// integer parts. Non digit/dot characters are dropped, unparsable parts become 0.
pub fn parse_version_parts(version: &str) -> Vec<u64> {
    let trimmed = version.trim();
    let stripped = if trimmed
        .chars()
        .next()
        .map(|first| first.eq_ignore_ascii_case(&'v'))
        .unwrap_or(false)
    {
        &trimmed[1..]
    } else {
        trimmed
    };
    let filtered: String = stripped
        .chars()
        .filter(|ch| ch.is_ascii_digit() || *ch == '.')
        .collect();
    if filtered.is_empty() {
        return vec![0];
    }
    filtered
        .split('.')
        .map(|part| part.parse::<u64>().unwrap_or(0))
        .collect()
}

/// `get_version_comparison_info`: `(is_newer, message)` with Python's exact texts.
pub fn version_comparison(latest_version: &str, current_version: &str) -> (bool, String) {
    let latest_version = latest_version.trim();
    let current_version = current_version.trim();
    if latest_version.is_empty() {
        return (false, "Latest version is missing.".into());
    }
    if current_version.is_empty() {
        return (
            true,
            format!("Current version is missing, so {latest_version} is treated as newer."),
        );
    }
    let mut latest = parse_version_parts(latest_version);
    let mut current = parse_version_parts(current_version);
    let max_len = latest.len().max(current.len());
    latest.resize(max_len, 0);
    current.resize(max_len, 0);
    if latest > current {
        (
            true,
            format!("{latest_version} is newer than {current_version}."),
        )
    } else if latest < current {
        (
            false,
            format!("{latest_version} is older than {current_version}."),
        )
    } else {
        (false, format!("Versions are equal ({current_version})."))
    }
}

/// `compare_versions`: True when `v1` counts as newer than `v2`.
pub fn version_is_newer(v1: &str, v2: &str) -> bool {
    version_comparison(v1, v2).0
}

/// `get_preferred_update_asset`: pick the safest release asset for the updater.
pub fn preferred_asset(release: &Value, require_installer: bool) -> Option<ReleaseAsset> {
    let assets = release.get("assets").and_then(Value::as_array)?;
    let is_exe = |asset: &Value| -> bool {
        asset
            .get("name")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_ascii_lowercase()
            .ends_with(".exe")
    };
    let is_installer = |asset: &Value| -> bool {
        let name = asset
            .get("name")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_ascii_lowercase();
        name.contains("setup") || name.contains("installer")
    };
    let pick = |assets: &[&Value]| -> Option<ReleaseAsset> {
        assets.first().and_then(|asset| {
            Some(ReleaseAsset {
                name: asset.get("name").and_then(Value::as_str)?.to_string(),
                url: asset
                    .get("browser_download_url")
                    .and_then(Value::as_str)?
                    .to_string(),
            })
        })
    };
    let installer_assets: Vec<&Value> = assets
        .iter()
        .filter(|asset| is_exe(asset) && is_installer(asset))
        .collect();
    if require_installer {
        return pick(&installer_assets);
    }
    if !installer_assets.is_empty() {
        return pick(&installer_assets);
    }
    let exe_assets: Vec<&Value> = assets.iter().filter(|asset| is_exe(asset)).collect();
    pick(&exe_assets)
}

/// `fetch_latest_release_info`: fetch the latest GitHub release without
/// blocking the UI thread.
pub fn fetch_latest_release_info(repo: &str, current_version: &str) -> ReleaseCheck {
    let fallback_url = format!("https://github.com/{repo}/releases/latest");
    let client = match reqwest::blocking::Client::builder()
        .user_agent(format!("Yamin-media-downloader/{current_version}"))
        .timeout(Duration::from_secs(15))
        .build()
    {
        Ok(client) => client,
        // Python catches this as a generic `Exception`.
        Err(error) => {
            return ReleaseCheck::failed(error.to_string(), fallback_url, current_version)
        }
    };
    let url = format!("https://api.github.com/repos/{repo}/releases/latest");
    let response = match client.get(&url).send() {
        Ok(response) => response,
        Err(error) => {
            return ReleaseCheck::failed(
                format!("Network error: {error}"),
                fallback_url,
                current_version,
            )
        }
    };
    if response.status().as_u16() != 200 {
        return ReleaseCheck::failed(
            format!("GitHub returned HTTP {}.", response.status().as_u16()),
            fallback_url,
            current_version,
        );
    }
    let release: Value = match response.json() {
        Ok(value) => value,
        Err(error) => {
            return ReleaseCheck::failed(error.to_string(), fallback_url, current_version)
        }
    };
    let latest_version = release
        .get("tag_name")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim_start_matches('v')
        .trim()
        .to_string();
    if latest_version.is_empty() {
        return ReleaseCheck::failed(
            "The latest GitHub release has no version tag.".into(),
            fallback_url,
            current_version,
        );
    }
    let (is_newer, comparison) = version_comparison(&latest_version, current_version);
    let release_url = release
        .get("html_url")
        .and_then(Value::as_str)
        .unwrap_or(&fallback_url)
        .to_string();
    ReleaseCheck {
        ok: true,
        error: None,
        release: release.clone(),
        latest_version,
        current_version: current_version.to_string(),
        is_newer,
        comparison,
        release_url,
        installer: preferred_asset(&release, true),
    }
}

fn unix_now() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|elapsed| elapsed.as_secs_f64())
        .unwrap_or(0.0)
}

/// `should_check_for_updates`: once per day, or when forced.
pub fn should_check_for_updates(update_check_file: &Path, force: bool) -> bool {
    if force {
        return true;
    }
    let Ok(text) = std::fs::read_to_string(update_check_file) else {
        return true;
    };
    match text.trim().parse::<f64>() {
        Ok(last_check) => unix_now() - last_check >= UPDATE_CHECK_INTERVAL_SECS,
        Err(_) => true,
    }
}

/// `update_check_timestamp`: record now as the last update-check time.
pub fn update_check_timestamp(update_check_file: &Path) {
    if let Some(parent) = update_check_file.parent() {
        let _ = std::fs::create_dir_all(parent);
    }
    let _ = std::fs::write(update_check_file, format!("{:.6}", unix_now()));
}

/// Howard Hinnant's `civil_from_days`: days since 1970-01-01 to (y, m, d).
#[cfg(not(windows))]
fn civil_from_days(days: i64) -> (i64, u32, u32) {
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe as i64 + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}

/// Local-time broken-down value for a unix timestamp (Python `time.localtime`).
struct LocalTime {
    year: i64,
    month: u32,
    day: u32,
    hour: i64,
    minute: i64,
    second: i64,
    /// 0 = Monday ... 6 = Sunday.
    weekday: usize,
}

#[cfg(windows)]
fn local_time(timestamp: f64) -> LocalTime {
    use windows_sys::Win32::Foundation::SYSTEMTIME;
    use windows_sys::Win32::System::Time::{
        SystemTimeToTzSpecificLocalTime, TIME_ZONE_INFORMATION,
    };
    let total_seconds = timestamp.floor();
    let days = (total_seconds / 86_400.0).floor() as i64;
    let secs_of_day = (total_seconds - days as f64 * 86_400.0) as i64;
    // Days since 1970-01-01 to a UTC SYSTEMTIME via the civil algorithm.
    let z = days + 719_468;
    let era = if z >= 0 { z } else { z - 146_096 } / 146_097;
    let doe = (z - era * 146_097) as u64;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe as i64 + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    let year = if m <= 2 { y + 1 } else { y };
    let utc = SYSTEMTIME {
        wYear: year as u16,
        wMonth: m as u16,
        wDayOfWeek: 0,
        wDay: d as u16,
        wHour: (secs_of_day / 3600) as u16,
        wMinute: ((secs_of_day % 3600) / 60) as u16,
        wSecond: (secs_of_day % 60) as u16,
        wMilliseconds: 0,
    };
    let mut local = SYSTEMTIME {
        wYear: 0,
        wMonth: 0,
        wDayOfWeek: 0,
        wDay: 0,
        wHour: 0,
        wMinute: 0,
        wSecond: 0,
        wMilliseconds: 0,
    };
    let timezone: *mut TIME_ZONE_INFORMATION = std::ptr::null_mut();
    // SAFETY: both pointers are valid; a null timezone asks for the active zone.
    unsafe {
        SystemTimeToTzSpecificLocalTime(timezone, &utc, &mut local);
    }
    // Recompute the weekday from the (possibly shifted) local date.
    let local_days = days_from_civil(local.wYear as i64, local.wMonth as u32, local.wDay as u32);
    let weekday = ((local_days % 7 + 7) % 7) as usize; // 1970-01-01 was a Thursday.
    let weekday = (weekday + 3) % 7; // shift so 0 = Monday.
    LocalTime {
        year: local.wYear as i64,
        month: local.wMonth as u32,
        day: local.wDay as u32,
        hour: local.wHour as i64,
        minute: local.wMinute as i64,
        second: local.wSecond as i64,
        weekday,
    }
}

#[cfg(windows)]
/// Howard Hinnant's `days_from_civil`.
fn days_from_civil(y: i64, m: u32, d: u32) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = (y - era * 400) as u64;
    let mp = if m > 2 { m - 3 } else { m + 9 } as u64;
    let doy = (153 * mp + 2) / 5 + d as u64 - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe as i64 - 719_468
}

#[cfg(not(windows))]
fn local_time(timestamp: f64) -> LocalTime {
    let total_seconds = timestamp.floor();
    let days = (total_seconds / 86_400.0).floor() as i64;
    let secs_of_day = total_seconds - days * 86_400;
    let (year, month, day) = civil_from_days(days);
    let weekday = ((days % 7 + 7) % 7) as usize; // 1970-01-01 was a Thursday.
    let weekday = (weekday + 3) % 7; // shift so 0 = Monday.
    LocalTime {
        year,
        month,
        day,
        hour: secs_of_day / 3600,
        minute: (secs_of_day % 3600) / 60,
        second: secs_of_day % 60,
        weekday,
    }
}

/// Python `time.ctime(timestamp)` in local time, e.g. `Thu Oct  1 16:00:00 2026`.
pub fn ctime_label(timestamp: f64) -> String {
    const WDAY: [&str; 7] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
    const MON: [&str; 12] = [
        "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
    ];
    let local = local_time(timestamp);
    format!(
        "{} {} {:2} {:02}:{:02}:{:02} {}",
        WDAY[local.weekday],
        MON[(local.month - 1) as usize],
        local.day,
        local.hour,
        local.minute,
        local.second,
        local.year
    )
}

/// `_last_update_check_label`: human label for the last check, or the default.
pub fn last_update_check_label(update_check_file: &Path) -> String {
    if let Ok(text) = std::fs::read_to_string(update_check_file) {
        if let Ok(last_check) = text.trim().parse::<f64>() {
            return ctime_label(last_check);
        }
    }
    "Not checked yet".into()
}

/// `is_packaged_runtime` for the Rust app: an installed/bundled exe rather
/// than a development `cargo run` checkout. Python treats any non-python
/// `.exe` as packaged; the Rust equivalent is an exe that does not live in a
/// cargo `target` directory (a build tree is the development runtime, where
/// the source git-pull update path applies).
pub fn is_packaged_runtime() -> bool {
    let exe = std::env::current_exe().unwrap_or_default();
    let in_cargo_target = exe
        .components()
        .any(|component| component.as_os_str().to_string_lossy() == "target");
    !in_cargo_target
}

/// `webbrowser.open(url)` — open a URL in the user's default browser.
pub fn open_in_browser(url: &str) -> Result<(), String> {
    #[cfg(windows)]
    {
        std::process::Command::new("explorer")
            .arg(url)
            .spawn()
            .map(|_| ())
            .map_err(|error| error.to_string())
    }
    #[cfg(target_os = "macos")]
    {
        std::process::Command::new("open")
            .arg(url)
            .spawn()
            .map(|_| ())
            .map_err(|error| error.to_string())
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        std::process::Command::new("xdg-open")
            .arg(url)
            .spawn()
            .map(|_| ())
            .map_err(|error| error.to_string())
    }
}

/// Python `re.sub(r"[^A-Za-z0-9._-]+", "_", value)` — one underscore per run.
fn sanitize_version_tag(value: &str) -> String {
    let mut out = String::new();
    let mut replaced = false;
    for ch in value.chars() {
        if ch.is_ascii_alphanumeric() || matches!(ch, '.' | '_' | '-') {
            out.push(ch);
            replaced = false;
        } else if !replaced {
            out.push('_');
            replaced = true;
        }
    }
    if out.is_empty() {
        "latest".to_string()
    } else {
        out
    }
}

pub struct UpdateDownloadOutcome {
    pub installer_path: PathBuf,
    pub already_downloaded: bool,
}

/// `download_and_install_update`: stream the installer to
/// `<user data>/updates/<safe_version>-<asset name>` and report progress.
/// `progress` receives `(percent, message, indeterminate)` like the dep job
/// panel; `log` receives the `[App Update]` activity lines (without prefix).
pub fn download_and_install_update(
    installer: &ReleaseAsset,
    latest_version: &str,
    log: &mut dyn FnMut(String),
    progress: &mut dyn FnMut(Option<f64>, String, bool),
) -> Result<UpdateDownloadOutcome, String> {
    let update_dir = paths::app_update_dir();
    std::fs::create_dir_all(&update_dir).map_err(|error| error.to_string())?;
    let safe_version = sanitize_version_tag(if latest_version.is_empty() {
        "latest"
    } else {
        latest_version
    });
    let exe_path = update_dir.join(format!("{safe_version}-{}", installer.name));
    let part_path = PathBuf::from(format!("{}.part", exe_path.display()));

    if exe_path.is_file()
        && std::fs::metadata(&exe_path)
            .map(|meta| meta.len())
            .unwrap_or(0)
            > 0
    {
        log(format!(
            "Using already downloaded installer: {}",
            exe_path.display()
        ));
        return Ok(UpdateDownloadOutcome {
            installer_path: exe_path,
            already_downloaded: true,
        });
    }

    log(format!(
        "Downloading update installer for version {latest_version}..."
    ));
    progress(
        Some(0.0),
        format!("Downloading update {latest_version}..."),
        false,
    );

    let result = (|| -> Result<(), String> {
        let client = reqwest::blocking::Client::builder()
            .user_agent(format!("Yamin-media-downloader/{}", crate::APP_VERSION))
            .timeout(Duration::from_secs(30))
            .build()
            .map_err(|error| error.to_string())?;
        let mut response = client
            .get(&installer.url)
            .send()
            .map_err(|error| error.to_string())?;
        if !response.status().is_success() {
            return Err(format!(
                "Update download returned HTTP {}.",
                response.status().as_u16()
            ));
        }
        let total_size = response
            .headers()
            .get(reqwest::header::CONTENT_LENGTH)
            .and_then(|value| value.to_str().ok())
            .and_then(|value| value.parse::<u64>().ok())
            .unwrap_or(0);

        let mut downloaded: u64 = 0;
        let mut last_logged_bucket: i64 = -1;
        let mut last_ui_percent: i64 = -2;
        let started = Instant::now();
        let mut last_ui_at = Duration::ZERO;
        let mut last_unknown_report: u64 = 0;
        let mut file = std::fs::File::create(&part_path).map_err(|error| error.to_string())?;
        let mut chunk = [0u8; 256 * 1024];
        loop {
            let read = response
                .read(&mut chunk)
                .map_err(|error| error.to_string())?;
            if read == 0 {
                break;
            }
            file.write_all(&chunk[..read])
                .map_err(|error| error.to_string())?;
            downloaded += read as u64;
            let elapsed = started.elapsed();
            if total_size > 0 {
                let percent = (downloaded as f64 / total_size as f64) * 100.0;
                let ui_percent = percent as i64;
                if ui_percent >= last_ui_percent + 2
                    || elapsed - last_ui_at >= Duration::from_millis(400)
                {
                    last_ui_percent = ui_percent;
                    last_ui_at = elapsed;
                    progress(
                        Some(percent),
                        format!("Downloading update {latest_version}... {ui_percent}%"),
                        false,
                    );
                }
                let bucket = (percent / 25.0) as i64;
                if bucket > last_logged_bucket {
                    last_logged_bucket = bucket;
                    log(format!("Download progress: {percent:.0}%"));
                }
            } else if downloaded - last_unknown_report >= 4 * 1024 * 1024 {
                last_unknown_report = downloaded;
                progress(
                    None,
                    format!(
                        "Downloading update {latest_version}... {:.1} MB",
                        downloaded as f64 / (1024.0 * 1024.0)
                    ),
                    true,
                );
            }
        }
        if downloaded == 0 {
            return Err("The update download returned no data.".into());
        }
        drop(file);
        move_file(&part_path, &exe_path)?;
        Ok(())
    })();

    match result {
        Ok(()) => {
            log(format!("Installer downloaded to: {}", exe_path.display()));
            Ok(UpdateDownloadOutcome {
                installer_path: exe_path,
                already_downloaded: false,
            })
        }
        Err(error) => {
            let _ = std::fs::remove_file(&part_path);
            Err(error)
        }
    }
}

fn move_file(from: &Path, to: &Path) -> Result<(), String> {
    if std::fs::rename(from, to).is_ok() {
        return Ok(());
    }
    // shutil.move across volumes: copy + delete.
    std::fs::copy(from, to).map_err(|error| error.to_string())?;
    let _ = std::fs::remove_file(from);
    Ok(())
}

/// `build_background_update_script`: create the helper that installs the
/// update after this process exits.
pub fn build_background_update_script(installer_path: &Path) -> Result<PathBuf, String> {
    let update_dir = paths::app_update_dir();
    std::fs::create_dir_all(&update_dir).map_err(|error| error.to_string())?;
    let script_path = update_dir.join(format!("install_update_{}.cmd", unix_now() as i64));
    let installer_log_path = update_dir.join("installer-update.log");
    let current_pid = std::process::id();
    let current_executable = std::env::current_exe()
        .map_err(|error| error.to_string())?
        .canonicalize()
        .unwrap_or_else(|_| PathBuf::new());
    let script_contents = [
        "@echo off".to_string(),
        "setlocal".to_string(),
        format!("set \"APP_PID={current_pid}\""),
        format!("set \"INSTALLER={}\"", installer_path.display()),
        format!("set \"TARGET_EXE={}\"", current_executable.display()),
        format!("set \"INSTALL_LOG={}\"", installer_log_path.display()),
        String::new(),
        ":wait_for_app_exit".to_string(),
        "tasklist /FI \"PID eq %APP_PID%\" 2>NUL | find \"%APP_PID%\" >NUL".to_string(),
        "if not errorlevel 1 (".to_string(),
        "  timeout /t 1 /nobreak >NUL".to_string(),
        "  goto wait_for_app_exit".to_string(),
        ")".to_string(),
        String::new(),
        "start /wait \"\" \"%INSTALLER%\" /SP- /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /CLOSEAPPLICATIONS /LOG=\"%INSTALL_LOG%\"".to_string(),
        "if exist \"%TARGET_EXE%\" start \"\" \"%TARGET_EXE%\"".to_string(),
        "del \"%INSTALLER%\" >NUL 2>&1".to_string(),
        "del \"%~f0\" >NUL 2>&1".to_string(),
    ]
    .join("\n")
        + "\n";
    std::fs::write(&script_path, script_contents).map_err(|error| error.to_string())?;
    Ok(script_path)
}

/// `launch_background_update_installer`: detached, windowless helper launch.
pub fn launch_background_update_installer(script_path: &Path) -> Result<(), String> {
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        const DETACHED_PROCESS: u32 = 0x0000_0008;
        const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;
        Command::new("cmd")
            .args(["/c", &script_path.display().to_string()])
            .creation_flags(CREATE_NO_WINDOW | DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP)
            .spawn()
            .map(|_| ())
            .map_err(|error| error.to_string())
    }
    #[cfg(not(windows))]
    {
        let _ = script_path;
        Err("App self-update requires Windows.".into())
    }
}

/// `schedule_install_and_exit` step 1: write the helper script and launch it.
/// The caller polls `app_is_busy_for_update` on the UI thread and exits when idle.
pub fn schedule_install_and_exit(installer_path: &Path) -> Result<PathBuf, String> {
    let script_path = build_background_update_installer_script(installer_path)?;
    launch_background_update_installer(&script_path)?;
    Ok(script_path)
}

fn build_background_update_installer_script(installer_path: &Path) -> Result<PathBuf, String> {
    build_background_update_script(installer_path)
}

/// `source_working_tree_is_clean` / `run_git_command` / branch detection.
struct GitOutput {
    code: i32,
    stdout: String,
    stderr: String,
}

fn run_git_command(args: &[&str], cwd: &Path, timeout: Duration) -> Result<GitOutput, String> {
    let mut child = Command::new("git")
        .args(args)
        .current_dir(cwd)
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|error| error.to_string())?;
    let started = Instant::now();
    loop {
        match child.try_wait().map_err(|error| error.to_string())? {
            Some(status) => {
                use std::io::Read;
                let mut stdout = String::new();
                let mut stderr = String::new();
                if let Some(mut pipe) = child.stdout.take() {
                    let _ = pipe.read_to_string(&mut stdout);
                }
                if let Some(mut pipe) = child.stderr.take() {
                    let _ = pipe.read_to_string(&mut stderr);
                }
                return Ok(GitOutput {
                    code: status.code().unwrap_or(-1),
                    stdout,
                    stderr,
                });
            }
            None => {
                if started.elapsed() > timeout {
                    let _ = child.kill();
                    let _ = child.wait();
                    return Err("git command timed out".into());
                }
                std::thread::sleep(Duration::from_millis(25));
            }
        }
    }
}

/// `shutil.which("git")` — search PATH for an executable git.
pub fn git_on_path() -> bool {
    let path_env = std::env::var_os("PATH").unwrap_or_default();
    let ext = if cfg!(windows) { ".exe" } else { "" };
    for dir in std::env::split_paths(&path_env) {
        let candidate = dir.join(format!("git{ext}"));
        if candidate.is_file() {
            return true;
        }
    }
    false
}

/// Result of `check_and_apply_source_git_update`, mapped from its bool/exception mix.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum SourceUpdateOutcome {
    /// Pull succeeded; `restart` mirrors `source_auto_restart_after_pull || user_initiated`.
    Applied { restart: bool },
    /// `behind_count <= 0`.
    UpToDate,
    /// Returned `False` with a logged reason and no error dialog.
    Skipped(String),
    /// Exception path: log + (user-initiated) status and error dialog.
    Failed(String),
}

/// `check_and_apply_source_git_update`: fast-forward the local source checkout
/// when the tree is clean. `log` receives `[App Update]` lines, `progress`
/// updates the indeterminate "App update" dep job.
pub fn check_and_apply_source_git_update(
    flags: &AppFlags,
    user_initiated: bool,
    log: &mut dyn FnMut(String),
    progress: &mut dyn FnMut(String),
) -> SourceUpdateOutcome {
    if !flags.source_auto_pull && !user_initiated {
        log("Source auto-pull is disabled in app_flags.json.".into());
        return SourceUpdateOutcome::Skipped("source auto-pull disabled".into());
    }
    let repo_root = paths::project_root();
    if !repo_root.join(".git").exists() {
        log("Source auto-update skipped: project is not a git checkout.".into());
        return SourceUpdateOutcome::Skipped("not a git checkout".into());
    }
    if !git_on_path() {
        log("Source auto-update skipped: git is not installed.".into());
        return SourceUpdateOutcome::Failed("git is not installed".into());
    }
    let status = match run_git_command(
        &["status", "--porcelain"],
        &repo_root,
        Duration::from_secs(60),
    ) {
        Ok(output) => output,
        Err(error) => return SourceUpdateOutcome::Failed(error),
    };
    if status.code != 0 {
        let detail = if status.stderr.trim().is_empty() {
            status.stdout.trim()
        } else {
            status.stderr.trim()
        };
        return SourceUpdateOutcome::Failed(if detail.is_empty() {
            "git status failed".into()
        } else {
            detail.to_string()
        });
    }
    if !status.stdout.trim().is_empty() {
        log("Source auto-update skipped: local repository has uncommitted changes.".into());
        return SourceUpdateOutcome::Skipped("uncommitted changes".into());
    }

    let mut inner = || -> Result<SourceUpdateOutcome, String> {
        let mut branch = flags.source_branch.trim().to_string();
        if branch.eq_ignore_ascii_case("auto") {
            let proc = run_git_command(
                &["rev-parse", "--abbrev-ref", "HEAD"],
                &repo_root,
                Duration::from_secs(60),
            )?;
            if proc.code != 0 {
                let detail = proc.stderr.trim();
                return Err(if detail.is_empty() {
                    "Could not detect current branch".into()
                } else {
                    detail.to_string()
                });
            }
            branch = if proc.stdout.trim().is_empty() {
                "main".to_string()
            } else {
                proc.stdout.trim().to_string()
            };
        }
        let remote = if flags.source_remote.trim().is_empty() {
            "origin".to_string()
        } else {
            flags.source_remote.trim().to_string()
        };
        log(format!("Checking git updates from {remote}/{branch}..."));
        progress(format!("Checking git updates from {remote}/{branch}..."));
        let fetch = run_git_command(
            &["fetch", "--prune", &remote, &branch],
            &repo_root,
            Duration::from_secs(120),
        )?;
        if fetch.code != 0 {
            let detail = fetch.stderr.trim();
            return Err(if detail.is_empty() {
                "git fetch failed".into()
            } else {
                detail.to_string()
            });
        }
        let behind = run_git_command(
            &["rev-list", "--count", &format!("HEAD..{remote}/{branch}")],
            &repo_root,
            Duration::from_secs(60),
        )?;
        if behind.code != 0 {
            let detail = behind.stderr.trim();
            return Err(if detail.is_empty() {
                "Could not compare local and remote revisions".into()
            } else {
                detail.to_string()
            });
        }
        let behind_count: i64 = behind.stdout.trim().parse().unwrap_or(0);
        if behind_count <= 0 {
            log("Source repository already up to date.".into());
            return Ok(SourceUpdateOutcome::UpToDate);
        }
        log(format!(
            "Pulling {behind_count} new commit(s) from {remote}/{branch}..."
        ));
        progress(format!(
            "Pulling {behind_count} update(s) from {remote}/{branch}..."
        ));
        let pull = run_git_command(
            &["pull", "--ff-only", &remote, &branch],
            &repo_root,
            Duration::from_secs(180),
        )?;
        if pull.code != 0 {
            let detail = if pull.stderr.trim().is_empty() {
                pull.stdout.trim()
            } else {
                pull.stderr.trim()
            };
            return Err(if detail.is_empty() {
                "git pull failed".into()
            } else {
                detail.to_string()
            });
        }
        log("Source update applied successfully.".into());
        let restart = flags.source_auto_restart_after_pull || user_initiated;
        Ok(SourceUpdateOutcome::Applied { restart })
    };
    inner().unwrap_or_else(SourceUpdateOutcome::Failed)
}

/// `restart_source_app`: relaunch this exe with the current CLI args.
pub fn restart_source_app() -> Result<(), String> {
    let executable = std::env::current_exe().map_err(|error| error.to_string())?;
    let args: Vec<String> = std::env::args().skip(1).collect();
    Command::new(&executable)
        .args(&args)
        .current_dir(paths::project_root())
        .spawn()
        .map(|_| ())
        .map_err(|error| error.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn compares_version_tags() {
        assert!(version_is_newer("v3.1.0", "3.0.0"));
        assert!(!version_is_newer("v3.0.0", "3.0.0"));
        assert!(!version_is_newer("2.9.0", "3.0.0"));
        // Python treats a missing current version as "the latest is newer".
        assert!(version_is_newer("1.2.3", ""));
        assert!(!version_is_newer("", "1.2.3"));
    }

    #[test]
    fn parse_version_parts_matches_python() {
        assert_eq!(parse_version_parts("v1.2.3"), vec![1, 2, 3]);
        assert_eq!(parse_version_parts(" 3.0.0 "), vec![3, 0, 0]);
        assert_eq!(parse_version_parts("beta"), vec![0]);
        assert_eq!(parse_version_parts("1.x.2"), vec![1, 0, 2]);
        assert_eq!(parse_version_parts(""), vec![0]);
    }

    #[test]
    fn comparison_messages_match_python() {
        assert_eq!(
            version_comparison("3.1.0", "3.0.0"),
            (true, "3.1.0 is newer than 3.0.0.".to_string())
        );
        assert_eq!(
            version_comparison("2.9.0", "3.0.0"),
            (false, "2.9.0 is older than 3.0.0.".to_string())
        );
        assert_eq!(
            version_comparison("3.0.0", "3.0.0"),
            (false, "Versions are equal (3.0.0).".to_string())
        );
        assert_eq!(
            version_comparison("", "3.0.0"),
            (false, "Latest version is missing.".to_string())
        );
        assert_eq!(
            version_comparison("3.1.0", ""),
            (
                true,
                "Current version is missing, so 3.1.0 is treated as newer.".to_string()
            )
        );
    }

    #[test]
    fn picks_the_safest_asset() {
        let release = json!({
            "assets": [
                {"name": "app.zip", "browser_download_url": "https://x/app.zip"},
                {"name": "MediaDownloader-3.1.exe", "browser_download_url": "https://x/app.exe"},
                {"name": "setup-media-downloader.exe", "browser_download_url": "https://x/setup.exe"}
            ]
        });
        let preferred = preferred_asset(&release, false).unwrap();
        assert_eq!(preferred.name, "setup-media-downloader.exe");
        let installer = preferred_asset(&release, true).unwrap();
        assert_eq!(installer.url, "https://x/setup.exe");

        let release = json!({
            "assets": [
                {"name": "portable.exe", "browser_download_url": "https://x/portable.exe"},
                {"name": "notes.txt", "browser_download_url": "https://x/notes.txt"}
            ]
        });
        assert!(preferred_asset(&release, true).is_none());
        assert_eq!(
            preferred_asset(&release, false).unwrap().name,
            "portable.exe"
        );
    }

    #[test]
    fn sanitizes_version_tags_like_python_sub() {
        assert_eq!(sanitize_version_tag("3.1.0"), "3.1.0");
        assert_eq!(sanitize_version_tag("v 3.1.0 beta"), "v_3.1.0_beta");
        assert_eq!(sanitize_version_tag("a//b"), "a_b");
        assert_eq!(sanitize_version_tag(""), "latest");
    }

    #[test]
    fn ctime_label_matches_python_format() {
        // Local-time formatting, same as Python's time.ctime. Only the exact
        // shape is asserted here (no TZ dependence).
        let label = ctime_label(0.0);
        assert_eq!(label.len(), 24, "{label}");
        assert!(label.ends_with("1970"), "{label}");
        assert!(label.starts_with("Thu "), "{label}");
        assert!(label.contains("Jan"), "{label}");
    }

    #[test]
    fn throttles_update_checks_daily() {
        let dir = std::env::temp_dir().join(format!("md-update-{}", std::process::id()));
        let _ = std::fs::create_dir_all(&dir);
        let file = dir.join("last_update_check.txt");
        // Missing file: check.
        assert!(should_check_for_updates(&file, false));
        // Fresh timestamp: skip.
        std::fs::write(&file, format!("{:.6}", unix_now())).unwrap();
        assert!(!should_check_for_updates(&file, false));
        // Old timestamp: check.
        std::fs::write(&file, format!("{:.6}", unix_now() - 86401.0)).unwrap();
        assert!(should_check_for_updates(&file, false));
        // Force overrides everything.
        std::fs::write(&file, format!("{:.6}", unix_now())).unwrap();
        assert!(should_check_for_updates(&file, true));
        let _ = std::fs::remove_dir_all(&dir);
    }
}
