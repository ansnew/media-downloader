//! URL preview metadata (WP7).
//!
//! Ported from `media_download.py`: `_format_duration_text` and the preview
//! worker that feeds `url_preview_frame` (title / uploader / duration / source
//! plus a thumbnail image).

use std::path::Path;
use std::process::Command;

use serde_json::Value;

/// `_format_duration_text`.
pub fn format_duration(seconds: Option<f64>) -> String {
    let Some(seconds) = seconds.filter(|value| value.is_finite()) else {
        return "Unknown".into();
    };
    let total = seconds as i64;
    let hours = total / 3600;
    let minutes = (total % 3600) / 60;
    let secs = total % 60;
    if hours > 0 {
        format!("{hours:02}:{minutes:02}:{secs:02}")
    } else {
        format!("{minutes:02}:{secs:02}")
    }
}

/// Everything the preview panel needs.
#[derive(Debug, Clone, Default)]
pub struct UrlPreview {
    pub title: String,
    pub uploader: String,
    pub duration: String,
    pub source: String,
    /// Raw image bytes (PNG/JPEG/WebP) for the thumbnail, when one was fetched.
    pub thumbnail: Option<Vec<u8>>,
}

impl UrlPreview {
    /// The four lines Python joins into the preview text.
    pub fn lines(&self) -> Vec<String> {
        let mut parts = Vec::new();
        if !self.title.is_empty() {
            parts.push(format!("Title: {}", self.title));
        }
        if !self.uploader.is_empty() {
            parts.push(format!("Uploader: {}", self.uploader));
        }
        if !self.duration.is_empty() {
            parts.push(format!("Duration: {}", self.duration));
        }
        if !self.source.is_empty() {
            parts.push(format!("Source: {}", self.source));
        }
        parts
    }

    pub fn text(&self) -> String {
        let parts = self.lines();
        if parts.is_empty() {
            "Preview not available for this URL yet.".into()
        } else {
            parts.join("\n")
        }
    }
}

fn pick_str(value: &Value, keys: &[&str]) -> String {
    for key in keys {
        if let Some(text) = value.get(*key).and_then(Value::as_str) {
            let text = text.trim();
            if !text.is_empty() {
                return text.to_string();
            }
        }
    }
    String::new()
}

/// Fetch preview metadata for a URL. Never fails hard: on error the caller shows
/// Python's "Preview not available for this URL yet." text.
pub fn fetch(url: &str) -> Result<UrlPreview, String> {
    let bin = crate::ytdlp::ensure_ytdlp()?;
    fetch_with_bin(&bin, url)
}

/// Same as [`fetch`] but with an explicit yt-dlp binary.
pub fn fetch_with_bin(bin: &Path, url: &str) -> Result<UrlPreview, String> {
    let mut command = Command::new(bin);
    command.args([
        "--dump-single-json",
        "--no-warnings",
        "--skip-download",
        "--no-playlist",
        url,
    ]);
    crate::ffmpeg::no_window(&mut command);
    let output = command.output().map_err(|error| error.to_string())?;
    if !output.status.success() {
        return Err(String::from_utf8_lossy(&output.stderr).trim().to_string());
    }
    let value: Value = serde_json::from_slice(&output.stdout).map_err(|error| error.to_string())?;
    Ok(build(&value))
}

/// Build the preview from a yt-dlp info dict (playlist-aware, like Python).
pub fn build(value: &Value) -> UrlPreview {
    let mut info = value;
    let mut playlist: Option<&Value> = None;

    if value.get("_type").and_then(Value::as_str) == Some("playlist") {
        playlist = Some(value);
        let first = value
            .get("entries")
            .and_then(Value::as_array)
            .and_then(|entries| entries.iter().find(|entry| entry.is_object()));
        if let Some(entry) = first {
            info = entry;
        }
    }

    let mut title = pick_str(info, &["title"]);
    if title.is_empty() {
        title = "Unknown title".into();
    }
    let mut uploader = pick_str(info, &["uploader", "channel"]);
    let duration = format_duration(info.get("duration").and_then(Value::as_f64));
    let mut source = pick_str(info, &["extractor_key", "extractor"]);
    let mut thumbnail_url = info
        .get("thumbnail")
        .and_then(Value::as_str)
        .map(str::to_string);

    if let Some(playlist) = playlist {
        let playlist_title = pick_str(playlist, &["title"]);
        if !playlist_title.is_empty() {
            title = playlist_title;
        }
        let playlist_uploader = pick_str(playlist, &["uploader", "channel", "creator"]);
        if !playlist_uploader.is_empty() {
            uploader = playlist_uploader;
        }
        source = "Playlist".into();
        thumbnail_url = playlist
            .get("thumbnail")
            .and_then(Value::as_str)
            .map(str::to_string)
            .or(thumbnail_url)
            .or_else(|| {
                info.get("thumbnail")
                    .and_then(Value::as_str)
                    .map(str::to_string)
            });
    }

    let thumbnail = thumbnail_url
        .as_deref()
        .and_then(|url| download_thumbnail(url).ok());

    UrlPreview {
        title,
        uploader,
        duration,
        source,
        thumbnail,
    }
}

/// Fetch a thumbnail image (8 s timeout, like Python's `requests.get`).
pub fn download_thumbnail(url: &str) -> Result<Vec<u8>, String> {
    let client = reqwest::blocking::Client::builder()
        .user_agent("MediaDownloader/1.0")
        .timeout(std::time::Duration::from_secs(8))
        .build()
        .map_err(|error| error.to_string())?;
    let response = client.get(url).send().map_err(|error| error.to_string())?;
    if !response.status().is_success() {
        return Err(format!("thumbnail returned {}", response.status()));
    }
    response
        .bytes()
        .map(|bytes| bytes.to_vec())
        .map_err(|error| error.to_string())
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    #[test]
    fn duration_formatting_matches_python() {
        assert_eq!(format_duration(Some(59.0)), "00:59");
        assert_eq!(format_duration(Some(125.0)), "02:05");
        assert_eq!(format_duration(Some(3725.0)), "01:02:05");
        assert_eq!(format_duration(None), "Unknown");
    }

    #[test]
    fn builds_single_video_preview() {
        let value = json!({
            "_type": "video",
            "title": "A clip",
            "uploader": "Someone",
            "duration": 90,
            "extractor_key": "Youtube"
        });
        let preview = build(&value);
        assert_eq!(preview.title, "A clip");
        assert_eq!(preview.uploader, "Someone");
        assert_eq!(preview.duration, "01:30");
        assert_eq!(preview.source, "Youtube");
        assert_eq!(
            preview.text(),
            "Title: A clip\nUploader: Someone\nDuration: 01:30\nSource: Youtube"
        );
    }

    #[test]
    fn playlist_preview_uses_playlist_identity() {
        let value = json!({
            "_type": "playlist",
            "title": "My playlist",
            "uploader": "Channel",
            "entries": [{"title": "Part 1", "duration": 10, "extractor_key": "Youtube"}]
        });
        let preview = build(&value);
        assert_eq!(preview.title, "My playlist");
        assert_eq!(preview.uploader, "Channel");
        assert_eq!(preview.source, "Playlist");
    }

    #[test]
    fn missing_title_falls_back_to_unknown() {
        let preview = build(&json!({"_type": "video"}));
        assert_eq!(preview.title, "Unknown title");
        assert_eq!(preview.duration, "Unknown");
    }
}
