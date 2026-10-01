//! Messages sent from worker threads back to the egui UI thread.

use image::RgbaImage;
use md_core::ffmpeg::FfmpegPair;

pub enum AppMsg {
    /// A log line (mirrors Python's `log()` / `ffmpeg_log()`).
    Status(String),
    /// FFmpeg discovery / managed download finished.
    Ffmpeg(Result<FfmpegPair, String>),
    /// A converter log line (Ok) or error (Err). Does not end the queue.
    Convert(Result<String, String>),
    /// Per-file converter status update for the queue list. Python's
    /// `_update_item(item_id, status=None, progress=None)` leaves the previous
    /// value in place when a field is `None`.
    ConvertStatus {
        input: std::path::PathBuf,
        status: Option<String>,
        progress: Option<String>,
    },
    /// The whole converter queue finished.
    ConvertFinished,
    /// Converter progress percent (0..=100).
    ConvertProgress(f64),
    /// Background remover progress line.
    Bg(String),
    /// Background remover produced a result image (for preview).
    BgPreview(RgbaImage),
    /// Background remover finished.
    BgDone(Result<String, String>),
    /// A screenshot was captured: image plus the virtual-desktop rect it covers.
    Shot(Result<(RgbaImage, egui::Rect), String>),
    /// The recorder overlay's desktop snapshot.
    RecordShot(Result<RgbaImage, String>),
    /// One event from the `check_updates_on_startup` worker. Mirrors the
    /// Python side effects: `refresh_update_system_ui`, `app_update_log`,
    /// `begin/update/end_dep_job`, dialogs and status text.
    UpdateEvent(UpdateEvent),
    /// `check_internet_connection()` finished.
    Network(bool),
    /// URL preview metadata finished (Ok) or failed (Err).
    Preview(Result<md_core::preview::UrlPreview, String>),
}

/// Events emitted by the app-update worker thread.
#[derive(Clone, Debug)]
pub enum UpdateEvent {
    /// `app_update_log` — an `[App Update]` activity line.
    Log(String),
    /// `refresh_update_system_ui(info=..., status=..., apply_enabled=...)`.
    /// `info` replaces the stored release info first; the window then derives
    /// its status text/color, latest label and note from it, and the explicit
    /// `status` (when present) overrides the derived text.
    RefreshUi {
        info: Option<Box<md_core::update::ReleaseCheck>>,
        status: Option<String>,
        apply_enabled: Option<bool>,
    },
    /// `set_status_threadsafe` — the main window's bottom status bar.
    SetStatus(String),
    /// Dep-job panel update: `(message, percent, indeterminate)`.
    Progress(String, Option<f64>, bool),
    /// The installer was staged and the helper script launched.
    InstallerReady(std::path::PathBuf),
    /// `show_error_threadsafe(title, message)` from the update worker.
    ShowError(String, String),
    /// The source git pull was applied; restart is requested.
    SourceApplied(bool),
    /// The worker is done; clear the checking/applying flags.
    Done,
}
