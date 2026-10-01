//! YScreenshot overlay. Layout and colors from `screenshot_app.py`.

use std::sync::OnceLock;

use ab_glyph::{Font, ScaleFont};

use eframe::egui;
use image::RgbaImage;
use md_core::capture;

use crate::app::MediaApp;
use crate::msg::AppMsg;
use crate::theme;

const TOOLS: &[(&str, &str, &str)] = &[
    ("pen", "✎", "Pen"),
    ("highlighter", "🖍", "Mark"),
    ("line", "／", "Line"),
    ("arrow", "➜", "Arrow"),
    ("border", "▭", "Box"),
    ("circle", "◯", "Circle"),
    ("triangle", "△", "Tri"),
    ("text", "T", "Text"),
];
const COLORS: [[u8; 3]; 7] = [
    [0xFF, 0x4D, 0x6D],
    [0xF9, 0x73, 0x16],
    [0xFA, 0xCC, 0x15],
    [0x22, 0xC5, 0x5E],
    [0x38, 0xBD, 0xF8],
    [0x8B, 0x5C, 0xF6],
    [0xFF, 0xFF, 0xFF],
];
const STROKE_WIDTHS: [i32; 3] = [3, 6, 10];
const TEXT_SIZES: [f32; 4] = [16.0, 22.0, 30.0, 40.0];

/// One annotation stored in image-pixel coordinates.
#[derive(Clone)]
pub enum ShotMark {
    Free {
        tool: String,
        points: Vec<egui::Pos2>,
        color: [u8; 3],
        width: f32,
    },
    Shape {
        tool: String,
        start: egui::Pos2,
        end: egui::Pos2,
        color: [u8; 3],
        width: f32,
    },
    Text {
        pos: egui::Pos2,
        text: String,
        color: [u8; 3],
        size: f32,
    },
}

impl ShotMark {
    fn paint(&self, painter: &egui::Painter, origin: egui::Pos2, scale: egui::Vec2) {
        let map = |point: egui::Pos2| origin + egui::vec2(point.x * scale.x, point.y * scale.y);
        let width_scale = (scale.x + scale.y) * 0.5;
        match self {
            Self::Free {
                tool,
                points,
                color,
                width,
            } => {
                let alpha = if tool == "highlighter" { 96 } else { 255 };
                let stroke = egui::Stroke::new(
                    if tool == "highlighter" {
                        *width + 6.0
                    } else {
                        *width
                    } * width_scale,
                    rgba(*color, alpha),
                );
                let mapped: Vec<_> = points.iter().copied().map(map).collect();
                if mapped.len() >= 2 {
                    painter.add(egui::Shape::line(mapped, stroke));
                } else if let Some(point) = mapped.first() {
                    painter.circle_filled(*point, stroke.width.max(1.0) / 2.0, stroke.color);
                }
            }
            Self::Shape {
                tool,
                start,
                end,
                color,
                width,
            } => {
                let a = map(*start);
                let b = map(*end);
                let color = rgba(*color, 255);
                let stroke = egui::Stroke::new(*width * width_scale, color);
                match tool.as_str() {
                    "line" => {
                        painter.line_segment([a, b], stroke);
                    }
                    "arrow" => paint_arrow(painter, a, b, color, stroke.width),
                    "circle" => {
                        painter.add(egui::Shape::closed_line(ellipse_points(a, b), stroke));
                    }
                    "triangle" => {
                        let points = triangle_points(a, b);
                        painter.add(egui::Shape::closed_line(points.to_vec(), stroke));
                    }
                    _ => {
                        painter.rect_stroke(
                            egui::Rect::from_two_pos(a, b),
                            0.0,
                            stroke,
                            egui::StrokeKind::Outside,
                        );
                    }
                }
            }
            Self::Text {
                pos,
                text,
                color,
                size,
            } => {
                painter.text(
                    map(*pos),
                    egui::Align2::LEFT_TOP,
                    text,
                    egui::FontId::proportional(*size * scale.y),
                    rgba(*color, 255),
                );
            }
        }
    }

    fn raster(&self, image: &mut RgbaImage, ox: i32, oy: i32) {
        match self {
            Self::Free {
                tool,
                points,
                color,
                width,
            } => {
                let alpha = if tool == "highlighter" { 96 } else { 255 };
                let width = if tool == "highlighter" {
                    *width + 6.0
                } else {
                    *width
                };
                let mapped: Vec<_> = points
                    .iter()
                    .map(|point| egui::pos2(point.x - ox as f32, point.y - oy as f32))
                    .collect();
                if mapped.len() == 1 {
                    fill_disk(image, mapped[0], width / 2.0, *color, alpha);
                }
                for pair in mapped.windows(2) {
                    stroke_line(image, pair[0], pair[1], width, *color, alpha);
                }
            }
            Self::Shape {
                tool,
                start,
                end,
                color,
                width,
            } => {
                let a = egui::pos2(start.x - ox as f32, start.y - oy as f32);
                let b = egui::pos2(end.x - ox as f32, end.y - oy as f32);
                match tool.as_str() {
                    "line" => stroke_line(image, a, b, *width, *color, 255),
                    "arrow" => raster_arrow(image, a, b, *width, *color),
                    "circle" => raster_ellipse(image, a, b, *width, *color),
                    "triangle" => {
                        let [p0, p1, p2] = triangle_points(a, b);
                        stroke_line(image, p0, p1, *width, *color, 255);
                        stroke_line(image, p1, p2, *width, *color, 255);
                        stroke_line(image, p2, p0, *width, *color, 255);
                    }
                    _ => {
                        let rect = egui::Rect::from_two_pos(a, b);
                        let corners = [
                            rect.left_top(),
                            rect.right_top(),
                            rect.right_bottom(),
                            rect.left_bottom(),
                        ];
                        for pair in corners.windows(2) {
                            stroke_line(image, pair[0], pair[1], *width, *color, 255);
                        }
                        stroke_line(image, corners[3], corners[0], *width, *color, 255);
                    }
                }
            }
            Self::Text {
                pos,
                text,
                color,
                size,
            } => draw_text_pixels(
                image,
                (pos.x as i32 - ox, pos.y as i32 - oy),
                text,
                *color,
                *size,
            ),
        }
    }
}

impl MediaApp {
    pub fn screenshot_ui(&mut self, ui: &mut egui::Ui) {
        self.shot_shortcuts(ui);
        let canvas = ui.available_rect_before_wrap();
        let (image_rect, scale) = self.shot_placement(canvas);
        self.shot_scale = (scale.x + scale.y) * 0.5;
        self.paint_shot(ui.painter(), image_rect, scale);

        // HUD rectangles are resolved before the canvas interaction so clicks on
        // a toolbar never fall through to the canvas underneath.
        self.shot_panels = if self.selection.is_some() && !self.shot_selecting {
            shot_panel_rects(self.selection, image_rect, scale, canvas).to_vec()
        } else {
            Vec::new()
        };
        if self.shot_color_open {
            self.shot_panels.push(shot_color_rect(canvas));
        }
        self.shot_pointer(ui, image_rect, scale);

        if self.selection.is_some() && !self.shot_selecting {
            self.shot_toolbars(ui, image_rect, scale, canvas);
        } else if !self.shot_selecting {
            shot_hint(ui, canvas.min + egui::vec2(20.0, 20.0));
        }
        if self.shot_color_open {
            self.shot_color_popup(ui, canvas);
        }
    }

    fn shot_shortcuts(&mut self, ui: &mut egui::Ui) {
        let (escape, save, undo, redo) = ui.input(|input| {
            let command = input.modifiers.command;
            (
                input.key_pressed(egui::Key::Escape),
                command && input.key_pressed(egui::Key::S),
                command && input.key_pressed(egui::Key::Z),
                command && input.key_pressed(egui::Key::Y),
            )
        });
        if escape {
            if self.shot_text.is_some() {
                self.shot_text = None;
            } else {
                self.show_screenshot = false;
            }
        }
        if save {
            self.save_selection();
        }
        if undo {
            self.undo_mark();
        }
        if redo {
            self.redo_mark();
        }
    }

    /// Python resizes the grab to the overlay window size, so the canvas is the
    /// image 1:1 (`screenshot_app.py:135`). Letterboxing (the old behaviour) left
    /// black bars and made the preview a different scale than the window.
    fn shot_placement(&self, canvas: egui::Rect) -> (egui::Rect, egui::Vec2) {
        let Some(image) = &self.shot else {
            return (canvas, egui::Vec2::splat(1.0));
        };
        let size = egui::vec2(image.width() as f32, image.height() as f32);
        if size.x < 1.0 || size.y < 1.0 {
            return (canvas, egui::Vec2::splat(1.0));
        }
        (
            canvas,
            egui::vec2(canvas.width() / size.x, canvas.height() / size.y),
        )
    }

    fn paint_shot(&self, painter: &egui::Painter, image_rect: egui::Rect, scale: egui::Vec2) {
        // Python's SCREEN_DIM_ALPHA is 0.42 → 107/255.
        let shade = egui::Color32::from_rgba_unmultiplied(0, 0, 0, 107);
        if let Some(texture) = &self.shot_texture {
            painter.image(
                texture.id(),
                image_rect,
                egui::Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0)),
                egui::Color32::WHITE,
            );
        }
        painter.rect_filled(image_rect, 0.0, shade);
        let Some(selection) = self.selection else {
            return;
        };
        let local = egui::Rect::from_min_max(
            image_rect.min + egui::vec2(selection.min.x * scale.x, selection.min.y * scale.y),
            image_rect.min + egui::vec2(selection.max.x * scale.x, selection.max.y * scale.y),
        );
        if let Some(texture) = &self.shot_texture {
            let bright = painter.with_clip_rect(local);
            bright.image(
                texture.id(),
                image_rect,
                egui::Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0)),
                egui::Color32::WHITE,
            );
        } else {
            painter.rect_filled(local, 0.0, theme::screenshot::HUD_BG);
        }
        for mark in &self.shot_marks {
            mark.paint(painter, image_rect.min, scale);
        }
        if let Some(draft) = &self.shot_draft {
            draft.paint(painter, image_rect.min, scale);
        }
        // Python draws a dashed outline plus four corner handles and a size label.
        paint_dashed_rect(
            painter,
            local,
            egui::Stroke::new(2.0_f32, theme::screenshot::OUTLINE),
        );
        for corner in [
            local.left_top(),
            local.right_top(),
            local.left_bottom(),
            local.right_bottom(),
        ] {
            painter.rect_filled(
                egui::Rect::from_center_size(corner, egui::vec2(6.0, 6.0)),
                0.0,
                egui::Color32::WHITE,
            );
        }
        let label = format!(
            "{} x {}",
            selection.width().round() as i32,
            selection.height().round() as i32
        );
        painter.text(
            egui::pos2(
                local.min.x + 10.0,
                (local.min.y - 10.0).max(image_rect.min.y + 12.0),
            ),
            egui::Align2::LEFT_BOTTOM,
            label,
            egui::FontId::proportional(12.0),
            egui::Color32::WHITE,
        );
    }

    fn shot_pointer(&mut self, ui: &mut egui::Ui, image_rect: egui::Rect, scale: egui::Vec2) {
        let response = ui.interact(
            image_rect,
            ui.id().with("shot-canvas"),
            egui::Sense::click_and_drag(),
        );
        let Some(pointer) = response
            .interact_pointer_pos()
            .or(ui.input(|input| input.pointer.hover_pos()))
        else {
            return;
        };
        if let Some(layer) = ui.ctx().layer_id_at(pointer) {
            if layer.order == egui::Order::Foreground {
                return;
            }
        }
        // A HUD panel owns the pointer; the canvas must not react underneath it.
        if self.shot_panels.iter().any(|rect| rect.contains(pointer)) {
            return;
        }
        if !image_rect.contains(pointer) && self.drag_origin.is_none() {
            return;
        }
        let image_point = egui::pos2(
            ((pointer.x - image_rect.min.x) / scale.x).clamp(0.0, image_rect.width() / scale.x),
            ((pointer.y - image_rect.min.y) / scale.y).clamp(0.0, image_rect.height() / scale.y),
        );
        if response.drag_started() {
            self.begin_shot_gesture(image_point);
        } else if response.dragged() && self.drag_origin.is_some() {
            self.update_shot_gesture(image_point);
        } else if response.drag_stopped() {
            self.finish_shot_gesture(image_point);
        } else if response.clicked() {
            // Python starts an annotation on ButtonPress and finishes on
            // ButtonRelease, so a plain click leaves a dot.
            self.begin_shot_gesture(image_point);
            self.finish_shot_gesture(image_point);
        }
    }

    fn begin_shot_gesture(&mut self, point: egui::Pos2) {
        if self.shot_text.is_some() {
            self.commit_shot_text();
        }
        let inside = self
            .selection
            .is_some_and(|selection| selection.contains(point));
        if !inside || self.shot_selecting {
            self.shot_selecting = true;
            self.drag_origin = Some(point);
            self.selection = None;
            self.shot_marks.clear();
            self.shot_redo.clear();
            self.shot_draft = None;
            self.shot_text = None;
            return;
        }
        if self.shot_tool == "text" {
            self.shot_text = Some((point, String::new()));
            self.drag_origin = None;
            return;
        }
        let point = clamp_point(point, self.selection);
        self.drag_origin = Some(point);
        self.shot_draft = Some(self.mark_from(point, point));
    }

    fn update_shot_gesture(&mut self, point: egui::Pos2) {
        let Some(origin) = self.drag_origin else {
            return;
        };
        if self.shot_selecting {
            self.selection = normalize_box(origin, point, 2.0);
            return;
        }
        let point = clamp_point(point, self.selection);
        if let Some(ShotMark::Free { points, .. }) = self.shot_draft.as_mut() {
            points.push(point);
        } else {
            self.shot_draft = Some(self.mark_from(origin, point));
        }
    }

    fn finish_shot_gesture(&mut self, point: egui::Pos2) {
        let Some(origin) = self.drag_origin.take() else {
            self.shot_selecting = false;
            return;
        };
        if self.shot_selecting {
            self.selection = normalize_box(origin, point, 8.0);
            self.shot_selecting = false;
            self.shot_draft = None;
            return;
        }
        let point = clamp_point(point, self.selection);
        if let Some(ShotMark::Free { .. }) = &self.shot_draft {
            if let Some(mark) = self.shot_draft.take() {
                self.push_mark(mark);
            }
            return;
        }
        self.shot_draft = None;
        if normalize_box(origin, point, 2.0).is_some() {
            self.push_mark(self.mark_from(origin, point));
        }
    }

    fn mark_from(&self, start: egui::Pos2, end: egui::Pos2) -> ShotMark {
        let width = self.shot_stroke as f32;
        if self.shot_tool == "pen" || self.shot_tool == "highlighter" {
            ShotMark::Free {
                tool: self.shot_tool.clone(),
                points: vec![start, end],
                color: self.shot_color,
                width,
            }
        } else {
            ShotMark::Shape {
                tool: self.shot_tool.clone(),
                start,
                end,
                color: self.shot_color,
                width,
            }
        }
    }

    fn push_mark(&mut self, mark: ShotMark) {
        self.shot_marks.push(mark);
        self.shot_redo.clear();
    }

    fn undo_mark(&mut self) {
        if let Some(mark) = self.shot_marks.pop() {
            self.shot_redo.push(mark);
        }
    }

    fn redo_mark(&mut self) {
        if let Some(mark) = self.shot_redo.pop() {
            self.shot_marks.push(mark);
        }
    }

    fn commit_shot_text(&mut self) {
        let Some((pos, text)) = self.shot_text.take() else {
            return;
        };
        let text = text.trim_end().to_string();
        if text.trim().is_empty() {
            return;
        }
        let index = (self.shot_text_index.clamp(0, 3)) as usize;
        self.push_mark(ShotMark::Text {
            pos,
            text,
            color: self.shot_color,
            size: TEXT_SIZES[index],
        });
    }

    fn shot_toolbars(
        &mut self,
        ui: &mut egui::Ui,
        image_rect: egui::Rect,
        scale: egui::Vec2,
        canvas: egui::Rect,
    ) {
        if self.selection.is_none() {
            return;
        }
        let [tool_rect, style_rect, action_rect] =
            shot_panel_rects(self.selection, image_rect, scale, canvas);

        let mut tool = None;
        let mut size_step = 0_i32;
        let mut color_toggle = false;
        let mut copy = false;
        let mut swatch = None;
        let mut undo = false;
        let mut redo = false;
        let mut save = false;
        let mut reset = false;
        let mut close = false;
        let active = self.shot_tool.clone();

        place_at(ui, tool_rect, |ui| {
            hud_frame().show(ui, |ui| {
                ui.vertical(|ui| {
                    for (id, icon, label) in TOOLS {
                        if stack_button(ui, icon, label, active == *id).clicked() {
                            tool = Some((*id).to_string());
                        }
                    }
                });
            });
        });
        place_at(ui, style_rect, |ui| {
            hud_frame().show(ui, |ui| {
                ui.horizontal(|ui| {
                    if mini_button(ui, "－").clicked() {
                        size_step = -1;
                    }
                    let label = if active == "text" {
                        let index = self.shot_text_index.clamp(0, 3) as usize;
                        format!("Text {} px", TEXT_SIZES[index] as i32)
                    } else {
                        format!("Size {} px", self.shot_stroke)
                    };
                    ui.label(
                        egui::RichText::new(label)
                            .size(12.0)
                            .strong()
                            .color(theme::screenshot::HUD_TEXT),
                    );
                    if mini_button(ui, "＋").clicked() {
                        size_step = 1;
                    }
                    if mini_button(ui, "Color").clicked() {
                        color_toggle = true;
                    }
                    if mini_button(ui, "Copy").clicked() {
                        copy = true;
                    }
                    for (index, rgb) in COLORS.iter().enumerate() {
                        if swatch_button(ui, *rgb, self.shot_color == *rgb).clicked() {
                            swatch = Some(index);
                        }
                    }
                });
            });
        });
        place_at(ui, action_rect, |ui| {
            hud_frame().show(ui, |ui| {
                ui.horizontal(|ui| {
                    if mini_button(ui, "Undo").clicked() {
                        undo = true;
                    }
                    if mini_button(ui, "Redo").clicked() {
                        redo = true;
                    }
                    if mini_button(ui, "Save").clicked() {
                        save = true;
                    }
                    if mini_button(ui, "Reset").clicked() {
                        reset = true;
                    }
                    if mini_button(ui, "Close").clicked() {
                        close = true;
                    }
                });
            });
        });

        if let Some(tool) = tool {
            // Python commits any pending text before switching tools.
            self.commit_shot_text();
            self.shot_tool = tool;
        }
        if size_step != 0 {
            self.step_shot_size(size_step > 0);
        }
        if color_toggle {
            self.shot_color_open = !self.shot_color_open;
        }
        if let Some(index) = swatch {
            self.shot_color = COLORS[index];
        }
        if copy {
            self.commit_shot_text();
            self.copy_selection();
        }
        if undo || redo {
            self.commit_shot_text();
        }
        if undo {
            self.undo_mark();
        }
        if redo {
            self.redo_mark();
        }
        if save {
            self.commit_shot_text();
            self.save_selection();
        }
        if reset {
            self.selection = None;
            self.drag_origin = None;
            self.shot_marks.clear();
            self.shot_redo.clear();
            self.shot_draft = None;
            self.shot_text = None;
            self.shot_selecting = false;
        }
        if close {
            self.show_screenshot = false;
        }
        self.shot_text_editor(ui, image_rect, scale);
    }

    fn step_shot_size(&mut self, up: bool) {
        if self.shot_tool == "text" {
            let next = if up {
                (self.shot_text_index + 1).min(3)
            } else {
                (self.shot_text_index - 1).max(0)
            };
            self.shot_text_index = next;
            return;
        }
        let index = STROKE_WIDTHS
            .iter()
            .position(|width| *width == self.shot_stroke)
            .unwrap_or(1);
        let next = if up {
            (index + 1).min(STROKE_WIDTHS.len() - 1)
        } else {
            index.saturating_sub(1)
        };
        self.shot_stroke = STROKE_WIDTHS[next];
    }

    fn shot_text_editor(&mut self, ui: &mut egui::Ui, image_rect: egui::Rect, scale: egui::Vec2) {
        let Some((pos, _)) = self.shot_text else {
            return;
        };
        let screen = image_rect.min + egui::vec2(pos.x * scale.x, pos.y * scale.y);
        let mut commit = false;
        let mut text = self
            .shot_text
            .as_ref()
            .map(|(_, text)| text.clone())
            .unwrap_or_default();
        place_at(
            ui,
            egui::Rect::from_min_size(screen, egui::vec2(220.0, 90.0)),
            |ui| {
                hud_frame().show(ui, |ui| {
                    let editor = egui::TextEdit::multiline(&mut text)
                        .desired_width(180.0)
                        .desired_rows(2)
                        .text_color(rgba(self.shot_color, 255))
                        .show(ui);
                    if editor.response.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter))
                    {
                        commit = true;
                    }
                });
            },
        );
        if let Some(slot) = self.shot_text.as_mut() {
            slot.1 = text;
        }
        if commit {
            self.commit_shot_text();
        }
    }

    fn shot_color_popup(&mut self, ui: &mut egui::Ui, canvas: egui::Rect) {
        let mut color = self.shot_color;
        let mut close = false;
        place_at(ui, shot_color_rect(canvas), |ui| {
            hud_frame().show(ui, |ui| {
                ui.label(
                    egui::RichText::new("Color")
                        .strong()
                        .color(theme::screenshot::HUD_TEXT),
                );
                for (index, name) in ["R", "G", "B"].iter().enumerate() {
                    ui.horizontal(|ui| {
                        ui.label(egui::RichText::new(*name).color(theme::screenshot::HUD_TEXT));
                        ui.add(egui::Slider::new(&mut color[index], 0..=255));
                    });
                }
                if mini_button(ui, "Close").clicked() {
                    close = true;
                }
            });
        });
        self.shot_color = color;
        if close {
            self.shot_color_open = false;
        }
    }

    pub fn capture_screen(&mut self) {
        self.shot_pending = true;
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            let _ = tx.send(AppMsg::Shot(capture_desktop()));
        });
    }

    pub fn cropped_shot(&self) -> Option<image::RgbaImage> {
        let image = self.shot.as_ref()?;
        let selection = self.selection?;
        let x = selection.min.x.max(0.0) as u32;
        let y = selection.min.y.max(0.0) as u32;
        let w = selection.width().round().max(1.0) as u32;
        let h = selection.height().round().max(1.0) as u32;
        let w = w.min(image.width().saturating_sub(x)).max(1);
        let h = h.min(image.height().saturating_sub(y)).max(1);
        let mut crop = image::imageops::crop_imm(image, x, y, w, h).to_image();
        self.bake_marks(&mut crop, x as i32, y as i32);
        Some(crop)
    }

    fn bake_marks(&self, image: &mut RgbaImage, ox: i32, oy: i32) {
        for mark in &self.shot_marks {
            mark.raster(image, ox, oy);
        }
        if let Some(draft) = &self.shot_draft {
            draft.raster(image, ox, oy);
        }
    }

    fn save_selection(&mut self) {
        // Python: `messagebox.showinfo("YScreenshot", "Select an area first.")`
        // instead of silently saving the whole screen.
        if self.selection.is_none() {
            self.show_info("YScreenshot", "Select an area first.");
            return;
        }
        let Some(image) = self.cropped_shot() else {
            self.show_info(
                "YScreenshot",
                "Capture the screen and select an area first.",
            );
            return;
        };
        let default_dir = self.output.root.clone();
        let name = format!("screenshot-{}.png", capture::timestamp_stamp());
        let Some(path) = rfd::FileDialog::new()
            .set_directory(&default_dir)
            .set_file_name(&name)
            .add_filter("PNG", &["png"])
            .save_file()
        else {
            return;
        };
        let path = capture::unique_png(&path);
        match image.save(&path) {
            Ok(()) => self.note(format!("Saved {}", path.display())),
            Err(error) => self.show_error("Screenshot", error.to_string()),
        }
    }

    fn copy_selection(&mut self) {
        if self.selection.is_none() {
            self.show_info("YScreenshot", "Select an area first.");
            return;
        }
        let Some(image) = self.cropped_shot() else {
            self.show_info(
                "YScreenshot",
                "Capture the screen and select an area first.",
            );
            return;
        };
        match capture::copy_image_to_clipboard(&image) {
            Ok(()) => self.note("Copied the screenshot to the clipboard"),
            Err(error) => self.show_error("Copy Failed", error),
        }
    }
}

/// HUD panel rectangles for the current selection, in canvas coordinates.
fn shot_panel_rects(
    selection: Option<egui::Rect>,
    image_rect: egui::Rect,
    scale: egui::Vec2,
    canvas: egui::Rect,
) -> [egui::Rect; 3] {
    let fallback = [
        egui::Rect::NOTHING,
        egui::Rect::NOTHING,
        egui::Rect::NOTHING,
    ];
    let Some(selection) = selection else {
        return fallback;
    };
    let local = egui::Rect::from_min_max(
        image_rect.min + egui::vec2(selection.min.x * scale.x, selection.min.y * scale.y),
        image_rect.min + egui::vec2(selection.max.x * scale.x, selection.max.y * scale.y),
    );
    let tool_size = egui::vec2(64.0, 8.0 * 50.0 + 8.0);
    let mut tool_pos = egui::pos2(local.max.x + 10.0, local.min.y);
    if tool_pos.x + tool_size.x > canvas.max.x - 8.0 {
        tool_pos.x = local.min.x - tool_size.x - 10.0;
    }
    tool_pos = clamp_panel(tool_pos, tool_size, canvas);

    let style_size = egui::vec2(560.0, 52.0);
    let mut style_pos = egui::pos2(local.min.x, local.max.y + 10.0);
    if style_pos.y + style_size.y > canvas.max.y - 8.0 {
        style_pos.y = local.min.y - style_size.y - 10.0;
    }
    style_pos = clamp_panel(style_pos, style_size, canvas);

    // Python puts the style bar and the action bar on the same baseline.
    let action_size = egui::vec2(390.0, 52.0);
    let mut action_pos = egui::pos2(
        (local.max.x - action_size.x).max(style_pos.x + style_size.x + 8.0),
        style_pos.y,
    );
    if action_pos.x + action_size.x > canvas.max.x - 8.0 {
        action_pos.x = (canvas.max.x - action_size.x - 8.0).max(canvas.min.x + 8.0);
        action_pos.y = style_pos.y + style_size.y + 8.0;
    }
    action_pos = clamp_panel(action_pos, action_size, canvas);

    [
        egui::Rect::from_min_size(tool_pos, tool_size),
        egui::Rect::from_min_size(style_pos, style_size),
        egui::Rect::from_min_size(action_pos, action_size),
    ]
}

fn shot_color_rect(canvas: egui::Rect) -> egui::Rect {
    egui::Rect::from_min_size(
        canvas.min + egui::vec2(24.0, 80.0),
        egui::vec2(240.0, 150.0),
    )
}

/// Dashed rectangle, like Python's `(8, 4)` dash pattern.
fn paint_dashed_rect(painter: &egui::Painter, rect: egui::Rect, stroke: egui::Stroke) {
    for [from, to] in [
        [rect.left_top(), rect.right_top()],
        [rect.right_top(), rect.right_bottom()],
        [rect.right_bottom(), rect.left_bottom()],
        [rect.left_bottom(), rect.left_top()],
    ] {
        let delta = to - from;
        let length = delta.length();
        if length < 1.0 {
            continue;
        }
        let unit = delta / length;
        let mut start = 0.0;
        while start < length {
            let end = (start + 8.0).min(length);
            painter.line_segment([from + unit * start, from + unit * end], stroke);
            start = end + 4.0;
        }
    }
}

/// `capture_desktop_snapshot`: grab every monitor and composite them into one
/// image covering the whole virtual desktop. Python uses
/// `ImageGrab.grab(all_screens=True)` placed at the virtual origin, so a
/// multi-monitor desktop must not be cropped to the primary monitor.
pub(crate) fn capture_desktop() -> Result<(image::RgbaImage, egui::Rect), String> {
    match xcap::Monitor::all() {
        Ok(monitors) => composite_monitors(&monitors),
        Err(error) => {
            if cfg!(windows) {
                return Err(error.to_string());
            }
            capture_linux()
                .map(|image| {
                    let rect = egui::Rect::from_min_size(
                        egui::pos2(0.0, 0.0),
                        egui::vec2(image.width() as f32, image.height() as f32),
                    );
                    (image, rect)
                })
                .map_err(|linux| format!("{error}; {linux}"))
        }
    }
}

/// Convenience wrapper for callers that only need the pixels (recorder overlay).
pub(crate) fn capture_primary() -> Result<image::RgbaImage, String> {
    capture_desktop().map(|(image, _)| image)
}

fn composite_monitors(
    monitors: &[xcap::Monitor],
) -> Result<(image::RgbaImage, egui::Rect), String> {
    let mut placed = Vec::new();
    for monitor in monitors {
        let (Ok(x), Ok(y), Ok(width), Ok(height)) =
            (monitor.x(), monitor.y(), monitor.width(), monitor.height())
        else {
            continue;
        };
        if width == 0 || height == 0 {
            continue;
        }
        placed.push((x, y, width, height));
    }
    if placed.is_empty() {
        return Err("No monitor was found".to_string());
    }
    let min_x = placed.iter().map(|(x, _, _, _)| *x).min().unwrap_or(0);
    let min_y = placed.iter().map(|(_, y, _, _)| *y).min().unwrap_or(0);
    let max_x = placed
        .iter()
        .map(|(x, _, w, _)| *x + *w as i32)
        .max()
        .unwrap_or(0);
    let max_y = placed
        .iter()
        .map(|(_, y, _, h)| *y + *h as i32)
        .max()
        .unwrap_or(0);

    // A single monitor is the common case: return its capture untouched so the
    // fast path costs nothing extra.
    if placed.len() == 1 {
        let (x, y, _, _) = placed[0];
        let image = monitors
            .iter()
            .find(|monitor| {
                monitor.x().unwrap_or(i32::MIN) == x && monitor.y().unwrap_or(i32::MIN) == y
            })
            .ok_or_else(|| "No monitor was found".to_string())?
            .capture_image()
            .map_err(|error| error.to_string())?;
        let rect = egui::Rect::from_min_size(
            egui::pos2(x as f32, y as f32),
            egui::vec2(image.width() as f32, image.height() as f32),
        );
        return Ok((image, rect));
    }

    let total_w = (max_x - min_x).max(1) as u32;
    let total_h = (max_y - min_y).max(1) as u32;
    let mut canvas = image::RgbaImage::from_pixel(total_w, total_h, image::Rgba([0, 0, 0, 255]));
    let mut captured = 0usize;
    for monitor in monitors {
        let (Ok(x), Ok(y), Ok(_), Ok(_)) =
            (monitor.x(), monitor.y(), monitor.width(), monitor.height())
        else {
            continue;
        };
        let Ok(frame) = monitor.capture_image() else {
            continue;
        };
        captured += 1;
        let dx = (x - min_x).max(0) as u32;
        let dy = (y - min_y).max(0) as u32;
        image::imageops::overlay(&mut canvas, &frame, dx as i64, dy as i64);
    }
    if captured == 0 {
        return Err("Could not capture any monitor".to_string());
    }
    let rect = egui::Rect::from_min_size(
        egui::pos2(min_x as f32, min_y as f32),
        egui::vec2(total_w as f32, total_h as f32),
    );
    Ok((canvas, rect))
}

fn capture_linux() -> Result<image::RgbaImage, String> {
    let path = std::env::temp_dir().join(format!("md-shot-{}.png", std::process::id()));
    for command in md_core::recorder::linux_screenshot_commands(&path) {
        let mut process = std::process::Command::new(&command[0]);
        process.args(&command[1..]);
        md_core::ffmpeg::no_window(&mut process);
        if process
            .status()
            .map(|status| status.success())
            .unwrap_or(false)
            && path.is_file()
        {
            let image = image::open(&path).map_err(|error| error.to_string())?;
            let _ = std::fs::remove_file(&path);
            return Ok(image.to_rgba8());
        }
    }
    Err(
        "Could not capture the screen on Linux. Install grim, gnome-screenshot, scrot, or ImageMagick import."
            .into(),
    )
}

fn place_at(ui: &mut egui::Ui, rect: egui::Rect, add: impl FnOnce(&mut egui::Ui)) {
    ui.allocate_new_ui(egui::UiBuilder::new().max_rect(rect), add);
}

fn shot_hint(ui: &mut egui::Ui, pos: egui::Pos2) {
    place_at(
        ui,
        egui::Rect::from_min_size(pos, egui::vec2(430.0, 68.0)),
        |ui| {
            hud_frame().show(ui, |ui| {
                ui.set_max_width(400.0);
                ui.label(
                    egui::RichText::new("YScreenshot: drag to select an area")
                        .strong()
                        .color(theme::screenshot::HUD_TEXT),
                );
                ui.label(
                    egui::RichText::new("Use the side tools and bottom actions after selecting.")
                        .color(theme::screenshot::HUD_MUTED),
                );
            });
        },
    );
}

fn hud_frame() -> egui::Frame {
    egui::Frame::new()
        .fill(theme::screenshot::HUD_PANEL)
        .stroke(egui::Stroke::new(1.0_f32, theme::screenshot::HUD_BORDER))
        .inner_margin(egui::Margin::same(4))
        .corner_radius(egui::CornerRadius::same(6))
}

fn stack_button(ui: &mut egui::Ui, icon: &str, label: &str, active: bool) -> egui::Response {
    let (rect, response) = ui.allocate_exact_size(egui::vec2(58.0, 46.0), egui::Sense::click());
    let fill = if active {
        theme::screenshot::HUD_ACTIVE
    } else if response.hovered() {
        theme::screenshot::HUD_BORDER
    } else {
        theme::screenshot::HUD_PANEL
    };
    let fg = if active {
        theme::screenshot::HUD_BG
    } else {
        theme::screenshot::HUD_TEXT
    };
    ui.painter().rect_filled(rect, 4.0, fill);
    ui.painter().text(
        rect.center() - egui::vec2(0.0, 8.0),
        egui::Align2::CENTER_CENTER,
        icon,
        egui::FontId::proportional(16.0),
        fg,
    );
    ui.painter().text(
        rect.center() + egui::vec2(0.0, 12.0),
        egui::Align2::CENTER_CENTER,
        label,
        egui::FontId::proportional(11.0),
        fg,
    );
    response
}

fn mini_button(ui: &mut egui::Ui, label: &str) -> egui::Response {
    let width = (label.len() as f32 * 7.0 + 18.0).clamp(28.0, 72.0);
    let (rect, response) = ui.allocate_exact_size(egui::vec2(width, 28.0), egui::Sense::click());
    let fill = if response.hovered() {
        theme::screenshot::HUD_BORDER
    } else {
        theme::screenshot::SIZE_BG
    };
    ui.painter().rect_filled(rect, 4.0, fill);
    ui.painter().text(
        rect.center(),
        egui::Align2::CENTER_CENTER,
        label,
        egui::FontId::proportional(12.0),
        theme::screenshot::HUD_TEXT,
    );
    response
}

fn swatch_button(ui: &mut egui::Ui, rgb: [u8; 3], active: bool) -> egui::Response {
    let (rect, response) = ui.allocate_exact_size(egui::vec2(22.0, 22.0), egui::Sense::click());
    ui.painter()
        .rect_filled(rect, 4.0, egui::Color32::from_rgb(rgb[0], rgb[1], rgb[2]));
    if active || response.hovered() {
        ui.painter().rect_stroke(
            rect,
            4.0,
            egui::Stroke::new(2.0_f32, theme::screenshot::HUD_TEXT),
            egui::StrokeKind::Inside,
        );
    }
    response
}

fn clamp_panel(pos: egui::Pos2, size: egui::Vec2, bounds: egui::Rect) -> egui::Pos2 {
    egui::pos2(
        pos.x.clamp(
            bounds.min.x + 8.0,
            (bounds.max.x - size.x - 8.0).max(bounds.min.x),
        ),
        pos.y.clamp(
            bounds.min.y + 8.0,
            (bounds.max.y - size.y - 8.0).max(bounds.min.y),
        ),
    )
}

fn clamp_point(point: egui::Pos2, selection: Option<egui::Rect>) -> egui::Pos2 {
    let Some(selection) = selection else {
        return point;
    };
    egui::pos2(
        point.x.clamp(selection.min.x, selection.max.x),
        point.y.clamp(selection.min.y, selection.max.y),
    )
}

fn normalize_box(start: egui::Pos2, end: egui::Pos2, minimum: f32) -> Option<egui::Rect> {
    let rect = egui::Rect::from_two_pos(start, end);
    if rect.width() < minimum || rect.height() < minimum {
        None
    } else {
        Some(rect)
    }
}

fn rgba(color: [u8; 3], alpha: u8) -> egui::Color32 {
    egui::Color32::from_rgba_unmultiplied(color[0], color[1], color[2], alpha)
}

fn ellipse_points(start: egui::Pos2, end: egui::Pos2) -> Vec<egui::Pos2> {
    let rect = egui::Rect::from_two_pos(start, end);
    let center = rect.center();
    let radius = rect.size() * 0.5;
    (0..72)
        .map(|step| {
            let angle = step as f32 / 72.0 * std::f32::consts::TAU;
            egui::pos2(
                center.x + radius.x * angle.cos(),
                center.y + radius.y * angle.sin(),
            )
        })
        .collect()
}

fn triangle_points(start: egui::Pos2, end: egui::Pos2) -> [egui::Pos2; 3] {
    let rect = egui::Rect::from_two_pos(start, end);
    [
        egui::pos2(rect.center().x, rect.min.y),
        rect.left_bottom(),
        rect.right_bottom(),
    ]
}

fn paint_arrow(
    painter: &egui::Painter,
    start: egui::Pos2,
    end: egui::Pos2,
    color: egui::Color32,
    width: f32,
) {
    let delta = end - start;
    if delta.length() < 2.0 {
        return;
    }
    painter.line_segment([start, end], egui::Stroke::new(width, color));
    let angle = delta.y.atan2(delta.x);
    let head = width.max(4.0) * 3.0;
    let spread = width.max(4.0) * 1.8;
    let left = egui::pos2(
        end.x - head * angle.cos() + spread * angle.sin(),
        end.y - head * angle.sin() - spread * angle.cos(),
    );
    let right = egui::pos2(
        end.x - head * angle.cos() - spread * angle.sin(),
        end.y - head * angle.sin() + spread * angle.cos(),
    );
    painter.add(egui::Shape::convex_polygon(
        vec![end, left, right],
        color,
        egui::Stroke::NONE,
    ));
}

fn raster_arrow(
    image: &mut RgbaImage,
    start: egui::Pos2,
    end: egui::Pos2,
    width: f32,
    color: [u8; 3],
) {
    stroke_line(image, start, end, width, color, 255);
    let delta = end - start;
    if delta.length() < 2.0 {
        return;
    }
    let angle = delta.y.atan2(delta.x);
    let head = width.max(4.0) * 3.0;
    let spread = width.max(4.0) * 1.8;
    let left = egui::pos2(
        end.x - head * angle.cos() + spread * angle.sin(),
        end.y - head * angle.sin() - spread * angle.cos(),
    );
    let right = egui::pos2(
        end.x - head * angle.cos() - spread * angle.sin(),
        end.y - head * angle.sin() + spread * angle.cos(),
    );
    let steps = 12;
    for step in 0..=steps {
        let t = step as f32 / steps as f32;
        let point = left + (right - left) * t;
        stroke_line(image, end, point, width.max(2.0), color, 255);
    }
}

fn raster_ellipse(
    image: &mut RgbaImage,
    start: egui::Pos2,
    end: egui::Pos2,
    width: f32,
    color: [u8; 3],
) {
    let rect = egui::Rect::from_two_pos(start, end);
    let center = rect.center();
    let radius = egui::vec2(rect.width() / 2.0, rect.height() / 2.0);
    if radius.x < 1.0 || radius.y < 1.0 {
        return;
    }
    let steps = 72;
    let mut previous = egui::pos2(center.x + radius.x, center.y);
    for step in 1..=steps {
        let angle = step as f32 / steps as f32 * std::f32::consts::TAU;
        let point = egui::pos2(
            center.x + radius.x * angle.cos(),
            center.y + radius.y * angle.sin(),
        );
        stroke_line(image, previous, point, width, color, 255);
        previous = point;
    }
}

fn stroke_line(
    image: &mut RgbaImage,
    start: egui::Pos2,
    end: egui::Pos2,
    width: f32,
    color: [u8; 3],
    alpha: u8,
) {
    let delta = end - start;
    let steps = delta.length().max(1.0) as i32;
    for step in 0..=steps {
        let t = step as f32 / steps as f32;
        fill_disk(image, start + delta * t, width / 2.0, color, alpha);
    }
}

fn fill_disk(image: &mut RgbaImage, center: egui::Pos2, radius: f32, color: [u8; 3], alpha: u8) {
    let radius = radius.max(0.5);
    let min_x = (center.x - radius).floor() as i32;
    let max_x = (center.x + radius).ceil() as i32;
    let min_y = (center.y - radius).floor() as i32;
    let max_y = (center.y + radius).ceil() as i32;
    for y in min_y..=max_y {
        for x in min_x..=max_x {
            let dx = x as f32 - center.x;
            let dy = y as f32 - center.y;
            if dx * dx + dy * dy <= radius * radius {
                blend(image, x, y, color, alpha);
            }
        }
    }
}

fn blend(image: &mut RgbaImage, x: i32, y: i32, color: [u8; 3], alpha: u8) {
    if x < 0 || y < 0 || x as u32 >= image.width() || y as u32 >= image.height() {
        return;
    }
    let pixel = image.get_pixel_mut(x as u32, y as u32);
    if alpha == 255 {
        *pixel = image::Rgba([color[0], color[1], color[2], 255]);
        return;
    }
    let cover = alpha as f32 / 255.0;
    for channel in 0..3 {
        let src = color[channel] as f32;
        let dst = pixel[channel] as f32;
        pixel[channel] = (src * cover + dst * (1.0 - cover)).round() as u8;
    }
    pixel[3] = 255;
}

fn draw_text_pixels(
    image: &mut RgbaImage,
    origin: (i32, i32),
    text: &str,
    color: [u8; 3],
    px: f32,
) {
    let Some(font) = segoe_font() else {
        return;
    };
    let scaled = font.as_scaled(ab_glyph::PxScale::from(px.max(8.0)));
    let mut caret_x = origin.0 as f32;
    let mut baseline = origin.1 as f32 + scaled.ascent();
    let line_height = scaled.height() + 4.0;
    for ch in text.chars() {
        if ch == '\n' {
            caret_x = origin.0 as f32;
            baseline += line_height;
            continue;
        }
        let glyph = scaled.scaled_glyph(ch);
        if let Some(outline) = scaled.outline_glyph(glyph.clone()) {
            let bounds = outline.px_bounds();
            outline.draw(|x, y, coverage| {
                let px = (caret_x + bounds.min.x).floor() as i32 + x as i32;
                let py = (baseline + bounds.min.y).floor() as i32 + y as i32;
                blend(image, px, py, color, (coverage * 255.0) as u8);
            });
        }
        caret_x += scaled.h_advance(glyph.id);
    }
}

fn segoe_font() -> Option<&'static ab_glyph::FontVec> {
    static FONT: OnceLock<Option<ab_glyph::FontVec>> = OnceLock::new();
    FONT.get_or_init(|| {
        let bytes = std::fs::read(r"C:\Windows\Fonts\segoeuib.ttf").ok()?;
        ab_glyph::FontVec::try_from_vec(bytes).ok()
    })
    .as_ref()
}
