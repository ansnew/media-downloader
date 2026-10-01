//! The Python main window from `media_download.py`: flat white page, header,
//! URL entry, preview, save path, playlist row, colored buttons, progress, log.

use eframe::egui;
use md_core::ytdlp::{self, DownloadRequest, OutputKind};

use crate::app::{ConfirmAction, MediaApp};
use crate::theme;

const URL_PREVIEW_THUMB_SIZE: [f32; 2] = [220.0, 124.0];

/// Settings ▸ Video Quality labels (media_download.py `video_quality_menu`).
pub const VIDEO_QUALITIES: [(&str, &str); 5] = [
    ("best", "Best Quality"),
    ("1080", "1080p"),
    ("720", "720p"),
    ("480", "480p"),
    ("360", "360p"),
];

/// Settings ▸ Audio Quality labels.
pub const AUDIO_QUALITIES: [(&str, &str); 5] = [
    ("320", "320 kbps"),
    ("256", "256 kbps"),
    ("192", "192 kbps"),
    ("128", "128 kbps"),
    ("96", "96 kbps"),
];

/// Settings ▸ Format labels.
pub const FORMATS: [(&str, &str); 3] = [("mp4", "MP4"), ("webm", "WebM"), ("mkv", "MKV")];

impl MediaApp {
    pub fn main_ui(&mut self, ui: &mut egui::Ui) {
        ui.spacing_mut().item_spacing = egui::vec2(0.0, 0.0);
        self.header_row(ui);
        ui.add_space(20.0);
        self.url_section(ui);
        ui.add_space(20.0);
        self.options_row(ui);
        ui.add_space(20.0);
        self.action_buttons(ui);
        // Python hides both progress sections until a download is actually running.
        if self.site.is_running() || self.downloads.active_record().is_some() {
            ui.add_space(20.0);
            self.progress_section(ui);
        }
        ui.add_space(20.0);
        self.activity_log_ui(ui);
    }

    fn header_row(&mut self, ui: &mut egui::Ui) {
        let (net_text, net_color) = match self.network_online {
            Some(true) => ("Network: online", theme::ONLINE),
            Some(false) => ("Network: offline", theme::DANGER),
            None => ("Network: checking...", theme::MUTED),
        };
        let logo = self.logo.clone();
        let version = format!("v{}", self.flags.version);
        let width = self.content_width;
        let row_height = theme::LOGO_SIZE;
        let (rect, _) = ui.allocate_exact_size(egui::vec2(width, row_height), egui::Sense::hover());

        let mut cursor_x = rect.min.x;
        if let Some(logo) = logo {
            ui.painter().image(
                logo.id(),
                egui::Rect::from_min_size(rect.min, egui::vec2(row_height, row_height)),
                egui::Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0)),
                egui::Color32::WHITE,
            );
            cursor_x += row_height + 10.0;
        }

        // Tk sizes are points. At 96 DPI, 24pt is 32px. egui's font size is that pixel size.
        let title_font = egui::FontId::new(32.0, egui::FontFamily::Name("segoe-bold".into()));
        let title = ui.fonts(|fonts| {
            fonts.layout_no_wrap("Media Downloader".to_owned(), title_font, theme::PRIMARY)
        });
        let title_y = rect.min.y + (row_height - title.size().y) * 0.5;
        let title_w = title.size().x;
        let title_h = title.size().y;
        ui.painter()
            .galley(egui::pos2(cursor_x, title_y), title, theme::PRIMARY);
        cursor_x += title_w + 10.0;

        let version_font = egui::FontId::new(13.0, egui::FontFamily::Proportional);
        let version_galley =
            ui.fonts(|fonts| fonts.layout_no_wrap(version, version_font, theme::MUTED));
        let baseline_y = title_y + title_h - version_galley.size().y - 3.0;
        ui.painter().galley(
            egui::pos2(cursor_x, baseline_y),
            version_galley,
            theme::MUTED,
        );

        let net_font = egui::FontId::new(13.0, egui::FontFamily::Name("segoe-bold".into()));
        let net = ui.fonts(|fonts| fonts.layout_no_wrap(net_text.to_owned(), net_font, net_color));
        let net_x = rect.max.x - net.size().x;
        ui.painter()
            .galley(egui::pos2(net_x, baseline_y), net, net_color);
    }

    fn url_section(&mut self, ui: &mut egui::Ui) {
        let mut change_folder = false;
        let path_text = self.output.root.display().to_string();
        let width = self.content_width;

        ui.label(
            egui::RichText::new("Enter Media URL:")
                .size(16.0)
                .font(egui::FontId::new(
                    16.0,
                    egui::FontFamily::Name("segoe-bold".into()),
                ))
                .color(theme::TEXT),
        );
        ui.add_space(5.0);
        let url_id = egui::Id::new("media-url");
        let focused = ui.memory(|memory| memory.has_focus(url_id));
        let entry_fill = if focused {
            egui::Color32::WHITE
        } else {
            theme::LIGHT_GRAY
        };
        let response = egui::Frame::new()
            .fill(entry_fill)
            .inner_margin(egui::Margin::symmetric(8, 8))
            .show(ui, |ui| {
                ui.add(
                    egui::TextEdit::singleline(&mut self.site_url)
                        .id(url_id)
                        .frame(false)
                        .desired_width((width - 16.0).max(40.0))
                        .font(egui::FontId::new(13.0, egui::FontFamily::Proportional))
                        .text_color(theme::TEXT),
                )
            })
            .inner;
        if response.lost_focus()
            || (response.changed() && ui.input(|i| i.key_pressed(egui::Key::Enter)))
        {
            self.request_url_preview();
        }

        if !self.site_url.trim().is_empty() {
            ui.add_space(10.0);
            egui::Frame::new()
                .fill(theme::LIGHT_GRAY)
                .stroke(egui::Stroke::new(1.0_f32, theme::BORDER))
                .inner_margin(egui::Margin::same(12))
                .show(ui, |ui| {
                    ui.horizontal(|ui| {
                        let (rect, _) = ui.allocate_exact_size(
                            egui::vec2(URL_PREVIEW_THUMB_SIZE[0], URL_PREVIEW_THUMB_SIZE[1]),
                            egui::Sense::hover(),
                        );
                        let thumb = self.url_preview.as_ref().and_then(|p| p.thumbnail.clone());
                        match thumb {
                            Some(texture) => {
                                let size = texture.size_vec2();
                                let scale = (rect.width() / size.x)
                                    .min(rect.height() / size.y)
                                    .clamp(0.01, 1.0);
                                ui.put(rect, egui::Image::new((texture.id(), size * scale)));
                            }
                            None => {
                                ui.painter().rect_filled(rect, 0.0, theme::LIGHT_GRAY);
                                if self.url_preview_loading {
                                    ui.put(rect, egui::Spinner::new());
                                }
                            }
                        }
                        ui.add_space(8.0);
                        ui.vertical(|ui| {
                            if self.url_preview_loading {
                                ui.label(
                                    egui::RichText::new("Loading preview...")
                                        .size(12.0)
                                        .color(theme::TEXT),
                                );
                            } else if let Some(preview) = &self.url_preview {
                                for line in preview_lines(preview) {
                                    ui.label(
                                        egui::RichText::new(line).size(12.0).color(theme::TEXT),
                                    );
                                }
                            } else {
                                ui.label(
                                    egui::RichText::new(
                                        "Paste or type a supported URL to preview thumbnail and metadata.",
                                    )
                                    .size(12.0)
                                    .color(theme::TEXT),
                                );
                            }
                        });
                    });
                });
        }

        ui.add_space(10.0);
        ui.horizontal(|ui| {
            ui.set_min_width(width);
            ui.label(
                egui::RichText::new("Save to:")
                    .size(13.0)
                    .strong()
                    .color(theme::TEXT),
            );
            ui.add_space(8.0);
            ui.label(
                egui::RichText::new(path_text)
                    .size(12.0)
                    .color(theme::MUTED),
            );
            let button_w = 120.0;
            let used = ui.cursor().min.x - ui.min_rect().min.x;
            ui.add_space((width - used - button_w).max(8.0));
            if theme::soft_button(
                ui,
                "Change Folder",
                theme::LIGHT_GRAY,
                theme::TEXT,
                theme::BORDER,
                egui::vec2(button_w, 28.0),
                true,
            )
            .clicked()
            {
                change_folder = true;
            }
        });

        if change_folder {
            if let Some(path) = rfd::FileDialog::new()
                .set_title("Choose Download Folder")
                .set_directory(&self.output.root)
                .pick_folder()
            {
                self.apply_download_root(path, true);
            }
        }
    }

    fn options_row(&mut self, ui: &mut egui::Ui) {
        let mut playlist_changed = false;
        let mut max_files_committed = false;
        let width = self.content_width;
        ui.horizontal(|ui| {
            ui.set_min_width(width);
            ui.spacing_mut().item_spacing.x = 0.0;
            if playlist_checkbox(ui, &mut self.settings.download_playlist) {
                playlist_changed = true;
            }
            let cluster = 140.0;
            let used = ui.cursor().min.x - ui.min_rect().min.x;
            ui.add_space((width - used - cluster).max(8.0));
            ui.label(
                egui::RichText::new("Max Files:")
                    .size(13.0)
                    .color(theme::TEXT),
            );
            ui.add_space(6.0);
            let enabled = self.settings.download_playlist;
            if ui
                .add_enabled(
                    enabled,
                    egui::TextEdit::singleline(&mut self.settings.max_files).desired_width(52.0),
                )
                .lost_focus()
            {
                max_files_committed = true;
            }
        });
        ui.add_space(8.0);
        ui.label(
            egui::RichText::new(
                "Use Download List for direct file links with queue, resume, history, and broken-link replacement.",
            )
            .size(12.0)
            .color(theme::MUTED),
        );
        if playlist_changed || max_files_committed {
            self.settings.max_files = md_core::settings::sanitize_max_files(
                &serde_json::Value::String(self.settings.max_files.clone()),
            );
            self.save_settings();
        }
    }

    fn action_buttons(&mut self, ui: &mut egui::Ui) {
        let running = self.site.is_running();
        let active = self.downloads.active_record();
        let mut pause_resume: Option<(String, bool)> = None;
        let mut cancel_active = false;
        let mut open_list = false;
        let mut start_video = false;
        let mut start_audio = false;

        let gap = 10.0;
        let button_w = ((self.content_width - gap * 2.0) / 3.0).max(80.0);
        let button_h = theme::BUTTON_HEIGHT;
        ui.horizontal(|ui| {
            if theme::color_button(
                ui,
                "🎬 Download Video",
                theme::PRIMARY,
                theme::ON_ACCENT,
                theme::PRESSED,
                egui::vec2(button_w, button_h),
                !running,
            )
            .clicked()
            {
                start_video = true;
            }
            ui.add_space(gap);
            if theme::color_button(
                ui,
                "🎵 Download Audio",
                theme::PRIMARY,
                theme::ON_ACCENT,
                theme::PRESSED,
                egui::vec2(button_w, button_h),
                !running,
            )
            .clicked()
            {
                start_audio = true;
            }
            ui.add_space(gap);
            if theme::color_button(
                ui,
                "📋 Download List",
                theme::SUCCESS,
                theme::ON_ACCENT,
                theme::PRESSED,
                egui::vec2(button_w, button_h),
                true,
            )
            .clicked()
            {
                open_list = true;
            }
        });

        // Python hides Pause / Cancel until a site or direct download is active.
        let direct_busy = active.is_some();
        if running || direct_busy {
            ui.add_space(10.0);
            ui.horizontal(|ui| {
                if let Some(record) = &active {
                    let (label, pause) = if record.state == "downloading" {
                        ("⏸ Pause Direct", true)
                    } else {
                        ("▶ Resume Direct", false)
                    };
                    if theme::color_button(
                        ui,
                        label,
                        theme::PAUSE,
                        theme::ON_ACCENT,
                        theme::PRESSED,
                        egui::vec2(180.0, button_h),
                        true,
                    )
                    .clicked()
                    {
                        pause_resume = Some((record.id.clone(), pause));
                    }
                }
                if active.is_some() {
                    ui.add_space(10.0);
                }
                if theme::color_button(
                    ui,
                    "✖ Cancel Download",
                    theme::DANGER,
                    theme::ON_ACCENT,
                    theme::PRESSED,
                    egui::vec2(180.0, button_h),
                    true,
                )
                .clicked()
                {
                    cancel_active = true;
                }
            });
        }

        if let Some((id, pause)) = pause_resume {
            if pause {
                self.downloads.pause(&id);
            } else {
                self.downloads.resume(&id);
            }
        }
        if cancel_active {
            if let Some(record) = &active {
                self.downloads.cancel(&record.id);
            }
            if running {
                self.site.cancel();
            }
        }
        if open_list {
            self.open_tool(crate::app::Screen::DownloadList);
        }
        if start_video {
            self.start_site_download(false);
        }
        if start_audio {
            self.start_site_download(true);
        }
    }

    fn progress_section(&mut self, ui: &mut egui::Ui) {
        let width = self.content_width.max(240.0);
        // Python shows only one section: site while yt-dlp runs, otherwise the list.
        if self.site.is_running() {
            let job = self.site.snapshot();
            ui.label(
                egui::RichText::new("Site / Streaming Download Progress")
                    .size(13.0)
                    .font(egui::FontId::new(
                        13.0,
                        egui::FontFamily::Name("segoe-bold".into()),
                    ))
                    .color(theme::TEXT),
            );
            ui.add_space(4.0);
            ui.label(
                egui::RichText::new(if job.progress.message.is_empty() {
                    "Ready to download".to_string()
                } else {
                    job.progress.message.clone()
                })
                .size(13.0)
                .color(theme::TEXT),
            );
            ui.add_space(5.0);
            theme::progress(
                ui,
                (job.progress.percent / 100.0) as f32,
                width,
                theme::PRIMARY,
            );
            if !job.error.is_empty() {
                ui.add_space(4.0);
                ui.colored_label(theme::DANGER, &job.error);
            }
            return;
        }

        let active = self.downloads.active_record();
        ui.label(
            egui::RichText::new("Download List Activity")
                .size(13.0)
                .font(egui::FontId::new(
                    13.0,
                    egui::FontFamily::Name("segoe-bold".into()),
                ))
                .color(theme::TEXT),
        );
        ui.add_space(4.0);
        ui.label(
            egui::RichText::new(match &active {
                Some(record) if !record.last_message.is_empty() => record.last_message.clone(),
                Some(record) => format!("Download list: {}", record.state),
                None => "Download list idle".to_string(),
            })
            .size(13.0)
            .color(theme::TEXT),
        );
        ui.add_space(5.0);
        let percent = active
            .as_ref()
            .map(|record| (record.progress_percent() / 100.0) as f32)
            .unwrap_or(0.0);
        theme::progress(ui, percent, width, theme::SUCCESS);
    }

    fn activity_log_ui(&mut self, ui: &mut egui::Ui) {
        let mut clear = false;
        let width = self.content_width;
        ui.horizontal(|ui| {
            ui.set_min_width(width);
            ui.spacing_mut().item_spacing.x = 0.0;
            ui.label(
                egui::RichText::new("Activity Log:")
                    .size(16.0)
                    .font(egui::FontId::new(
                        16.0,
                        egui::FontFamily::Name("segoe-bold".into()),
                    ))
                    .color(theme::TEXT),
            );
            let clear_w = 72.0;
            let used = ui.cursor().min.x - ui.min_rect().min.x;
            ui.add_space((width - used - clear_w).max(8.0));
            if theme::clickable_text(
                ui,
                "Clear Logs",
                theme::PRIMARY,
                theme::SECONDARY,
                false,
                13.0,
            )
            .clicked()
            {
                clear = true;
            }
        });
        ui.add_space(5.0);
        // The log is the expanding region. Newest line is first, same as Python's insert at 1.0.
        let height = ui.available_height().max(160.0);
        egui::Frame::new()
            .fill(theme::LIGHT_GRAY)
            .inner_margin(egui::Margin::same(10))
            .show(ui, |ui| {
                egui::ScrollArea::vertical()
                    .id_salt("activity-log")
                    .max_height(height)
                    .auto_shrink([false, false])
                    .stick_to_bottom(false)
                    .show(ui, |ui| {
                        ui.set_min_width((width - 20.0).max(40.0));
                        let lines: Vec<String> = self.logger.lines().cloned().collect();
                        for line in lines.iter().rev() {
                            ui.label(
                                egui::RichText::new(line)
                                    .size(13.0)
                                    .monospace()
                                    .color(theme::TEXT),
                            );
                        }
                    });
            });
        if clear {
            self.logger = md_core::Logger::new(self.flags.debug_logging, self.flags.max_log_lines);
            self.note("Activity log cleared");
        }
    }

    fn start_site_download(&mut self, audio_only: bool) {
        // Python `threaded_download`: a direct download blocks a site download.
        if self.downloads.active_record().is_some() {
            self.show_info(
                "Download Busy",
                "A direct download is already active. Pause or cancel it first.",
            );
            return;
        }
        if let Some(error) = self.reject_url(&self.site_url) {
            self.url_prompt = crate::app::UrlPrompt::Main;
            self.url_dialog = Some(crate::widgets::UrlDialog::new(self.site_url.clone(), error));
            return;
        }
        let url = self.site_url.trim().to_string();
        // Python `download_media`: with the playlist box unchecked, a playlist
        // URL triggers `askyesno("Playlist Detected", ...)`; Yes downloads the
        // whole playlist, No falls through to the single-video output path.
        if !self.settings.download_playlist && ytdlp::is_playlist_url(&url) {
            self.show_yes_no(
                "Playlist Detected",
                "This appears to be a playlist URL. Would you like to download the entire playlist?\n\n\
                 If not, only the first video will be downloaded.",
                ConfirmAction::PlaylistDetected {
                    audio_only,
                    url: url.clone(),
                },
            );
            return;
        }
        self.start_site_download_for(audio_only, url, self.settings.download_playlist);
    }

    /// The tail of Python `download_media` once the playlist question is
    /// settled: strip YouTube playlist context for single videos, pick the
    /// output kind and launch yt-dlp.
    pub fn start_site_download_for(&mut self, audio_only: bool, url: String, playlist: bool) {
        let mut url = url;
        if ytdlp::is_youtube_url(&url) && !playlist {
            let normalized = ytdlp::strip_youtube_playlist_context(&url);
            if normalized != url {
                self.note("Removed YouTube playlist context and kept only the selected video.");
            }
            url = normalized;
        }
        let kind = if playlist {
            OutputKind::Playlist
        } else if audio_only {
            OutputKind::Audio
        } else {
            OutputKind::Video
        };
        let max_files: u32 = self.settings.max_files.parse().unwrap_or(100);
        let request = DownloadRequest {
            url,
            output_template: ytdlp::output_template(&self.output.root, kind),
            audio_only,
            video_quality: self.settings.video_quality.clone(),
            audio_quality: self.settings.audio_quality.clone(),
            merge_format: self.settings.format.clone(),
            playlist,
            max_files,
            ffmpeg: self.ffmpeg.as_ref().map(|pair| pair.ffmpeg.clone()),
            js_runtime: ytdlp::detect_js_runtime(),
            cookies_browser: None,
            fallback: false,
        };
        match self.site.start(request) {
            Ok(()) => self.note("Site download started"),
            Err(error) => self.show_error("Download Error", error),
        }
    }
}

/// Tk `ModernCheckbutton`: white box, gray border, light-gray fill when checked.
fn playlist_checkbox(ui: &mut egui::Ui, checked: &mut bool) -> bool {
    let (rect, response) = ui.allocate_exact_size(egui::vec2(16.0, 16.0), egui::Sense::click());
    let mut toggled = false;
    if response.clicked() {
        *checked = !*checked;
        toggled = true;
    }
    ui.painter().rect(
        rect,
        egui::CornerRadius::ZERO,
        if *checked {
            theme::LIGHT_GRAY
        } else {
            egui::Color32::WHITE
        },
        egui::Stroke::new(1.0_f32, egui::Color32::from_rgb(0x9E, 0x9E, 0x9E)),
        egui::StrokeKind::Inside,
    );
    if *checked {
        ui.painter().text(
            rect.center(),
            egui::Align2::CENTER_CENTER,
            "\u{2713}",
            egui::FontId::new(12.0, egui::FontFamily::Proportional),
            theme::TEXT,
        );
    }
    ui.add_space(8.0);
    let label = ui.add(
        egui::Label::new(
            egui::RichText::new("Download Entire Playlist")
                .size(13.0)
                .color(theme::TEXT),
        )
        .sense(egui::Sense::click()),
    );
    if label.clicked() {
        *checked = !*checked;
        toggled = true;
    }
    toggled
}

fn preview_lines(preview: &crate::app::UrlPreview) -> Vec<String> {
    let mut parts = Vec::new();
    if !preview.title.is_empty() {
        parts.push(format!("Title: {}", preview.title));
    }
    if !preview.uploader.is_empty() {
        parts.push(format!("Uploader: {}", preview.uploader));
    }
    if !preview.duration.is_empty() {
        parts.push(format!("Duration: {}", preview.duration));
    }
    if !preview.source.is_empty() {
        parts.push(format!("Source: {}", preview.source));
    }
    if parts.is_empty() {
        parts.push("Preview not available for this URL yet.".into());
    }
    parts
}
