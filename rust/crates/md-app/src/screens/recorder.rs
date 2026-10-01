//! YScreenRecorder overlay. Colors and controls from `yscreenrecorder_app.py`.

use std::path::PathBuf;
use std::time::Duration;

use eframe::egui;
use md_core::recorder::{self, CaptureRegion};

use crate::app::{run_capture_stderr, spawn_record, stop_child, MediaApp};
use crate::msg::AppMsg;
use crate::theme;

impl MediaApp {
    pub fn recorder_ui(&mut self, ui: &mut egui::Ui) {
        let recording = self.record_state == "recording";
        let paused = self.record_state == "paused";
        if recording || paused {
            ui.ctx().request_repaint_after(Duration::from_millis(200));
        }
        if recording {
            // Python withdraws the overlay while ffmpeg is capturing so the
            // recorder never appears in its own video. Pause / finish stay
            // available through the global Ctrl+Shift+P / Ctrl+Shift+S hotkeys,
            // and the control bar comes back as soon as the capture is paused.
            ui.ctx()
                .send_viewport_cmd(egui::ViewportCommand::Visible(false));
            return;
        }
        ui.ctx()
            .send_viewport_cmd(egui::ViewportCommand::Visible(true));
        if ui.input(|input| input.key_pressed(egui::Key::Escape)) {
            self.show_recorder = false;
            return;
        }

        ui.ctx()
            .send_viewport_cmd(egui::ViewportCommand::Fullscreen(true));
        let canvas = ui.available_rect_before_wrap();

        let (image_rect, scale) = self.record_placement(canvas);
        self.paint_record_backdrop(ui.painter(), image_rect, scale);
        self.record_pointer(ui, image_rect, scale);
        record_hint(ui, canvas.min + egui::vec2(20.0, 20.0));
        if self.record_minimized && !paused {
            self.record_mini_timer(ui, canvas);
        } else {
            self.record_control_bar(ui, canvas);
        }
    }

    pub fn capture_record_screen(&mut self) {
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            let _ = tx.send(AppMsg::RecordShot(super::screenshot::capture_primary()));
        });
    }

    fn record_placement(&self, canvas: egui::Rect) -> (egui::Rect, f32) {
        let Some(texture) = &self.record_texture else {
            return (canvas, 1.0);
        };
        let size = texture.size_vec2();
        if size.x < 1.0 || size.y < 1.0 {
            return (canvas, 1.0);
        }
        let scale = (canvas.width() / size.x)
            .min(canvas.height() / size.y)
            .min(1.0);
        let placed = size * scale;
        let origin = canvas.min + (canvas.size() - placed) * 0.5;
        (egui::Rect::from_min_size(origin, placed), scale)
    }

    fn paint_record_backdrop(&self, painter: &egui::Painter, image_rect: egui::Rect, scale: f32) {
        let shade = egui::Color32::from_rgba_unmultiplied(0, 0, 0, 102);
        if let Some(texture) = &self.record_texture {
            let uv = egui::Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0));
            painter.image(texture.id(), image_rect, uv, egui::Color32::WHITE);
            painter.rect_filled(image_rect, 0.0, shade);
            if let Some(selection) = self.record_selection {
                let local = egui::Rect::from_min_max(
                    image_rect.min + selection.min.to_vec2() * scale,
                    image_rect.min + selection.max.to_vec2() * scale,
                );
                let bright = painter.with_clip_rect(local);
                bright.image(texture.id(), image_rect, uv, egui::Color32::WHITE);
                painter.rect_stroke(
                    local,
                    0.0,
                    egui::Stroke::new(2.0_f32, theme::recorder::ACCENT),
                    egui::StrokeKind::Outside,
                );
            }
        } else {
            painter.rect_filled(image_rect, 0.0, theme::recorder::PANEL);
        }
    }

    fn record_pointer(&mut self, ui: &mut egui::Ui, image_rect: egui::Rect, scale: f32) {
        let response = ui.interact(image_rect, ui.id().with("rec-canvas"), egui::Sense::drag());
        let Some(pointer) = response.interact_pointer_pos() else {
            return;
        };
        if self.record_drag.is_none() {
            if let Some(layer) = ui.ctx().layer_id_at(pointer) {
                if layer.order == egui::Order::Foreground {
                    return;
                }
            }
        }
        let point = egui::pos2(
            ((pointer.x - image_rect.min.x) / scale).max(0.0),
            ((pointer.y - image_rect.min.y) / scale).max(0.0),
        );
        if response.drag_started() {
            self.record_drag = Some(point);
            self.show_record_area = true;
        } else if response.dragged() {
            if let Some(origin) = self.record_drag {
                self.record_selection = box_at_least(origin, point, 2.0);
            }
        }
        if response.drag_stopped() {
            if let Some(origin) = self.record_drag.take() {
                if let Some(selection) = box_at_least(origin, point, 8.0) {
                    self.apply_record_selection(selection);
                }
            }
        }
    }

    fn apply_record_selection(&mut self, selection: egui::Rect) {
        let (origin_x, origin_y) = monitor_origin();
        self.record_selection = Some(selection);
        self.record_region = CaptureRegion {
            x: origin_x + selection.min.x.round() as i32,
            y: origin_y + selection.min.y.round() as i32,
            width: selection.width().round().max(1.0) as i32,
            height: selection.height().round().max(1.0) as i32,
        };
        self.show_record_area = true;
        self.record_status = format!(
            "{}x{} at {}, {}.",
            self.record_region.width,
            self.record_region.height,
            self.record_region.x,
            self.record_region.y
        );
    }

    fn select_full_monitor(&mut self) {
        self.record_region = full_screen_region();
        if let Some(texture) = &self.record_texture {
            self.record_selection = Some(egui::Rect::from_min_size(
                egui::Pos2::ZERO,
                texture.size_vec2(),
            ));
        }
        self.show_record_area = false;
        self.record_status = "Full screen selected.".into();
    }

    fn record_control_bar(&mut self, ui: &mut egui::Ui, canvas: egui::Rect) {
        let width = (canvas.width() - 32.0).clamp(280.0, 920.0);
        let default = egui::pos2(
            canvas.center().x - width / 2.0,
            (canvas.max.y - 230.0).max(canvas.min.y + 80.0),
        );
        let pos = self
            .record_controls
            .unwrap_or(default)
            .clamp(canvas.min, canvas.max);
        let mut drag = egui::Vec2::ZERO;
        let mut full_screen = false;
        let mut select_area = false;
        let mut start = false;
        let mut pause = false;
        let mut finish = false;
        let mut play_last = false;
        let mut open_folder = false;
        let mut minimize = false;
        let mut close = false;
        let recording = self.record_state == "recording";
        let paused = self.record_state == "paused";
        let (state, timer) = self.record_clock();
        let status = self.record_status.clone();
        let summary = self.record_summary();
        let full_active = !self.show_record_area && self.record_selection.is_some();
        let area_active = self.show_record_area;

        place_at(
            ui,
            egui::Rect::from_min_size(pos, egui::vec2(width, 220.0)),
            |ui| {
                ui.set_max_width(width);
                record_frame().show(ui, |ui| {
                    let (title_rect, title) =
                        ui.allocate_exact_size(egui::vec2(width - 16.0, 22.0), egui::Sense::drag());
                    if title.dragged() {
                        drag += title.drag_delta();
                    }
                    ui.painter().text(
                        title_rect.left_center() + egui::vec2(4.0, 0.0),
                        egui::Align2::LEFT_CENTER,
                        "YScreenRecorder",
                        egui::FontId::proportional(14.0),
                        theme::recorder::TEXT,
                    );
                    ui.label(egui::RichText::new(status).color(theme::recorder::MUTED));
                    ui.horizontal(|ui| {
                        timer_chip(ui, &state, &timer);
                    });
                    ui.label(
                        egui::RichText::new(summary)
                            .size(12.0)
                            .color(theme::recorder::SOFT),
                    );
                    ui.horizontal_wrapped(|ui| {
                        ui.spacing_mut().item_spacing.x = 6.0;
                        if mode_button(ui, "Full Screen", full_active).clicked() {
                            full_screen = true;
                        }
                        if mode_button(ui, "Select Area", area_active).clicked() {
                            select_area = true;
                        }
                        let start_label = if recording {
                            "Recording..."
                        } else if paused {
                            "Resume Recording"
                        } else {
                            "Start Recording"
                        };
                        if bar_button(ui, start_label, theme::recorder::SUCCESS, !recording)
                            .clicked()
                        {
                            start = true;
                        }
                        if bar_button(ui, "Pause", theme::recorder::PAUSED, recording).clicked() {
                            pause = true;
                        }
                        if bar_button(
                            ui,
                            "Finish & Save",
                            theme::recorder::DANGER,
                            recording || paused,
                        )
                        .clicked()
                        {
                            finish = true;
                        }
                        if bar_button(
                            ui,
                            "Play Last",
                            theme::recorder::ACCENT,
                            !recording && !paused,
                        )
                        .clicked()
                        {
                            play_last = true;
                        }
                        if bar_button(ui, "Open Folder", theme::recorder::ALT, true).clicked() {
                            open_folder = true;
                        }
                        if bar_button(ui, "Minimize", theme::recorder::ALT, true).clicked() {
                            minimize = true;
                        }
                        if bar_button(ui, "Close", theme::recorder::DANGER, true).clicked() {
                            close = true;
                        }
                    });
                });
            },
        );

        if drag != egui::Vec2::ZERO {
            self.record_controls = Some(pos + drag);
        }
        if full_screen {
            self.select_full_monitor();
        }
        if select_area {
            self.show_record_area = true;
            self.record_selection = None;
            self.record_status = "Drag to select an area or use Full Screen.".into();
        }
        if start {
            self.start_recording();
        }
        if pause {
            self.pause_recording();
        }
        if finish {
            self.finish_recording();
        }
        if play_last {
            if let Some(path) = self.record_last.clone() {
                let _ = md_core::ytdlp::open_path_in_file_manager(&path);
            } else {
                self.note("No recording to play yet");
            }
        }
        if open_folder {
            let _ = md_core::ytdlp::open_path_in_file_manager(&self.record_output_dir());
        }
        if minimize {
            self.record_minimized = true;
        }
        if close {
            self.show_recorder = false;
        }
    }

    fn record_mini_timer(&mut self, ui: &mut egui::Ui, canvas: egui::Rect) {
        let (state, timer) = self.record_clock();
        let mut restore = false;
        let pos = egui::pos2(canvas.max.x - 140.0, canvas.max.y - 72.0);
        place_at(
            ui,
            egui::Rect::from_min_size(pos, egui::vec2(150.0, 56.0)),
            |ui| {
                record_frame().show(ui, |ui| {
                    let response = timer_chip(ui, &state, &timer);
                    if response.clicked() {
                        restore = true;
                    }
                });
            },
        );
        if restore {
            self.record_minimized = false;
        }
    }

    fn record_clock(&self) -> (String, String) {
        let mut seconds = self.record_banked;
        if self.record_state == "recording" {
            if let Some(start) = self.record_segment_start {
                seconds += start.elapsed().as_secs_f64();
            }
        }
        let total = seconds.max(0.0) as u64;
        let state = if self.record_state == "recording" {
            "LIVE"
        } else if self.record_state == "paused" {
            "PAUSED"
        } else {
            "READY"
        };
        (
            state.to_string(),
            format!("{:02}:{:02}", total / 60, total % 60),
        )
    }

    fn record_summary(&self) -> String {
        let pause = self
            .flags
            .hotkeys
            .get("record_pause")
            .map(String::as_str)
            .unwrap_or("Ctrl+Shift+P");
        let finish = self
            .flags
            .hotkeys
            .get("record_finish")
            .map(String::as_str)
            .unwrap_or("Ctrl+Shift+S");
        format!("Start recording. Use the tray icon, pause with {pause}, finish with {finish}.")
    }

    fn bank_record_segment(&mut self) {
        if let Some(start) = self.record_segment_start.take() {
            self.record_banked += start.elapsed().as_secs_f64();
        }
    }

    pub fn record_output_dir(&self) -> PathBuf {
        self.record_dir.clone()
    }

    pub fn start_recording(&mut self) {
        let Some(pair) = self.ffmpeg.clone() else {
            self.show_error("FFmpeg Required", "FFmpeg is not ready yet.");
            return;
        };
        // Python: `_record_region()` returns None and the UI says
        // "Select an area first." — never record an arbitrary default box.
        if self.record_selection.is_none() {
            self.show_error("YScreenRecorder", "Select an area first.");
            return;
        }
        if let Err(error) = recorder::normalize_region(self.record_region) {
            self.show_error("Recording", error);
            return;
        }

        // A brand-new session gets its own folder (Python `_session_output_dir`).
        if self.record_segments.is_empty() {
            let millis = (md_core::direct::unix_now() * 1000.0) as u64;
            let session = self
                .record_output_dir()
                .join(recorder::session_dirname(millis));
            if std::fs::create_dir_all(&session).is_err() {
                self.show_error("Recording", "Could not create the recording folder.");
                return;
            }
            self.record_session_dir = Some(session);
            self.record_started = Some(std::time::Instant::now());
            self.record_banked = 0.0;
            self.record_segment_start = None;
        }

        let dir = self
            .record_session_dir
            .clone()
            .unwrap_or_else(|| self.record_output_dir());
        let index = self.record_segments.len() + 1;
        let output = dir.join(recorder::segment_filename(index));

        let region = recorder::inset_region(self.record_region, recorder::RECORD_FRAME_THICKNESS);
        let attempts = if cfg!(windows) {
            recorder::windows_capture_commands(&pair.ffmpeg, region, &output)
        } else if let Some(display) = md_core::capture::linux_display_name() {
            vec![recorder::linux_x11_command(
                &pair.ffmpeg,
                &display,
                region,
                &output,
            )]
        } else {
            self.show_error(
                "Recording",
                "Linux recording needs an X11 DISPLAY. Wayland recording is not available yet.",
            );
            return;
        };

        let mut started = None;
        let mut last_error = "Could not start screen recording.".to_string();
        for command in &attempts {
            match spawn_record(command) {
                Ok(child) => {
                    started = Some((child, command.clone()));
                    break;
                }
                Err(error) => last_error = error,
            }
        }
        let Some((mut child, command)) = started else {
            self.show_error("Recording", last_error);
            return;
        };

        // Python probes the capture backend: if ffmpeg exits immediately the
        // next backend is tried, otherwise an empty clip would be saved.
        let mut alive = true;
        for _ in 0..18 {
            match child.try_wait() {
                Ok(Some(_)) => {
                    alive = false;
                    break;
                }
                Ok(None) => std::thread::sleep(Duration::from_millis(25)),
                Err(_) => break,
            }
        }
        if !alive {
            let probe = attempts.iter().position(|item| *item == command);
            let fallback = probe
                .and_then(|index| attempts.get(index + 1))
                .cloned()
                .or_else(|| attempts.get(1).cloned());
            if let Some(command) = fallback {
                let _ = child.kill();
                let _ = child.wait();
                if let Ok(child) = spawn_record(&command) {
                    self.record_child = Some(child);
                    self.record_segments.push(output);
                    self.record_state = "recording".into();
                    self.record_segment_start = Some(std::time::Instant::now());
                    if self.record_started.is_none() {
                        self.record_started = Some(std::time::Instant::now());
                    }
                    self.note("Recording is live.");
                    return;
                }
            }
            self.show_error(
                "Recording",
                "The screen capture backend could not start. Try Full Screen, or install the FFmpeg build this app downloaded.",
            );
            return;
        }

        self.record_child = Some(child);
        self.record_segments.push(output);
        self.record_state = "recording".into();
        self.record_segment_start = Some(std::time::Instant::now());
        if self.record_started.is_none() {
            self.record_started = Some(std::time::Instant::now());
        }
        self.note("Recording is live.");
    }

    /// `_create_tray_image` — a 64x64 rounded panel with an accent "screen"
    /// and a red record dot, drawn per pixel to match the PIL drawing.
    pub fn tray_icon() -> Option<tray_icon::Icon> {
        const SIZE: usize = 64;
        // RGBA tuples for the Python palette (PANEL_BG, ACCENT, DANGER, white).
        const PANEL_BG: [u8; 4] = [0x0F, 0x17, 0x2A, 0xFF];
        const ACCENT: [u8; 4] = [0x38, 0xBD, 0xF8, 0xFF];
        const DANGER: [u8; 4] = [0xF4, 0x3F, 0x5E, 0xFF];
        const WHITE: [u8; 4] = [0xFF, 0xFF, 0xFF, 0xFF];
        const TRANSPARENT: [u8; 4] = [0, 0, 0, 0];

        // Signed distance to a rounded rectangle (negative inside).
        let sd_rounded = |px: f32, py: f32, x0: f32, y0: f32, x1: f32, y1: f32, r: f32| -> f32 {
            let cx = (x0 + x1) * 0.5;
            let cy = (y0 + y1) * 0.5;
            let hx = (x1 - x0) * 0.5 - r;
            let hy = (y1 - y0) * 0.5 - r;
            let qx = (px - cx).abs() - hx;
            let qy = (py - cy).abs() - hy;
            let ox = qx.max(0.0);
            let oy = qy.max(0.0);
            ox.hypot(oy) + qx.max(oy).min(0.0) - r
        };
        // Normalized ellipse equation (< 0 inside), like PIL's ellipse box.
        let ellipse = |px: f32, py: f32, x0: f32, y0: f32, x1: f32, y1: f32| -> f32 {
            let cx = (x0 + x1) * 0.5;
            let cy = (y0 + y1) * 0.5;
            let rx = (x1 - x0) * 0.5;
            let ry = (y1 - y0) * 0.5;
            ((px - cx) / rx).powi(2) + ((py - cy) / ry).powi(2) - 1.0
        };

        let mut rgba = vec![0_u8; SIZE * SIZE * 4];
        for y in 0..SIZE {
            for x in 0..SIZE {
                let px = x as f32 + 0.5;
                let py = y as f32 + 0.5;
                // Draw order mirrors the PIL calls: panel, accent screen, dot.
                let mut color = TRANSPARENT;
                let panel = sd_rounded(px, py, 6.0, 6.0, 58.0, 58.0, 14.0);
                if panel <= 0.0 {
                    // 3px outline hugs the border inward.
                    color = if panel >= -3.0 { ACCENT } else { PANEL_BG };
                }
                if sd_rounded(px, py, 18.0, 16.0, 46.0, 40.0, 8.0) <= 0.0 {
                    color = ACCENT;
                }
                let dot = ellipse(px, py, 24.0, 44.0, 40.0, 60.0);
                if dot <= 0.0 {
                    // ~2px white outline around the dot (ring band).
                    color = if dot >= -0.12 { WHITE } else { DANGER };
                }
                let offset = (y * SIZE + x) * 4;
                rgba[offset..offset + 4].copy_from_slice(&color);
            }
        }
        tray_icon::Icon::from_rgba(rgba, SIZE as u32, SIZE as u32).ok()
    }

    /// Python's `toggle_pause_resume`: Ctrl+Shift+P pauses *and* resumes.
    pub fn toggle_pause_resume(&mut self) {
        if self.record_state == "recording" {
            self.pause_recording();
        } else if self.record_state == "paused" {
            self.start_recording();
        }
    }

    pub fn pause_recording(&mut self) {
        if self.record_child.is_none() {
            return;
        }
        stop_child(&mut self.record_child);
        self.bank_record_segment();
        // Python only keeps a segment when ffmpeg exited cleanly and wrote a file.
        if let Some(path) = self.record_segments.last() {
            let usable = std::fs::metadata(path)
                .map(|meta| meta.len() > 0)
                .unwrap_or(false);
            if !usable {
                let dropped = self.record_segments.pop();
                if let Some(path) = dropped {
                    let _ = std::fs::remove_file(path);
                }
            }
        }
        self.record_state = "paused".into();
        self.note("Recording paused");
    }

    /// Discard the recorded segments without saving (close / Discard).
    pub fn discard_recording(&mut self) {
        stop_child(&mut self.record_child);
        let segments = std::mem::take(&mut self.record_segments);
        if let Some(session) = self.record_session_dir.take() {
            let _ = std::fs::remove_dir_all(&session);
        } else {
            for path in segments {
                let _ = std::fs::remove_file(path);
            }
        }
        self.record_banked = 0.0;
        self.record_segment_start = None;
        self.record_state = "idle".into();
        self.record_close_confirm = false;
        self.note("Recording discarded");
    }

    pub fn finish_recording(&mut self) {
        stop_child(&mut self.record_child);
        self.record_banked = 0.0;
        self.record_segment_start = None;
        self.record_close_confirm = false;
        if self.record_segments.is_empty() {
            self.record_state = "idle".into();
            return;
        }
        // Only keep segments ffmpeg actually produced.
        self.record_segments.retain(|path| {
            std::fs::metadata(path)
                .map(|meta| meta.len() > 0)
                .unwrap_or(false)
        });
        if self.record_segments.is_empty() {
            if let Some(session) = self.record_session_dir.take() {
                let _ = std::fs::remove_dir_all(&session);
            }
            self.record_state = "idle".into();
            self.note("Nothing was recorded, so there is nothing to save.");
            return;
        }

        let segments = std::mem::take(&mut self.record_segments);
        let session = self.record_session_dir.take();
        let Some(pair) = self.ffmpeg.clone() else {
            self.note("FFmpeg is missing, so the last segment was left in place");
            self.record_state = "idle".into();
            return;
        };

        let stamp = stamp_now();
        // Python writes the finished clip to the output folder and removes the
        // session folder, so no temporary segments are left behind.
        let output_dir = self.record_output_dir();
        let output = output_dir.join(recorder::recording_filename(&stamp));
        let mut saved = None;

        if segments.len() == 1 {
            match replace_file(&segments[0], &output) {
                Ok(()) => saved = Some(output.clone()),
                Err(_) => {
                    self.note(format!("Saved {}", segments[0].display()));
                    saved = Some(segments[0].clone());
                }
            }
        } else {
            let manifest = output_dir.join(format!("segments-{stamp}.txt"));
            let list = recorder::concat_list(
                &segments
                    .iter()
                    .map(|path| path.display().to_string())
                    .collect::<Vec<_>>(),
            );
            if std::fs::write(&manifest, list).is_err() {
                self.show_error("Recording", "Could not write the segment list.");
                self.cleanup_session(session);
                self.record_state = "idle".into();
                return;
            }
            for command in recorder::concat_commands(&pair.ffmpeg, &manifest, &output) {
                match run_capture_stderr(&command) {
                    Ok((true, _)) => {
                        saved = Some(output.clone());
                        break;
                    }
                    Ok((false, stderr)) => self.note(format!(
                        "Could not join recording segments: {}",
                        tail(&stderr)
                    )),
                    Err(error) => self.note(error),
                }
            }
            let _ = std::fs::remove_file(&manifest);
        }

        self.cleanup_session(session);
        if let Some(path) = saved {
            self.record_last = Some(path.clone());
            self.note(format!("Saved {}", path.display()));
            // Python opens the output folder after saving.
            if let Some(parent) = path.parent() {
                let _ = md_core::ytdlp::open_path_in_file_manager(parent);
            }
        } else {
            self.show_error("Recording", "FFmpeg could not save this recording.");
        }
        self.record_state = "idle".into();
    }

    fn cleanup_session(&mut self, session: Option<PathBuf>) {
        let Some(session) = session else {
            return;
        };
        if std::fs::remove_dir_all(&session).is_err() {
            self.record_session_dir = Some(session);
        }
    }

    pub fn poll_recording(&mut self) {
        let finished = self
            .record_child
            .as_mut()
            .and_then(|child| child.try_wait().ok().flatten())
            .is_some();
        if finished {
            self.record_child = None;
            if self.record_state == "recording" {
                self.bank_record_segment();
                self.record_state = "paused".into();
                self.note("Recording stopped unexpectedly. Use Finish & Save to keep it.");
            }
        }
    }
}

/// Move `from` onto `to`, overwriting `to` first (Python's `Path.replace`).
fn replace_file(from: &std::path::Path, to: &std::path::Path) -> std::io::Result<()> {
    if to.exists() {
        std::fs::remove_file(to)?;
    }
    std::fs::rename(from, to)
}

/// Last non-empty stderr line, for a readable failure message.
fn tail(text: &str) -> String {
    text.lines()
        .rev()
        .find(|line| !line.trim().is_empty())
        .unwrap_or("unknown error")
        .to_string()
}

fn place_at(ui: &mut egui::Ui, rect: egui::Rect, add: impl FnOnce(&mut egui::Ui)) {
    ui.allocate_new_ui(egui::UiBuilder::new().max_rect(rect), add);
}

fn record_hint(ui: &mut egui::Ui, pos: egui::Pos2) {
    place_at(
        ui,
        egui::Rect::from_min_size(pos, egui::vec2(470.0, 72.0)),
        |ui| {
            ui.set_max_width(460.0);
            record_frame().show(ui, |ui| {
                ui.label(
                    egui::RichText::new("YScreenRecorder: transparent area with controls below.")
                        .strong()
                        .color(theme::recorder::TEXT),
                );
                ui.label(
                    egui::RichText::new(
                        "Drag to select an area. Full Screen and Play Last are available below.",
                    )
                    .color(theme::recorder::MUTED),
                );
            });
        },
    );
}

fn record_frame() -> egui::Frame {
    egui::Frame::new()
        .fill(theme::recorder::PANEL)
        .stroke(egui::Stroke::new(1.0_f32, theme::recorder::BORDER))
        .inner_margin(egui::Margin::same(8))
        .corner_radius(egui::CornerRadius::same(8))
}

fn timer_chip(ui: &mut egui::Ui, state: &str, timer: &str) -> egui::Response {
    let (rect, response) = ui.allocate_exact_size(egui::vec2(118.0, 28.0), egui::Sense::click());
    ui.painter().rect_filled(rect, 4.0, theme::recorder::CHIP);
    ui.painter().text(
        rect.left_center() + egui::vec2(8.0, 0.0),
        egui::Align2::LEFT_CENTER,
        state,
        egui::FontId::proportional(11.0),
        theme::recorder::ACCENT,
    );
    ui.painter().text(
        rect.right_center() - egui::vec2(8.0, 0.0),
        egui::Align2::RIGHT_CENTER,
        timer,
        egui::FontId::monospace(14.0),
        theme::recorder::TEXT,
    );
    response
}

fn mode_button(ui: &mut egui::Ui, label: &str, active: bool) -> egui::Response {
    let fill = if active {
        theme::recorder::ACCENT
    } else {
        theme::recorder::ALT
    };
    let fg = if active {
        egui::Color32::from_rgb(0x03, 0x19, 0x25)
    } else {
        theme::recorder::TEXT
    };
    bar_button_colored(ui, label, fill, fg, true)
}

fn bar_button(
    ui: &mut egui::Ui,
    label: &str,
    fill: egui::Color32,
    enabled: bool,
) -> egui::Response {
    let fill = if enabled {
        fill
    } else {
        egui::Color32::from_rgb(0x1B, 0x2D, 0x46)
    };
    let fg = if enabled {
        theme::recorder::TEXT
    } else {
        theme::recorder::SOFT
    };
    bar_button_colored(ui, label, fill, fg, enabled)
}

fn bar_button_colored(
    ui: &mut egui::Ui,
    label: &str,
    fill: egui::Color32,
    fg: egui::Color32,
    enabled: bool,
) -> egui::Response {
    let width = (label.len() as f32 * 7.0 + 20.0).clamp(78.0, 150.0);
    let sense = if enabled {
        egui::Sense::click()
    } else {
        egui::Sense::hover()
    };
    let (rect, response) = ui.allocate_exact_size(egui::vec2(width, 30.0), sense);
    ui.painter().rect_filled(rect, 4.0, fill);
    ui.painter().text(
        rect.center(),
        egui::Align2::CENTER_CENTER,
        label,
        egui::FontId::proportional(12.0),
        fg,
    );
    response
}

fn box_at_least(start: egui::Pos2, end: egui::Pos2, minimum: f32) -> Option<egui::Rect> {
    let rect = egui::Rect::from_two_pos(start, end);
    if rect.width() < minimum || rect.height() < minimum {
        None
    } else {
        Some(rect)
    }
}

fn monitor_origin() -> (i32, i32) {
    let region = full_screen_region();
    (region.x, region.y)
}

/// The whole virtual desktop, like Python's `ImageGrab.grab(all_screens=True)`
/// snapshot — not just the primary monitor.
fn full_screen_region() -> CaptureRegion {
    let Ok(monitors) = xcap::Monitor::all() else {
        return CaptureRegion {
            x: 0,
            y: 0,
            width: 1280,
            height: 720,
        };
    };
    let mut placed = Vec::new();
    for monitor in &monitors {
        let (Ok(x), Ok(y), Ok(width), Ok(height)) =
            (monitor.x(), monitor.y(), monitor.width(), monitor.height())
        else {
            continue;
        };
        if width == 0 || height == 0 {
            continue;
        }
        placed.push((x, y, width as i32, height as i32));
    }
    let Some((min_x, min_y)) = placed
        .iter()
        .map(|(x, y, _, _)| (*x, *y))
        .reduce(|a, b| (a.0.min(b.0), a.1.min(b.1)))
    else {
        return CaptureRegion {
            x: 0,
            y: 0,
            width: 1280,
            height: 720,
        };
    };
    let max_x = placed.iter().map(|(x, _, w, _)| *x + *w).max().unwrap_or(0);
    let max_y = placed.iter().map(|(_, y, _, h)| *y + *h).max().unwrap_or(0);
    CaptureRegion {
        x: min_x,
        y: min_y,
        width: (max_x - min_x).max(1),
        height: (max_y - min_y).max(1),
    }
}

/// `_output_path` timestamp: `YYYYmmdd-HHMMSS` in **local** time, like Python.
fn stamp_now() -> String {
    md_core::capture::timestamp_stamp()
}
