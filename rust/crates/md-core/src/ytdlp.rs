//! yt-dlp orchestration: option mapping, progress parsing, YouTube fallbacks.
//!
//! Ported from the yt-dlp sections of `src/desktop_tools/app/media_download.py`
//! (`download_media`, `create_progress_hook`, `is_youtube_url`,
//! `strip_youtube_playlist_context`, `get_available_ytdlp_js_runtimes`,
//! `get_available_browser_cookie_sources`, `is_youtube_bot_or_login_error`,
//! `try_extract_info_with_youtube_fallbacks`, `check_internet_connection`,
//! `open_path_in_file_manager`, `sanitize_max_files`).
//!
//! Python drives yt-dlp through the Python API with an `ydl_opts` dict; the Rust
//! app spawns the bundled `yt-dlp` executable, so the same options are rendered
//! into CLI flags. The progress hook dict is replaced by
//! `--progress-template` + [`parse_progress_line`].

use std::fs;
use std::io::{BufRead, BufReader};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::{Arc, Mutex};

use serde_json::Value;

use crate::ffmpeg::no_window;
use crate::paths::ytdlp_dir;

/// `format_code` for the "best" video quality.
pub const VIDEO_FORMAT_BEST: &str =
    "bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best";
/// `format_code` for audio-only downloads.
pub const AUDIO_FORMAT: &str = "bestaudio/best";
/// `http_headers` User-Agent used by Python.
pub const USER_AGENT: &str = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36";
/// Progress template consumed by [`parse_progress_line`].
pub const PROGRESS_TEMPLATE: &str = "download:%(progress.downloaded_bytes)s|%(progress.total_bytes)s|%(progress.total_bytes_estimate)s|%(progress.speed)s|%(progress.eta)s";

/// Direct-download subfolder name (`direct_output_dir`).
pub const DIRECT_DIRNAME: &str = "files";

#[derive(Debug, Clone, Default)]
pub struct DownloadProgress {
    pub downloaded: u64,
    pub total: Option<u64>,
    pub speed: Option<f64>,
    pub eta_secs: Option<u64>,
    pub percent: f64,
    pub message: String,
}

#[derive(Debug, Clone)]
pub struct SiteJob {
    pub url: String,
    pub title: String,
    pub running: bool,
    pub progress: DownloadProgress,
    pub error: String,
    pub output_hint: String,
}

impl SiteJob {
    fn new() -> Self {
        Self {
            url: String::new(),
            title: String::new(),
            running: false,
            progress: DownloadProgress::default(),
            error: String::new(),
            output_hint: String::new(),
        }
    }
}

// ---------------------------------------------------------------------------
// URL helpers
// ---------------------------------------------------------------------------

/// `normalize_domain_name` from `media_download.py`.
pub fn normalize_domain_name(domain: &str) -> String {
    let mut normalized = domain.trim().to_lowercase();
    while normalized.ends_with('.') {
        normalized.pop();
    }
    while normalized.starts_with('.') {
        normalized.remove(0);
    }
    if let Some(rest) = normalized.strip_prefix("www.") {
        normalized = rest.to_string();
    }
    normalized
}

/// Host component of a URL (no port), mirroring `urlparse(url).hostname`.
fn url_host(url: &str) -> Option<String> {
    let (_, rest) = url.split_once("://")?;
    let authority = rest.split(['/', '?', '#']).next().unwrap_or("");
    let host_port = authority.rsplit('@').next().unwrap_or(authority);
    let host = host_port.split(':').next().unwrap_or(host_port);
    if host.is_empty() {
        None
    } else {
        Some(host.to_string())
    }
}

/// `is_youtube_url`.
pub fn is_youtube_url(url: &str) -> bool {
    let Some(host) = url_host(url) else {
        return false;
    };
    matches!(
        normalize_domain_name(&host).as_str(),
        "youtube.com" | "youtu.be" | "www.youtube.com" | "m.youtube.com"
    )
}

/// Inline playlist detection from `download_media`.
pub fn is_playlist_url(url: &str) -> bool {
    let lower = url.to_lowercase();
    lower.contains("playlist") || lower.contains("list=") || lower.contains("/sets/")
}

fn percent_decode(input: &str) -> String {
    let bytes = input.as_bytes();
    let mut out: Vec<u8> = Vec::with_capacity(bytes.len());
    let mut index = 0;
    while index < bytes.len() {
        match bytes[index] {
            b'+' => {
                out.push(b' ');
                index += 1;
            }
            b'%' if index + 2 < bytes.len() => {
                let high = (bytes[index + 1] as char).to_digit(16);
                let low = (bytes[index + 2] as char).to_digit(16);
                if let (Some(high), Some(low)) = (high, low) {
                    out.push((high * 16 + low) as u8);
                    index += 3;
                } else {
                    out.push(b'%');
                    index += 1;
                }
            }
            byte => {
                out.push(byte);
                index += 1;
            }
        }
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// Python `urllib.parse.quote_plus` (space -> `+`, `_.-~` kept safe).
fn quote_plus(input: &str) -> String {
    let mut out = String::new();
    for &byte in input.as_bytes() {
        if byte.is_ascii_alphanumeric() || matches!(byte, b'_' | b'.' | b'-' | b'~') {
            out.push(byte as char);
        } else if byte == b' ' {
            out.push('+');
        } else {
            out.push('%');
            out.push_str(&format!("{byte:02X}"));
        }
    }
    out
}

/// `strip_youtube_playlist_context` — drop `list`, `index`, `start_radio`.
pub fn strip_youtube_playlist_context(url: &str) -> String {
    let (without_fragment, fragment) = match url.split_once('#') {
        Some((head, frag)) => (head, Some(frag)),
        None => (url, None),
    };
    let (base, query) = match without_fragment.split_once('?') {
        Some((head, query)) => (head, Some(query)),
        None => (without_fragment, None),
    };
    let Some(query) = query else {
        return url.to_string();
    };
    let mut pairs: Vec<(String, String)> = Vec::new();
    for item in query.split('&') {
        if item.is_empty() {
            continue;
        }
        let (key, value) = match item.split_once('=') {
            Some((key, value)) => (key, value),
            None => (item, ""),
        };
        let key = percent_decode(key);
        if matches!(
            key.to_lowercase().as_str(),
            "list" | "index" | "start_radio"
        ) {
            continue;
        }
        pairs.push((key, percent_decode(value)));
    }
    let mut rebuilt = base.to_string();
    if !pairs.is_empty() {
        let encoded = pairs
            .iter()
            .map(|(key, value)| format!("{}={}", quote_plus(key), quote_plus(value)))
            .collect::<Vec<_>>()
            .join("&");
        rebuilt.push('?');
        rebuilt.push_str(&encoded);
    }
    if let Some(fragment) = fragment {
        rebuilt.push('#');
        rebuilt.push_str(fragment);
    }
    rebuilt
}

// ---------------------------------------------------------------------------
// Settings / error helpers
// ---------------------------------------------------------------------------

/// `sanitize_max_files` — a positive integer string, else `"100"`.
pub fn sanitize_max_files(value: &str) -> String {
    match crate::pyint::py_int(value.trim()) {
        Some(number) => number.max(1).to_string(),
        None => "100".to_string(),
    }
}

/// `normalize_error_details` — strip a repeated leading prefix.
pub fn normalize_error_details(details: &str, remove_prefix: Option<&str>) -> String {
    let cleaned = details.trim();
    if let Some(prefix) = remove_prefix {
        if !prefix.is_empty() && cleaned.to_lowercase().starts_with(&prefix.to_lowercase()) {
            let rest = &cleaned[prefix.len().min(cleaned.len())..];
            return rest.trim_start_matches([':', ' ', '-']).to_string();
        }
    }
    cleaned.to_string()
}

/// `is_youtube_bot_or_login_error` — exact indicator strings from Python.
pub fn is_youtube_bot_or_login_error(error: &str) -> bool {
    let text = error.to_lowercase();
    const INDICATORS: [&str; 6] = [
        "http error 429",
        "sign in to confirm you\u{2019}re not a bot",
        "sign in to confirm you're not a bot",
        "login_required",
        "cookies-from-browser",
        "no supported javascript runtime",
    ];
    INDICATORS.iter().any(|indicator| text.contains(indicator))
}

// ---------------------------------------------------------------------------
// Tool discovery
// ---------------------------------------------------------------------------

pub fn ytdlp_binary_name() -> &'static str {
    if cfg!(windows) {
        "yt-dlp.exe"
    } else {
        "yt-dlp"
    }
}

pub fn managed_ytdlp_path() -> PathBuf {
    ytdlp_dir().join(ytdlp_binary_name())
}

fn updated_marker() -> PathBuf {
    ytdlp_dir().join("version.txt")
}

pub fn bundled_ytdlp() -> Option<PathBuf> {
    crate::paths::bundled_bin_dirs()
        .into_iter()
        .map(|dir| dir.join(ytdlp_binary_name()))
        .find(|path| path.is_file())
}

pub fn find_ytdlp() -> Option<PathBuf> {
    let managed = managed_ytdlp_path();
    if updated_marker().is_file() && managed.is_file() {
        return Some(managed);
    }
    if let Some(bundled) = bundled_ytdlp() {
        return Some(bundled);
    }
    if managed.is_file() {
        return Some(managed);
    }
    which_binary("yt-dlp")
}

pub fn ytdlp_version(path: &Path) -> String {
    let Ok(output) = base_command(path).arg("--version").output() else {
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

pub fn latest_ytdlp_tag() -> Result<String, String> {
    let client = reqwest::blocking::Client::builder()
        .user_agent("media-downloader/rust")
        .timeout(std::time::Duration::from_secs(30))
        .build()
        .map_err(|err| err.to_string())?;
    let response = client
        .get("https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest")
        .header("Accept", "application/vnd.github+json")
        .send()
        .map_err(|err| err.to_string())?;
    let value: Value = response.json().map_err(|err| err.to_string())?;
    value
        .get("tag_name")
        .and_then(Value::as_str)
        .map(str::trim)
        .filter(|tag| !tag.is_empty())
        .map(str::to_string)
        .ok_or_else(|| "yt-dlp release tag was missing".into())
}

pub fn update_ytdlp_if_needed() -> Result<String, String> {
    let current_path = find_ytdlp();
    let current_version = current_path
        .as_ref()
        .map(|path| ytdlp_version(path))
        .unwrap_or_default();
    let bundled_version = crate::paths::bundled_tool_version("ytdlp").unwrap_or_default();
    let installed = if updated_marker().is_file() {
        fs::read_to_string(updated_marker()).unwrap_or(current_version.clone())
    } else if !bundled_version.is_empty() {
        bundled_version
    } else {
        current_version.clone()
    };
    let latest = latest_ytdlp_tag()?;
    let installed_trim = installed.trim().trim_start_matches('v');
    if !installed_trim.is_empty() && !crate::update::version_is_newer(&latest, installed_trim) {
        return Ok(format!("yt-dlp is already up to date ({installed_trim})"));
    }
    let path = download_ytdlp_to(managed_ytdlp_path())?;
    fs::write(updated_marker(), latest.trim_start_matches('v')).map_err(|err| err.to_string())?;
    Ok(format!(
        "Updated yt-dlp to {} ({})",
        latest.trim_start_matches('v'),
        path.display()
    ))
}

pub fn download_url() -> &'static str {
    if cfg!(windows) {
        "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp.exe"
    } else {
        "https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp"
    }
}

pub fn ensure_ytdlp() -> Result<PathBuf, String> {
    if let Some(path) = find_ytdlp() {
        return Ok(path);
    }
    download_ytdlp_to(managed_ytdlp_path())
}

fn download_ytdlp_to(destination: PathBuf) -> Result<PathBuf, String> {
    if let Some(parent) = destination.parent() {
        fs::create_dir_all(parent).map_err(|err| err.to_string())?;
    }
    let client = reqwest::blocking::Client::builder()
        .user_agent("media-downloader/rust")
        .timeout(std::time::Duration::from_secs(180))
        .build()
        .map_err(|err| err.to_string())?;
    let response = client
        .get(download_url())
        .send()
        .map_err(|err| err.to_string())?;
    if !response.status().is_success() {
        return Err(format!("yt-dlp download returned {}", response.status()));
    }
    let bytes = response.bytes().map_err(|err| err.to_string())?;
    fs::write(&destination, &bytes).map_err(|err| err.to_string())?;
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        let _ = fs::set_permissions(&destination, fs::Permissions::from_mode(0o755));
    }
    Ok(destination)
}

fn which_binary(name: &str) -> Option<PathBuf> {
    let path_var = std::env::var_os("PATH")?;
    let file = if cfg!(windows) {
        format!("{name}.exe")
    } else {
        name.to_string()
    };
    std::env::split_paths(&path_var)
        .map(|dir| dir.join(&file))
        .find(|candidate| candidate.is_file())
}

/// `get_available_ytdlp_js_runtimes` — supported runtimes on this system, in
/// Python's dict order (`node`, `deno`, `bun`).
pub fn get_available_ytdlp_js_runtimes() -> Vec<String> {
    ["node", "deno", "bun"]
        .into_iter()
        .filter(|runtime| which_binary(runtime).is_some())
        .map(str::to_string)
        .collect()
}

/// Backwards-compatible single-runtime detector used by `md-app`.
pub fn detect_js_runtime() -> Option<String> {
    get_available_ytdlp_js_runtimes().into_iter().next()
}

/// `get_available_browser_cookie_sources` — browsers with cookie databases.
pub fn get_available_browser_cookie_sources() -> Vec<String> {
    let candidates: Vec<(&str, PathBuf)> = browser_cookie_paths();
    let mut found: Vec<String> = Vec::new();
    for (name, path) in candidates {
        if path.exists() && !found.iter().any(|item| item == name) {
            found.push(name.to_string());
        }
    }
    found
}

/// Backwards-compatible single-browser detector used by `md-app`.
pub fn detect_cookie_browser() -> Option<String> {
    get_available_browser_cookie_sources().into_iter().next()
}

#[cfg(windows)]
fn browser_cookie_paths() -> Vec<(&'static str, PathBuf)> {
    let local = std::env::var("LOCALAPPDATA")
        .map(PathBuf::from)
        .unwrap_or_default();
    let roaming = std::env::var("APPDATA")
        .map(PathBuf::from)
        .unwrap_or_default();
    vec![
        (
            "firefox",
            roaming.join("Mozilla").join("Firefox").join("Profiles"),
        ),
        (
            "edge",
            local.join("Microsoft").join("Edge").join("User Data"),
        ),
        (
            "chrome",
            local.join("Google").join("Chrome").join("User Data"),
        ),
        (
            "brave",
            local
                .join("BraveSoftware")
                .join("Brave-Browser")
                .join("User Data"),
        ),
    ]
}

#[cfg(all(unix, not(target_os = "macos")))]
fn browser_cookie_paths() -> Vec<(&'static str, PathBuf)> {
    let home = crate::paths::home_dir();
    vec![
        ("firefox", home.join(".mozilla").join("firefox")),
        ("chromium", home.join(".config").join("chromium")),
        ("chrome", home.join(".config").join("google-chrome")),
        ("edge", home.join(".config").join("microsoft-edge")),
        (
            "brave",
            home.join(".config")
                .join("BraveSoftware")
                .join("Brave-Browser"),
        ),
    ]
}

#[cfg(not(any(windows, all(unix, not(target_os = "macos")))))]
fn browser_cookie_paths() -> Vec<(&'static str, PathBuf)> {
    Vec::new()
}

/// `check_internet_connection`.
pub fn check_internet_connection() -> bool {
    let client = match reqwest::blocking::Client::builder()
        .timeout(std::time::Duration::from_secs(3))
        .build()
    {
        Ok(client) => client,
        Err(_) => return false,
    };
    for test_url in [
        "https://clients3.google.com/generate_204",
        "https://www.cloudflare.com/cdn-cgi/trace",
    ] {
        if let Ok(response) = client.get(test_url).send() {
            if response.status().as_u16() < 500 {
                return true;
            }
        }
    }
    false
}

/// `open_path_in_file_manager`.
pub fn open_path_in_file_manager(path: &Path) -> Result<(), String> {
    let resolved = path.canonicalize().unwrap_or_else(|_| path.to_path_buf());
    #[cfg(windows)]
    {
        Command::new("explorer")
            .arg(&resolved)
            .spawn()
            .map(|_| ())
            .map_err(|err| err.to_string())
    }
    #[cfg(target_os = "macos")]
    {
        Command::new("open")
            .arg(&resolved)
            .spawn()
            .map(|_| ())
            .map_err(|err| err.to_string())
    }
    #[cfg(all(unix, not(target_os = "macos")))]
    {
        Command::new("xdg-open")
            .arg(&resolved)
            .spawn()
            .map(|_| ())
            .map_err(|err| err.to_string())
    }
}

// ---------------------------------------------------------------------------
// Output paths
// ---------------------------------------------------------------------------

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum OutputKind {
    Video,
    Audio,
    Playlist,
}

impl OutputKind {
    fn dirname(self) -> &'static str {
        match self {
            OutputKind::Video => "video",
            OutputKind::Audio => "audio",
            OutputKind::Playlist => "playlists",
        }
    }

    fn filename(self) -> &'static str {
        match self {
            OutputKind::Playlist => "%(playlist_index)s_%(title)s.%(ext)s",
            _ => "%(title)s.%(ext)s",
        }
    }
}

/// `video_output_dir` / `audio_output_dir` / `playlist_output_dir`.
pub fn output_dir(root: &Path, kind: OutputKind) -> PathBuf {
    root.join(kind.dirname())
}

/// The `outtmpl` Python builds for each download kind.
pub fn output_template(root: &Path, kind: OutputKind) -> PathBuf {
    output_dir(root, kind).join(kind.filename())
}

// ---------------------------------------------------------------------------
// Progress parsing
// ---------------------------------------------------------------------------

pub fn parse_progress_line(line: &str) -> Option<DownloadProgress> {
    let payload = line.trim().strip_prefix("download:")?;
    let parts: Vec<&str> = payload.split('|').collect();
    if parts.len() < 5 {
        return None;
    }
    let downloaded = parse_u64(parts[0]).unwrap_or(0);
    let total = parse_u64(parts[1]).or_else(|| parse_u64(parts[2]));
    let Some(total) = total.filter(|total| *total > 0) else {
        // Python's hook only reports while `total > 0`.
        return None;
    };
    let speed = parse_f64(parts[3]);
    let eta = parse_u64(parts[4]);
    let percent = downloaded as f64 / total as f64 * 100.0;
    let message = match speed.filter(|speed| *speed != 0.0) {
        Some(speed) => {
            let eta_text = eta
                .map(|eta| format!("ETA: {}m {}s", eta / 60, eta % 60))
                .unwrap_or_default();
            format!(
                "Downloading: {percent:.1}% | Speed: {:.1} MB/s | {eta_text}",
                speed / 1024.0 / 1024.0
            )
        }
        None => format!("Downloading: {percent:.1}%"),
    };
    Some(DownloadProgress {
        downloaded,
        total: Some(total),
        speed,
        eta_secs: eta,
        percent,
        message,
    })
}

fn parse_u64(value: &str) -> Option<u64> {
    let value = value.trim();
    if value.is_empty() || value.eq_ignore_ascii_case("NA") || value.eq_ignore_ascii_case("None") {
        None
    } else {
        value.parse().ok()
    }
}

fn parse_f64(value: &str) -> Option<f64> {
    let value = value.trim();
    if value.is_empty() || value.eq_ignore_ascii_case("NA") || value.eq_ignore_ascii_case("None") {
        None
    } else {
        value.parse().ok()
    }
}

// ---------------------------------------------------------------------------
// Download request -> CLI args
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct DownloadRequest {
    pub url: String,
    pub output_template: PathBuf,
    pub audio_only: bool,
    pub video_quality: String,
    pub audio_quality: String,
    pub merge_format: String,
    pub playlist: bool,
    pub max_files: u32,
    pub ffmpeg: Option<PathBuf>,
    /// Enable flag: when set on a YouTube URL, every detected JS runtime is
    /// passed (Python passes all detected runtimes).
    pub js_runtime: Option<String>,
    /// Browser for the cookie fallback. The engine never uses this on the first
    /// attempt (Python's primary `ydl_opts` has no `cookiesfrombrowser`).
    pub cookies_browser: Option<String>,
    pub fallback: bool,
}

impl DownloadRequest {
    /// Python's `format_code` mapping.
    pub fn format_code(&self) -> String {
        if self.fallback {
            return if self.audio_only {
                "bestaudio".into()
            } else {
                "best".into()
            };
        }
        if self.audio_only {
            return AUDIO_FORMAT.into();
        }
        if self.video_quality == "best" {
            VIDEO_FORMAT_BEST.into()
        } else {
            let height = &self.video_quality;
            format!(
                "bestvideo[height<={height}][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<={height}]+bestaudio/best[height<={height}]"
            )
        }
    }

    /// Render the Python `ydl_opts` dict into yt-dlp CLI arguments.
    pub fn args(&self) -> Vec<String> {
        if self.fallback {
            return self.fallback_args();
        }
        let mut args = vec![
            "--newline".into(),
            "--no-colors".into(),
            "--verbose".into(),
            "-f".into(),
            self.format_code(),
            "-o".into(),
            self.output_template.display().to_string(),
            "--restrict-filenames".into(),
            "--windows-filenames".into(),
            "--no-check-certificates".into(),
            "--no-overwrites".into(),
            "--ignore-errors".into(),
            "--continue".into(),
            "--socket-timeout".into(),
            "30".into(),
            "--retries".into(),
            "10".into(),
            "--extractor-retries".into(),
            "10".into(),
            "--user-agent".into(),
            USER_AGENT.into(),
            "--progress-template".into(),
            PROGRESS_TEMPLATE.into(),
        ];
        if let Some(ffmpeg) = &self.ffmpeg {
            args.push("--ffmpeg-location".into());
            args.push(ffmpeg.display().to_string());
        }
        if self.audio_only {
            args.extend([
                "-x".into(),
                "--audio-format".into(),
                "mp3".into(),
                "--audio-quality".into(),
                self.audio_quality.clone(),
            ]);
        } else {
            args.push("--merge-output-format".into());
            args.push(self.merge_format.clone());
            args.push("--recode-video".into());
            args.push(self.merge_format.clone());
        }
        if self.playlist {
            args.push("--playlist-items".into());
            args.push(format!("1-{}", self.max_files));
        } else {
            args.push("--no-playlist".into());
        }
        if is_youtube_url(&self.url) && self.js_runtime.is_some() {
            for runtime in get_available_ytdlp_js_runtimes() {
                args.push("--js-runtimes".into());
                args.push(runtime);
            }
        }
        if let Some(browser) = &self.cookies_browser {
            args.push("--cookies-from-browser".into());
            args.push(browser.clone());
        }
        args.push(self.url.clone());
        args
    }

    /// Python's `fallback_opts` from the download `except` block.
    fn fallback_args(&self) -> Vec<String> {
        let mut args = vec![
            "--newline".into(),
            "--no-colors".into(),
            "--verbose".into(),
            "-f".into(),
            self.format_code(),
            "-o".into(),
            self.output_template.display().to_string(),
            "--no-check-certificates".into(),
            "--ignore-errors".into(),
            "--no-warnings".into(),
            "--progress-template".into(),
            PROGRESS_TEMPLATE.into(),
        ];
        if self.audio_only {
            args.extend([
                "-x".into(),
                "--audio-format".into(),
                "mp3".into(),
                "--audio-quality".into(),
                self.audio_quality.clone(),
            ]);
        }
        if is_youtube_url(&self.url) && self.js_runtime.is_some() {
            for runtime in get_available_ytdlp_js_runtimes() {
                args.push("--js-runtimes".into());
                args.push(runtime);
            }
        }
        if let Some(browser) = &self.cookies_browser {
            args.push("--cookies-from-browser".into());
            args.push(browser.clone());
        }
        args.push(self.url.clone());
        args
    }
}

fn base_command(bin: &Path) -> Command {
    let mut command = Command::new(bin);
    no_window(&mut command);
    command
}

/// `extract_info` equivalent: `yt-dlp -J --skip-download` with the request's
/// options applied (Python reuses `ydl_opts` for `extract_info`).
pub fn extract_info(bin: &Path, request: &DownloadRequest) -> Result<Value, String> {
    let mut args = vec!["-J".to_string(), "--skip-download".to_string()];
    let mut base = request.args();
    base.pop(); // drop the URL; re-added below
    args.extend(base);
    args.push(request.url.clone());
    let output = base_command(bin)
        .args(&args)
        .output()
        .map_err(|err| err.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_string());
    }
    serde_json::from_slice(&output.stdout).map_err(|err| err.to_string())
}

/// `try_extract_info_with_youtube_fallbacks`.
pub fn try_extract_info_with_youtube_fallbacks(
    bin: &Path,
    request: &DownloadRequest,
    extract_error: &str,
) -> (DownloadRequest, Option<Value>, String) {
    if !is_youtube_url(&request.url) || !is_youtube_bot_or_login_error(extract_error) {
        return (request.clone(), None, extract_error.to_string());
    }
    let sources = get_available_browser_cookie_sources();
    if sources.is_empty() {
        return (request.clone(), None, extract_error.to_string());
    }
    let mut last_error = extract_error.to_string();
    for browser in sources {
        let mut retry = request.clone();
        retry.cookies_browser = Some(browser);
        match extract_info(bin, &retry) {
            Ok(info) => return (retry, Some(info), String::new()),
            Err(error) => last_error = error,
        }
    }
    (request.clone(), None, last_error)
}

pub fn spawn_download(bin: &Path, request: &DownloadRequest) -> Result<Child, String> {
    base_command(bin)
        .args(request.args())
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::piped())
        .spawn()
        .map_err(|err| err.to_string())
}

pub struct SiteDownloader {
    pub job: Arc<Mutex<SiteJob>>,
    child: Arc<Mutex<Option<Child>>>,
}

impl Default for SiteDownloader {
    fn default() -> Self {
        Self::new()
    }
}

impl SiteDownloader {
    pub fn new() -> Self {
        Self {
            job: Arc::new(Mutex::new(SiteJob::new())),
            child: Arc::new(Mutex::new(None)),
        }
    }

    pub fn is_running(&self) -> bool {
        self.job.lock().expect("site lock").running
    }

    pub fn snapshot(&self) -> SiteJob {
        self.job.lock().expect("site lock").clone()
    }

    pub fn cancel(&self) {
        if let Some(child) = self.child.lock().expect("child lock").as_mut() {
            let _ = child.kill();
        }
        let mut job = self.job.lock().expect("site lock");
        if job.running {
            job.running = false;
            job.progress.message = "Download cancelled by user".into();
        }
    }

    pub fn start(&self, request: DownloadRequest) -> Result<(), String> {
        if self.is_running() {
            return Err("A site download is already running".into());
        }
        let bin = ensure_ytdlp()?;
        {
            let mut job = self.job.lock().expect("site lock");
            job.url = request.url.clone();
            job.title = "Reading media info...".into();
            job.running = true;
            job.error.clear();
            job.output_hint = request.output_template.display().to_string();
            job.progress = DownloadProgress {
                message: "Reading media info...".into(),
                ..DownloadProgress::default()
            };
        }
        let job = self.job.clone();
        let child_slot = self.child.clone();
        std::thread::spawn(move || {
            if let Err(error) = run_site(&bin, request, &job, &child_slot) {
                let mut guard = job.lock().expect("site lock");
                guard.running = false;
                guard.error = error.clone();
                if guard.progress.message.is_empty()
                    || guard.progress.message.starts_with("Reading")
                {
                    guard.progress.message = error;
                }
            }
        });
        Ok(())
    }
}

fn set_title(job: &Arc<Mutex<SiteJob>>, info: &Value) {
    let title = info
        .get("title")
        .and_then(Value::as_str)
        .unwrap_or("Untitled");
    job.lock().expect("site lock").title = title.to_string();
}

fn run_site(
    bin: &Path,
    request: DownloadRequest,
    job: &Arc<Mutex<SiteJob>>,
    child_slot: &Arc<Mutex<Option<Child>>>,
) -> Result<(), String> {
    // Python's primary `ydl_opts` never contains `cookiesfrombrowser`; cookies
    // are only attached after the YouTube anti-bot fallback succeeds.
    let mut effective = request;
    effective.cookies_browser = None;

    match extract_info(bin, &effective) {
        Ok(info) => set_title(job, &info),
        Err(error) => {
            let (retry, retry_info, retry_error) =
                try_extract_info_with_youtube_fallbacks(bin, &effective, &error);
            match retry_info {
                Some(info) => {
                    effective = retry;
                    set_title(job, &info);
                }
                None => {
                    return Err(format!(
                        "Could Not Read Media Info: {}",
                        normalize_error_details(
                            &retry_error,
                            Some("Failed to extract video information")
                        )
                    ));
                }
            }
        }
    }

    let output_dir = effective
        .output_template
        .parent()
        .map(Path::to_path_buf)
        .unwrap_or_default();

    match run_once(bin, &effective, job, child_slot) {
        Ok(()) => {
            finish(job, "Download complete! Processing...");
            let _ = open_path_in_file_manager(&output_dir);
            Ok(())
        }
        Err(_) => {
            let mut fallback = effective.clone();
            fallback.fallback = true;
            run_once(bin, &fallback, job, child_slot)?;
            finish(job, "Download complete! Processing...");
            let _ = open_path_in_file_manager(&output_dir);
            Ok(())
        }
    }
}

fn finish(job: &Arc<Mutex<SiteJob>>, message: &str) {
    let mut guard = job.lock().expect("site lock");
    guard.running = false;
    guard.progress.percent = 100.0;
    guard.progress.message = message.to_string();
}

fn run_once(
    bin: &Path,
    request: &DownloadRequest,
    job: &Arc<Mutex<SiteJob>>,
    child_slot: &Arc<Mutex<Option<Child>>>,
) -> Result<(), String> {
    let mut child = spawn_download(bin, request)?;
    let stderr = child.stderr.take();
    let stdout = child.stdout.take();
    *child_slot.lock().expect("child lock") = Some(child);
    if let Some(stderr) = stderr {
        let reader = BufReader::new(stderr);
        for line in reader.lines().map_while(Result::ok) {
            absorb_line(job, &line);
        }
    }
    if let Some(stdout) = stdout {
        let reader = BufReader::new(stdout);
        for line in reader.lines().map_while(Result::ok) {
            absorb_line(job, &line);
        }
    }
    let status = child_slot
        .lock()
        .expect("child lock")
        .as_mut()
        .and_then(|child| child.wait().ok());
    *child_slot.lock().expect("child lock") = None;
    match status {
        Some(status) if status.success() => Ok(()),
        Some(status) => Err(format!("yt-dlp exited with {status}")),
        None => Err("yt-dlp did not report a status".into()),
    }
}

fn absorb_line(job: &Arc<Mutex<SiteJob>>, line: &str) {
    if let Some(progress) = parse_progress_line(line) {
        job.lock().expect("site lock").progress = progress;
    } else if line.contains("ERROR") {
        job.lock().expect("site lock").error = line.trim().to_string();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn base_request() -> DownloadRequest {
        DownloadRequest {
            url: "https://example.com/v".into(),
            output_template: PathBuf::from("out/%(title)s.%(ext)s"),
            audio_only: false,
            video_quality: "best".into(),
            audio_quality: "320".into(),
            merge_format: "mp4".into(),
            playlist: false,
            max_files: 10,
            ffmpeg: None,
            js_runtime: None,
            cookies_browser: None,
            fallback: false,
        }
    }

    #[test]
    fn video_quality_maps_to_format_code() {
        assert_eq!(base_request().format_code(), VIDEO_FORMAT_BEST);
        let mut request = base_request();
        request.video_quality = "1080p".into();
        assert_eq!(
            request.format_code(),
            "bestvideo[height<=1080p][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=1080p]+bestaudio/best[height<=1080p]"
        );
    }

    #[test]
    fn audio_only_maps_to_bestaudio() {
        let mut request = base_request();
        request.audio_only = true;
        assert_eq!(request.format_code(), AUDIO_FORMAT);
    }

    #[test]
    fn fallback_uses_simplest_format() {
        let mut request = base_request();
        request.fallback = true;
        assert_eq!(request.format_code(), "best");
        request.audio_only = true;
        assert_eq!(request.format_code(), "bestaudio");
    }

    #[test]
    fn video_args_include_merge_and_recode() {
        let args = base_request().args();
        assert!(args
            .windows(2)
            .any(|pair| pair == ["--merge-output-format", "mp4"]));
        assert!(args
            .windows(2)
            .any(|pair| pair == ["--recode-video", "mp4"]));
        assert!(args
            .windows(2)
            .any(|pair| pair == ["-f", VIDEO_FORMAT_BEST]));
        assert!(args
            .windows(2)
            .any(|pair| pair == ["-o", "out/%(title)s.%(ext)s"]));
        assert!(args.iter().any(|arg| arg == "--no-playlist"));
        assert!(!args.iter().any(|arg| arg == "-x"));
    }

    #[test]
    fn audio_args_extract_mp3() {
        let mut request = base_request();
        request.audio_only = true;
        request.audio_quality = "192".into();
        let args = request.args();
        assert!(args
            .windows(2)
            .any(|pair| pair == ["--audio-format", "mp3"]));
        assert!(args
            .windows(2)
            .any(|pair| pair == ["--audio-quality", "192"]));
        assert!(args.iter().any(|arg| arg == "-x"));
        assert!(!args.iter().any(|arg| arg == "--merge-output-format"));
    }

    #[test]
    fn playlist_args_use_playlist_items() {
        let mut request = base_request();
        request.playlist = true;
        request.max_files = 25;
        let args = request.args();
        assert!(args
            .windows(2)
            .any(|pair| pair == ["--playlist-items", "1-25"]));
        assert!(!args.iter().any(|arg| arg == "--no-playlist"));
    }

    #[test]
    fn fallback_args_skip_merge_and_recode() {
        let mut request = base_request();
        request.fallback = true;
        let args = request.args();
        assert!(!args.iter().any(|arg| arg == "--merge-output-format"));
        assert!(!args.iter().any(|arg| arg == "--recode-video"));
        assert!(args.iter().any(|arg| arg == "--no-warnings"));
    }

    #[test]
    fn output_template_matches_python() {
        let root = Path::new("D:/dl");
        assert_eq!(
            output_template(root, OutputKind::Video),
            PathBuf::from("D:/dl/video/%(title)s.%(ext)s")
        );
        assert_eq!(
            output_template(root, OutputKind::Audio),
            PathBuf::from("D:/dl/audio/%(title)s.%(ext)s")
        );
        assert_eq!(
            output_template(root, OutputKind::Playlist),
            PathBuf::from("D:/dl/playlists/%(playlist_index)s_%(title)s.%(ext)s")
        );
        assert_eq!(
            output_dir(root, OutputKind::Video),
            PathBuf::from("D:/dl/video")
        );
    }

    #[test]
    fn parses_progress_template() {
        let progress = parse_progress_line("download:5242880|10485760|NA|2621440|125").unwrap();
        assert_eq!(progress.downloaded, 5_242_880);
        assert_eq!(progress.total, Some(10_485_760));
        assert!((progress.percent - 50.0).abs() < 0.01);
        assert_eq!(progress.eta_secs, Some(125));
        assert!(progress.message.contains("Speed: 2.5 MB/s"));
        assert!(progress.message.contains("ETA: 2m 5s"));
    }

    #[test]
    fn progress_falls_back_to_total_estimate() {
        let progress = parse_progress_line("download:1000|NA|2000|NA|NA").unwrap();
        assert_eq!(progress.total, Some(2000));
        assert!((progress.percent - 50.0).abs() < 0.01);
        assert_eq!(progress.message, "Downloading: 50.0%");
    }

    #[test]
    fn ignores_lines_without_total() {
        assert!(parse_progress_line("download:1000|NA|NA|NA|NA").is_none());
        assert!(parse_progress_line("[download] 10%").is_none());
    }

    #[test]
    fn detects_youtube_urls() {
        assert!(is_youtube_url("https://www.youtube.com/watch?v=abc"));
        assert!(is_youtube_url("https://youtu.be/abc"));
        assert!(is_youtube_url("https://m.youtube.com/watch?v=abc"));
        assert!(!is_youtube_url("https://example.com/watch?v=abc"));
        assert!(!is_youtube_url("youtube.com/watch"));
    }

    #[test]
    fn strips_playlist_context() {
        assert_eq!(
            strip_youtube_playlist_context(
                "https://www.youtube.com/watch?v=dQw4w9WgXcQ&list=PLabc&index=3&start_radio=1"
            ),
            "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
        );
        assert_eq!(
            strip_youtube_playlist_context("https://youtu.be/dQw4w9WgXcQ?list=PLabc"),
            "https://youtu.be/dQw4w9WgXcQ"
        );
        assert_eq!(
            strip_youtube_playlist_context("https://www.youtube.com/watch?v=abc&t=42"),
            "https://www.youtube.com/watch?v=abc&t=42"
        );
    }

    #[test]
    fn detects_bot_or_login_errors_with_exact_strings() {
        assert!(is_youtube_bot_or_login_error(
            "ERROR: HTTP Error 429: Too Many Requests"
        ));
        assert!(is_youtube_bot_or_login_error(
            "Sign in to confirm you\u{2019}re not a bot. Use --cookies-from-browser"
        ));
        assert!(is_youtube_bot_or_login_error(
            "Sign in to confirm you're not a bot."
        ));
        assert!(is_youtube_bot_or_login_error("ERROR: login_required"));
        assert!(is_youtube_bot_or_login_error(
            "No supported JavaScript runtime could be found"
        ));
        assert!(!is_youtube_bot_or_login_error("Video unavailable"));
    }

    #[test]
    fn sanitize_max_files_matches_python() {
        assert_eq!(sanitize_max_files("50"), "50");
        assert_eq!(sanitize_max_files("  7 "), "7");
        assert_eq!(sanitize_max_files("0"), "1");
        assert_eq!(sanitize_max_files("-3"), "1");
        assert_eq!(sanitize_max_files("abc"), "100");
        assert_eq!(sanitize_max_files(""), "100");
    }

    #[test]
    fn normalize_error_details_strips_prefix() {
        assert_eq!(
            normalize_error_details(
                "Failed to extract video information: boom",
                Some("Failed to extract video information")
            ),
            "boom"
        );
        assert_eq!(normalize_error_details("plain", None), "plain");
    }

    #[test]
    fn detects_playlist_urls() {
        assert!(is_playlist_url("https://youtube.com/playlist?list=PL1"));
        assert!(is_playlist_url("https://soundcloud.com/user/sets/album"));
        assert!(!is_playlist_url("https://youtube.com/watch?v=abc"));
    }
}
