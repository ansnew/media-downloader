//! Media Downloader — egui port of the Python desktop app.
//!
//! Layout mirrors `media_download.py`: a File/Settings/Tools/Help menubar over
//! the flat white main window. Tools open as their own windows. About, FFmpeg,
//! and Update System stay separate dialogs.

mod app;
mod msg;
mod screens;
mod theme;
mod widgets;

use app::{ConfirmAction, MediaApp, Screen, UpdateStatusKind};
use eframe::egui;
use md_core::AppFlags;
use screens::main::{AUDIO_QUALITIES, FORMATS, VIDEO_QUALITIES};
use widgets::{ConfirmDialog, DialogOutcome};

impl eframe::App for MediaApp {
    fn update(&mut self, ctx: &egui::Context, frame: &mut eframe::Frame) {
        self.poll_clipboard(ctx);
        self.ui(ctx, Some(frame));
    }
}

impl MediaApp {
    /// Render one frame. `frame` is `None` in the headless render tests.
    pub fn ui(&mut self, ctx: &egui::Context, frame: Option<&eframe::Frame>) {
        theme::apply_skin(ctx, theme::Skin::Main);
        self.handle_close_request(ctx);
        self.poll(ctx);
        self.schedule_network_check();
        // Python `_sync_tray_icon` runs on every recorder state refresh.
        self.sync_recorder_tray();

        egui::TopBottomPanel::top("menubar")
            .frame(
                egui::Frame::new()
                    .fill(theme::BG)
                    .inner_margin(egui::Margin::symmetric(8, 4)),
            )
            .show(ctx, |ui| {
                self.menu_bar(ui);
                let rect = ui.max_rect();
                let y = rect.bottom();
                ui.painter().line_segment(
                    [egui::pos2(rect.left(), y), egui::pos2(rect.right(), y)],
                    egui::Stroke::new(1.0_f32, theme::BORDER),
                );
            });

        let status = self.status();
        egui::TopBottomPanel::bottom("status")
            .frame(
                egui::Frame::new()
                    .fill(theme::BORDER)
                    .inner_margin(egui::Margin::symmetric(10, 4)),
            )
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    let width = ui.available_width();
                    ui.label(egui::RichText::new(status).size(12.0).color(theme::TEXT));
                    let used = ui.cursor().min.x - ui.min_rect().min.x;
                    ui.add_space((width - used - 110.0).max(8.0));
                    if theme::clickable_text(
                        ui,
                        "ANSNEW TECH.",
                        theme::MUTED,
                        theme::SECONDARY,
                        true,
                        12.0,
                    )
                    .clicked()
                    {
                        let _ = md_core::ytdlp::open_path_in_file_manager(std::path::Path::new(
                            "https://inside.ansnew.com",
                        ));
                    }
                });
            });

        egui::CentralPanel::default()
            .frame(
                egui::Frame::new()
                    .fill(theme::BG)
                    .inner_margin(egui::Margin::same(20)),
            )
            .show(ctx, |ui| {
                // `available_width()` is unbounded inside a vertical ScrollArea, so
                // pin the content width to the panel — otherwise a widget sized from
                // `available_width()` stretches the page past the window.
                let content_width = ui.available_width();
                self.content_width = content_width;
                // The activity log fills the leftover height, so the page itself does not scroll.
                ui.set_min_width(content_width);
                self.main_ui(ui);
            });

        if self.record_state == "recording" {
            if let Some(frame) = frame {
                exclude_from_capture(frame);
            }
        }

        self.render_dialogs(ctx);
        self.render_windows(ctx);
        self.render_tool_viewports(ctx);
    }

    /// The File / Settings / Tools / Help menubar from media_download.py.
    fn menu_bar(&mut self, ui: &mut egui::Ui) {
        egui::menu::bar(ui, |ui| {
            ui.menu_button("File", |ui| {
                if ui.button("Open Folder").clicked() {
                    self.open_download_folder();
                    ui.close_menu();
                }
                if ui.button("Choose Folder").clicked() {
                    if let Some(path) = rfd::FileDialog::new()
                        .set_title("Choose Download Folder")
                        .set_directory(&self.output.root)
                        .pick_folder()
                    {
                        self.apply_download_root(path, true);
                    }
                    ui.close_menu();
                }
                ui.separator();
                let mut auto_start = self.auto_start;
                if ui.checkbox(&mut auto_start, "Auto-start").changed() {
                    self.toggle_auto_start(auto_start);
                }
                ui.separator();
                if ui.button("Exit").clicked() {
                    self.request_quit(ui.ctx());
                }
            });

            ui.menu_button("Settings", |ui| {
                ui.menu_button("Video Quality", |ui| {
                    for (value, label) in VIDEO_QUALITIES {
                        if ui
                            .radio(self.settings.video_quality == value, label)
                            .clicked()
                        {
                            self.settings.video_quality = value.to_string();
                            self.save_settings();
                            ui.close_menu();
                        }
                    }
                });
                ui.menu_button("Audio Quality", |ui| {
                    for (value, label) in AUDIO_QUALITIES {
                        if ui
                            .radio(self.settings.audio_quality == value, label)
                            .clicked()
                        {
                            self.settings.audio_quality = value.to_string();
                            self.save_settings();
                            ui.close_menu();
                        }
                    }
                });
                ui.menu_button("Format", |ui| {
                    for (value, label) in FORMATS {
                        if ui.radio(self.settings.format == value, label).clicked() {
                            self.settings.format = value.to_string();
                            self.save_settings();
                            ui.close_menu();
                        }
                    }
                });
                ui.separator();
                if ui.button("FFmpeg...").clicked() {
                    self.show_ffmpeg_settings = true;
                    ui.close_menu();
                }
                if ui.button("Restore Default Settings").clicked() {
                    self.confirm_reset_settings();
                    ui.close_menu();
                }
            });

            ui.menu_button("Tools", |ui| {
                for (label, accelerator, screen) in [
                    ("Video Converter", "Ctrl+Shift+V", Screen::Converter),
                    ("BG Remover", "Ctrl+Shift+B", Screen::Remover),
                    ("YScreenshot", "Ctrl+Shift+Y", Screen::Screenshot),
                    ("YScreenRecorder", "Ctrl+Shift+R", Screen::Recorder),
                ] {
                    if ui.button(format!("{label}   {accelerator}")).clicked() {
                        self.open_tool(screen);
                        ui.close_menu();
                    }
                }
                ui.separator();
                if ui.button("Anika   Ctrl+Shift+A").clicked() {
                    self.launch_anika();
                    ui.close_menu();
                }
            });

            ui.menu_button("Help", |ui| {
                if ui.button("About Us").clicked() {
                    self.show_about = true;
                    ui.close_menu();
                }
                if ui.button("Check for Updates").clicked() {
                    self.open_update_system(true);
                    ui.close_menu();
                }
                ui.separator();
                if ui.button("Report Issue").clicked() {
                    let _ = md_core::update::open_in_browser(
                        "https://github.com/needyamin/media-downloader/issues",
                    );
                    ui.close_menu();
                }
            });
        });
    }

    /// Python Toplevels. Closing one returns focus to the main downloader.
    fn render_tool_viewports(&mut self, ctx: &egui::Context) {
        let recorder_hud = self.record_state == "recording" || self.record_state == "paused";
        let tools = [
            (
                "md-download-list",
                "Download List",
                [1160.0, 700.0],
                [980.0, 560.0],
                false,
                theme::Skin::Main,
                self.show_download_list,
            ),
            (
                "md-converter",
                "Video Converter",
                [500.0, 560.0],
                [500.0, 560.0],
                false,
                theme::Skin::Converter,
                self.show_converter,
            ),
            (
                "md-remover",
                "Background Remover",
                [920.0, 680.0],
                [760.0, 560.0],
                false,
                theme::Skin::Remover,
                self.show_remover,
            ),
            (
                "md-screenshot",
                "YScreenshot",
                [1280.0, 800.0],
                [640.0, 480.0],
                true,
                theme::Skin::Screenshot,
                self.show_screenshot,
            ),
            (
                "md-recorder",
                "YScreenRecorder",
                if recorder_hud {
                    [560.0, 84.0]
                } else {
                    [1280.0, 800.0]
                },
                if recorder_hud {
                    [420.0, 64.0]
                } else {
                    [640.0, 480.0]
                },
                !recorder_hud,
                theme::Skin::Recorder,
                self.show_recorder,
            ),
        ];
        let mut closed: Option<theme::Skin> = None;
        for (id, title, size, min_size, fullscreen, skin, open) in tools {
            if !open {
                continue;
            }
            let mut close = false;
            let mut builder = egui::ViewportBuilder::default().with_title(title);
            if fullscreen {
                // Python spans the whole virtual desktop, so a second monitor is
                // part of the capture instead of being silently cropped away.
                match (skin, self.shot_virtual) {
                    (theme::Skin::Screenshot, Some(rect)) => {
                        builder = builder
                            .with_decorations(false)
                            .with_position(rect.min)
                            .with_inner_size([rect.width(), rect.height()]);
                    }
                    _ => {
                        builder = builder
                            .with_fullscreen(true)
                            .with_decorations(false)
                            .with_inner_size([1920.0, 1080.0]);
                    }
                }
            } else {
                builder = builder.with_inner_size(size).with_min_inner_size(min_size);
            }
            if matches!(skin, theme::Skin::Screenshot | theme::Skin::Recorder) {
                builder = builder.with_always_on_top();
            }
            if let Some(icon) = theme::window_icon_arc() {
                builder = builder.with_icon(icon);
            }
            let fill = skin_fill(skin);
            ctx.show_viewport_immediate(
                egui::ViewportId::from_hash_of(id),
                builder,
                |ctx, _class| {
                    theme::apply_skin(ctx, skin);
                    if ctx.input(|input| input.viewport().close_requested()) {
                        close = true;
                    }
                    let overlay = fullscreen
                        && matches!(skin, theme::Skin::Screenshot | theme::Skin::Recorder);
                    let margin = if overlay {
                        0
                    } else if matches!(skin, theme::Skin::Recorder) {
                        6
                    } else if fullscreen {
                        8
                    } else {
                        14
                    };
                    egui::CentralPanel::default()
                        .frame(
                            egui::Frame::new()
                                .fill(fill)
                                .inner_margin(egui::Margin::same(margin)),
                        )
                        .show(ctx, |ui| {
                            let width = ui.available_width();
                            if width.is_finite() {
                                self.content_width = width;
                            }
                            match skin {
                                theme::Skin::Main => self.download_list_ui(ui),
                                theme::Skin::Converter => self.converter_ui(ui),
                                theme::Skin::Remover => self.remover_ui(ui),
                                theme::Skin::Screenshot => self.screenshot_ui(ui),
                                theme::Skin::Recorder => self.recorder_ui(ui),
                            }
                        });
                },
            );
            if close {
                closed = Some(skin);
            }
        }
        if let Some(skin) = closed {
            // Python asks "Yes = Finish & Save / No = Discard / Cancel = keep
            // open" before closing a live recording, so a close never throws
            // the captured video away.
            if skin == theme::Skin::Recorder && self.record_state != "idle" {
                self.record_close_confirm = true;
            } else {
                match skin {
                    theme::Skin::Main => self.show_download_list = false,
                    theme::Skin::Converter => {
                        // Python's `on_close`: "Conversion in progress. Stop
                        // and close?" — No keeps the window open.
                        if self.convert_running {
                            self.confirm_dialog = Some(ConfirmDialog {
                                title: "Exit".into(),
                                message: "Conversion in progress. Stop and close?".into(),
                                with_cancel: false,
                            });
                            self.confirm_action = Some(ConfirmAction::CloseConverter);
                            self.confirm_has_cancel = false;
                        } else {
                            self.show_converter = false;
                        }
                    }
                    theme::Skin::Remover => self.show_remover = false,
                    theme::Skin::Screenshot => self.show_screenshot = false,
                    theme::Skin::Recorder => self.show_recorder = false,
                }
            }
        }
        if self.record_close_confirm {
            self.record_close_dialog(ctx);
        }
    }

    /// Python's three-way close prompt for a live recording.
    fn record_close_dialog(&mut self, ctx: &egui::Context) {
        let mut save = false;
        let mut discard = false;
        let mut keep = false;
        egui::Window::new("Recording in progress")
            .collapsible(false)
            .resizable(false)
            .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
            .show(ctx, |ui| {
                ui.set_min_width(320.0);
                ui.label("A recording is in progress. What should happen to it?");
                ui.add_space(12.0);
                ui.horizontal(|ui| {
                    if ui
                        .add(crate::theme::primary_button("Finish & Save"))
                        .clicked()
                    {
                        save = true;
                    }
                    if ui.add(crate::theme::ghost_button("Discard")).clicked() {
                        discard = true;
                    }
                    if ui
                        .add(crate::theme::ghost_button("Keep Recording"))
                        .clicked()
                    {
                        keep = true;
                    }
                });
            });
        if save {
            self.finish_recording();
            self.show_recorder = false;
        }
        if discard {
            self.discard_recording();
            self.show_recorder = false;
        }
        if keep {
            self.record_close_confirm = false;
        }
    }

    /// The separate windows Python opens as Toplevels.
    fn render_windows(&mut self, ctx: &egui::Context) {
        if self.show_about {
            self.about_window(ctx);
        }
        if self.show_ffmpeg_settings {
            self.ffmpeg_settings_window(ctx);
        }
        if self.show_update_system {
            self.update_system_window(ctx);
        }
    }

    fn about_window(&mut self, ctx: &egui::Context) {
        let mut open = self.show_about;
        let mut close = false;
        let mut visit = false;
        let version = self.flags.version.clone();
        let logo = self.logo.clone();
        egui::Window::new("About Us")
            .open(&mut open)
            .collapsible(false)
            .resizable(true)
            .default_size([780.0, 560.0])
            .min_width(700.0)
            .min_height(500.0)
            .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
            .show(ctx, |ui| {
                ui.horizontal(|ui| {
                    if let Some(logo) = logo {
                        ui.add(egui::Image::new((logo.id(), egui::vec2(72.0, 72.0))));
                    }
                    ui.vertical(|ui| {
                        ui.label(
                            egui::RichText::new("Md. Yamin Hossain")
                                .size(21.0)
                                .strong()
                                .color(theme::TEXT),
                        );
                        ui.label(
                            egui::RichText::new("Sr. Software Engineer")
                                .size(14.0)
                                .color(theme::SECONDARY),
                        );
                        ui.label(
                            egui::RichText::new("Dhaka, Bangladesh")
                                .size(13.0)
                                .color(theme::MUTED),
                        );
                        ui.add_space(6.0);
                        ui.label(
                            egui::RichText::new(
                                "Software Engineer focused on scalable systems, infrastructure \
                                 automation, and intuitive user experiences.",
                            )
                            .size(13.0)
                            .color(theme::TEXT),
                        );
                        ui.label(
                            egui::RichText::new(format!("Media Downloader v{version}"))
                                .size(12.0)
                                .color(theme::MUTED),
                        );
                    });
                });
                ui.add_space(8.0);
                ui.separator();
                ui.add_space(8.0);
                ui.label(
                    egui::RichText::new("Profile Links")
                        .size(16.0)
                        .strong()
                        .color(theme::TEXT),
                );
                for (label, url) in [
                    ("GitHub", "https://github.com/needyamin"),
                    ("Website", "https://needyamin.github.io"),
                    ("ORCID", "https://orcid.org/0009-0009-1184-6005"),
                    ("Facebook", "https://facebook.com/needyaminofficial"),
                ] {
                    ui.horizontal(|ui| {
                        ui.label(
                            egui::RichText::new(format!("{label}:"))
                                .strong()
                                .color(theme::TEXT),
                        );
                        if ui
                            .link(egui::RichText::new(url).color(theme::PRIMARY))
                            .clicked()
                        {
                            let _ = md_core::ytdlp::open_path_in_file_manager(
                                std::path::Path::new(url),
                            );
                        }
                    });
                }
                ui.add_space(10.0);
                ui.label(
                    egui::RichText::new(
                        "Media Downloader is created and maintained by Md. Yamin Hossain. \
                         This open-source desktop app focuses on simple media tools with a clean user experience.",
                    )
                    .size(13.0)
                    .color(theme::TEXT),
                );
                ui.add_space(12.0);
                ui.horizontal(|ui| {
                    let width = (ui.available_width() - 8.0).max(120.0);
                    if theme::color_button(
                        ui,
                        "Visit GitHub",
                        theme::PRIMARY,
                        theme::ON_ACCENT,
                        theme::SECONDARY,
                        egui::vec2(140.0, 34.0),
                        true,
                    )
                    .clicked()
                    {
                        visit = true;
                    }
                    ui.add_space((width - 280.0).max(8.0));
                    if ui.add(theme::ghost_button("Close")).clicked() {
                        close = true;
                    }
                });
            });
        if visit {
            let _ = md_core::ytdlp::open_path_in_file_manager(std::path::Path::new(
                "https://github.com/needyamin",
            ));
        }
        if !open || close {
            self.show_about = false;
        }
    }

    fn ffmpeg_settings_window(&mut self, ctx: &egui::Context) {
        let mut open = self.show_ffmpeg_settings;
        let mut close = false;
        let mut save = false;
        let mut clear = false;
        let mut browse_ffmpeg = false;
        let mut browse_ffprobe = false;
        let using = match &self.ffmpeg {
            Some(pair) => pair.ffmpeg.display().to_string(),
            None => "FFmpeg not found yet".to_string(),
        };
        let found = self.ffmpeg.is_some();
        egui::Window::new("FFmpeg")
            .open(&mut open)
            .collapsible(false)
            .resizable(false)
            .default_width(460.0)
            .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
            .show(ctx, |ui| {
                ui.label(
                    egui::RichText::new("FFmpeg")
                        .size(18.0)
                        .strong()
                        .color(theme::TEXT),
                );
                ui.label(
                    egui::RichText::new(if found { "Ready" } else { "Not found" })
                        .size(12.0)
                        .color(if found { theme::SUCCESS } else { theme::DANGER }),
                );
                ui.add_space(6.0);
                egui::Frame::new()
                    .fill(theme::LIGHT_GRAY)
                    .inner_margin(egui::Margin::symmetric(8, 6))
                    .show(ui, |ui| {
                        ui.label(egui::RichText::new(&using).size(12.0).color(theme::TEXT));
                    });
                ui.add_space(8.0);
                ui.label(egui::RichText::new("ffmpeg").size(12.0).color(theme::MUTED));
                ui.horizontal(|ui| {
                    ui.add(
                        egui::TextEdit::singleline(&mut self.ffmpeg_custom_ffmpeg)
                            .desired_width(280.0),
                    );
                    if ui.add(theme::primary_button("Change path")).clicked() {
                        browse_ffmpeg = true;
                    }
                });
                ui.label(
                    egui::RichText::new("ffprobe")
                        .size(12.0)
                        .color(theme::MUTED),
                );
                ui.horizontal(|ui| {
                    ui.add(
                        egui::TextEdit::singleline(&mut self.ffmpeg_custom_ffprobe)
                            .desired_width(280.0),
                    );
                    if ui.add(theme::ghost_button("Browse")).clicked() {
                        browse_ffprobe = true;
                    }
                });
                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    if ui.add(theme::primary_button("Save")).clicked() {
                        save = true;
                    }
                    if ui.add(theme::ghost_button("Restore default")).clicked() {
                        clear = true;
                    }
                });
                ui.add_space(10.0);
                ui.label(
                    egui::RichText::new("Install if needed")
                        .size(13.0)
                        .strong()
                        .color(theme::TEXT),
                );
                ui.label(
                    egui::RichText::new(md_core::ffmpeg::install_help())
                        .size(12.0)
                        .color(theme::MUTED),
                );
                ui.add_space(8.0);
                if ui.add(theme::ghost_button("Close")).clicked() {
                    close = true;
                }
            });
        if browse_ffmpeg {
            if let Some(path) = rfd::FileDialog::new().pick_file() {
                self.ffmpeg_custom_ffmpeg = path.display().to_string();
            }
        }
        if browse_ffprobe {
            if let Some(path) = rfd::FileDialog::new().pick_file() {
                self.ffmpeg_custom_ffprobe = path.display().to_string();
            }
        }
        if save {
            self.save_custom_ffmpeg_paths();
        }
        if clear {
            self.ffmpeg_custom_ffmpeg.clear();
            self.ffmpeg_custom_ffprobe.clear();
            md_core::ffmpeg::clear_custom_ffmpeg_paths();
            self.note("Cleared custom FFmpeg paths");
        }
        if !open || close {
            self.show_ffmpeg_settings = false;
        }
    }

    fn update_system_window(&mut self, ctx: &egui::Context) {
        let mut open = self.show_update_system;
        let mut close = false;
        let mut install = false;
        let mut recheck = false;
        let mut open_release = false;
        let release_info = self.update_state.release_info.clone();
        let status_text = self.update_state.status_text.clone();
        let note_text = self.update_state.note_text.clone();
        let status_kind = self.update_state.status_kind;
        let apply_enabled = self.update_state.apply_enabled;
        let last_check = self.update_state.last_check_label.clone();
        let latest = if self.update_state.latest_label.is_empty() {
            "Checking…".to_string()
        } else {
            self.update_state.latest_label.clone()
        };
        let dep_active = self.update_state.dep_job_active;
        let dep_title = self.update_state.dep_title.clone();
        let dep_message = self.update_state.dep_message.clone();
        let dep_percent = self.update_state.dep_percent;
        let dep_indeterminate = self.update_state.dep_indeterminate;
        let version = self.flags.version.clone();
        let release_url = release_info
            .as_ref()
            .map(|info| info.release_url.clone())
            .unwrap_or_default();
        let fallback_url = format!(
            "https://github.com/{}/releases/latest",
            self.flags.github_repo
        );
        egui::Window::new("Update System")
            .open(&mut open)
            .collapsible(false)
            .resizable(true)
            .default_size([520.0, 420.0])
            .min_width(480.0)
            .min_height(380.0)
            .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
            .show(ctx, |ui| {
                ui.set_min_width(470.0);
                ui.label(
                    egui::RichText::new("Update System")
                        .size(18.0)
                        .strong()
                        .color(theme::TEXT),
                );
                ui.label(
                    egui::RichText::new(
                        "Checks GitHub in the background. The app stays usable while an update downloads.",
                    )
                    .size(12.0)
                    .color(theme::MUTED),
                );
                ui.add_space(10.0);
                egui::Frame::new()
                    .fill(theme::LIGHT_GRAY)
                    .stroke(egui::Stroke::new(1.0_f32, theme::BORDER))
                    .inner_margin(egui::Margin::same(10))
                    .show(ui, |ui| {
                        egui::Grid::new("update_system_rows")
                            .num_columns(2)
                            .spacing([16.0, 4.0])
                            .show(ui, |ui| {
                                for (label, value) in [
                                    ("Current version", format!("v{version}")),
                                    ("Latest version", latest.clone()),
                                    ("Runtime", "Installed app".to_string()),
                                    ("Last check", last_check.clone()),
                                ] {
                                    ui.label(
                                        egui::RichText::new(label)
                                            .size(12.0)
                                            .strong()
                                            .color(theme::TEXT),
                                    );
                                    ui.label(
                                        egui::RichText::new(value).size(12.0).color(theme::TEXT),
                                    );
                                    ui.end_row();
                                }
                            });
                    });
                ui.add_space(12.0);
                let status_color = match status_kind {
                    UpdateStatusKind::Primary => theme::PRIMARY,
                    UpdateStatusKind::Success => theme::SUCCESS,
                    UpdateStatusKind::Error => theme::DANGER,
                };
                ui.label(
                    egui::RichText::new(&status_text)
                        .size(13.0)
                        .strong()
                        .color(status_color),
                );
                if !note_text.is_empty() {
                    ui.label(
                        egui::RichText::new(&note_text).size(12.0).color(theme::MUTED),
                    );
                }
                if dep_active {
                    ui.add_space(10.0);
                    ui.horizontal(|ui| {
                        ui.label(
                            egui::RichText::new(&dep_title)
                                .size(13.0)
                                .strong()
                                .color(theme::TEXT),
                        );
                        ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                            let percent = if dep_indeterminate {
                                "…".to_string()
                            } else {
                                dep_percent
                                    .map(|value| format!("{value:.0}%"))
                                    .unwrap_or_default()
                            };
                            if !percent.is_empty() {
                                ui.label(
                                    egui::RichText::new(percent)
                                        .size(13.0)
                                        .strong()
                                        .color(theme::TEXT),
                                );
                            }
                        });
                    });
                    let bar = if dep_indeterminate {
                        egui::ProgressBar::new(0.0).animate(true)
                    } else {
                        egui::ProgressBar::new(
                            ((dep_percent.unwrap_or(0.0) / 100.0).clamp(0.0, 1.0)) as f32,
                        )
                    };
                    ui.add_sized([ui.available_width(), 12.0], bar);
                    if !dep_message.is_empty() {
                        ui.label(
                            egui::RichText::new(&dep_message)
                                .size(12.0)
                                .color(theme::MUTED),
                        );
                    }
                }
                ui.add_space(14.0);
                ui.horizontal(|ui| {
                    if ui
                        .add_enabled(apply_enabled, theme::primary_button("Install Update"))
                        .clicked()
                    {
                        install = true;
                    }
                    if ui.add(theme::ghost_button("Check Again")).clicked() {
                        recheck = true;
                    }
                    if ui.add(theme::ghost_button("Open Release")).clicked() {
                        open_release = true;
                    }
                    ui.with_layout(egui::Layout::right_to_left(egui::Align::Center), |ui| {
                        if ui.add(theme::ghost_button("Close")).clicked() {
                            close = true;
                        }
                    });
                });
            });
        if install {
            self.apply_available_update(true);
        }
        if recheck {
            self.start_app_update_check(true);
        }
        if open_release {
            let url = if release_url.is_empty() {
                fallback_url
            } else {
                release_url
            };
            let _ = md_core::update::open_in_browser(&url);
        }
        if !open || close {
            self.show_update_system = false;
        }
    }

    fn render_dialogs(&mut self, ctx: &egui::Context) {
        if let Some(message) = self.loading.clone() {
            widgets::loading_overlay(ctx, &message);
        }

        let mut close_error = false;
        if let Some(dialog) = self.error_dialog.as_mut() {
            if !dialog.show(ctx) {
                close_error = true;
            }
        }
        if close_error {
            self.error_dialog = None;
        }

        let mut url_outcome: Option<DialogOutcome<String>> = None;
        if let Some(dialog) = self.url_dialog.as_mut() {
            match dialog.show(ctx) {
                DialogOutcome::Open => {}
                other => url_outcome = Some(other),
            }
        }
        if let Some(outcome) = url_outcome {
            match outcome {
                DialogOutcome::Accepted(text) => match self.url_prompt.clone() {
                    crate::app::UrlPrompt::Main => self.site_url = text,
                    crate::app::UrlPrompt::Direct => {
                        self.direct_url = text;
                        self.queue_direct();
                    }
                    crate::app::UrlPrompt::Replace(id) => {
                        self.apply_replace(&id, text);
                    }
                },
                DialogOutcome::Closed => {}
                DialogOutcome::Open => {}
            }
            self.url_dialog = None;
            self.url_prompt = crate::app::UrlPrompt::Main;
        }

        if let Some((title, message)) = self.notice.clone() {
            let mut open = true;
            egui::Window::new(title)
                .collapsible(false)
                .resizable(false)
                .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
                .show(ctx, |ui| {
                    ui.set_min_width(280.0);
                    ui.label(message);
                    ui.add_space(12.0);
                    if ui.add(crate::theme::primary_button("OK")).clicked() {
                        open = false;
                    }
                });
            if !open {
                self.notice = None;
            }
        }

        let mut confirm_outcome: Option<DialogOutcome<bool>> = None;
        if let Some(dialog) = self.confirm_dialog.as_mut() {
            dialog.with_cancel = self.confirm_has_cancel;
            match dialog.show(ctx) {
                DialogOutcome::Open => {}
                other => confirm_outcome = Some(other),
            }
        }
        if let Some(outcome) = confirm_outcome {
            self.confirm_dialog = None;
            self.confirm_has_cancel = false;
            let Some(action) = self.confirm_action.take() else {
                return;
            };
            let DialogOutcome::Accepted(delete_files) = outcome else {
                // Cancel / dismissed: leave everything as it was.
                return;
            };
            match action {
                ConfirmAction::PlaylistDetected { audio_only, url } => {
                    // Python: "If not, only the first video will be downloaded."
                    self.start_site_download_for(audio_only, url, false);
                }
                ConfirmAction::ResetSettings => self.reset_settings(),
                ConfirmAction::CreateConvertOutputDir => {
                    let dir = self.convert_output_dir.clone();
                    if let Err(error) = std::fs::create_dir_all(&dir) {
                        self.note(format!("Could not create output folder: {error}"));
                    } else {
                        self.start_convert_queue();
                    }
                }
                ConfirmAction::CloseConverter => {
                    self.stop_convert_queue();
                    self.show_converter = false;
                }
                ConfirmAction::DeleteDownloadRecord { id, .. } => {
                    let found = self.downloads.delete(&id, delete_files);
                    if !found {
                        self.note("Could not delete the download record");
                    }
                    self.selected_download = None;
                }
                ConfirmAction::ClearFinishedDownloads { .. } => {
                    let removed = self.downloads.clear_finished(delete_files);
                    if removed > 0 {
                        self.note(format!(
                            "Cleared {removed} direct download history item(s)."
                        ));
                    }
                }
                ConfirmAction::DeleteModels => self.delete_models(),
            }
        }
    }
}

fn skin_fill(skin: theme::Skin) -> egui::Color32 {
    match skin {
        theme::Skin::Main => theme::BG,
        theme::Skin::Converter => theme::converter::BG,
        theme::Skin::Remover => theme::remover::BG,
        theme::Skin::Screenshot => theme::screenshot::HUD_BG,
        theme::Skin::Recorder => theme::recorder::PANEL,
    }
}

fn exclude_from_capture(frame: &eframe::Frame) {
    #[cfg(windows)]
    {
        use raw_window_handle::{HasWindowHandle, RawWindowHandle};
        let Ok(handle) = frame.window_handle() else {
            return;
        };
        let RawWindowHandle::Win32(win) = handle.as_raw() else {
            return;
        };
        unsafe {
            windows_sys::Win32::UI::WindowsAndMessaging::SetWindowDisplayAffinity(
                win.hwnd.get() as _,
                WDA_EXCLUDEFROMCAPTURE,
            );
        }
    }
    #[cfg(not(windows))]
    {
        let _ = frame;
    }
}

#[cfg(windows)]
const WDA_EXCLUDEFROMCAPTURE: u32 = 0x0000_0011;

fn main() -> eframe::Result {
    let data_dir = md_core::ensure_user_data_dir().unwrap_or_else(|_| md_core::user_data_dir());
    println!("Media Downloader data directory: {}", data_dir.display());

    if std::env::args().any(|arg| arg == "--check") {
        let flags = AppFlags::load();
        let settings = md_core::settings::load();
        println!("version {}", flags.version);
        println!("project {}", md_core::project_root().display());
        println!("download_root {}", settings.download_root.display());
        println!("video_quality {}", settings.video_quality);
        println!("audio_quality {}", settings.audio_quality);
        println!("format {}", settings.format);
        println!("max_files {}", settings.max_files);
        return Ok(());
    }

    // QA aid: parse a settings.json at a given path and print the normalized
    // values, so the Python oracle and the Rust port can be compared directly.
    let mut args = std::env::args().skip(1);
    while let Some(arg) = args.next() {
        if arg == "--dump-settings" {
            if let Some(path) = args.next() {
                let settings = md_core::settings::load_from(std::path::Path::new(&path));
                println!("download_root={}", settings.download_root.display());
                println!("video_quality={}", settings.video_quality);
                println!("audio_quality={}", settings.audio_quality);
                println!("format={}", settings.format);
                println!("download_playlist={}", settings.download_playlist);
                println!("max_files={}", settings.max_files);
            }
            return Ok(());
        }
        if arg == "--check-url" {
            if let Some(url) = args.next() {
                let flags = AppFlags::load();
                let domains =
                    md_core::url_policy::compute_disabled_domains(&flags.disabled_domains);
                match md_core::url_policy::blocked_domain(&url, &domains) {
                    Some(domain) => println!("blocked={domain}"),
                    None => println!("blocked="),
                }
            }
            return Ok(());
        }
    }

    let mut options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([880.0, 840.0])
            .with_min_inner_size([760.0, 740.0])
            .with_title("Media Downloader"),
        ..Default::default()
    };
    if let Some(icon) = theme::window_icon() {
        options.viewport = options.viewport.with_icon(std::sync::Arc::new(icon));
    }
    eframe::run_native(
        "Media Downloader",
        options,
        Box::new(|cc| Ok(Box::new(MediaApp::new(cc)))),
    )
}

#[cfg(test)]
mod render_tests {
    use super::*;

    fn render_full(screen: Screen) -> (usize, Vec<String>, Vec<(String, egui::Rect)>) {
        render_case(screen, false)
    }

    fn render_case(
        screen: Screen,
        shot_selected: bool,
    ) -> (usize, Vec<String>, Vec<(String, egui::Rect)>) {
        let ctx = egui::Context::default();
        let mut app = MediaApp::headless(&ctx);
        if shot_selected {
            app.selection = Some(egui::Rect::from_min_max(
                egui::pos2(40.0, 40.0),
                egui::pos2(320.0, 200.0),
            ));
        }
        // Tall virtual window so the whole scrollable page is rendered in one
        // frame (egui culls anything below the viewport); width stays realistic
        // so the horizontal-overflow check is meaningful.
        let screen_rect =
            egui::Rect::from_min_size(egui::pos2(0.0, 0.0), egui::vec2(1000.0, 1800.0));
        let input = egui::RawInput {
            screen_rect: Some(screen_rect),
            ..Default::default()
        };
        let output = ctx.run(input, |ctx| {
            if screen == Screen::Main {
                app.ui(ctx, None);
                return;
            }
            // Tool windows are immediate viewports in the running app. The
            // headless check draws the same body into this context so the
            // Python labels can be asserted without a second OS window.
            let skin = match screen {
                Screen::Converter => theme::Skin::Converter,
                Screen::Remover => theme::Skin::Remover,
                Screen::Screenshot => theme::Skin::Screenshot,
                Screen::Recorder => theme::Skin::Recorder,
                Screen::DownloadList | Screen::Main => theme::Skin::Main,
            };
            theme::apply_skin(ctx, skin);
            egui::CentralPanel::default()
                .frame(
                    egui::Frame::new()
                        .fill(skin_fill(skin))
                        .inner_margin(egui::Margin::same(14)),
                )
                .show(ctx, |ui| {
                    app.content_width = 960.0;
                    match screen {
                        Screen::DownloadList => app.download_list_ui(ui),
                        Screen::Converter => app.converter_ui(ui),
                        Screen::Remover => app.remover_ui(ui),
                        Screen::Screenshot => app.screenshot_ui(ui),
                        Screen::Recorder => app.recorder_ui(ui),
                        Screen::Main => {}
                    }
                });
        });

        let mut shapes = 0usize;
        let mut texts = Vec::new();
        let mut rects = Vec::new();
        for clipped in &output.shapes {
            collect(&clipped.shape, &mut shapes, &mut texts, &mut rects);
        }
        (shapes, texts, rects)
    }

    fn render(screen: Screen) -> (usize, Vec<String>) {
        let (shapes, texts, _) = render_full(screen);
        (shapes, texts)
    }

    fn collect(
        shape: &egui::Shape,
        shapes: &mut usize,
        texts: &mut Vec<String>,
        rects: &mut Vec<(String, egui::Rect)>,
    ) {
        *shapes += 1;
        match shape {
            egui::Shape::Text(text) => {
                let value = text.galley.text().to_owned();
                rects.push((
                    value.clone(),
                    egui::Rect::from_min_size(text.pos, text.galley.size()),
                ));
                texts.push(value);
            }
            egui::Shape::Vec(inner) => {
                for shape in inner {
                    collect(shape, shapes, texts, rects);
                }
            }
            _ => {}
        }
    }

    fn assert_screen(screen: Screen, expected: &[&str]) {
        let (shapes, texts) = render(screen);
        assert!(shapes > 20, "{screen:?} drew only {shapes} shapes");
        let joined = texts.join("\n");
        for needle in expected {
            assert!(
                joined.contains(needle),
                "{screen:?} is missing the label {needle:?}.\nDrew:\n{joined}"
            );
        }
    }

    /// The main window must match media_download.py's layout.
    #[test]
    fn main_window_matches_python_layout() {
        assert_screen(
            Screen::Main,
            &[
                "Media Downloader",
                "Network:",
                "Enter Media URL:",
                "Save to:",
                "Change Folder",
                "Download Entire Playlist",
                "Max Files:",
                "Download Video",
                "Download Audio",
                "Download List",
                "Use Download List for direct file links",
                "Activity Log:",
                "Clear Logs",
                "ANSNEW TECH.",
            ],
        );
    }

    #[test]
    fn menubar_has_python_menus() {
        let (_, texts) = render(Screen::Main);
        let joined = texts.join("\n");
        for menu in ["File", "Settings", "Tools", "Help"] {
            assert!(joined.contains(menu), "menubar is missing {menu}");
        }
    }

    /// The Update System window must mirror `open_update_system`'s layout.
    #[test]
    fn update_system_window_matches_python_layout() {
        let ctx = egui::Context::default();
        let mut app = MediaApp::headless(&ctx);
        app.show_update_system = true;
        app.update_state.status_text = "Checking for updates…".into();
        let input = egui::RawInput {
            screen_rect: Some(egui::Rect::from_min_size(
                egui::pos2(0.0, 0.0),
                egui::vec2(1000.0, 900.0),
            )),
            ..Default::default()
        };
        // Two frames: a fresh egui context spends the first pass on init and
        // emits the window shapes on the second.
        // Warm-up frame (a fresh egui context emits shapes on the second pass).
        let _ = ctx.run(input.clone(), |ctx| {
            app.ui(ctx, None);
        });
        let output = ctx.run(input, |ctx| {
            app.ui(ctx, None);
        });
        let mut shapes = 0usize;
        let mut texts = Vec::new();
        let mut rects = Vec::new();
        for clipped in &output.shapes {
            collect(&clipped.shape, &mut shapes, &mut texts, &mut rects);
        }
        let joined = texts.join("\n");
        for needle in [
            "Update System",
            "Checks GitHub in the background. The app stays usable while an update downloads.",
            "Current version",
            "Latest version",
            "Runtime",
            "Installed app",
            "Last check",
            "Checking…",
            "Checking for updates…",
            "Install Update",
            "Check Again",
            "Open Release",
            "Close",
        ] {
            assert!(
                joined.contains(needle),
                "Update System window is missing {needle:?}.\nDrew:\n{joined}"
            );
        }
    }

    #[test]
    fn download_list_draws_columns() {
        assert_screen(
            Screen::DownloadList,
            &[
                "Download List",
                "IDM-style queue",
                "Add Current URL",
                "Add URL",
                "Clear Done",
                "Status",
                "Name",
                "Progress",
                "Size",
                "Updated",
            ],
        );
    }

    #[test]
    fn tool_screens_draw_their_controls() {
        assert_screen(
            Screen::Converter,
            &[
                "Video Converter",
                "Add",
                "Remove",
                "Clear done",
                "Convert",
                "Stop",
            ],
        );
        assert_screen(
            Screen::Remover,
            &[
                "Background Remover",
                "Open",
                "Paste",
                "Save PNG",
                "Model",
                "Refine edges",
                "Delete models",
            ],
        );
        let (_, idle_texts, _) = render_case(Screen::Screenshot, false);
        let idle = idle_texts.join("\n");
        assert!(
            idle.contains("YScreenshot: drag to select an area"),
            "idle screenshot is missing the hint.\nDrew:\n{idle}"
        );
        assert!(
            idle.contains("Use the side tools and bottom actions after selecting."),
            "idle screenshot is missing the second hint line.\nDrew:\n{idle}"
        );
        let (shapes, texts, rects) = render_case(Screen::Screenshot, true);
        assert!(shapes > 20, "selected screenshot drew only {shapes} shapes");
        let joined = texts.join("\n");
        for needle in ["Pen", "Mark", "Save", "Copy", "Undo", "Reset"] {
            assert!(
                joined.contains(needle),
                "selected screenshot is missing {needle:?}.\nDrew:\n{joined}"
            );
        }
        let overflowing: Vec<&String> = rects
            .iter()
            .filter(|(_, rect)| rect.max.x > 1001.0)
            .map(|(text, _)| text)
            .collect();
        assert!(
            overflowing.is_empty(),
            "selected screenshot overflows: {overflowing:?}"
        );
        assert_screen(
            Screen::Recorder,
            &[
                "YScreenRecorder",
                "Full Screen",
                "Select Area",
                "Start Recording",
                "Play Last",
            ],
        );
    }

    #[test]
    fn every_screen_draws_text_without_overflow() {
        for screen in [
            Screen::Main,
            Screen::DownloadList,
            Screen::Converter,
            Screen::Remover,
            Screen::Screenshot,
            Screen::Recorder,
        ] {
            let (shapes, texts, rects) = render_full(screen);
            assert!(!texts.is_empty(), "{screen:?} drew no text at all");
            let minimum = if screen == Screen::Screenshot { 3 } else { 20 };
            assert!(shapes > minimum, "{screen:?} drew {shapes} shapes");
            let overflowing: Vec<&String> = rects
                .iter()
                .filter(|(_, rect)| rect.max.x > 1001.0)
                .map(|(text, _)| text)
                .collect();
            assert!(
                overflowing.is_empty(),
                "{screen:?} has text overflowing the window: {overflowing:?}"
            );
        }
    }

    /// Diagnostic: `cargo test -p md-app dump_screens -- --ignored --nocapture`
    #[test]
    #[ignore]
    fn dump_screens() {
        for screen in [
            Screen::Main,
            Screen::DownloadList,
            Screen::Converter,
            Screen::Remover,
            Screen::Screenshot,
            Screen::Recorder,
        ] {
            let (shapes, texts, rects) = render_full(screen);
            println!(
                "\n===== {screen:?} — {shapes} shapes, {} text runs =====",
                texts.len()
            );
            for text in &texts {
                println!("  | {text}");
            }
            let overflowing: Vec<&(String, egui::Rect)> = rects
                .iter()
                .filter(|(_, rect)| rect.max.x > 1001.0)
                .collect();
            println!("  [layout] {} runs overflow", overflowing.len());
            for (text, rect) in overflowing {
                println!("    ! {text:?} x=[{:.1} .. {:.1}]", rect.min.x, rect.max.x);
            }
        }
    }
}
