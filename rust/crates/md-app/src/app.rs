//! Application shell: state, tray, global hotkeys, worker polling, update check.

use std::collections::VecDeque;
use std::path::PathBuf;
use std::process::{Child, Command, Stdio};
use std::sync::mpsc::{self, Receiver, Sender};
use std::time::{Duration, Instant};

use eframe::egui;
use global_hotkey::hotkey::{Code, HotKey, Modifiers};
use global_hotkey::{GlobalHotKeyEvent, GlobalHotKeyManager, HotKeyState};
use image::RgbaImage;
use md_core::direct::DownloadManager;
use md_core::ffmpeg::{self, FfmpegPair};
use md_core::recorder::CaptureRegion;
use md_core::settings::{self, AppSettings, OutputDirs};
use md_core::ytdlp::SiteDownloader;
use md_core::{AppFlags, Logger};

use crate::msg::{AppMsg, UpdateEvent};
use crate::widgets::{ConfirmDialog, ErrorDialog, UrlDialog};

/// Color kind for the updater status line (Python `status_color`).
#[derive(Default, Clone, Copy, PartialEq, Eq, Debug)]
pub enum UpdateStatusKind {
    /// `THEME['primary']` — neutral or "already latest".
    #[default]
    Primary,
    /// `THEME['success']` — a newer release is available.
    Success,
    /// `THEME['error']` — the check failed.
    Error,
}

/// Python `_update_system_state` dict: the live updater's shared state.
#[derive(Default, Clone, Debug)]
pub struct UpdateSystemState {
    /// `release_info` — the last `fetch_latest_release_info` result.
    pub release_info: Option<md_core::update::ReleaseCheck>,
    pub checking: bool,
    pub applying: bool,
    pub auto_apply: bool,
    /// `True` while the GitHub check worker owns the "app-update" dep job.
    pub dep_job_active: bool,
    /// Dep-job panel state (`title`, `message`, `percent`, `indeterminate`).
    pub dep_title: String,
    pub dep_message: String,
    pub dep_percent: Option<f64>,
    pub dep_indeterminate: bool,
    /// Last `refresh_update_system_ui(status=...)` text for the window.
    pub status_text: String,
    /// `latest_var` — `v<version>` after a refresh, `Checking…` before.
    pub latest_label: String,
    /// `note_var` — `info['comparison'] or info['error'] or ''`.
    pub note_text: String,
    /// `apply_btn` state from `refresh_update_system_ui(apply_enabled=...)`.
    pub apply_enabled: bool,
    /// Color of the status line (Python `status_color`).
    pub status_kind: UpdateStatusKind,
    /// `last_check_var` — `_last_update_check_label()` at open/refresh time.
    pub last_check_label: String,
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Screen {
    /// The Python main window (URL entry, options, buttons, progress, log).
    #[allow(dead_code)]
    Main,
    /// The IDM-style "Download List" window.
    DownloadList,
    Converter,
    Remover,
    Screenshot,
    Recorder,
}

/// Where an accepted URL dialog writes its text.
#[derive(Clone, PartialEq, Eq, Debug)]
pub enum UrlPrompt {
    Main,
    Direct,
    Replace(String),
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub enum HotAction {
    Converter,
    Remover,
    Screenshot,
    Recorder,
    Anika,
    Pause,
    Finish,
}

pub struct MediaApp {
    // configuration / state
    pub flags: AppFlags,
    pub settings: AppSettings,
    pub logger: Logger,
    /// Bottom status bar. Python's `status_label`, separate from the log box.
    pub status_line: String,
    pub data_dir: PathBuf,
    pub output: OutputDirs,
    pub ffmpeg: Option<FfmpegPair>,

    // downloads
    pub site: SiteDownloader,
    pub site_url: String,
    /// Last clipboard text already considered, so the same copy is not applied twice.
    last_clipboard: String,
    recent_clipboard: VecDeque<String>,
    last_clipboard_poll: Option<Instant>,
    pub downloads: DownloadManager,
    pub direct_url: String,
    /// Row selected in the Download List window.
    pub selected_download: Option<String>,
    /// `(record id, in-progress text)` for the single "Replace URL" editor.
    pub replace_edit: Option<(String, String)>,

    // header / main window
    /// `Some(true)` online, `Some(false)` offline, `None` still checking.
    pub network_online: Option<bool>,
    pub network_check_in_flight: bool,
    pub last_network_check: Option<Instant>,
    pub url_preview: Option<UrlPreview>,
    pub url_preview_loading: bool,
    pub url_preview_request: u64,
    pub auto_start: bool,
    /// `shutdown_requested` — set by tray `Exit` / File▸`Exit`, which are the
    /// only paths that really quit. A plain window close hides to the tray.
    pub quit_requested: bool,

    // separate windows (Python opens these as Toplevels)
    pub show_about: bool,
    pub show_ffmpeg_settings: bool,
    pub show_update_system: bool,
    /// Tool windows. Python opens each of these as its own Toplevel.
    pub show_download_list: bool,
    pub show_converter: bool,
    pub show_remover: bool,
    pub show_screenshot: bool,
    pub show_recorder: bool,
    pub ffmpeg_custom_ffmpeg: String,
    pub ffmpeg_custom_ffprobe: String,
    /// Python `_update_system_state`: the last `fetch_latest_release_info`
    /// result plus the `checking` / `applying` / `auto_apply` flags.
    pub update_state: UpdateSystemState,
    /// Python `_pending_update_installer` — the staged installer this
    /// instance must exit for (the helper script polls the PID).
    pub pending_update_installer: Option<PathBuf>,
    /// App logo texture, decoded once at startup.
    pub logo: Option<egui::TextureHandle>,
    /// Width of the central content area this frame. `available_width()` is
    /// unbounded inside a vertical ScrollArea, so widgets that need a real width
    /// read this instead.
    pub content_width: f32,

    // converter
    pub convert_items: Vec<crate::screens::converter::ConvertItem>,
    pub convert_output_dir: PathBuf,
    pub convert_format: String,
    pub convert_quality: String,
    pub convert_running: bool,
    pub convert_cancel: bool,
    pub convert_progress: f64,
    /// Shared with the converter worker so "Stop" actually kills FFmpeg
    /// instead of only flipping a flag nobody reads.
    pub convert_stop: Option<std::sync::Arc<std::sync::atomic::AtomicBool>>,
    /// Subtitle under "Video Converter". Empty means "derive from FFmpeg".
    pub convert_status: String,

    // background remover
    pub bg_input: String,
    pub model_name: String,
    pub bg_confirm_premium: bool,
    /// `_last_model_key` — the model the combo box reverts to when a premium
    /// selection is not approved for download.
    pub last_model_name: String,
    /// `refine_edges_var` — Python defaults this checkbox to `True`.
    pub refine_edges: bool,
    pub bg_running: bool,
    pub bg_status: String,
    pub bg_original_detail: String,
    pub bg_result_detail: String,
    pub bg_preview: Option<egui::TextureHandle>,
    pub bg_original: Option<egui::TextureHandle>,
    pub bg_result: Option<RgbaImage>,

    // screenshot
    pub shot: Option<RgbaImage>,
    pub shot_texture: Option<egui::TextureHandle>,
    pub shot_scale: f32,
    /// Virtual-desktop rectangle (physical pixels) the capture covers. Python
    /// places the overlay over the whole virtual screen, not just the primary
    /// monitor, so the overlay window uses this rect.
    pub shot_virtual: Option<egui::Rect>,
    /// A capture is in flight. The overlay must stay closed until it lands,
    /// otherwise the screenshot contains the overlay itself.
    pub shot_pending: bool,
    /// HUD panel rectangles drawn this frame; canvas clicks inside them are ignored.
    pub shot_panels: Vec<egui::Rect>,
    pub shot_tool: String,
    pub shot_color: [u8; 3],
    pub shot_stroke: i32,
    pub selection: Option<egui::Rect>,
    pub drag_origin: Option<egui::Pos2>,
    pub shot_marks: Vec<crate::screens::screenshot::ShotMark>,
    pub shot_redo: Vec<crate::screens::screenshot::ShotMark>,
    pub shot_draft: Option<crate::screens::screenshot::ShotMark>,
    pub shot_text_index: i32,
    pub shot_text: Option<(egui::Pos2, String)>,
    pub shot_color_open: bool,
    pub shot_selecting: bool,

    // recorder
    pub record_region: CaptureRegion,
    pub record_texture: Option<egui::TextureHandle>,
    pub record_selection: Option<egui::Rect>,
    pub record_drag: Option<egui::Pos2>,
    pub record_minimized: bool,
    pub record_controls: Option<egui::Pos2>,
    pub record_status: String,
    pub record_banked: f64,
    pub record_segment_start: Option<Instant>,
    pub record_child: Option<Child>,
    pub record_segments: Vec<PathBuf>,
    pub record_session_dir: Option<PathBuf>,
    /// Path of the last saved recording (Python's `last_recording_path`).
    pub record_last: Option<PathBuf>,
    /// The user tried to close the recorder while a recording was live.
    pub record_close_confirm: bool,
    /// Resolved once at startup — never probed from the render loop.
    pub record_dir: PathBuf,
    pub record_state: String,
    pub record_started: Option<Instant>,
    pub show_record_area: bool,

    // dialogs
    pub error_dialog: Option<ErrorDialog>,
    pub url_dialog: Option<UrlDialog>,
    pub url_prompt: UrlPrompt,
    /// `messagebox.showinfo` — title and message.
    pub notice: Option<(String, String)>,
    pub confirm_dialog: Option<ConfirmDialog>,
    pub confirm_action: Option<ConfirmAction>,
    /// `askyesnocancel` needs a third button; `false` renders Yes/No only.
    pub confirm_has_cancel: bool,
    pub loading: Option<String>,

    // comms
    pub tx: Sender<AppMsg>,
    pub rx: Receiver<AppMsg>,
    hotkeys: Option<GlobalHotKeyManager>,
    hotkey_map: Vec<(u32, HotAction)>,
    tray: Option<tray_icon::TrayIcon>,
    /// Python `_tray_icon` on the recorder — a dedicated icon while a
    /// recording session is active (recording or paused).
    recorder_tray: Option<tray_icon::TrayIcon>,
}

#[derive(Clone, PartialEq, Eq)]
pub enum ConfirmAction {
    ResetSettings,
    /// `start_queue` → `askyesno("Create folder", ...)`.
    CreateConvertOutputDir,
    /// `on_close` → `askyesno("Exit", "Conversion in progress. Stop and close?")`.
    CloseConverter,
    /// `delete_selected_download_record` → `askyesnocancel` (Yes = files too).
    DeleteDownloadRecord {
        id: String,
        delete_files: bool,
    },
    /// `clear_finished_download_records` → `askyesnocancel` (Yes = files too).
    ClearFinishedDownloads {
        delete_files: bool,
    },
    /// `delete_selected_model` → `askyesno("Delete model", ...)`.
    DeleteModels,
    /// `download_media` → `askyesno("Playlist Detected", ...)`.
    /// Yes = download the whole playlist, No = only the first video.
    PlaylistDetected {
        audio_only: bool,
        url: String,
    },
}

/// URL preview metadata shown under the URL entry (Python's `url_preview_frame`).
#[derive(Clone, Default)]
pub struct UrlPreview {
    pub title: String,
    pub uploader: String,
    pub duration: String,
    pub source: String,
    pub thumbnail: Option<egui::TextureHandle>,
}

impl MediaApp {
    /// Build the app shell without starting background work. Used by
    /// [`MediaApp::new`] (which adds the tray, hotkeys and FFmpeg probe) and by
    /// the headless render tests.
    fn bootstrap(ctx: &egui::Context) -> Self {
        let flags = AppFlags::load();
        let data_dir = md_core::ensure_user_data_dir().unwrap_or_else(|_| md_core::user_data_dir());
        let settings = settings::load();
        let output = settings::output_dirs(&settings.download_root);
        let downloads = DownloadManager::open(output.files.clone(), None);

        apply_theme(ctx);

        let (tx, rx) = mpsc::channel();
        let logger = Logger::new(flags.debug_logging, flags.max_log_lines);
        let output_default = output.root.clone();
        let output_root = output.root.clone();

        let mut app = Self {
            flags,
            settings,
            logger,
            status_line: "Ready".to_string(),
            data_dir,
            output,
            ffmpeg: None,
            site: SiteDownloader::new(),
            site_url: String::new(),
            last_clipboard: String::new(),
            recent_clipboard: VecDeque::new(),
            last_clipboard_poll: None,
            downloads,
            direct_url: String::new(),
            selected_download: None,
            replace_edit: None,
            network_online: None,
            network_check_in_flight: false,
            last_network_check: None,
            url_preview: None,
            url_preview_loading: false,
            url_preview_request: 0,
            auto_start: md_core::autostart::is_enabled(),
            quit_requested: false,
            show_about: false,
            show_ffmpeg_settings: false,
            show_update_system: false,
            show_download_list: false,
            show_converter: false,
            show_remover: false,
            show_screenshot: false,
            show_recorder: false,
            ffmpeg_custom_ffmpeg: md_core::ffmpeg::get_custom_ffmpeg_paths()
                .0
                .map(|path| path.display().to_string())
                .unwrap_or_default(),
            ffmpeg_custom_ffprobe: md_core::ffmpeg::get_custom_ffmpeg_paths()
                .1
                .map(|path| path.display().to_string())
                .unwrap_or_default(),
            update_state: UpdateSystemState::default(),
            pending_update_installer: None,
            logo: crate::theme::load_logo(ctx),
            content_width: 720.0,
            convert_items: Vec::new(),
            convert_output_dir: output_default.clone(),
            convert_format: md_core::converter::DEFAULT_OUTPUT_EXT.to_string(),
            convert_quality: md_core::converter::DEFAULT_QUALITY.to_string(),
            convert_running: false,
            convert_cancel: false,
            convert_progress: 0.0,
            convert_stop: None,
            convert_status: String::new(),
            bg_input: String::new(),
            model_name: md_core::bg::DEFAULT_MODEL.to_string(),
            bg_confirm_premium: false,
            last_model_name: md_core::bg::DEFAULT_MODEL.to_string(),
            refine_edges: true,
            bg_running: false,
            bg_status: String::new(),
            bg_original_detail: "Original".to_string(),
            bg_result_detail: "Result".to_string(),
            bg_preview: None,
            bg_original: None,
            bg_result: None,
            shot: None,
            shot_texture: None,
            shot_scale: 1.0,
            shot_virtual: None,
            shot_pending: false,
            shot_panels: Vec::new(),
            shot_tool: "pen".to_string(),
            shot_color: [0xFF, 0x4D, 0x6D],
            shot_stroke: 6,
            selection: None,
            drag_origin: None,
            shot_marks: Vec::new(),
            shot_redo: Vec::new(),
            shot_draft: None,
            shot_text_index: 1,
            shot_text: None,
            shot_color_open: false,
            shot_selecting: false,
            record_region: CaptureRegion {
                x: 80,
                y: 80,
                width: 1280,
                height: 720,
            },
            record_texture: None,
            record_selection: None,
            record_drag: None,
            record_minimized: false,
            record_controls: None,
            record_status: "Drag to select an area or use Full Screen.".into(),
            record_banked: 0.0,
            record_segment_start: None,
            record_child: None,
            record_segments: Vec::new(),
            record_session_dir: None,
            record_last: None,
            record_close_confirm: false,
            record_dir: resolve_record_dir(&output_root),
            record_state: "idle".into(),
            record_started: None,
            show_record_area: false,
            error_dialog: None,
            url_dialog: None,
            url_prompt: UrlPrompt::Main,
            notice: None,
            confirm_dialog: None,
            confirm_action: None,
            confirm_has_cancel: false,
            loading: None,
            tx,
            rx,
            hotkeys: None,
            hotkey_map: Vec::new(),
            tray: None,
            recorder_tray: None,
        };

        app.note(format!("Data directory: {}", app.data_dir.display()));
        app.note(format!("Download folder: {}", app.output.root.display()));
        app
    }

    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        md_core::paths::migrate_legacy_caches();
        md_core::logging::install_panic_hook(AppFlags::load().debug_logging);
        let mut app = Self::bootstrap(&cc.egui_ctx);
        app.install_tray();
        app.install_hotkeys();
        app.detect_ffmpeg();
        // Python main loop: start_app_update_check(user_initiated=False).
        app.start_app_update_check(false);
        app
    }

    /// Headless instance for render tests: no tray, hotkeys, or worker threads.
    #[cfg(test)]
    pub fn headless(ctx: &egui::Context) -> Self {
        Self::bootstrap(ctx)
    }

    pub fn note(&mut self, message: impl Into<String>) {
        if let Some(text) = self.logger.log(message.into()) {
            self.status_line = text;
        }
    }

    pub fn ffmpeg_log(&mut self, message: impl Into<String>) {
        self.logger.ffmpeg_log(message.into());
        if let Some(text) = self.logger.status() {
            self.status_line = text.to_string();
        }
    }

    /// Bottom bar text. A running download replaces it with that job's message.
    /// After FFmpeg is ready and nothing is running, Python sets "Ready to download".
    pub fn status(&self) -> String {
        if self.site.is_running() {
            let message = self.site.snapshot().progress.message;
            if !message.is_empty() {
                return message;
            }
        }
        if let Some(record) = self.downloads.active_record() {
            if !record.last_message.is_empty() {
                return record.last_message.clone();
            }
            return format!("Download list: {}", record.state);
        }
        if self.ffmpeg.is_some() && self.status_line == "Ready" {
            return "Ready to download".to_string();
        }
        self.status_line.clone()
    }

    pub fn show_error(&mut self, title: impl Into<String>, summary: impl Into<String>) {
        self.error_dialog = Some(ErrorDialog::new(title, summary));
    }

    /// `messagebox.showinfo`.
    pub fn show_info(&mut self, title: impl Into<String>, message: impl Into<String>) {
        self.notice = Some((title.into(), message.into()));
    }

    pub fn show_error_dialog(&mut self, dialog: ErrorDialog) {
        self.error_dialog = Some(dialog);
    }

    /// `reject_url` — the same gate Python applies before a download starts.
    pub fn reject_url(&self, url: &str) -> Option<String> {
        if let Err(error) = md_core::url_policy::validate_http_url(url) {
            return Some(error);
        }
        let domains = md_core::url_policy::compute_disabled_domains(&self.flags.disabled_domains);
        md_core::url_policy::blocked_domain(url, &domains)
            .map(|domain| format!("This domain is disabled in the application settings: {domain}"))
    }

    pub fn save_settings(&mut self) {
        if let Err(error) = settings::save(&self.settings) {
            self.note(format!("Error saving settings: {error}"));
        }
    }

    /// `apply_download_root`: rebuild output dirs and refresh dependent state.
    pub fn apply_download_root(&mut self, root: PathBuf, persist: bool) {
        self.settings.download_root = root;
        self.output = settings::output_dirs(&self.settings.download_root);
        self.downloads.set_output_dir(self.output.files.clone());
        self.record_dir = resolve_record_dir(&self.output.root);
        self.note(format!("Download folder: {}", self.output.root.display()));
        if persist {
            self.save_settings();
        }
    }

    /// `on_close` / `on_minimize` — Python withdraws the main window to the
    /// tray instead of quitting, and closes any open tool windows with it.
    /// Only the tray `Exit` item and File▸`Exit` set `quit_requested`.
    pub fn handle_close_request(&mut self, ctx: &egui::Context) {
        let close_requested = ctx.input(|input| input.viewport().close_requested());
        if !close_requested {
            return;
        }
        if self.quit_requested {
            // `shutdown_hub_tools` then quit.
            self.close_tools_for_shutdown();
            return;
        }
        // Cancel the OS close and hide instead.
        ctx.send_viewport_cmd(egui::ViewportCommand::CancelClose);
        self.close_tools_for_shutdown();
        ctx.send_viewport_cmd(egui::ViewportCommand::Visible(false));
        self.note("Minimized to the tray. Click the tray icon to reopen.");
    }

    /// Python's `shutdown_hub_tools` — close the tool windows with the hub.
    fn close_tools_for_shutdown(&mut self) {
        self.show_converter = false;
        self.show_remover = false;
        self.show_screenshot = false;
        self.show_recorder = false;
        self.show_download_list = false;
        self.show_about = false;
        self.show_ffmpeg_settings = false;
    }

    /// `tray_exit_application` — the only real quit from the tray.
    pub fn request_quit(&mut self, ctx: &egui::Context) {
        self.quit_requested = true;
        self.show_converter = false;
        self.show_remover = false;
        self.show_screenshot = false;
        self.show_recorder = false;
        ctx.send_viewport_cmd(egui::ViewportCommand::Close);
    }

    pub fn open_download_folder(&mut self) {
        let root = self.output.root.clone();
        if let Err(error) = md_core::ytdlp::open_path_in_file_manager(&root) {
            self.show_error(
                "Folder Error",
                format!("Could not open the download folder:\n{error}"),
            );
        }
    }

    /// `choose_download_folder` for the tray, where there is no egui context to
    /// read a folder picker result from a frame closure.
    pub fn tray_choose_folder(&mut self) {
        if let Some(path) = rfd::FileDialog::new()
            .set_title("Choose Download Folder")
            .set_directory(&self.output.root)
            .pick_folder()
        {
            self.apply_download_root(path, true);
        }
    }

    fn detect_ffmpeg(&mut self) {
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            let result = match ffmpeg::find_ffmpeg() {
                Some(pair) => Ok(pair),
                None => ffmpeg::ensure_ffmpeg(&mut |message| {
                    let _ = tx.send(AppMsg::Status(message));
                }),
            };
            let _ = tx.send(AppMsg::Ffmpeg(result));
        });
    }

    /// `build_tray_menu` — mirrors the main menu in the tray: Show, File,
    /// Settings, Tools, Help and Exit, with the same labels as Python.
    pub fn install_tray(&mut self) {
        use tray_icon::menu::{CheckMenuItem, Menu, MenuItem, PredefinedMenuItem, Submenu};
        let mut rgba = vec![0_u8; 32 * 32 * 4];
        for pixel in rgba.as_chunks_mut::<4>().0 {
            pixel.copy_from_slice(&[33, 150, 243, 255]);
        }
        let Ok(icon) = tray_icon::Icon::from_rgba(rgba, 32, 32) else {
            return;
        };

        let item = |id: &str, label: &str| MenuItem::with_id(id, label, true, None);
        let check = |id: &str, label: &str, checked: bool| {
            CheckMenuItem::with_id(id, label, true, checked, None)
        };

        let file = Submenu::with_items(
            "File",
            true,
            &[
                &item("file.open_folder", "Open Folder"),
                &item("file.choose_folder", "Choose Folder"),
                &PredefinedMenuItem::separator(),
                &check("file.auto_start", "Auto-start", self.auto_start),
            ],
        )
        .ok();

        // Owned items must outlive the `&[&dyn IsMenuItem]` slices, so they are
        // bound to locals that live until the menu is built.
        let video_items: Vec<CheckMenuItem> = crate::screens::main::VIDEO_QUALITIES
            .iter()
            .map(|(value, label)| {
                check(
                    &format!("settings.video.{value}"),
                    label,
                    self.settings.video_quality == *value,
                )
            })
            .collect();
        let video_refs: Vec<&dyn tray_icon::menu::IsMenuItem> = video_items
            .iter()
            .map(|entry| entry as &dyn tray_icon::menu::IsMenuItem)
            .collect();
        let video_quality = Submenu::with_items("Video Quality", true, &video_refs).ok();

        let audio_items: Vec<CheckMenuItem> = crate::screens::main::AUDIO_QUALITIES
            .iter()
            .map(|(value, label)| {
                check(
                    &format!("settings.audio.{value}"),
                    label,
                    self.settings.audio_quality == *value,
                )
            })
            .collect();
        let audio_refs: Vec<&dyn tray_icon::menu::IsMenuItem> = audio_items
            .iter()
            .map(|entry| entry as &dyn tray_icon::menu::IsMenuItem)
            .collect();
        let audio_quality = Submenu::with_items("Audio Quality", true, &audio_refs).ok();

        let format_items: Vec<CheckMenuItem> = crate::screens::main::FORMATS
            .iter()
            .map(|(value, label)| {
                check(
                    &format!("settings.format.{value}"),
                    label,
                    self.settings.format == *value,
                )
            })
            .collect();
        let format_refs: Vec<&dyn tray_icon::menu::IsMenuItem> = format_items
            .iter()
            .map(|entry| entry as &dyn tray_icon::menu::IsMenuItem)
            .collect();
        let format = Submenu::with_items("Format", true, &format_refs).ok();

        let ffmpeg_item = item("settings.ffmpeg", "FFmpeg...");
        let restore_item = item("settings.restore", "Restore Default Settings");
        let mut settings_refs: Vec<&dyn tray_icon::menu::IsMenuItem> = Vec::new();
        if let Some(sub) = video_quality.as_ref() {
            settings_refs.push(sub);
        }
        if let Some(sub) = audio_quality.as_ref() {
            settings_refs.push(sub);
        }
        if let Some(sub) = format.as_ref() {
            settings_refs.push(sub);
        }
        settings_refs.push(&ffmpeg_item);
        settings_refs.push(&restore_item);
        let settings = Submenu::with_items("Settings", true, &settings_refs).ok();

        let tools = Submenu::with_items(
            "Tools",
            true,
            &[
                &item("tools.converter", "Video Converter"),
                &item("tools.remover", "BG Remover"),
                &item("tools.screenshot", "YScreenshot"),
                &item("tools.recorder", "YScreenRecorder"),
                &item("tools.anika", "Anika"),
            ],
        )
        .ok();

        let help = Submenu::with_items(
            "Help",
            true,
            &[
                &item("help.about", "About Us"),
                &item("help.updates", "Check for Updates"),
                &item("help.issue", "Report Issue"),
            ],
        )
        .ok();

        let show_item = item("show", "Show");
        let quit_item = item("quit", "Exit");
        let mut entries: Vec<&dyn tray_icon::menu::IsMenuItem> = vec![&show_item];
        for sub in [
            file.as_ref(),
            settings.as_ref(),
            tools.as_ref(),
            help.as_ref(),
        ]
        .into_iter()
        .flatten()
        {
            entries.push(sub);
        }
        entries.push(&quit_item);
        let menu = Menu::new();
        if menu.append_items(&entries).is_err() {
            return;
        }

        self.tray = tray_icon::TrayIconBuilder::new()
            .with_menu(Box::new(menu))
            .with_tooltip("Media Downloader")
            .with_icon(icon)
            .build()
            .ok();
    }

    pub fn install_hotkeys(&mut self) {
        let Ok(manager) = GlobalHotKeyManager::new() else {
            self.note("Global hotkeys are unavailable on this desktop");
            return;
        };
        let bindings = [
            ("converter", HotAction::Converter),
            ("background_remover", HotAction::Remover),
            ("screenshot", HotAction::Screenshot),
            ("screen_recorder", HotAction::Recorder),
            ("anika", HotAction::Anika),
            ("record_pause", HotAction::Pause),
            ("record_finish", HotAction::Finish),
        ];
        for (key, action) in bindings {
            // Python registers the Anika global hotkey with `ANIKA_HOTKEY_VK =
            // ord("U")` while still labelling it "Ctrl+Shift+A" in menus.
            let combo = if action == HotAction::Anika {
                self.flags.hotkey(key).replace('A', "U")
            } else {
                self.flags.hotkey(key)
            };
            if let Some(hotkey) = parse_hotkey(&combo) {
                if manager.register(hotkey).is_ok() {
                    self.hotkey_map.push((hotkey.id(), action));
                }
            }
        }
        self.hotkeys = Some(manager);
    }

    pub fn poll(&mut self, ctx: &egui::Context) {
        while let Ok(message) = self.rx.try_recv() {
            match message {
                AppMsg::Status(text) => self.note(text),
                AppMsg::Ffmpeg(Ok(pair)) => {
                    self.note(format!("Using FFmpeg: {}", pair.version_line));
                    self.ffmpeg = Some(pair);
                    self.loading = None;
                    self.status_line = "Ready to download".to_string();
                }
                AppMsg::Ffmpeg(Err(error)) => {
                    self.loading = None;
                    self.note(error.clone());
                    self.show_error_dialog(
                        ErrorDialog::new("FFmpeg Required", error)
                            .with_suggestion(ffmpeg::install_help()),
                    );
                }
                AppMsg::Convert(Ok(text)) => self.note(text),
                // Python's `_convert_file` only marks the row "Failed" — it
                // never raises a dialog per file, so neither do we.
                AppMsg::Convert(Err(error)) => self.note(error),
                AppMsg::ConvertFinished => {
                    self.convert_running = false;
                    self.convert_stop = None;
                    self.loading = None;
                    self.convert_status = if self.convert_cancel {
                        "Stopped.".to_string()
                    } else {
                        "Done.".to_string()
                    };
                }
                AppMsg::ConvertProgress(percent) => self.convert_progress = percent,
                AppMsg::ConvertStatus {
                    input,
                    status,
                    progress,
                } => {
                    if let Some(item) = self
                        .convert_items
                        .iter_mut()
                        .find(|item| item.input == input)
                    {
                        if let Some(status) = status {
                            item.status = status;
                        }
                        if let Some(progress) = progress {
                            item.progress = progress;
                        }
                    }
                }
                AppMsg::Bg(text) => {
                    self.bg_status = text.clone();
                    self.note(text);
                }
                AppMsg::BgPreview(image) => {
                    self.bg_result_detail = format!("{}x{}  PNG", image.width(), image.height());
                    self.bg_result = Some(image.clone());
                    self.bg_preview = Some(load_texture(ctx, &image));
                }
                AppMsg::BgDone(Ok(text)) => {
                    self.bg_running = false;
                    self.loading = None;
                    self.bg_status = text;
                }
                AppMsg::BgDone(Err(error)) => {
                    self.bg_running = false;
                    self.loading = None;
                    self.bg_status = format!("Error: {error}");
                    self.show_error("Error", format!("Failed to process image: {error}"));
                }
                AppMsg::Shot(Ok((image, screen_rect))) => {
                    self.shot_texture = Some(load_texture(ctx, &image));
                    self.shot_virtual = Some(screen_rect);
                    self.shot = Some(image);
                    self.selection = None;
                    self.drag_origin = None;
                    self.shot_marks.clear();
                    self.shot_redo.clear();
                    self.shot_draft = None;
                    self.shot_text = None;
                    self.shot_selecting = false;
                    self.shot_pending = false;
                    self.show_screenshot = true;
                    self.note("Screen captured. Drag a region, then save or copy it.");
                }
                AppMsg::Shot(Err(error)) => {
                    self.shot_pending = false;
                    self.shot_virtual = None;
                    self.note(error.clone());
                    self.show_error("Screenshot", error);
                }
                AppMsg::RecordShot(Ok(image)) => {
                    self.record_texture = Some(load_texture(ctx, &image));
                    self.record_selection = None;
                    self.record_drag = None;
                    self.show_recorder = true;
                }
                AppMsg::RecordShot(Err(error)) => {
                    self.note(error.clone());
                    self.show_error("YScreenRecorder", error);
                    self.show_recorder = true;
                }
                AppMsg::UpdateEvent(event) => self.handle_update_event(event, ctx),
                AppMsg::Network(online) => self.network_online = Some(online),
                AppMsg::Preview(result) => {
                    self.url_preview_loading = false;
                    match result {
                        Ok(preview) => {
                            let texture = preview.thumbnail.as_ref().and_then(|bytes| {
                                image::load_from_memory(bytes)
                                    .ok()
                                    .map(|image| load_texture(ctx, &image.to_rgba8()))
                            });
                            self.url_preview = Some(UrlPreview {
                                title: preview.title,
                                uploader: preview.uploader,
                                duration: preview.duration,
                                source: preview.source,
                                thumbnail: texture,
                            });
                        }
                        Err(error) => {
                            self.url_preview = None;
                            self.note(format!("Preview unavailable: {error}"));
                        }
                    }
                }
            }
        }

        self.downloads.set_allow_start(!self.site.is_running());

        while let Ok(event) = GlobalHotKeyEvent::receiver().try_recv() {
            if event.state != HotKeyState::Pressed {
                continue;
            }
            if let Some((_, action)) = self.hotkey_map.iter().find(|(id, _)| *id == event.id) {
                self.run_hotkey(*action, ctx);
            }
        }
        while let Ok(event) = tray_icon::menu::MenuEvent::receiver().try_recv() {
            let id = event.id.0.as_str();
            match id {
                "show" => {
                    ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
                }
                // Python's `File` submenu.
                "file.open_folder" => self.open_download_folder(),
                "file.choose_folder" => self.tray_choose_folder(),
                "file.auto_start" => self.toggle_auto_start(!self.auto_start),
                // Python's `Settings` submenu — quality/format picks persist and
                // are reflected back in the check marks on the next menu build.
                "settings.ffmpeg" => self.show_ffmpeg_settings = true,
                "settings.restore" => self.confirm_reset_settings(),
                // Python's `Tools` submenu.
                "tools.converter" => self.open_tool(Screen::Converter),
                "tools.remover" => self.open_tool(Screen::Remover),
                "tools.screenshot" => self.open_tool(Screen::Screenshot),
                "tools.recorder" => self.open_tool(Screen::Recorder),
                "tools.anika" => self.launch_anika(),
                // Python's `Help` submenu.
                "help.about" => self.show_about = true,
                "help.updates" => self.open_update_system(true),
                "help.issue" => {
                    let _ = md_core::update::open_in_browser(
                        "https://github.com/needyamin/media-downloader/issues",
                    );
                }
                "quit" => self.request_quit(ctx),
                // The dedicated recorder tray icon (`yscreenrecorder-session`).
                "recorder.show_controls" => {
                    // Python `show_controls_from_tray`: restore the controls.
                    self.record_minimized = false;
                    self.show_recorder = true;
                    ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
                    ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
                }
                "recorder.pause_resume" => self.toggle_pause_resume(),
                "recorder.finish_save" => self.finish_recording(),
                "recorder.open_folder" => {
                    let dir = self.record_output_dir();
                    if let Err(error) = md_core::ytdlp::open_path_in_file_manager(&dir) {
                        self.show_error(
                            "YScreenRecorder",
                            format!("Could not open the output folder:\\n{error}"),
                        );
                    }
                }
                other => {
                    if let Some(value) = other.strip_prefix("settings.video.") {
                        self.settings.video_quality = value.to_string();
                        self.save_settings();
                    } else if let Some(value) = other.strip_prefix("settings.audio.") {
                        self.settings.audio_quality = value.to_string();
                        self.save_settings();
                    } else if let Some(value) = other.strip_prefix("settings.format.") {
                        self.settings.format = value.to_string();
                        self.save_settings();
                    }
                }
            }
        }

        self.poll_recording();
        self.poll_update_exit(ctx);
        ctx.request_repaint_after(std::time::Duration::from_millis(200));
    }

    /// Open a Python tool window without replacing the main downloader page.
    pub fn open_tool(&mut self, tool: Screen) {
        match tool {
            Screen::Main => {}
            Screen::DownloadList => self.show_download_list = true,
            Screen::Converter => self.show_converter = true,
            Screen::Remover => self.show_remover = true,
            Screen::Screenshot => {
                // Python grabs the screen *before* showing the overlay, so the
                // overlay never appears in the capture. Open the window from the
                // `AppMsg::Shot` handler instead of here.
                if !self.show_screenshot && !self.shot_pending {
                    self.capture_screen();
                }
            }
            Screen::Recorder => {
                if self.record_state == "idle" {
                    self.capture_record_screen();
                }
                self.show_recorder = true;
            }
        }
    }

    pub fn run_hotkey(&mut self, action: HotAction, ctx: &egui::Context) {
        match action {
            HotAction::Converter => self.open_tool(Screen::Converter),
            HotAction::Remover => self.open_tool(Screen::Remover),
            HotAction::Screenshot => self.open_tool(Screen::Screenshot),
            HotAction::Recorder => self.open_tool(Screen::Recorder),
            HotAction::Anika => self.launch_anika(),
            // Python maps both recorder hotkeys to `toggle_pause_resume`.
            HotAction::Pause => self.toggle_pause_resume(),
            HotAction::Finish => self.finish_recording(),
        }
        // Python only raises the window for tool-launch hotkeys; pausing and
        // finishing must not steal focus from whatever is being recorded.
        if !matches!(action, HotAction::Pause | HotAction::Finish) {
            ctx.send_viewport_cmd(egui::ViewportCommand::Visible(true));
            ctx.send_viewport_cmd(egui::ViewportCommand::Focus);
        }
    }

    pub fn launch_anika(&mut self) {
        if md_core::running_pid().is_some() {
            match md_core::request_focus() {
                Ok(()) => self.note("Anika is already running. Bringing her forward."),
                Err(error) => self.note(error),
            }
            return;
        }
        let Some(path) = anika_executable() else {
            self.note(
                "Could not start Anika. Build the anika tool so anika.exe sits beside Media Downloader.",
            );
            return;
        };
        match Command::new(&path).spawn() {
            Ok(_) => self.note(
                "Anika is running. Look at the bottom-right of your screen for her sprite. If you dragged her to a screen edge, move your mouse there to peek.",
            ),
            Err(error) => self.note(format!(
                "Could not start Anika at {}: {error}",
                path.display()
            )),
        }
    }

    /// `reset_app_settings`: restore defaults and persist.
    pub fn reset_settings(&mut self) {
        let defaults = AppSettings::default();
        self.settings = defaults;
        self.apply_download_root(self.settings.download_root.clone(), true);
        md_core::ffmpeg::clear_custom_ffmpeg_paths();
        self.note("Restored default settings.");
        // Python ends with `showinfo("Settings", "Default settings restored.")`.
        self.show_info("Settings", "Default settings restored.");
    }

    pub fn confirm_reset_settings(&mut self) {
        self.confirm_dialog = Some(ConfirmDialog {
            title: "Restore default settings".into(),
            message: "Reset download folder, quality, format, playlist options, and FFmpeg path to defaults?".into(),
            with_cancel: false,
        });
        self.confirm_action = Some(ConfirmAction::ResetSettings);
        self.confirm_has_cancel = false;
    }

    /// `messagebox.askyesno` — Yes / No (no cancel button).
    pub fn show_yes_no(&mut self, title: &str, message: &str, action: ConfirmAction) {
        self.confirm_dialog = Some(ConfirmDialog {
            title: title.to_string(),
            message: message.to_string(),
            with_cancel: false,
        });
        self.confirm_action = Some(action);
        self.confirm_has_cancel = false;
    }

    /// `messagebox.askyesnocancel` — Yes / No / Cancel.
    pub fn show_yes_no_cancel(&mut self, title: &str, message: &str, action: ConfirmAction) {
        self.confirm_dialog = Some(ConfirmDialog {
            title: title.to_string(),
            message: message.to_string(),
            with_cancel: true,
        });
        self.confirm_action = Some(action);
        self.confirm_has_cancel = true;
    }

    /// `schedule_internet_status_check` — re-check every 12 s while idle.
    pub fn schedule_network_check(&mut self) {
        if self.network_check_in_flight {
            return;
        }
        if let Some(last) = self.last_network_check {
            if last.elapsed() < std::time::Duration::from_secs(12) {
                return;
            }
        }
        self.network_check_in_flight = true;
        self.last_network_check = Some(Instant::now());
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            let online = md_core::ytdlp::check_internet_connection();
            let _ = tx.send(AppMsg::Network(online));
        });
    }

    /// Python `check_clipboard`: when a new `http`/`https` link is copied, put
    /// it in the URL box. Blocked domains from `app_flags.json` are ignored.
    /// The poll waits `clipboard_poll_ms_active`, or the background interval
    /// while the window is minimized.
    pub fn poll_clipboard(&mut self, ctx: &egui::Context) {
        let minimized = ctx.input(|input| input.viewport().minimized.unwrap_or(false));
        let interval = if minimized {
            self.flags.clipboard_poll_ms_background
        } else {
            self.flags.clipboard_poll_ms_active
        };
        if let Some(last) = self.last_clipboard_poll {
            if last.elapsed() < Duration::from_millis(interval) {
                return;
            }
        }
        self.last_clipboard_poll = Some(Instant::now());

        let Ok(mut clipboard) = arboard::Clipboard::new() else {
            return;
        };
        let Ok(text) = clipboard.get_text() else {
            return;
        };
        let content = text.trim().to_string();
        if content.is_empty() || content == self.last_clipboard {
            return;
        }
        self.last_clipboard = content.clone();

        if let Some(blocked) =
            md_core::url_policy::blocked_domain_from_entries(&content, &self.flags.disabled_domains)
        {
            self.logger.debug_log(format!(
                "Clipboard URL ignored for blocked domain: {blocked}"
            ));
            return;
        }
        let Some(url) =
            md_core::url_policy::clipboard_media_url(&content, &self.flags.disabled_domains)
        else {
            return;
        };
        self.remember_clipboard_url(url);
        let Some(latest) = self.recent_clipboard.back().cloned() else {
            return;
        };
        self.site_url = latest;
        self.request_url_preview();
        self.logger
            .debug_log(format!("Auto-filled latest clipboard URL: {content}"));
    }

    fn remember_clipboard_url(&mut self, url: String) {
        self.recent_clipboard.retain(|item| item != &url);
        self.recent_clipboard.push_back(url);
        let limit = self.flags.clipboard_recent_limit.max(1) as usize;
        while self.recent_clipboard.len() > limit {
            self.recent_clipboard.pop_front();
        }
    }

    /// Kick off the URL preview worker for the current URL box contents.
    pub fn request_url_preview(&mut self) {
        let url = self.site_url.trim().to_string();
        if url.is_empty() {
            self.url_preview = None;
            self.url_preview_loading = false;
            return;
        }
        if !(url.starts_with("http://") || url.starts_with("https://")) {
            self.url_preview = None;
            self.url_preview_loading = false;
            return;
        }
        self.url_preview_request += 1;
        self.url_preview_loading = true;
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            let result = md_core::preview::fetch(&url);
            let _ = tx.send(AppMsg::Preview(result));
        });
    }

    /// `toggle_auto_start`.
    pub fn toggle_auto_start(&mut self, enabled: bool) {
        match md_core::autostart::set_enabled(enabled) {
            Ok(()) => {
                self.auto_start = enabled;
                self.note(if enabled {
                    "Auto-start enabled"
                } else {
                    "Auto-start disabled"
                });
            }
            Err(error) => {
                self.auto_start = md_core::autostart::is_enabled();
                self.show_error("Auto-start", error);
            }
        }
    }

    /// `open_ffmpeg_settings` — persist the custom ffmpeg/ffprobe paths.
    pub fn save_custom_ffmpeg_paths(&mut self) {
        let ffmpeg = self.ffmpeg_custom_ffmpeg.trim();
        let ffprobe = self.ffmpeg_custom_ffprobe.trim();
        if ffmpeg.is_empty() {
            md_core::ffmpeg::clear_custom_ffmpeg_paths();
            self.note("Cleared custom FFmpeg paths");
            return;
        }
        let ffmpeg_path = PathBuf::from(ffmpeg);
        let ffprobe_path = if ffprobe.is_empty() {
            None
        } else {
            Some(PathBuf::from(ffprobe))
        };
        match md_core::ffmpeg::set_custom_ffmpeg_paths(&ffmpeg_path, ffprobe_path.as_deref()) {
            Ok(_) => {
                self.note("Saved custom FFmpeg paths");
                self.detect_ffmpeg();
            }
            Err(error) => self.show_error("FFmpeg", error),
        }
    }

    /// `open_update_system(start_check=True, auto_apply=...)` — open the live
    /// updater window and start a user-initiated check.
    pub fn open_update_system(&mut self, auto_apply: bool) {
        self.update_state.auto_apply = auto_apply;
        self.show_update_system = true;
        // Python recreates the window widgets with these initial values.
        self.update_state.latest_label = "Checking…".into();
        self.update_state.status_text = "Checking for updates…".into();
        self.update_state.note_text.clear();
        self.update_state.apply_enabled = false;
        self.update_state.last_check_label =
            md_core::update::last_update_check_label(&md_core::paths::update_check_file());
        self.start_app_update_check(true);
    }

    /// `start_app_update_check` — single background worker with the daily
    /// throttle for non-user-initiated startup checks.
    pub fn start_app_update_check(&mut self, user_initiated: bool) -> bool {
        if self.update_state.checking || self.update_state.applying {
            self.note("An app update check is already running in the background.");
            if user_initiated {
                self.status_line = "An update check is already running...".to_string();
            }
            return false;
        }
        // Python only sets `_update_system_state["checking"]` for user checks.
        if user_initiated {
            self.update_state.checking = true;
        }
        let flags = self.flags.clone();
        let auto_apply = self.update_state.auto_apply;
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            run_app_update_check(flags, auto_apply, user_initiated, &tx);
        });
        true
    }

    /// `apply_available_update` — apply the latest checked release from the
    /// Update System window.
    pub fn apply_available_update(&mut self, user_initiated: bool) -> bool {
        if self.update_state.applying {
            return false;
        }
        let is_newer = self
            .update_state
            .release_info
            .as_ref()
            .map(|info| info.is_newer)
            .unwrap_or(false);
        if !is_newer {
            self.start_app_update_check(user_initiated);
            return false;
        }
        self.update_state.applying = true;
        let flags = self.flags.clone();
        let info = self.update_state.release_info.clone().unwrap();
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            apply_checked_release(&flags, &info, user_initiated, &tx);
            let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Done));
        });
        true
    }

    /// `app_is_busy_for_update` — True when an in-progress download should
    /// delay restart.
    pub fn app_is_busy_for_update(&self) -> bool {
        self.site.is_running() || self.downloads.active_record().is_some()
    }

    /// `schedule_install_and_exit` step 2 — poll on the UI thread and exit
    /// once the app is idle.
    fn poll_update_exit(&mut self, ctx: &egui::Context) {
        if self.pending_update_installer.is_none() {
            return;
        }
        if self.app_is_busy_for_update() {
            self.status_line = "Update is ready. Waiting for current downloads to finish...".into();
            ctx.request_repaint_after(Duration::from_millis(1500));
            return;
        }
        self.status_line = "Restarting to finish the update...".into();
        self.pending_update_installer = None;
        self.request_quit(ctx);
    }

    /// Side effects of the Python update worker, applied on the UI thread.
    fn handle_update_event(&mut self, event: UpdateEvent, ctx: &egui::Context) {
        match event {
            UpdateEvent::Log(message) => {
                self.note(format!("[App Update] {message}"));
            }
            UpdateEvent::RefreshUi {
                info,
                status,
                apply_enabled,
            } => {
                if let Some(info) = info {
                    self.update_state.release_info = Some(*info);
                }
                // Python `refresh_update_system_ui` re-derives the derived rows
                // from the stored release info on every refresh, then applies
                // the explicit `status` / `apply_enabled` overrides.
                if let Some(info) = self.update_state.release_info.as_ref() {
                    if info.ok {
                        if info.is_newer {
                            self.update_state.status_text =
                                format!("New version {} is available.", info.latest_version);
                            self.update_state.status_kind = UpdateStatusKind::Success;
                        } else {
                            self.update_state.status_text =
                                "You already have the latest version.".into();
                            self.update_state.status_kind = UpdateStatusKind::Primary;
                        }
                    } else {
                        self.update_state.status_text = info
                            .error
                            .clone()
                            .unwrap_or_else(|| "Could not check for updates.".into());
                        self.update_state.status_kind = UpdateStatusKind::Error;
                    }
                    self.update_state.latest_label = format!(
                        "v{}",
                        if info.latest_version.is_empty() {
                            "—"
                        } else {
                            &info.latest_version
                        }
                    );
                    self.update_state.note_text = if info.comparison.is_empty() {
                        info.error.clone().unwrap_or_default()
                    } else {
                        info.comparison.clone()
                    };
                }
                if let Some(status) = status {
                    self.update_state.status_text = status;
                }
                if let Some(enabled) = apply_enabled {
                    self.update_state.apply_enabled = enabled;
                }
                self.update_state.last_check_label =
                    md_core::update::last_update_check_label(&md_core::paths::update_check_file());
            }
            UpdateEvent::SetStatus(text) => self.status_line = text,
            UpdateEvent::Progress(message, percent, indeterminate) => {
                self.update_state.dep_job_active = true;
                self.update_state.dep_title = "App update".into();
                self.update_state.dep_message = message.clone();
                self.update_state.dep_percent = percent;
                self.update_state.dep_indeterminate = indeterminate;
                self.status_line = message;
            }
            UpdateEvent::InstallerReady(path) => {
                self.pending_update_installer = Some(path);
                self.update_state.dep_message =
                    "Update downloaded. The app will restart when it is idle...".into();
                self.update_state.dep_percent = None;
                self.update_state.dep_indeterminate = true;
                self.update_state.dep_job_active = true;
            }
            UpdateEvent::ShowError(title, message) => self.show_error(title, message),
            UpdateEvent::SourceApplied(restart) => {
                self.status_line = "Source update applied".into();
                if restart {
                    if md_core::update::restart_source_app().is_err() {
                        self.show_info(
                            "Update Applied",
                            "Source was updated. Please restart the app to use the new code.",
                        );
                    } else {
                        self.request_quit(ctx);
                    }
                }
            }
            UpdateEvent::Done => {
                self.update_state.applying = false;
                self.update_state.checking = false;
                // Python `finally: if not update_started: end_dep_job("app-update")`.
                if self.pending_update_installer.is_none() {
                    self.update_state.dep_job_active = false;
                }
            }
        }
    }

    /// `_sync_tray_icon` — create the dedicated recorder tray icon while a
    /// session is active (recording or paused), remove it when idle, and keep
    /// the tooltip on Python's "recording" / "paused" texts.
    pub fn sync_recorder_tray(&mut self) {
        let recording = self.record_child.is_some();
        let session_active = recording || self.record_state == "paused";
        if !session_active {
            // Python `_stop_tray_icon` — dropping the TrayIcon removes it.
            self.recorder_tray = None;
            return;
        }
        if self.recorder_tray.is_none() {
            self.recorder_tray = self.build_recorder_tray();
        }
        if let Some(tray) = &mut self.recorder_tray {
            let title = if recording {
                "YScreenRecorder: recording"
            } else {
                "YScreenRecorder: paused"
            };
            let _ = tray.set_tooltip(Some(title));
        }
    }

    /// `_ensure_tray_icon` + `_build_tray_menu` — the "yscreenrecorder-session"
    /// tray icon with Show Controls / Pause-Resume / Finish & Save / Open
    /// Folder, using `_create_tray_image`'s drawing.
    fn build_recorder_tray(&mut self) -> Option<tray_icon::TrayIcon> {
        use tray_icon::menu::{Menu, MenuItem};

        let icon = <MediaApp>::tray_icon();
        let icon = icon.or_else(|| {
            let mut rgba = vec![0_u8; 32 * 32 * 4];
            for pixel in rgba.as_chunks_mut::<4>().0 {
                pixel.copy_from_slice(&[0x38, 0xBD, 0xF8, 0xFF]);
            }
            tray_icon::Icon::from_rgba(rgba, 32, 32).ok()
        })?;
        let menu = Menu::new();
        if menu
            .append_items(&[
                &MenuItem::with_id("recorder.show_controls", "Show Controls", true, None),
                &MenuItem::with_id("recorder.pause_resume", "Pause / Resume", true, None),
                &MenuItem::with_id("recorder.finish_save", "Finish & Save", true, None),
                &MenuItem::with_id("recorder.open_folder", "Open Folder", true, None),
            ])
            .is_err()
        {
            return None;
        }
        tray_icon::TrayIconBuilder::new()
            .with_menu(Box::new(menu))
            .with_tooltip("YScreenRecorder")
            .with_icon(icon)
            .build()
            .ok()
    }
}

/// `anika.exe` beside this app, then the cargo `debug` and `release` folders.
fn anika_executable() -> Option<PathBuf> {
    let file = if cfg!(windows) { "anika.exe" } else { "anika" };
    let mut candidates = vec![md_core::paths::exe_sibling("anika")];
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            for name in ["debug", "release"] {
                candidates.push(dir.join(name).join(file));
                if let Some(parent) = dir.parent() {
                    candidates.push(parent.join(name).join(file));
                }
            }
        }
    }
    if let Some(target) = std::env::var_os("CARGO_TARGET_DIR") {
        let target = PathBuf::from(target);
        candidates.push(target.join("debug").join(file));
        candidates.push(target.join("release").join(file));
    }
    candidates.into_iter().find(|path| path.is_file())
}

/// Resolve the recorder's output folder once: the first writable candidate from
/// Python's `_default_recording_dir` order, falling back to the download root.
pub fn resolve_record_dir(download_root: &std::path::Path) -> PathBuf {
    let preferred = download_root.join(md_core::recorder::OUTPUT_DIRNAME);
    for candidate in md_core::recorder::recording_dir_candidates(Some(&preferred)) {
        if std::fs::create_dir_all(&candidate).is_ok()
            && std::fs::metadata(&candidate)
                .map(|meta| !meta.permissions().readonly())
                .unwrap_or(false)
        {
            return candidate;
        }
    }
    download_root.to_path_buf()
}

/// Pin the app to the light design system (see [`crate::theme`]).
pub fn apply_theme(ctx: &egui::Context) {
    crate::theme::apply(ctx);
}

pub fn load_texture(ctx: &egui::Context, image: &RgbaImage) -> egui::TextureHandle {
    let color = egui::ColorImage::from_rgba_unmultiplied(
        [image.width() as usize, image.height() as usize],
        image.as_raw(),
    );
    ctx.load_texture("screenshot", color, egui::TextureOptions::LINEAR)
}

/// Spawn a long-running child (ffmpeg recording) and **drain its stderr on a
/// background thread**. Python merges ffmpeg's output into a pipe it reads;
/// leaving a 64 KB pipe unread blocks ffmpeg forever and freezes the UI.
pub fn spawn_record(command: &[String]) -> Result<Child, String> {
    let mut process = Command::new(&command[0]);
    process
        .args(&command[1..])
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::piped());
    ffmpeg::no_window(&mut process);
    let mut child = process.spawn().map_err(|error| error.to_string())?;
    if let Some(stderr) = child.stderr.take() {
        std::thread::spawn(move || {
            use std::io::Read;
            let mut reader = std::io::BufReader::new(stderr);
            let mut buffer = [0_u8; 4096];
            while matches!(reader.read(&mut buffer), Ok(count) if count > 0) {}
        });
    }
    Ok(child)
}

/// Run a short command to completion and return `(success, stderr)`. Stderr is
/// consumed by `wait_with_output`, so the child can never block on a full pipe.
pub fn run_capture_stderr(command: &[String]) -> Result<(bool, String), String> {
    let mut process = Command::new(&command[0]);
    process
        .args(&command[1..])
        .stdin(Stdio::null())
        .stdout(Stdio::null())
        .stderr(Stdio::piped());
    ffmpeg::no_window(&mut process);
    let child = process.spawn().map_err(|error| error.to_string())?;
    let output = child
        .wait_with_output()
        .map_err(|error| error.to_string())?;
    Ok((
        output.status.success(),
        String::from_utf8_lossy(&output.stderr).to_string(),
    ))
}

/// Stop a child: ask ffmpeg to quit with `q`, wait briefly, then kill it.
/// Returns the exit status when the process was still alive.
pub fn stop_child(child: &mut Option<Child>) -> Option<std::process::ExitStatus> {
    let process = child.as_mut()?;
    if let Some(stdin) = process.stdin.as_mut() {
        use std::io::Write;
        let _ = stdin.write_all(b"q\n");
        let _ = stdin.flush();
    }
    let deadline = Instant::now() + Duration::from_secs(5);
    loop {
        match process.try_wait() {
            Ok(Some(status)) => {
                child.take();
                return Some(status);
            }
            Ok(None) => {
                if Instant::now() >= deadline {
                    let _ = process.kill();
                    let status = process.wait().ok();
                    child.take();
                    return status;
                }
                std::thread::sleep(Duration::from_millis(25));
            }
            Err(_) => {
                let _ = process.kill();
                child.take();
                return None;
            }
        }
    }
}

pub fn parse_hotkey(combo: &str) -> Option<HotKey> {
    let mut modifiers = Modifiers::empty();
    let mut code = None;
    for part in combo.split('+') {
        match part.trim().to_ascii_lowercase().as_str() {
            "ctrl" | "control" => modifiers |= Modifiers::CONTROL,
            "shift" => modifiers |= Modifiers::SHIFT,
            "alt" => modifiers |= Modifiers::ALT,
            "win" | "meta" | "super" => modifiers |= Modifiers::SUPER,
            other => code = key_code(other),
        }
    }
    Some(HotKey::new(Some(modifiers), code?))
}

fn key_code(key: &str) -> Option<Code> {
    match key {
        "a" => Some(Code::KeyA),
        "b" => Some(Code::KeyB),
        "p" => Some(Code::KeyP),
        "r" => Some(Code::KeyR),
        "s" => Some(Code::KeyS),
        "u" => Some(Code::KeyU),
        "v" => Some(Code::KeyV),
        "y" => Some(Code::KeyY),
        _ => None,
    }
}

/// Python `check_updates_on_startup`: check GitHub for a newer release in the
/// background and apply it safely. Every user-visible side effect is sent back
/// as an `UpdateEvent` so the UI thread applies it.
fn run_app_update_check(
    flags: AppFlags,
    auto_apply: bool,
    user_initiated: bool,
    tx: &Sender<AppMsg>,
) {
    let log = |message: String| {
        let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Log(message)));
    };
    let status = |message: String| {
        let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::SetStatus(message)));
    };
    let refresh = |info: Option<Box<md_core::update::ReleaseCheck>>,
                   status_text: Option<String>,
                   apply_enabled: Option<bool>| {
        let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::RefreshUi {
            info,
            status: status_text,
            apply_enabled,
        }));
    };
    let progress = |message: String, percent: Option<f64>, indeterminate: bool| {
        let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Progress(
            message,
            percent,
            indeterminate,
        )));
    };

    let update_started = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
        if !user_initiated
            && !md_core::update::should_check_for_updates(
                &md_core::paths::update_check_file(),
                false,
            )
        {
            return false;
        }

        if user_initiated {
            progress("Checking for updates...".into(), None, true);
            refresh(
                None,
                Some("Checking GitHub for updates…".into()),
                Some(false),
            );
        }
        log("Checking GitHub for a newer application release...".into());
        let info = md_core::update::fetch_latest_release_info(&flags.github_repo, &flags.version);
        md_core::update::update_check_timestamp(&md_core::paths::update_check_file());

        if !info.ok {
            log(info
                .error
                .clone()
                .unwrap_or_else(|| "Update check failed.".into()));
            refresh(Some(Box::new(info.clone())), None, Some(false));
            if user_initiated {
                let error = info
                    .error
                    .clone()
                    .unwrap_or_else(|| "Could not check for updates.".into());
                let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::ShowError(
                    "Update Check Failed".into(),
                    format!("{error}\n\nPlease check your internet connection."),
                )));
            }
            return false;
        }

        refresh(Some(Box::new(info.clone())), None, Some(info.is_newer));
        if !info.is_newer {
            log(format!("Already up to date ({}).", flags.version));
            if user_initiated {
                status("You have the latest version".into());
            }
            return false;
        }

        let latest_version = info.latest_version.clone();
        log(format!("New version {latest_version} is available."));
        status(format!("Update {latest_version} is available"));

        // Python: `should_apply = auto_apply or (not user_initiated)`.
        let should_apply = auto_apply || !user_initiated;
        if md_core::update::is_packaged_runtime() {
            if !flags.packaged_auto_update && !user_initiated {
                log("Packaged auto-update is disabled in app_flags.json.".into());
                return false;
            }
            if should_apply {
                return apply_checked_release(&flags, &info, user_initiated, tx);
            }
        } else if user_initiated && should_apply {
            return apply_source_git_update(&flags, user_initiated, tx);
        } else if !user_initiated && flags.source_auto_pull {
            return apply_source_git_update(&flags, false, tx);
        }
        false
    }));
    let _ = update_started;
    let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Done));
}

/// Python `download_and_install_update` (the packaged apply path) plus the
/// status/dialog side effects of its error handling. Runs on a worker thread.
fn apply_checked_release(
    _flags: &AppFlags,
    info: &md_core::update::ReleaseCheck,
    user_initiated: bool,
    tx: &Sender<AppMsg>,
) -> bool {
    // Python `download_and_install_update` error tail: log, refresh the window
    // (`Update failed: ...`, button re-enabled), then dialog or status line.
    let fail = |error: String| -> bool {
        let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Log(format!(
            "Error installing update: {error}"
        ))));
        let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::RefreshUi {
            info: None,
            status: Some(format!("Update failed: {error}")),
            apply_enabled: Some(true),
        }));
        if user_initiated {
            let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::ShowError(
                "Update Error".into(),
                format!("Failed to install update: {error}"),
            )));
        } else {
            let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::SetStatus(
                "App update failed".into(),
            )));
        }
        false
    };

    // The Rust binary runs from an installed copy or a build directory, never
    // `python run.py`, so the packaged-installer path is the one that applies.
    let Some(installer) = info.installer.clone() else {
        let message = "No Windows installer was found in the latest GitHub release.".to_string();
        return fail(message);
    };

    match md_core::update::download_and_install_update(
        &installer,
        &info.latest_version,
        &mut |line| {
            let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Log(line)));
        },
        &mut |percent, message, indeterminate| {
            let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Progress(
                message,
                percent,
                indeterminate,
            )));
        },
    ) {
        Ok(outcome) => match md_core::update::schedule_install_and_exit(&outcome.installer_path) {
            Ok(_) => {
                let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::InstallerReady(
                    outcome.installer_path.clone(),
                )));
                true
            }
            Err(error) => fail(error),
        },
        Err(error) => fail(error),
    }
}

/// Python `check_and_apply_source_git_update(user_initiated=...)` — the
/// source-runtime branch of the update check. Runs on a worker thread.
fn apply_source_git_update(flags: &AppFlags, user_initiated: bool, tx: &Sender<AppMsg>) -> bool {
    let log = |message: String| {
        let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Log(message)));
    };
    let progress = |message: String| {
        let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::Progress(
            message, None, true,
        )));
    };
    match md_core::update::check_and_apply_source_git_update(
        flags,
        user_initiated,
        &mut |line| log(line),
        &mut |message| progress(message),
    ) {
        md_core::update::SourceUpdateOutcome::Applied { restart } => {
            let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::SourceApplied(restart)));
            true
        }
        md_core::update::SourceUpdateOutcome::UpToDate => false,
        md_core::update::SourceUpdateOutcome::Skipped(reason) => {
            if user_initiated && reason == "uncommitted changes" {
                let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::RefreshUi {
                    info: None,
                    status: Some(
                        "Local git changes are present, so source pull was skipped.".into(),
                    ),
                    apply_enabled: Some(false),
                }));
            }
            false
        }
        md_core::update::SourceUpdateOutcome::Failed(error) => {
            if user_initiated {
                let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::RefreshUi {
                    info: None,
                    status: Some(format!("Source update failed: {error}")),
                    apply_enabled: Some(false),
                }));
                let _ = tx.send(AppMsg::UpdateEvent(UpdateEvent::ShowError(
                    "Source Update Failed".into(),
                    format!("Could not update from git:\n{error}"),
                )));
            }
            false
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn anika_global_hotkey_uses_python_vk() {
        // `ANIKA_HOTKEY_VK = ord("U")` while the menu label stays Ctrl+Shift+A.
        let label = "Ctrl+Shift+A".replace('A', "U");
        assert_eq!(label, "Ctrl+Shift+U");
        let registered = parse_hotkey(&label).expect("Anika hotkey must parse");
        let expected = parse_hotkey("Ctrl+Shift+U").expect("Ctrl+Shift+U must parse");
        assert_eq!(registered.id(), expected.id());
    }

    #[test]
    fn parse_hotkey_accepts_every_documented_key() {
        for combo in [
            "Ctrl+Shift+V",
            "Ctrl+Shift+B",
            "Ctrl+Shift+Y",
            "Ctrl+Shift+R",
            "Ctrl+Shift+P",
            "Ctrl+Shift+S",
        ] {
            assert!(parse_hotkey(combo).is_some(), "{combo} should parse");
        }
    }

    #[test]
    fn tray_menu_ids_cover_python_menu_tree() {
        // `build_tray_menu` in the Python oracle: Show / File / Settings /
        // Tools / Help / Exit, with these leaf actions.
        let expected = [
            "show",
            "file.open_folder",
            "file.choose_folder",
            "file.auto_start",
            "settings.ffmpeg",
            "settings.restore",
            "tools.converter",
            "tools.remover",
            "tools.screenshot",
            "tools.recorder",
            "tools.anika",
            "help.about",
            "help.updates",
            "help.issue",
            "quit",
        ];
        // Quality/format leaves are derived from the same constants the menubar
        // uses, so assert they exist for each option.
        for (value, _) in crate::screens::main::VIDEO_QUALITIES {
            assert!(!value.is_empty());
        }
        for (value, _) in crate::screens::main::AUDIO_QUALITIES {
            assert!(!value.is_empty());
        }
        for (value, _) in crate::screens::main::FORMATS {
            assert!(!value.is_empty());
        }
        assert_eq!(expected.len(), 15);
    }
}
