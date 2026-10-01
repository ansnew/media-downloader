//! Modal dialog equivalents of Python's `messagebox` / `filedialog` / `simpledialog`
//! helpers (`show_error_dialog`, `show_url_validation_dialog`, `show_loading`).

/// Generic error dialog: title, summary, expandable details, suggestion, copy button.
/// Mirrors Python's `show_error_dialog(title, summary, details, suggestion)`.
#[derive(Clone, Default)]
pub struct ErrorDialog {
    pub title: String,
    pub summary: String,
    pub details: String,
    pub suggestion: String,
}

impl ErrorDialog {
    pub fn new(title: impl Into<String>, summary: impl Into<String>) -> Self {
        Self {
            title: title.into(),
            summary: summary.into(),
            details: String::new(),
            suggestion: String::new(),
        }
    }

    pub fn with_details(mut self, details: impl Into<String>) -> Self {
        self.details = details.into();
        self
    }

    pub fn with_suggestion(mut self, suggestion: impl Into<String>) -> Self {
        self.suggestion = suggestion.into();
        self
    }

    /// The text Python puts on the clipboard from "Copy Details".
    pub fn clipboard_text(&self) -> String {
        let mut text = format!("{}\n\n{}", self.title, self.summary);
        if !self.details.trim().is_empty() {
            text.push_str(&format!("\n\nDetails:\n{}", self.details));
        }
        if !self.suggestion.trim().is_empty() {
            text.push_str(&format!("\n\nSuggestion:\n{}", self.suggestion));
        }
        text
    }
}

/// URL validation dialog (`show_url_validation_dialog`): an editable URL, a hint
/// message, "Paste Clipboard" and "Go to URL Box".
#[derive(Clone)]
pub struct UrlDialog {
    pub title: String,
    pub text: String,
    pub message: String,
    pub accept_label: String,
}

impl UrlDialog {
    pub fn new(current: impl Into<String>, message: impl Into<String>) -> Self {
        Self {
            title: "Enter Media URL".into(),
            text: current.into(),
            message: message.into(),
            accept_label: "Go to URL Box".into(),
        }
    }

    pub fn with_title(mut self, title: impl Into<String>) -> Self {
        self.title = title.into();
        self
    }

    pub fn with_accept_label(mut self, label: impl Into<String>) -> Self {
        self.accept_label = label.into();
        self
    }
}

/// A yes/no confirmation (`messagebox.askyesno`), or a yes/no/cancel one
/// (`messagebox.askyesnocancel`) when `with_cancel` is set.
#[derive(Clone)]
pub struct ConfirmDialog {
    pub title: String,
    pub message: String,
    pub with_cancel: bool,
}

/// What the caller should do after rendering a dialog.
pub enum DialogOutcome<T> {
    /// Keep the dialog open.
    Open,
    /// Dialog dismissed without a value.
    Closed,
    /// Dialog accepted with a value.
    Accepted(T),
}

impl ErrorDialog {
    pub fn show(&mut self, ctx: &egui::Context) -> bool {
        let mut open = true;
        let mut dismissed = false;
        egui::Window::new(&self.title)
            .collapsible(false)
            .resizable(true)
            .default_width(470.0)
            .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
            .show(ctx, |ui| {
                ui.set_max_width(470.0);
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new("⚠")
                            .size(22.0)
                            .color(crate::theme::DANGER),
                    );
                    ui.vertical(|ui| {
                        ui.label(
                            egui::RichText::new(&self.title)
                                .size(16.0)
                                .strong()
                                .color(crate::theme::DANGER),
                        );
                        ui.label(egui::RichText::new(&self.summary).size(13.0));
                    });
                });
                if !self.details.trim().is_empty() {
                    ui.add_space(8.0);
                    egui::CollapsingHeader::new("Details")
                        .default_open(true)
                        .show(ui, |ui| {
                            egui::Frame::new()
                                .fill(crate::theme::SUNKEN)
                                .corner_radius(egui::CornerRadius::same(6))
                                .inner_margin(egui::Margin::same(8))
                                .show(ui, |ui| {
                                    egui::ScrollArea::vertical()
                                        .max_height(170.0)
                                        .auto_shrink([false, false])
                                        .show(ui, |ui| {
                                            ui.add(egui::Label::new(
                                                egui::RichText::new(&self.details)
                                                    .monospace()
                                                    .size(12.0),
                                            ));
                                        });
                                });
                        });
                }
                if !self.suggestion.trim().is_empty() {
                    ui.add_space(8.0);
                    egui::Frame::new()
                        .fill(crate::theme::PRIMARY_SOFT)
                        .corner_radius(egui::CornerRadius::same(6))
                        .inner_margin(egui::Margin::symmetric(10, 6))
                        .show(ui, |ui| {
                            ui.label(
                                egui::RichText::new(&self.suggestion)
                                    .size(12.0)
                                    .color(crate::theme::PRIMARY_DARK),
                            );
                        });
                }
                ui.add_space(12.0);
                ui.horizontal(|ui| {
                    if ui.add(crate::theme::ghost_button("Copy Details")).clicked() {
                        copy_text(&self.clipboard_text());
                    }
                    if ui.add(crate::theme::primary_button("Close")).clicked() {
                        dismissed = true;
                    }
                });
            });
        if dismissed {
            open = false;
        }
        open
    }
}

impl UrlDialog {
    pub fn show(&mut self, ctx: &egui::Context) -> DialogOutcome<String> {
        let mut outcome = DialogOutcome::Open;
        egui::Window::new(&self.title)
            .collapsible(false)
            .resizable(false)
            .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
            .show(ctx, |ui| {
                ui.set_min_width(470.0);
                ui.label(
                    egui::RichText::new("URL")
                        .size(12.0)
                        .strong()
                        .color(crate::theme::MUTED),
                );
                ui.add(
                    egui::TextEdit::singleline(&mut self.text)
                        .desired_width(450.0)
                        .hint_text("Example: https://www.youtube.com/watch?v=example")
                        .margin(egui::Margin::symmetric(10, 8)),
                );
                if !self.message.trim().is_empty() {
                    ui.add_space(6.0);
                    egui::Frame::new()
                        .fill(crate::theme::DANGER_SOFT)
                        .corner_radius(egui::CornerRadius::same(6))
                        .inner_margin(egui::Margin::symmetric(10, 6))
                        .show(ui, |ui| {
                            ui.label(
                                egui::RichText::new(&self.message)
                                    .size(12.0)
                                    .color(crate::theme::DANGER),
                            );
                        });
                }
                ui.add_space(10.0);
                ui.horizontal(|ui| {
                    if ui
                        .add(crate::theme::ghost_button("Paste Clipboard"))
                        .clicked()
                    {
                        if let Some(text) = paste_text() {
                            self.text = text;
                        }
                    }
                    if ui
                        .add(crate::theme::primary_button(self.accept_label.clone()))
                        .clicked()
                    {
                        outcome = DialogOutcome::Accepted(self.text.clone());
                    }
                    if ui.add(crate::theme::ghost_button("Close")).clicked() {
                        outcome = DialogOutcome::Closed;
                    }
                });
            });
        outcome
    }
}

impl ConfirmDialog {
    pub fn show(&mut self, ctx: &egui::Context) -> DialogOutcome<bool> {
        let mut outcome = DialogOutcome::Open;
        let mut open = true;
        egui::Window::new(&self.title)
            .collapsible(false)
            .resizable(false)
            .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
            .show(ctx, |ui| {
                ui.set_max_width(460.0);
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new("❓")
                            .size(20.0)
                            .color(crate::theme::PRIMARY),
                    );
                    ui.label(egui::RichText::new(&self.message).size(13.0));
                });
                ui.add_space(12.0);
                ui.horizontal(|ui| {
                    if ui.add(crate::theme::primary_button("Yes")).clicked() {
                        outcome = DialogOutcome::Accepted(true);
                        open = false;
                    }
                    if ui.add(crate::theme::ghost_button("No")).clicked() {
                        outcome = DialogOutcome::Accepted(false);
                        open = false;
                    }
                    if self.with_cancel && ui.add(crate::theme::ghost_button("Cancel")).clicked() {
                        outcome = DialogOutcome::Closed;
                        open = false;
                    }
                });
            });
        let _ = open;
        outcome
    }
}

/// Loading overlay (`show_loading` / `hide_loading`).
pub fn loading_overlay(ctx: &egui::Context, message: &str) {
    egui::Window::new("Working")
        .collapsible(false)
        .resizable(false)
        .title_bar(false)
        .anchor(egui::Align2::CENTER_CENTER, egui::Vec2::ZERO)
        .show(ctx, |ui| {
            ui.set_min_width(280.0);
            ui.horizontal(|ui| {
                ui.spinner();
                ui.add_space(4.0);
                ui.label(egui::RichText::new(message).size(13.0));
            });
        });
}

pub fn copy_text(text: &str) {
    if let Ok(mut clipboard) = arboard::Clipboard::new() {
        let _ = clipboard.set_text(text.to_string());
    }
}

pub fn paste_text() -> Option<String> {
    arboard::Clipboard::new().ok()?.get_text().ok()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn error_clipboard_text_includes_all_sections() {
        let dialog = ErrorDialog::new("Download Error", "Download failed: 403")
            .with_details("HTTP 403 Forbidden")
            .with_suggestion("Try again later");
        let text = dialog.clipboard_text();
        assert!(text.contains("Download Error"));
        assert!(text.contains("HTTP 403 Forbidden"));
        assert!(text.contains("Try again later"));
    }
}
