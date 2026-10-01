//! Direct file downloads with pause/resume and a persisted queue.
//!
//! Ported from `src/desktop_tools/shared/direct_download.py` and
//! `src/desktop_tools/shared/direct_download_manager.py`. The queue/history
//! JSON keeps the exact Python field names so a file written by either app
//! loads in the other.

use std::fs;
use std::io::{Read, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Instant, SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use serde_json::{json, Value};

use crate::paths::direct_history_path;

const DOWNLOADABLE_EXTENSIONS: &[&str] = &[
    ".mp4", ".m4v", ".mkv", ".webm", ".mov", ".avi", ".wmv", ".flv", ".mp3", ".m4a", ".aac",
    ".wav", ".flac", ".ogg", ".opus", ".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg",
    ".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".pdf", ".epub", ".apk", ".exe",
    ".msi", ".dmg", ".iso",
];

const DOWNLOADABLE_CONTENT_TYPES: &[&str] = &[
    "application/octet-stream",
    "application/pdf",
    "application/zip",
    "application/x-zip-compressed",
    "application/x-rar-compressed",
    "application/x-7z-compressed",
];

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct DirectRecord {
    pub id: String,
    pub url: String,
    pub added_at: f64,
    pub updated_at: f64,
    #[serde(default = "default_queued")]
    pub state: String,
    #[serde(default)]
    pub final_url: String,
    #[serde(default)]
    pub filename: String,
    #[serde(default)]
    pub final_name: String,
    #[serde(default)]
    pub content_type: String,
    #[serde(default)]
    pub total_size: u64,
    #[serde(default)]
    pub downloaded_bytes: u64,
    #[serde(default)]
    pub supports_resume: bool,
    #[serde(default)]
    pub error_message: String,
    #[serde(default)]
    pub completed_at: f64,
    #[serde(default)]
    pub final_path: String,
    #[serde(default)]
    pub part_path: String,
    #[serde(default)]
    pub meta_path: String,
    #[serde(default)]
    pub last_message: String,
}

fn default_queued() -> String {
    "queued".into()
}

impl DirectRecord {
    pub fn progress_percent(&self) -> f64 {
        if self.total_size == 0 {
            0.0
        } else {
            (self.downloaded_bytes as f64 / self.total_size as f64 * 100.0).clamp(0.0, 100.0)
        }
    }
}

pub fn unix_now() -> f64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_secs_f64())
        .unwrap_or(0.0)
}

// ---------------------------------------------------------------------------
// State machine helpers (pure, testable)
// ---------------------------------------------------------------------------

/// `DirectDownloadTask.is_busy` — states that hold the single active slot.
pub fn is_busy_state(state: &str) -> bool {
    matches!(state, "probing" | "downloading" | "paused")
}

/// Terminal record states (Python `_finalize_active_task` next-queue set).
pub fn is_terminal_state(state: &str) -> bool {
    matches!(state, "completed" | "error" | "cancelled")
}

/// `resume_record` rejects these states.
pub fn can_resume_state(state: &str) -> bool {
    !matches!(state, "completed" | "downloading" | "probing")
}

/// `_normalize_stale_records` maps unfinished states to `paused`.
pub fn stale_state(state: &str) -> Option<&'static str> {
    match state {
        "probing" | "downloading" => Some("paused"),
        _ => None,
    }
}

// ---------------------------------------------------------------------------
// Filename / header helpers
// ---------------------------------------------------------------------------

/// `sanitize_filename` — filesystem-safe name, runs collapsed to one `_`.
pub fn sanitize_filename(name: &str) -> String {
    let mut cleaned = String::new();
    let mut in_run = false;
    for ch in name.trim().chars() {
        let bad = matches!(ch, '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*')
            || (ch as u32) <= 0x1f;
        if bad {
            if !in_run {
                cleaned.push('_');
                in_run = true;
            }
        } else {
            cleaned.push(ch);
            in_run = false;
        }
    }
    let cleaned = cleaned.trim_end_matches(['.', ' ']).to_string();
    if cleaned.is_empty() {
        "download.bin".into()
    } else {
        cleaned
    }
}

/// URL percent-decoding that leaves `+` untouched (Python `unquote`).
fn unquote(value: &str) -> String {
    let bytes = value.as_bytes();
    let mut out: Vec<u8> = Vec::with_capacity(bytes.len());
    let mut index = 0;
    while index < bytes.len() {
        if bytes[index] == b'%' && index + 2 < bytes.len() {
            let high = (bytes[index + 1] as char).to_digit(16);
            let low = (bytes[index + 2] as char).to_digit(16);
            if let (Some(high), Some(low)) = (high, low) {
                out.push((high * 16 + low) as u8);
                index += 3;
                continue;
            }
        }
        out.push(bytes[index]);
        index += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// `parse_content_disposition_filename`.
pub fn parse_content_disposition_filename(content_disposition: &str) -> Option<String> {
    if content_disposition.is_empty() {
        return None;
    }
    let lower = content_disposition.to_ascii_lowercase();
    let marker = "filename*=utf-8''";
    if let Some(index) = lower.find(marker) {
        let value = &content_disposition[index + marker.len()..];
        let value = value.split(';').next().unwrap_or(value);
        return Some(unquote(value));
    }
    let marker = "filename=";
    let index = lower.find(marker)?;
    let after = &content_disposition[index + marker.len()..];
    let after = after.strip_prefix('"').unwrap_or(after);
    let value: String = after
        .chars()
        .take_while(|ch| *ch != '"' && *ch != ';')
        .collect();
    if value.is_empty() {
        None
    } else {
        Some(value)
    }
}

fn header_value(headers: &[(String, String)], name: &str) -> String {
    headers
        .iter()
        .find(|(key, _)| key.eq_ignore_ascii_case(name))
        .map(|(_, value)| value.clone())
        .unwrap_or_default()
}

fn content_type_of(headers: &[(String, String)]) -> String {
    header_value(headers, "content-type")
        .split(';')
        .next()
        .unwrap_or("")
        .trim()
        .to_ascii_lowercase()
}

/// `mimetypes.guess_extension` subset used by [`infer_filename`].
fn guess_extension(content_type: &str) -> &'static str {
    match content_type {
        "application/octet-stream" => ".bin",
        "application/pdf" => ".pdf",
        "application/zip" | "application/x-zip-compressed" => ".zip",
        "application/x-rar-compressed" => ".rar",
        "application/x-7z-compressed" => ".7z",
        "application/x-tar" => ".tar",
        "application/gzip" => ".gz",
        "audio/mpeg" => ".mp3",
        "audio/mp4" | "audio/x-m4a" => ".m4a",
        "audio/aac" => ".aac",
        "audio/wav" | "audio/x-wav" => ".wav",
        "audio/flac" => ".flac",
        "audio/ogg" => ".ogg",
        "audio/opus" => ".opus",
        "video/mp4" => ".mp4",
        "video/webm" => ".webm",
        "video/x-matroska" => ".mkv",
        "video/quicktime" => ".mov",
        "image/jpeg" => ".jpg",
        "image/png" => ".png",
        "image/gif" => ".gif",
        "image/webp" => ".webp",
        "image/svg+xml" => ".svg",
        "image/bmp" => ".bmp",
        _ => ".bin",
    }
}

/// URL path portion (no query/fragment), or `""` when there is no authority.
fn url_path(url: &str) -> String {
    let Some((_, rest)) = url.split_once("://") else {
        return String::new();
    };
    let after_authority = match rest.find('/') {
        Some(index) => &rest[index..],
        None => "",
    };
    after_authority
        .split(['?', '#'])
        .next()
        .unwrap_or("")
        .to_string()
}

fn url_last_segment(url: &str) -> Option<String> {
    let path = url_path(url);
    let segment = path.rsplit('/').next().unwrap_or("");
    if segment.is_empty() {
        None
    } else {
        Some(segment.to_string())
    }
}

/// `infer_filename` — headers first, then the URL path, then content type.
pub fn infer_filename(url: &str, headers: &[(String, String)]) -> String {
    if let Some(name) =
        parse_content_disposition_filename(&header_value(headers, "content-disposition"))
    {
        return sanitize_filename(&name);
    }
    if let Some(segment) = url_last_segment(url) {
        return sanitize_filename(&unquote(&segment));
    }
    let content_type = content_type_of(headers);
    let extension = guess_extension(&content_type);
    sanitize_filename(&format!("download{extension}"))
}

/// `looks_like_direct_file`.
pub fn looks_like_direct_file(url: &str, headers: &[(String, String)]) -> bool {
    let content_type = content_type_of(headers);
    let disposition = header_value(headers, "content-disposition").to_ascii_lowercase();
    let suffix = url_last_segment(url)
        .map(|segment| unquote(&segment))
        .map(|segment| {
            Path::new(&segment)
                .extension()
                .and_then(|ext| ext.to_str())
                .map(|ext| format!(".{}", ext.to_ascii_lowercase()))
                .unwrap_or_default()
        })
        .unwrap_or_default();

    if disposition.contains("attachment") || disposition.contains("filename=") {
        return true;
    }
    if DOWNLOADABLE_EXTENSIONS.contains(&suffix.as_str()) {
        return true;
    }
    if content_type.starts_with("audio/")
        || content_type.starts_with("video/")
        || content_type.starts_with("image/")
    {
        return true;
    }
    if DOWNLOADABLE_CONTENT_TYPES.contains(&content_type.as_str()) {
        return true;
    }
    (content_type.starts_with("application/vnd.") || content_type.starts_with("application/x-"))
        && !content_type.contains("html")
}

/// `unique_path` — `"name (n).ext"` until it does not exist.
pub fn unique_path(path: &Path) -> PathBuf {
    if !path.exists() {
        return path.to_path_buf();
    }
    let stem = path
        .file_stem()
        .and_then(|n| n.to_str())
        .unwrap_or("download");
    let suffix = path.extension().and_then(|n| n.to_str()).unwrap_or("");
    let parent = path.parent().unwrap_or(Path::new("."));
    let mut counter: u64 = 1;
    loop {
        let name = if suffix.is_empty() {
            format!("{stem} ({counter})")
        } else {
            format!("{stem} ({counter}).{suffix}")
        };
        let candidate = parent.join(name);
        if !candidate.exists() {
            return candidate;
        }
        counter += 1;
    }
}

/// `Range` header value for a resume offset; `None` when starting fresh.
pub fn range_header(offset: u64) -> Option<String> {
    if offset == 0 {
        None
    } else {
        Some(format!("bytes={offset}-"))
    }
}

// ---------------------------------------------------------------------------
// Probing
// ---------------------------------------------------------------------------

#[derive(Debug, Clone)]
pub struct Probe {
    pub final_url: String,
    pub filename: String,
    pub content_type: String,
    pub total_size: u64,
    pub supports_resume: bool,
}

const NOT_A_DIRECT_FILE: &str = "This URL looks like a webpage or streaming page, not a direct file. Use the site downloader for video pages, or use a direct media/file link here.";

fn http_client() -> reqwest::blocking::Client {
    reqwest::blocking::Client::builder()
        .user_agent("media-downloader/rust")
        .redirect(reqwest::redirect::Policy::limited(10))
        .timeout(std::time::Duration::from_secs(60))
        .build()
        .unwrap_or_else(|_| reqwest::blocking::Client::new())
}

fn header_pairs(headers: &reqwest::header::HeaderMap) -> Vec<(String, String)> {
    headers
        .iter()
        .map(|(key, value)| {
            (
                key.as_str().to_string(),
                value.to_str().unwrap_or("").to_string(),
            )
        })
        .collect()
}

fn build_probe(final_url: String, pairs: &[(String, String)]) -> Probe {
    let total_size = header_value(pairs, "content-length").parse().unwrap_or(0);
    let supports_resume = header_value(pairs, "accept-ranges")
        .to_ascii_lowercase()
        .contains("bytes");
    Probe {
        filename: infer_filename(&final_url, pairs),
        final_url,
        content_type: content_type_of(pairs),
        total_size,
        supports_resume,
    }
}

/// `probe_direct_download` — HEAD first, GET fallback, then validate.
pub fn probe_direct_download(url: &str) -> Result<Probe, String> {
    let client = http_client();

    let mut head_final_url = url.to_string();
    let mut head_pairs: Option<Vec<(String, String)>> = None;
    if let Ok(response) = client.head(url).send() {
        let final_url = response.url().to_string();
        let pairs = header_pairs(response.headers());
        if response.status().as_u16() < 400 && looks_like_direct_file(&final_url, &pairs) {
            head_final_url = final_url;
            head_pairs = Some(pairs);
        }
    }

    let (final_url, pairs) = match head_pairs {
        Some(pairs) => (head_final_url, pairs),
        None => {
            let response = client
                .get(url)
                .send()
                .map_err(|err| format!("Network error probing direct link: {err}"))?;
            if !response.status().is_success() {
                return Err(format!(
                    "Network error probing direct link: HTTP {}",
                    response.status()
                ));
            }
            (response.url().to_string(), header_pairs(response.headers()))
        }
    };

    if !looks_like_direct_file(&final_url, &pairs) {
        return Err(NOT_A_DIRECT_FILE.to_string());
    }
    Ok(build_probe(final_url, &pairs))
}

// ---------------------------------------------------------------------------
// Queue manager
// ---------------------------------------------------------------------------

struct Control {
    pause: Arc<AtomicBool>,
    cancel: Arc<AtomicBool>,
}

struct Inner {
    output_dir: PathBuf,
    storage_path: PathBuf,
    records: Vec<DirectRecord>,
    active_id: Option<String>,
    control: Option<Control>,
    allow_start: bool,
}

pub struct DownloadManager {
    inner: Arc<Mutex<Inner>>,
}

impl DownloadManager {
    pub fn open(output_dir: PathBuf, storage_path: Option<PathBuf>) -> Self {
        let storage_path = storage_path.unwrap_or_else(direct_history_path);
        let _ = fs::create_dir_all(&output_dir);
        let mut manager = Self {
            inner: Arc::new(Mutex::new(Inner {
                output_dir,
                storage_path,
                records: Vec::new(),
                active_id: None,
                control: None,
                allow_start: true,
            })),
        };
        manager.load();
        manager
    }

    /// `refresh_output_directories` — point the queue at a new folder without
    /// dropping queued records.
    pub fn set_output_dir(&self, output_dir: PathBuf) {
        let mut inner = self.inner.lock().expect("download lock");
        let _ = fs::create_dir_all(&output_dir);
        inner.output_dir = output_dir;
    }

    /// The folder new downloads are written to.
    pub fn output_dir(&self) -> PathBuf {
        self.inner.lock().expect("download lock").output_dir.clone()
    }

    fn load(&mut self) {
        self.recover_stale();
    }

    /// Recover unfinished or orphaned state from disk. Shared by `load` and
    /// `reload`.
    fn recover_stale(&self) {
        let mut inner = self.inner.lock().expect("download lock");
        if let Ok(text) = fs::read_to_string(&inner.storage_path) {
            if let Ok(records) = serde_json::from_str::<Vec<DirectRecord>>(&text) {
                inner.records = records;
            }
        }
        let mut changed = false;
        for record in &mut inner.records {
            if let Some(stale) = stale_state(&record.state) {
                record.state = stale.into();
                record.last_message =
                    "Recovered unfinished download from a previous session.".into();
                record.updated_at = unix_now();
                changed = true;
            }
        }
        let output_dir = inner.output_dir.clone();
        if output_dir.is_dir() {
            if let Ok(entries) = fs::read_dir(&output_dir) {
                for entry in entries.flatten() {
                    let path = entry.path();
                    let name = path.file_name().and_then(|n| n.to_str()).unwrap_or("");
                    if !name.ends_with(".part.json") {
                        continue;
                    }
                    let resolved = path
                        .canonicalize()
                        .unwrap_or_else(|_| path.clone())
                        .display()
                        .to_string();
                    if inner
                        .records
                        .iter()
                        .any(|record| record.meta_path == resolved)
                    {
                        continue;
                    }
                    let Ok(text) = fs::read_to_string(&path) else {
                        continue;
                    };
                    let Ok(meta) = serde_json::from_str::<Value>(&text) else {
                        continue;
                    };
                    let fallback_name = name.trim_end_matches(".part.json");
                    let filename = meta
                        .get("filename")
                        .and_then(Value::as_str)
                        .unwrap_or(fallback_name)
                        .to_string();
                    let final_name = meta
                        .get("final_name")
                        .and_then(Value::as_str)
                        .unwrap_or(&filename)
                        .to_string();
                    let part_path = output_dir.join(format!("{filename}.part"));
                    let downloaded = fs::metadata(&part_path).map(|meta| meta.len()).unwrap_or(0);
                    inner.records.push(DirectRecord {
                        id: uuid::Uuid::new_v4().simple().to_string(),
                        url: meta
                            .get("url")
                            .and_then(Value::as_str)
                            .unwrap_or("")
                            .trim()
                            .to_string(),
                        added_at: unix_now(),
                        updated_at: unix_now(),
                        state: if downloaded > 0 { "paused" } else { "queued" }.into(),
                        final_url: meta
                            .get("final_url")
                            .and_then(Value::as_str)
                            .or_else(|| meta.get("url").and_then(Value::as_str))
                            .unwrap_or("")
                            .trim()
                            .to_string(),
                        final_path: resolve_path(&output_dir.join(&final_name)),
                        filename,
                        final_name,
                        content_type: meta
                            .get("content_type")
                            .and_then(Value::as_str)
                            .unwrap_or("")
                            .trim()
                            .to_string(),
                        total_size: meta.get("total_size").and_then(Value::as_u64).unwrap_or(0),
                        downloaded_bytes: downloaded,
                        supports_resume: meta
                            .get("supports_resume")
                            .and_then(Value::as_bool)
                            .unwrap_or(false),
                        error_message: String::new(),
                        completed_at: 0.0,
                        part_path: resolve_path(&part_path),
                        meta_path: resolved,
                        last_message: "Recovered existing partial direct download.".into(),
                    });
                    changed = true;
                }
            }
        }
        if changed {
            let _ = save_records(&inner.storage_path, &inner.records);
        }
    }

    /// `refresh_download_list` — re-read the on-disk history and pick up any
    /// `.part.json` sidecars that appeared since startup. Mirrors `load()`
    /// without dropping in-memory records that are still active.
    pub fn reload(&self) {
        let mut inner = self.inner.lock().expect("download lock");
        if let Ok(text) = fs::read_to_string(&inner.storage_path) {
            if let Ok(records) = serde_json::from_str::<Vec<DirectRecord>>(&text) {
                let active_id = inner.active_id.clone();
                let mut merged = records;
                // Keep the in-memory record for whatever is currently running:
                // its live byte counters are newer than the persisted copy.
                let running: Vec<DirectRecord> = inner
                    .records
                    .iter()
                    .filter(|record| record.id == active_id.as_deref().unwrap_or(""))
                    .cloned()
                    .collect();
                for record in running {
                    match merged.iter_mut().find(|item| item.id == record.id) {
                        Some(slot) => *slot = record,
                        None => merged.push(record),
                    }
                }
                inner.records = merged;
            }
        }
        drop(inner);
        self.recover_stale();
    }

    pub fn records(&self) -> Vec<DirectRecord> {
        let inner = self.inner.lock().expect("download lock");
        let mut records = inner.records.clone();
        records.sort_by(|a, b| {
            b.added_at
                .partial_cmp(&a.added_at)
                .unwrap_or(std::cmp::Ordering::Equal)
        });
        records
    }

    pub fn get_record(&self, id: &str) -> Option<DirectRecord> {
        self.inner
            .lock()
            .expect("download lock")
            .records
            .iter()
            .find(|record| record.id == id)
            .cloned()
    }

    pub fn active_record(&self) -> Option<DirectRecord> {
        let inner = self.inner.lock().expect("download lock");
        let id = inner.active_id.clone()?;
        inner.records.iter().find(|record| record.id == id).cloned()
    }

    pub fn set_allow_start(&self, allow: bool) {
        self.inner.lock().expect("download lock").allow_start = allow;
        if allow {
            self.start_next();
        }
    }

    pub fn has_active(&self) -> bool {
        self.inner
            .lock()
            .expect("download lock")
            .active_id
            .is_some()
    }

    /// `queue_download` — append a `queued` record and try to start it.
    pub fn queue(&self, url: &str) -> Result<DirectRecord, String> {
        let url = url.trim().to_string();
        if url.is_empty() {
            return Err("Please enter a direct file URL.".into());
        }
        let now = unix_now();
        let record = DirectRecord {
            id: uuid::Uuid::new_v4().simple().to_string(),
            url,
            added_at: now,
            updated_at: now,
            state: "queued".into(),
            final_url: String::new(),
            filename: String::new(),
            final_name: String::new(),
            content_type: String::new(),
            total_size: 0,
            downloaded_bytes: 0,
            supports_resume: false,
            error_message: String::new(),
            completed_at: 0.0,
            final_path: String::new(),
            part_path: String::new(),
            meta_path: String::new(),
            last_message: "Queued for direct download.".into(),
        };
        {
            let mut inner = self.inner.lock().expect("download lock");
            inner.records.push(record.clone());
            let _ = save_records(&inner.storage_path, &inner.records);
        }
        self.start_next();
        Ok(record)
    }

    /// `pause_record`.
    pub fn pause(&self, id: &str) -> bool {
        {
            let inner = self.inner.lock().expect("download lock");
            if inner.active_id.as_deref() == Some(id) {
                if let Some(control) = &inner.control {
                    if inner
                        .records
                        .iter()
                        .any(|record| record.id == id && record.state == "downloading")
                    {
                        control.pause.store(true, Ordering::SeqCst);
                        return true;
                    }
                }
            }
        }
        let mut paused = false;
        self.update(id, |record| {
            if record.state == "queued" {
                record.state = "paused".into();
                record.last_message = "Queued download paused.".into();
                paused = true;
            }
        });
        paused
    }

    /// `resume_record`.
    pub fn resume(&self, id: &str) -> bool {
        {
            let inner = self.inner.lock().expect("download lock");
            let Some(record) = inner.records.iter().find(|record| record.id == id) else {
                return false;
            };
            if !can_resume_state(&record.state) {
                return false;
            }
            let other_active = inner.active_id.is_some() && inner.active_id.as_deref() != Some(id);
            if other_active || !inner.allow_start {
                drop(inner);
                self.update(id, |record| {
                    record.state = "queued".into();
                    record.last_message = "Queued to resume.".into();
                });
                return true;
            }
        }
        self.start_record(id)
    }

    /// `cancel_record`.
    pub fn cancel(&self, id: &str) -> bool {
        {
            let mut inner = self.inner.lock().expect("download lock");
            if inner.records.iter().all(|record| record.id != id) {
                return false;
            }
            if inner.active_id.as_deref() == Some(id) {
                if let Some(control) = &inner.control {
                    control.cancel.store(true, Ordering::SeqCst);
                    if let Some(record) = inner.records.iter_mut().find(|record| record.id == id) {
                        record.last_message = "Cancelling download...".into();
                        record.updated_at = unix_now();
                    }
                    let _ = save_records(&inner.storage_path, &inner.records);
                    return true;
                }
                // Paused record (no live task): clear the active slot so the
                // queue can continue. Python leaves it set, which wedges the
                // queue; fixed here (see report).
                inner.active_id = None;
            }
        }
        self.update(id, |record| {
            record.state = "cancelled".into();
            record.last_message = "Download cancelled.".into();
        })
    }

    /// `replace_record_url`.
    pub fn replace_url(&self, id: &str, new_url: &str) -> bool {
        let cleaned = new_url.trim().to_string();
        if cleaned.is_empty() {
            return false;
        }
        let meta_path = {
            let mut inner = self.inner.lock().expect("download lock");
            let Some(record) = inner.records.iter_mut().find(|record| record.id == id) else {
                return false;
            };
            record.url = cleaned.clone();
            record.error_message.clear();
            record.last_message = "Direct link updated.".into();
            record.updated_at = unix_now();
            let meta_path = record.meta_path.clone();
            let _ = save_records(&inner.storage_path, &inner.records);
            meta_path
        };
        if !meta_path.is_empty() {
            let path = PathBuf::from(&meta_path);
            if path.exists() {
                let mut metadata: Value = fs::read_to_string(&path)
                    .ok()
                    .and_then(|text| serde_json::from_str(&text).ok())
                    .unwrap_or_else(|| json!({}));
                if let Some(map) = metadata.as_object_mut() {
                    map.insert("url".into(), json!(cleaned));
                }
                let _ = fs::write(
                    &path,
                    serde_json::to_string_pretty(&metadata).unwrap_or_default(),
                );
            }
        }
        true
    }

    /// `delete_record`.
    pub fn delete(&self, id: &str, delete_files: bool) -> bool {
        {
            let mut inner = self.inner.lock().expect("download lock");
            if inner.active_id.as_deref() == Some(id) && inner.control.is_some() {
                return false;
            }
            let Some(index) = inner.records.iter().position(|record| record.id == id) else {
                return false;
            };
            let record = inner.records.remove(index);
            if inner.active_id.as_deref() == Some(id) {
                inner.active_id = None;
            }
            if delete_files {
                for path in [record.final_path, record.part_path, record.meta_path] {
                    if !path.is_empty() {
                        let _ = fs::remove_file(path);
                    }
                }
            }
            let _ = save_records(&inner.storage_path, &inner.records);
        }
        true
    }

    /// `clear_finished`.
    pub fn clear_finished(&self, delete_files: bool) -> usize {
        let mut inner = self.inner.lock().expect("download lock");
        let active = inner.active_id.clone();
        let mut removed = 0;
        let mut kept = Vec::new();
        for record in inner.records.drain(..) {
            if is_terminal_state(&record.state) && Some(&record.id) != active.as_ref() {
                removed += 1;
                if delete_files {
                    for path in [&record.final_path, &record.part_path, &record.meta_path] {
                        if !path.is_empty() {
                            let _ = fs::remove_file(path);
                        }
                    }
                }
            } else {
                kept.push(record);
            }
        }
        if removed > 0 {
            inner.records = kept;
            let _ = save_records(&inner.storage_path, &inner.records);
        }
        removed
    }

    fn update(&self, id: &str, mutate: impl FnOnce(&mut DirectRecord)) -> bool {
        let mut inner = self.inner.lock().expect("download lock");
        let Some(record) = inner.records.iter_mut().find(|record| record.id == id) else {
            return false;
        };
        mutate(record);
        record.updated_at = unix_now();
        let _ = save_records(&inner.storage_path, &inner.records);
        true
    }

    /// `start_next_download`.
    fn start_next(&self) {
        let next = {
            let inner = self.inner.lock().expect("download lock");
            if inner.control.is_some() || inner.active_id.is_some() || !inner.allow_start {
                return;
            }
            inner
                .records
                .iter()
                .filter(|record| record.state == "queued")
                .min_by(|a, b| {
                    a.added_at
                        .partial_cmp(&b.added_at)
                        .unwrap_or(std::cmp::Ordering::Equal)
                })
                .map(|record| record.id.clone())
        };
        if let Some(id) = next {
            self.start_record(&id);
        }
    }

    /// `_start_record`.
    fn start_record(&self, id: &str) -> bool {
        let task = {
            let mut inner = self.inner.lock().expect("download lock");
            if inner.control.is_some() {
                return false;
            }
            if inner.active_id.is_some() && inner.active_id.as_deref() != Some(id) {
                return false;
            }
            if !inner.allow_start {
                return false;
            }
            let Some(record) = inner.records.iter_mut().find(|record| record.id == id) else {
                return false;
            };
            record.state = "probing".into();
            record.error_message.clear();
            record.last_message = "Inspecting direct link...".into();
            record.updated_at = unix_now();
            let url = record.url.clone();
            let pause = Arc::new(AtomicBool::new(false));
            let cancel = Arc::new(AtomicBool::new(false));
            inner.active_id = Some(id.to_string());
            inner.control = Some(Control {
                pause: pause.clone(),
                cancel: cancel.clone(),
            });
            let _ = save_records(&inner.storage_path, &inner.records);
            (url, pause, cancel)
        };
        let (url, pause, cancel) = task;
        let inner = self.inner.clone();
        let record_id = id.to_string();
        std::thread::spawn(move || run_download(inner, record_id, url, pause, cancel));
        true
    }
}

fn resolve_path(path: &Path) -> String {
    path.canonicalize()
        .unwrap_or_else(|_| path.to_path_buf())
        .display()
        .to_string()
}

fn save_records(path: &Path, records: &[DirectRecord]) -> std::io::Result<()> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent)?;
    }
    let text = serde_json::to_string_pretty(records).unwrap_or_else(|_| "[]".into());
    fs::write(path, text)
}

fn update_record(inner: &Arc<Mutex<Inner>>, id: &str, mutate: impl FnOnce(&mut DirectRecord)) {
    let mut guard = inner.lock().expect("download lock");
    if let Some(record) = guard.records.iter_mut().find(|record| record.id == id) {
        mutate(record);
        record.updated_at = unix_now();
    }
    let _ = save_records(&guard.storage_path, &guard.records);
}

fn record_state(inner: &Arc<Mutex<Inner>>, id: &str) -> String {
    inner
        .lock()
        .expect("download lock")
        .records
        .iter()
        .find(|record| record.id == id)
        .map(|record| record.state.clone())
        .unwrap_or_default()
}

fn run_download(
    inner: Arc<Mutex<Inner>>,
    id: String,
    url: String,
    pause: Arc<AtomicBool>,
    cancel: Arc<AtomicBool>,
) {
    let outcome = (|| -> Result<(), String> {
        let probe = probe_direct_download(&url)?;
        let output_dir = inner.lock().expect("download lock").output_dir.clone();
        fs::create_dir_all(&output_dir).map_err(|err| err.to_string())?;
        let part_path = output_dir.join(format!("{}.part", probe.filename));
        let meta_path = output_dir.join(format!("{}.part.json", probe.filename));
        let final_path = prepare_final_path(&output_dir, &probe, &meta_path, &url);

        let mut resume_offset = fs::metadata(&part_path).map(|meta| meta.len()).unwrap_or(0);
        if resume_offset > 0 && !probe.supports_resume {
            let _ = fs::remove_file(&part_path);
            resume_offset = 0;
        }

        update_record(&inner, &id, |record| {
            record.state = "downloading".into();
            record.final_url = probe.final_url.clone();
            record.filename = probe.filename.clone();
            record.final_name = final_path
                .file_name()
                .and_then(|n| n.to_str())
                .unwrap_or("")
                .to_string();
            record.content_type = probe.content_type.clone();
            record.supports_resume = probe.supports_resume;
            record.final_path = resolve_path(&final_path);
            record.part_path = resolve_path(&part_path);
            record.meta_path = resolve_path(&meta_path);
            record.downloaded_bytes = resume_offset;
            record.last_message = "Downloading...".into();
        });

        let client = http_client();
        let mut request = client.get(&probe.final_url);
        if let Some(header) = range_header(resume_offset) {
            request = request.header("Range", header);
        }
        let mut response = request.send().map_err(|err| err.to_string())?;
        if resume_offset > 0 && response.status() != reqwest::StatusCode::PARTIAL_CONTENT {
            let _ = fs::remove_file(&part_path);
            resume_offset = 0;
            response = client
                .get(&probe.final_url)
                .send()
                .map_err(|err| err.to_string())?;
        }
        if !response.status().is_success() {
            return Err(format!("Download failed: {}", response.status()));
        }
        let server_size = response
            .headers()
            .get("content-length")
            .and_then(|value| value.to_str().ok())
            .and_then(|value| value.parse::<u64>().ok())
            .unwrap_or(0);
        let total_size = if server_size > 0 {
            resume_offset + server_size
        } else {
            probe.total_size
        };
        let metadata = json!({
            "url": url,
            "final_url": probe.final_url,
            "final_name": final_path.file_name().and_then(|n| n.to_str()).unwrap_or(""),
            "filename": probe.filename,
            "content_type": probe.content_type,
            "total_size": total_size,
            "supports_resume": probe.supports_resume,
        });
        fs::write(
            &meta_path,
            serde_json::to_string_pretty(&metadata).unwrap_or_default(),
        )
        .map_err(|err| err.to_string())?;
        update_record(&inner, &id, |record| {
            record.total_size = total_size;
            record.downloaded_bytes = resume_offset;
        });

        let mut file = fs::OpenOptions::new()
            .create(true)
            .append(resume_offset > 0)
            .write(true)
            .truncate(resume_offset == 0)
            .open(&part_path)
            .map_err(|err| err.to_string())?;
        let mut downloaded = resume_offset;
        let mut buffer = [0_u8; 256 * 1024];
        let started_at = Instant::now();
        let mut last_report_at = 0.0_f64;
        let mut last_report_bytes = resume_offset;
        loop {
            if cancel.load(Ordering::SeqCst) {
                update_record(&inner, &id, |record| {
                    record.state = "cancelled".into();
                    record.last_message = "Download cancelled.".into();
                });
                return Ok(());
            }
            if pause.load(Ordering::SeqCst) {
                update_record(&inner, &id, |record| {
                    record.state = "paused".into();
                    record.downloaded_bytes = downloaded;
                    record.last_message = "Download paused.".into();
                });
                return Ok(());
            }
            let read = response.read(&mut buffer).map_err(|err| err.to_string())?;
            if read == 0 {
                break;
            }
            file.write_all(&buffer[..read])
                .map_err(|err| err.to_string())?;
            downloaded += read as u64;

            let now = started_at.elapsed().as_secs_f64();
            if now - last_report_at >= 0.35 {
                let elapsed = now.max(0.001);
                let average_speed = downloaded as f64 / elapsed;
                let latest_speed = (downloaded - last_report_bytes) as f64
                    / (now - last_report_at.max(0.0)).max(0.001);
                let speed = if last_report_at > 0.0 {
                    latest_speed
                } else {
                    average_speed
                };
                let message = if total_size > 0 {
                    let percent = downloaded as f64 / total_size as f64 * 100.0;
                    format!(
                        "Direct download: {percent:.1}% | {:.1}/{:.1} MB | {:.2} MB/s",
                        downloaded as f64 / 1024.0 / 1024.0,
                        total_size as f64 / 1024.0 / 1024.0,
                        speed / 1024.0 / 1024.0
                    )
                } else {
                    format!(
                        "Direct download: {:.1} MB | {:.2} MB/s",
                        downloaded as f64 / 1024.0 / 1024.0,
                        speed / 1024.0 / 1024.0
                    )
                };
                update_record(&inner, &id, |record| {
                    record.downloaded_bytes = downloaded;
                    record.total_size = total_size;
                    record.last_message = message;
                });
                last_report_at = now;
                last_report_bytes = downloaded;
            }
        }
        drop(file);
        fs::rename(&part_path, &final_path).map_err(|err| err.to_string())?;
        let _ = fs::remove_file(&meta_path);
        let final_name = final_path
            .file_name()
            .and_then(|n| n.to_str())
            .unwrap_or("")
            .to_string();
        update_record(&inner, &id, |record| {
            record.state = "completed".into();
            record.downloaded_bytes = downloaded;
            record.completed_at = unix_now();
            record.part_path.clear();
            record.meta_path.clear();
            record.last_message = format!("Downloaded: {final_name}");
        });
        Ok(())
    })();

    if let Err(error) = outcome {
        update_record(&inner, &id, |record| {
            record.state = "error".into();
            record.error_message = error.clone();
            record.last_message = error;
        });
    }

    let paused = record_state(&inner, &id) == "paused";
    {
        let mut guard = inner.lock().expect("download lock");
        if guard.active_id.as_deref() == Some(id.as_str()) {
            guard.control = None;
            if !paused {
                guard.active_id = None;
            }
        }
    }
    if !paused {
        let manager = DownloadManager { inner };
        manager.start_next();
    }
}

fn prepare_final_path(output_dir: &Path, probe: &Probe, meta_path: &Path, url: &str) -> PathBuf {
    if meta_path.is_file() {
        let metadata: Value = fs::read_to_string(meta_path)
            .ok()
            .and_then(|text| serde_json::from_str(&text).ok())
            .unwrap_or_else(|| json!({}));
        let final_name = metadata
            .get("final_name")
            .and_then(Value::as_str)
            .unwrap_or("");
        if metadata.get("url").and_then(Value::as_str) == Some(url) && !final_name.is_empty() {
            return output_dir.join(final_name);
        }
    }
    unique_path(&output_dir.join(&probe.filename))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_dir(tag: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "md-core-direct-{tag}-{}-{}",
            std::process::id(),
            uuid::Uuid::new_v4().simple()
        ));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    #[test]
    fn sanitizes_windows_filenames_collapsing_runs() {
        assert_eq!(sanitize_filename("a<b>:c?.mp4"), "a_b_c_.mp4");
        assert_eq!(sanitize_filename("bad\\/name:*"), "bad_name_");
        assert_eq!(sanitize_filename("   "), "download.bin");
        assert_eq!(sanitize_filename("trailing. "), "trailing");
        assert_eq!(sanitize_filename("keep_this.mp4"), "keep_this.mp4");
    }

    #[test]
    fn reads_content_disposition() {
        assert_eq!(
            parse_content_disposition_filename("attachment; filename=\"clip.mp4\"").unwrap(),
            "clip.mp4"
        );
        assert_eq!(
            parse_content_disposition_filename("attachment; filename=clip.mp4").unwrap(),
            "clip.mp4"
        );
        assert_eq!(
            parse_content_disposition_filename("attachment; filename*=UTF-8''na%C3%AFve.mp4")
                .unwrap(),
            "naïve.mp4"
        );
        assert_eq!(parse_content_disposition_filename("attachment"), None);
    }

    #[test]
    fn infers_filename_from_headers_then_url_then_type() {
        let headers = vec![(
            "content-disposition".to_string(),
            "attachment; filename=\"a.mp4\"".to_string(),
        )];
        assert_eq!(infer_filename("https://example.com/b", &headers), "a.mp4");
        assert_eq!(
            infer_filename("https://example.com/path/movie.mkv?token=1", &[]),
            "movie.mkv"
        );
        // Content type is only used when the URL path has no filename segment.
        let typed = vec![("content-type".to_string(), "application/pdf".to_string())];
        assert_eq!(
            infer_filename("https://example.com/", &typed),
            "download.pdf"
        );
        assert_eq!(
            infer_filename("https://example.com/download", &typed),
            "download"
        );
    }

    #[test]
    fn collision_naming_appends_counter() {
        let dir = temp_dir("collision");
        let base = dir.join("file.mp4");
        fs::write(&base, b"x").unwrap();
        let next = unique_path(&base);
        assert_eq!(
            next.file_name().and_then(|n| n.to_str()),
            Some("file (1).mp4")
        );
        fs::write(&next, b"x").unwrap();
        let third = unique_path(&base);
        assert_eq!(
            third.file_name().and_then(|n| n.to_str()),
            Some("file (2).mp4")
        );
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn range_header_only_when_resuming() {
        assert_eq!(range_header(0), None);
        assert_eq!(range_header(1024), Some("bytes=1024-".to_string()));
    }

    #[test]
    fn recognizes_direct_media_urls() {
        assert!(looks_like_direct_file("https://cdn.example.com/a.mp4", &[]));
        assert!(looks_like_direct_file(
            "https://example.com/get",
            &[("content-type".into(), "application/octet-stream".into())]
        ));
        assert!(!looks_like_direct_file(
            "https://example.com/watch",
            &[("content-type".into(), "text/html".into())]
        ));
    }

    #[test]
    fn progress_percent_is_clamped() {
        let mut record = DirectRecord {
            id: "x".into(),
            url: String::new(),
            added_at: 0.0,
            updated_at: 0.0,
            state: "downloading".into(),
            final_url: String::new(),
            filename: String::new(),
            final_name: String::new(),
            content_type: String::new(),
            total_size: 100,
            downloaded_bytes: 250,
            supports_resume: false,
            error_message: String::new(),
            completed_at: 0.0,
            final_path: String::new(),
            part_path: String::new(),
            meta_path: String::new(),
            last_message: String::new(),
        };
        assert_eq!(record.progress_percent(), 100.0);
        record.total_size = 0;
        assert_eq!(record.progress_percent(), 0.0);
    }

    #[test]
    fn state_machine_helpers_match_python() {
        assert!(is_busy_state("downloading"));
        assert!(is_busy_state("paused"));
        assert!(!is_busy_state("queued"));
        assert!(is_terminal_state("completed"));
        assert!(is_terminal_state("error"));
        assert!(is_terminal_state("cancelled"));
        assert!(!is_terminal_state("paused"));
        assert!(!can_resume_state("completed"));
        assert!(!can_resume_state("downloading"));
        assert!(can_resume_state("paused"));
        assert_eq!(stale_state("downloading"), Some("paused"));
        assert_eq!(stale_state("probing"), Some("paused"));
        assert_eq!(stale_state("completed"), None);
    }

    #[test]
    fn queue_transitions_without_network() {
        let dir = temp_dir("queue");
        let storage = dir.join("history.json");
        let manager = DownloadManager::open(dir.clone(), Some(storage));
        manager.set_allow_start(false);

        let record = manager.queue("https://example.com/a.mp4").unwrap();
        assert_eq!(manager.get_record(&record.id).unwrap().state, "queued");

        assert!(manager.pause(&record.id));
        let paused = manager.get_record(&record.id).unwrap();
        assert_eq!(paused.state, "paused");
        assert_eq!(paused.last_message, "Queued download paused.");

        assert!(manager.resume(&record.id));
        let resumed = manager.get_record(&record.id).unwrap();
        assert_eq!(resumed.state, "queued");
        assert_eq!(resumed.last_message, "Queued to resume.");

        assert!(manager.cancel(&record.id));
        let cancelled = manager.get_record(&record.id).unwrap();
        assert_eq!(cancelled.state, "cancelled");
        assert_eq!(cancelled.last_message, "Download cancelled.");

        assert_eq!(manager.clear_finished(false), 1);
        assert!(manager.records().is_empty());
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn stale_records_are_recovered_on_open() {
        let dir = temp_dir("stale");
        let storage = dir.join("history.json");
        let record = DirectRecord {
            id: "abc".into(),
            url: "https://example.com/a.mp4".into(),
            added_at: 1.0,
            updated_at: 1.0,
            state: "downloading".into(),
            final_url: String::new(),
            filename: "a.mp4".into(),
            final_name: "a.mp4".into(),
            content_type: String::new(),
            total_size: 10,
            downloaded_bytes: 4,
            supports_resume: false,
            error_message: String::new(),
            completed_at: 0.0,
            final_path: String::new(),
            part_path: String::new(),
            meta_path: String::new(),
            last_message: String::new(),
        };
        fs::write(
            &storage,
            serde_json::to_string_pretty(&vec![record]).unwrap(),
        )
        .unwrap();
        let manager = DownloadManager::open(dir.clone(), Some(storage));
        let recovered = manager.get_record("abc").unwrap();
        assert_eq!(recovered.state, "paused");
        assert_eq!(
            recovered.last_message,
            "Recovered unfinished download from a previous session."
        );
        let _ = fs::remove_dir_all(&dir);
    }

    #[test]
    fn history_json_keeps_python_fields() {
        let record = DirectRecord {
            id: "abc".into(),
            url: "https://example.com/a.mp4".into(),
            added_at: 1.0,
            updated_at: 2.0,
            state: "paused".into(),
            final_url: "https://cdn.example.com/a.mp4".into(),
            filename: "a.mp4".into(),
            final_name: "a.mp4".into(),
            content_type: "video/mp4".into(),
            total_size: 10,
            downloaded_bytes: 4,
            supports_resume: true,
            error_message: String::new(),
            completed_at: 0.0,
            final_path: "C:/a.mp4".into(),
            part_path: "C:/a.mp4.part".into(),
            meta_path: "C:/a.mp4.part.json".into(),
            last_message: "paused".into(),
        };
        let value = serde_json::to_value(&record).unwrap();
        for key in [
            "id",
            "url",
            "added_at",
            "updated_at",
            "state",
            "final_url",
            "filename",
            "final_name",
            "content_type",
            "total_size",
            "downloaded_bytes",
            "supports_resume",
            "error_message",
            "completed_at",
            "final_path",
            "part_path",
            "meta_path",
            "last_message",
        ] {
            assert!(value.get(key).is_some(), "missing {key}");
        }
    }
}
