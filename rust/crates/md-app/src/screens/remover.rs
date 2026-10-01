//! Background Remover window. Dark palette from `background_remover_app.py`.

use eframe::egui;
use md_core::bg;

use crate::app::MediaApp;
use crate::msg::AppMsg;
use crate::theme;

impl MediaApp {
    pub fn remover_ui(&mut self, ui: &mut egui::Ui) {
        let mut choose = false;
        let mut paste = false;
        let mut save = false;
        let mut clear = false;
        let mut delete_models = false;
        let mut copy = false;

        ui.label(
            egui::RichText::new("Background Remover")
                .size(18.0)
                .strong()
                .color(theme::remover::TEXT),
        );
        ui.label(
            egui::RichText::new(self.remover_status())
                .size(12.0)
                .color(theme::remover::MUTED),
        );
        ui.add_space(8.0);
        ui.horizontal(|ui| {
            if theme::color_button(
                ui,
                "Open",
                theme::remover::ACCENT_HOVER,
                theme::ON_ACCENT,
                theme::remover::ACCENT,
                egui::vec2(72.0, 30.0),
                true,
            )
            .clicked()
            {
                choose = true;
            }
            ui.add_space(6.0);
            if theme::color_button(
                ui,
                "Paste",
                theme::remover::BUTTON,
                theme::remover::TEXT,
                theme::remover::BUTTON_HOVER,
                egui::vec2(72.0, 30.0),
                true,
            )
            .clicked()
            {
                paste = true;
            }
            ui.add_space(6.0);
            if theme::color_button_dim(
                ui,
                "Save PNG",
                theme::remover::SUCCESS,
                theme::ON_ACCENT,
                theme::PRESSED,
                egui::vec2(96.0, 30.0),
                !self.bg_running && self.bg_result.is_some(),
                egui::Color32::from_rgb(0x37, 0x41, 0x51),
                egui::Color32::from_rgb(0x9C, 0xA3, 0xAF),
            )
            .clicked()
            {
                save = true;
            }
            ui.add_space(6.0);
            if theme::color_button(
                ui,
                "Clear",
                theme::remover::BUTTON,
                theme::remover::TEXT,
                theme::remover::BUTTON_HOVER,
                egui::vec2(72.0, 30.0),
                true,
            )
            .clicked()
            {
                clear = true;
            }
        });

        ui.add_space(8.0);
        egui::Frame::new()
            .fill(theme::remover::SURFACE)
            .inner_margin(egui::Margin::same(10))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new("Model")
                            .strong()
                            .color(theme::remover::TEXT),
                    );
                    let combo_width = (ui.available_width() - 250.0).max(160.0);
                    egui::ComboBox::from_id_salt("bg-model")
                        .width(combo_width)
                        .selected_text(bg::model_menu_label(&self.model_name))
                        .show_ui(ui, |ui| {
                            for name in bg::MODEL_MENU_ORDER {
                                let label = bg::model_menu_label(name);
                                if ui
                                    .selectable_label(self.model_name == name, label)
                                    .clicked()
                                {
                                    self.select_model(name);
                                }
                            }
                        });
                    ui.checkbox(
                        &mut self.refine_edges,
                        egui::RichText::new("Refine edges").color(theme::remover::TEXT),
                    );
                    if theme::color_button(
                        ui,
                        "Delete models",
                        theme::remover::DANGER,
                        theme::ON_ACCENT,
                        theme::PRESSED,
                        egui::vec2(120.0, 28.0),
                        true,
                    )
                    .clicked()
                    {
                        delete_models = true;
                    }
                });
                if let Some(info) = bg::model_info(&self.model_name) {
                    if info.premium && !bg::is_model_cached(&self.model_name) {
                        ui.checkbox(
                            &mut self.bg_confirm_premium,
                            egui::RichText::new("I agree to download this premium model")
                                .color(theme::remover::TEXT),
                        );
                    }
                }
            });
        ui.add_space(6.0);
        ui.label(
            egui::RichText::new(bg::describe_model_choice(&self.model_name))
                .size(12.0)
                .color(theme::remover::MUTED),
        );

        ui.add_space(8.0);
        let preview_height = ui.available_height().max(240.0);
        let original = self.bg_original.clone();
        let result = self.bg_preview.clone();
        let original_detail = self.bg_original_detail.clone();
        let result_detail = self.bg_result_detail.clone();
        let can_copy = self.bg_result.is_some();
        ui.columns(2, |columns| {
            columns[0].set_min_height(preview_height);
            columns[1].set_min_height(preview_height);
            paint_preview(
                &mut columns[0],
                "Original",
                &original_detail,
                original,
                preview_height,
                "Open a photo",
                false,
                false,
            );
            if paint_preview(
                &mut columns[1],
                "Result",
                &result_detail,
                result,
                preview_height,
                "Result",
                true,
                can_copy,
            ) {
                copy = true;
            }
        });

        if choose {
            if let Some(path) = rfd::FileDialog::new()
                .add_filter(
                    "Images",
                    &["png", "jpg", "jpeg", "webp", "bmp", "gif", "tif", "tiff"],
                )
                .pick_file()
            {
                let stored = path.display().to_string();
                self.load_original(ui.ctx(), &stored, &stored);
                self.start_remove();
            }
        }
        if paste {
            self.paste_clipboard_image(ui.ctx());
        }
        if save {
            self.save_result();
        }
        if copy {
            self.copy_result();
        }
        if clear {
            self.bg_input.clear();
            self.bg_original = None;
            self.bg_preview = None;
            self.bg_result = None;
            self.bg_original_detail = "Original".to_string();
            self.bg_result_detail = "Result".to_string();
            self.bg_status = "Open an image or press Ctrl+V to paste one".to_string();
        }
        if delete_models {
            self.confirm_delete_models();
        }
    }

    /// `_on_model_changed` — selecting a premium model that is not cached wants
    /// explicit consent; declining reverts to the previously selected model.
    fn select_model(&mut self, name: &str) {
        let key = bg::resolve_model_key(Some(name));
        let premium = bg::is_premium(key);
        let cached = bg::is_model_cached(key);
        if premium && !cached && !self.bg_confirm_premium {
            self.model_name = self.last_model_name.clone();
            self.bg_confirm_premium = false;
            self.bg_status = "Kept classic model — premium download cancelled.".to_string();
            return;
        }
        self.last_model_name = key.to_string();
        self.model_name = key.to_string();
        if cached {
            self.bg_status = format!(
                "{} is already downloaded — ready.",
                bg::model_short_label(key)
            );
        } else if premium {
            self.bg_confirm_premium = true;
            self.bg_status = format!(
                "Selected {}. It will download when you open an image.",
                bg::model_short_label(key)
            );
        } else {
            self.bg_status = bg::describe_model_choice(key);
        }
    }

    /// `delete_selected_model` — `askyesno("Delete model", ...)` listing the
    /// resolved path and size before anything is removed.
    fn confirm_delete_models(&mut self) {
        let paths: Vec<std::path::PathBuf> = bg::model_paths(&self.model_name)
            .into_iter()
            .filter(|path| path.is_file())
            .collect();
        if paths.is_empty() {
            self.show_info(
                "Delete model",
                format!(
                    "{} is not downloaded yet.",
                    bg::model_short_label(&self.model_name)
                ),
            );
            return;
        }
        let bytes: u64 = paths
            .iter()
            .filter_map(|path| std::fs::metadata(path).ok())
            .map(|meta| meta.len())
            .sum();
        let mb = bytes as f64 / (1024.0 * 1024.0);
        let label = bg::model_short_label(&self.model_name);
        let message = if paths.len() == 1 {
            format!(
                "Delete the cached model {label}?\n\n{}\n({mb:.0} MB)",
                paths[0].display()
            )
        } else {
            format!(
                "Delete all cached files for {label}?\n\n{} files\n({mb:.0} MB)",
                paths.len()
            )
        };
        self.show_yes_no(
            "Delete model",
            &message,
            crate::app::ConfirmAction::DeleteModels,
        );
    }

    /// Confirmed deletion path for `ConfirmAction::DeleteModels`.
    pub fn delete_models(&mut self) {
        let mut removed = 0usize;
        let mut bytes = 0u64;
        for path in bg::model_paths(&self.model_name) {
            if path.is_file() {
                bytes += std::fs::metadata(&path).map(|meta| meta.len()).unwrap_or(0);
                if std::fs::remove_file(&path).is_ok() {
                    removed += 1;
                }
            }
        }
        let mb = bytes as f64 / (1024.0 * 1024.0);
        self.bg_status = format!("Deleted {removed} model(s) ({mb:.0} MB).");
    }

    fn remover_status(&self) -> String {
        if !self.bg_status.is_empty() {
            return self.bg_status.clone();
        }
        if self.bg_running {
            return format!("Using {}…", bg::model_short_label(&self.model_name));
        }
        if bg::is_model_cached(&self.model_name) {
            "Ready.".to_string()
        } else {
            "Open an image or press Ctrl+V to paste one".to_string()
        }
    }

    fn load_original(&mut self, ctx: &egui::Context, path: &str, label: &str) {
        self.bg_input = path.to_string();
        self.bg_preview = None;
        self.bg_result = None;
        self.bg_result_detail = "Result".to_string();
        if let Some((texture, width, height)) = load_image_texture(ctx, path) {
            self.bg_original = Some(texture);
            let name = std::path::Path::new(label)
                .file_name()
                .and_then(|name| name.to_str())
                .unwrap_or(label);
            self.bg_original_detail = format!("{name}  {width}x{height}");
        }
    }

    fn save_result(&mut self) {
        let Some(image) = self.bg_result.clone() else {
            self.show_error("Error", "No processed image to save.");
            return;
        };
        let Some(path) = rfd::FileDialog::new()
            .add_filter("PNG files", &["png"])
            .set_file_name("background_removed.png")
            .save_file()
        else {
            return;
        };
        match image.save(&path) {
            Ok(()) => {
                let name = path
                    .file_name()
                    .and_then(|name| name.to_str())
                    .unwrap_or("image.png");
                self.bg_status = format!("Saved {name}");
                self.show_info("Saved", "Image saved.");
            }
            Err(error) => self.show_error("Error", format!("Failed to save image: {error}")),
        }
    }

    fn copy_result(&mut self) {
        let Some(image) = self.bg_result.clone() else {
            self.bg_status = "No result to copy yet.".to_string();
            return;
        };
        let Ok(mut clipboard) = arboard::Clipboard::new() else {
            self.show_error("Copy", "Could not open the clipboard.");
            return;
        };
        let clipboard_image = arboard::ImageData {
            width: image.width() as usize,
            height: image.height() as usize,
            bytes: std::borrow::Cow::Owned(image.into_raw()),
        };
        if clipboard.set_image(clipboard_image).is_err() {
            self.show_error("Copy", "Could not copy the result image.");
            return;
        }
        self.bg_status = "Result image copied. Paste it with Ctrl+V in another app.".to_string();
    }

    fn paste_clipboard_image(&mut self, ctx: &egui::Context) {
        let Ok(mut clipboard) = arboard::Clipboard::new() else {
            self.show_error("Paste", "Could not read the clipboard.");
            return;
        };
        let Ok(image) = clipboard.get_image() else {
            self.show_error("Paste", "The clipboard does not contain an image.");
            return;
        };
        let width = image.width as u32;
        let height = image.height as u32;
        let Some(rgba) = image::RgbaImage::from_raw(width, height, image.bytes.into_owned()) else {
            self.show_error("Paste", "Could not decode the clipboard image.");
            return;
        };
        let path = std::env::temp_dir().join(format!("md-paste-{}.png", std::process::id()));
        if rgba.save(&path).is_err() {
            self.show_error("Paste", "Could not store the clipboard image.");
            return;
        }
        let stored = path.display().to_string();
        self.load_original(ctx, &stored, "Clipboard");
        self.bg_original_detail = format!("Clipboard  {}x{}", rgba.width(), rgba.height());
        self.start_remove();
    }

    pub fn start_remove(&mut self) {
        if self.bg_input.is_empty() {
            self.show_error("Background remover", "Choose an image first.");
            return;
        }
        let premium = bg::is_premium(&self.model_name);
        let cached = bg::is_model_cached(&self.model_name);
        if premium && !cached && !self.bg_confirm_premium {
            self.show_error(
                "Premium model",
                bg::premium_not_installed_message(&self.model_name),
            );
            return;
        }

        self.bg_running = true;
        self.bg_status = if cached {
            format!("Using {}…", bg::model_short_label(&self.model_name))
        } else {
            format!("Downloading {}…", bg::model_short_label(&self.model_name))
        };
        self.loading = Some(self.bg_status.clone());
        let input = self.bg_input.clone();
        let model = self.model_name.clone();
        let refine = self.refine_edges;
        let allow_download = !premium || self.bg_confirm_premium || cached;
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            let result = (|| -> Result<String, String> {
                let image = image::open(&input).map_err(|error| error.to_string())?;
                let rgba = bg::remove_background(
                    &image,
                    &model,
                    allow_download,
                    refine,
                    &mut |message| {
                        let _ = tx.send(AppMsg::Bg(message));
                    },
                )?;
                let _ = tx.send(AppMsg::BgPreview(rgba));
                Ok("Done. Click ⧉ on the result to copy, or save the PNG.".to_string())
            })();
            let _ = tx.send(AppMsg::BgDone(result));
        });
    }
}

#[allow(clippy::too_many_arguments)]
fn paint_preview(
    ui: &mut egui::Ui,
    title: &str,
    detail: &str,
    texture: Option<egui::TextureHandle>,
    height: f32,
    placeholder: &str,
    checker: bool,
    copy_enabled: bool,
) -> bool {
    let mut copied = false;
    egui::Frame::new()
        .fill(theme::remover::CARD)
        .inner_margin(egui::Margin::same(8))
        .show(ui, |ui| {
            ui.label(
                egui::RichText::new(title)
                    .strong()
                    .color(theme::remover::TEXT),
            );
            ui.label(
                egui::RichText::new(detail)
                    .size(12.0)
                    .color(theme::remover::MUTED),
            );
            ui.add_space(6.0);
            let canvas_height = (height - 52.0).max(180.0);
            let canvas_width = ui.available_width();
            let (rect, _) = ui.allocate_exact_size(
                egui::vec2(canvas_width, canvas_height),
                egui::Sense::hover(),
            );
            // Python always draws the transparency grid on the result panel so
            // removed pixels read as transparent rather than black.
            if checker {
                paint_checker(ui, rect);
            } else {
                ui.painter().rect_filled(rect, 0.0, theme::remover::CANVAS);
            }
            if let Some(texture) = texture {
                let size = texture.size_vec2();
                let scale = (rect.width() / size.x)
                    .min(rect.height() / size.y)
                    .clamp(0.05, 1.0);
                let drawn = size * scale;
                let image_rect = egui::Rect::from_center_size(rect.center(), drawn);
                ui.painter().image(
                    texture.id(),
                    image_rect,
                    egui::Rect::from_min_max(egui::pos2(0.0, 0.0), egui::pos2(1.0, 1.0)),
                    egui::Color32::WHITE,
                );
            } else {
                ui.painter().text(
                    rect.center(),
                    egui::Align2::CENTER_CENTER,
                    placeholder,
                    egui::FontId::new(13.0, egui::FontFamily::Proportional),
                    theme::remover::SOFT,
                );
            }
            if checker {
                let clip = ui.clip_rect();
                let mut origin = rect.right_bottom() - egui::vec2(42.0, 42.0);
                origin.x = origin.x.min(clip.right() - 40.0);
                origin.y = origin.y.min(clip.bottom() - 40.0);
                let button = egui::Rect::from_min_size(origin, egui::vec2(32.0, 32.0));
                let response = ui.interact(
                    button,
                    ui.id().with("copy-result"),
                    if copy_enabled {
                        egui::Sense::click()
                    } else {
                        egui::Sense::hover()
                    },
                );
                ui.painter()
                    .rect_filled(button, 4.0, theme::remover::ACCENT);
                ui.painter().text(
                    button.center(),
                    egui::Align2::CENTER_CENTER,
                    "⧉",
                    egui::FontId::new(16.0, egui::FontFamily::Proportional),
                    egui::Color32::from_rgb(0x06, 0x11, 0x1E),
                );
                if response.clicked() {
                    copied = true;
                }
            }
        });
    copied
}

fn paint_checker(ui: &egui::Ui, rect: egui::Rect) {
    let dark = egui::Color32::from_rgb(0x1A, 0x27, 0x3A);
    let light = egui::Color32::from_rgb(0x24, 0x36, 0x4E);
    ui.painter().rect_filled(rect, 0.0, dark);
    let size = 16.0;
    let mut y = rect.top();
    let mut row = 0;
    while y < rect.bottom() {
        let mut x = rect.left();
        let mut col = 0;
        while x < rect.right() {
            if (row + col) % 2 == 0 {
                let cell = egui::Rect::from_min_max(
                    egui::pos2(x, y),
                    egui::pos2((x + size).min(rect.right()), (y + size).min(rect.bottom())),
                );
                ui.painter().rect_filled(cell, 0.0, light);
            }
            x += size;
            col += 1;
        }
        y += size;
        row += 1;
    }
}

fn load_image_texture(ctx: &egui::Context, path: &str) -> Option<(egui::TextureHandle, u32, u32)> {
    let image = image::open(path).ok()?.to_rgba8();
    let width = image.width();
    let height = image.height();
    let color =
        egui::ColorImage::from_rgba_unmultiplied([width as usize, height as usize], image.as_raw());
    Some((
        ctx.load_texture("bg-original", color, egui::TextureOptions::LINEAR),
        width,
        height,
    ))
}
