//! The IDM-style "Download List" window (`open_download_list_window`).

use eframe::egui;
use md_core::direct::DirectRecord;

use crate::app::{ConfirmAction, MediaApp};
use crate::theme;

/// Python's `update_download_list_action_states` — every action button is gated
/// by the selected record's state, not always-on.
#[derive(Clone, Copy, Default)]
struct ActionStates {
    resume: bool,
    pause: bool,
    cancel: bool,
    replace: bool,
    open_file: bool,
    open_folder: bool,
    delete: bool,
}

impl MediaApp {
    pub fn download_list_ui(&mut self, ui: &mut egui::Ui) {
        let mut add_current = false;
        let mut add_url = false;
        let mut resume = false;
        let mut pause = false;
        let mut cancel = false;
        let mut replace = false;
        let mut open_file = false;
        let mut open_folder = false;
        let mut delete = false;
        let mut clear_finished = false;
        let mut refresh = false;

        // Python `refresh_download_list_window` auto-selects the previous
        // selection, else the first row.
        let records = self.downloads.records();
        let selection_valid = self
            .selected_download
            .as_ref()
            .is_some_and(|id| records.iter().any(|record| &record.id == id));
        if !selection_valid {
            self.selected_download = records.first().map(|record| record.id.clone());
        }
        let selected = self.selected_download.clone();
        let selected_record = selected
            .as_ref()
            .and_then(|id| records.iter().find(|record| &record.id == id));
        let states = action_states(self, selected_record);

        egui::Frame::new()
            .fill(theme::LIGHT_GRAY)
            .inner_margin(egui::Margin::symmetric(10, 8))
            .show(ui, |ui| {
                ui.set_min_width((self.content_width - 20.0).max(480.0));
                ui.label(
                    egui::RichText::new("📋 Download List")
                        .size(17.0)
                        .strong()
                        .color(theme::TEXT),
                );
                ui.label(
                    egui::RichText::new(
                        "IDM-style queue: add links, resume/pause, replace broken URLs, and manage history.",
                    )
                    .size(11.0)
                    .color(theme::MUTED),
                );
            });
        ui.add_space(8.0);

        egui::Frame::new()
            .fill(theme::LIGHT_GRAY)
            .inner_margin(egui::Margin::same(8))
            .show(ui, |ui| {
                let left = [
                    (
                        "➕ Add Current URL",
                        egui::Color32::from_rgb(0x25, 0x63, 0xEB),
                        true,
                        Gated::AddCurrent,
                    ),
                    (
                        "🔗 Add URL",
                        egui::Color32::from_rgb(0x1D, 0x4E, 0xD8),
                        true,
                        Gated::AddUrl,
                    ),
                    (
                        "▶ Resume",
                        egui::Color32::from_rgb(0x08, 0x91, 0xB2),
                        states.resume,
                        Gated::Resume,
                    ),
                    (
                        "⏸ Pause",
                        egui::Color32::from_rgb(0xD9, 0x77, 0x06),
                        states.pause,
                        Gated::Pause,
                    ),
                    (
                        "✖ Cancel",
                        egui::Color32::from_rgb(0xDC, 0x26, 0x26),
                        states.cancel,
                        Gated::Cancel,
                    ),
                    (
                        "🔄 Replace Link",
                        egui::Color32::from_rgb(0x7C, 0x3A, 0xED),
                        states.replace,
                        Gated::Replace,
                    ),
                ];
                let right = [
                    (
                        "📄 Open File",
                        egui::Color32::from_rgb(0x33, 0x41, 0x55),
                        states.open_file,
                        Gated::OpenFile,
                    ),
                    (
                        "📁 Open Folder",
                        egui::Color32::from_rgb(0x47, 0x55, 0x69),
                        states.open_folder,
                        Gated::OpenFolder,
                    ),
                    (
                        "🗑 Delete",
                        egui::Color32::from_rgb(0x92, 0x40, 0x0E),
                        states.delete,
                        Gated::Delete,
                    ),
                    (
                        "🧹 Clear Done",
                        egui::Color32::from_rgb(0x64, 0x74, 0x8B),
                        true,
                        Gated::ClearFinished,
                    ),
                    (
                        "🔄 Refresh",
                        egui::Color32::from_rgb(0x0F, 0x76, 0x6E),
                        true,
                        Gated::Refresh,
                    ),
                ];
                ui.set_min_width((self.content_width - 16.0).max(480.0));
                let gap = 4.0;
                let left_width = left
                    .iter()
                    .map(|(label, _, _, _)| compact_width(ui, label))
                    .sum::<f32>()
                    + gap * (left.len() as f32 - 1.0);
                let right_width = right
                    .iter()
                    .map(|(label, _, _, _)| compact_width(ui, label))
                    .sum::<f32>()
                    + gap * (right.len() as f32 - 1.0);
                let fits = left_width + right_width + gap <= (self.content_width - 16.0).max(480.0);
                let mut click = |gate: Gated| {
                    match gate {
                        Gated::AddCurrent => add_current = true,
                        Gated::AddUrl => add_url = true,
                        Gated::Resume => resume = true,
                        Gated::Pause => pause = true,
                        Gated::Cancel => cancel = true,
                        Gated::Replace => replace = true,
                        Gated::OpenFile => open_file = true,
                        Gated::OpenFolder => open_folder = true,
                        Gated::Delete => delete = true,
                        Gated::ClearFinished => clear_finished = true,
                        Gated::Refresh => refresh = true,
                    };
                };
                if fits {
                    ui.horizontal(|ui| {
                        ui.spacing_mut().item_spacing.x = gap;
                        for (label, fill, enabled, gate) in left {
                            if compact_button(ui, label, fill, enabled).clicked() {
                                click(gate);
                            }
                        }
                        let spacer = ui.available_width() - right_width;
                        if spacer > 0.0 {
                            ui.add_space(spacer);
                        }
                        for (label, fill, enabled, gate) in right {
                            if compact_button(ui, label, fill, enabled).clicked() {
                                click(gate);
                            }
                        }
                    });
                } else {
                    ui.horizontal_wrapped(|ui| {
                        ui.spacing_mut().item_spacing.x = gap;
                        for (label, fill, enabled, gate) in left.into_iter().chain(right) {
                            if compact_button(ui, label, fill, enabled).clicked() {
                                click(gate);
                            }
                        }
                    });
                }
            });

        ui.add_space(8.0);
        let tree_height = (ui.available_height() - 88.0).max(180.0);
        let table_width = self.content_width.max(640.0);
        egui::Frame::new()
            .fill(theme::BG)
            .stroke(egui::Stroke::new(1.0_f32, theme::BORDER))
            .show(ui, |ui| {
                ui.set_min_width(table_width);
                let width = table_width;
                let scale = width / 1010.0;
                let status_w = 130.0 * scale;
                let name_w = 420.0 * scale;
                let progress_w = 120.0 * scale;
                let size_w = 170.0 * scale;
                let updated_w = 170.0 * scale;
                egui::Frame::new()
                    .fill(theme::LIGHT_GRAY)
                    .inner_margin(egui::Margin::symmetric(6, 4))
                    .show(ui, |ui| {
                        let (rect, _) = ui.allocate_exact_size(
                            egui::vec2(width - 12.0, 22.0),
                            egui::Sense::hover(),
                        );
                        let font = egui::FontId::new(12.0, egui::FontFamily::Proportional);
                        let mut x = rect.left();
                        // Python: name left, the other four centred.
                        for (label, column, centered) in [
                            ("📌 Status", status_w, false),
                            ("📄 Name", name_w, false),
                            ("📶 Progress", progress_w, true),
                            ("💾 Size", size_w, true),
                            ("🕒 Updated", updated_w, true),
                        ] {
                            let anchor = if centered {
                                egui::Align2::CENTER_CENTER
                            } else {
                                egui::Align2::LEFT_CENTER
                            };
                            let text_x = if centered { x + column / 2.0 } else { x + 4.0 };
                            ui.painter().text(
                                egui::pos2(text_x, rect.center().y),
                                anchor,
                                label,
                                font.clone(),
                                theme::TEXT,
                            );
                            x += column;
                        }
                    });
                egui::ScrollArea::vertical()
                    .id_salt("download-tree")
                    .auto_shrink([false, false])
                    .max_height(tree_height)
                    .show(ui, |ui| {
                        if records.is_empty() {
                            ui.add_space(tree_height - 8.0);
                        }
                        for record in &records {
                            let is_selected = selected.as_deref() == Some(record.id.as_str());
                            let fill = if is_selected {
                                theme::PRIMARY_SOFT
                            } else {
                                theme::BG
                            };
                            let response = egui::Frame::new()
                                .fill(fill)
                                .inner_margin(egui::Margin::symmetric(6, 3))
                                .show(ui, |ui| {
                                    ui.horizontal(|ui| {
                                        ui.spacing_mut().item_spacing.x = 0.0;
                                        let (state_color, _) = state_colors(&record.state);
                                        cell_left(
                                            ui,
                                            &record.state.to_uppercase(),
                                            status_w,
                                            state_color,
                                        );
                                        cell_left(ui, &friendly_name(record), name_w, theme::TEXT);
                                        cell_center(
                                            ui,
                                            &format!("{:.1}%", record.progress_percent()),
                                            progress_w,
                                        );
                                        cell_center(ui, &progress_text(record), size_w);
                                        cell_center(
                                            ui,
                                            &format_timestamp(record.updated_at),
                                            updated_w,
                                        );
                                    });
                                });
                            let id = ui.id().with(&record.id);
                            if ui
                                .interact(response.response.rect, id, egui::Sense::click())
                                .clicked()
                            {
                                self.selected_download = Some(record.id.clone());
                            }
                        }
                    });
            });

        ui.add_space(8.0);
        let details = selected_record.map(details_text).unwrap_or_else(|| {
            "Ready. Select a download item to view details and actions.".to_string()
        });
        egui::Frame::new()
            .fill(theme::LIGHT_GRAY)
            .inner_margin(egui::Margin::symmetric(10, 8))
            .show(ui, |ui| {
                ui.label(egui::RichText::new(details).size(12.0).color(theme::TEXT));
            });

        if add_current {
            self.add_current_url_to_download_list();
        }
        if add_url {
            self.url_prompt = crate::app::UrlPrompt::Direct;
            self.url_dialog = Some(
                crate::widgets::UrlDialog::new(
                    self.site_url.trim(),
                    "Enter a direct file or media URL:",
                )
                .with_title("Add Direct Download")
                .with_accept_label("OK"),
            );
        }
        if refresh {
            // Python re-reads the manager's own on-disk state.
            self.downloads.reload();
            self.note("Download list refreshed");
        }
        if let Some(id) = selected {
            if resume {
                self.apply_action(&id, Action::Resume);
            }
            if pause {
                self.apply_action(&id, Action::Pause);
            }
            if cancel {
                self.apply_action(&id, Action::Cancel);
            }
            if replace {
                let current = self
                    .downloads
                    .get_record(&id)
                    .map(|record| record.url)
                    .unwrap_or_default();
                self.url_prompt = crate::app::UrlPrompt::Replace(id.clone());
                self.url_dialog = Some(
                    crate::widgets::UrlDialog::new(
                        current,
                        "Enter a new direct file URL for this item:",
                    )
                    .with_title("Replace Download Link")
                    .with_accept_label("OK"),
                );
            }
            if open_file {
                self.open_selected_download_file(&id);
            }
            if open_folder {
                let folder = self
                    .downloads
                    .get_record(&id)
                    .map(|record| {
                        if record.final_path.is_empty() {
                            self.output.files.clone()
                        } else {
                            std::path::PathBuf::from(&record.final_path)
                                .parent()
                                .map(std::path::Path::to_path_buf)
                                .unwrap_or_else(|| self.output.files.clone())
                        }
                    })
                    .unwrap_or_else(|| self.output.files.clone());
                let _ = md_core::ytdlp::open_path_in_file_manager(&folder);
            }
            if delete {
                self.confirm_delete_download(&id);
            }
        }
        if clear_finished {
            self.show_yes_no_cancel(
                "Clear Finished Items",
                "Clear completed, cancelled, and failed downloads from the list?\n\n\
                 Yes = Clear records and files\nNo = Clear records only\nCancel = Keep everything",
                ConfirmAction::ClearFinishedDownloads {
                    delete_files: false,
                },
            );
        }
    }

    /// `add_current_url_to_download_list` — queue the main URL box, then clear it.
    fn add_current_url_to_download_list(&mut self) {
        self.direct_url = self.site_url.trim().to_string();
        let queued = self.queue_direct();
        if queued {
            self.site_url.clear();
        }
    }

    /// `open_selected_download_file` — report a missing file instead of no-op.
    fn open_selected_download_file(&mut self, id: &str) {
        let Some(record) = self.downloads.get_record(id) else {
            return;
        };
        if record.final_path.is_empty() {
            return;
        }
        let path = std::path::PathBuf::from(&record.final_path);
        if !path.exists() {
            self.show_info(
                "File Missing",
                "The downloaded file could not be found on disk.",
            );
            return;
        }
        let _ = md_core::ytdlp::open_path_in_file_manager(&path);
    }

    /// `delete_selected_download_record` — refuse while the item is live, then
    /// ask Yes (record + files) / No (record only) / Cancel.
    fn confirm_delete_download(&mut self, id: &str) {
        let Some(record) = self.downloads.get_record(id) else {
            return;
        };
        let is_active = self
            .downloads
            .active_record()
            .is_some_and(|active| active.id == record.id);
        if is_active && matches!(record.state.as_str(), "probing" | "downloading") {
            self.show_info(
                "Download Busy",
                "Cancel or pause the active direct download before deleting it.",
            );
            return;
        }
        self.show_yes_no_cancel(
            "Delete Download Record",
            "Do you want to delete the selected download from the list?\n\n\
             Yes = Delete record and files\nNo = Delete record only\nCancel = Keep it",
            ConfirmAction::DeleteDownloadRecord {
                id: record.id.clone(),
                delete_files: false,
            },
        );
    }

    fn apply_action(&mut self, id: &str, action: Action) {
        match action {
            Action::Pause => {
                self.downloads.pause(id);
            }
            Action::Resume => {
                self.downloads.resume(id);
            }
            Action::Cancel => {
                self.downloads.cancel(id);
            }
            Action::Delete(with_file) => {
                self.downloads.delete(id, with_file);
            }
            Action::Replace(url) => {
                if self.downloads.replace_url(id, &url) {
                    self.note("Replaced the download URL");
                } else {
                    self.note("Could not replace the URL");
                }
                self.replace_edit = None;
            }
        }
    }

    pub(crate) fn apply_replace(&mut self, id: &str, url: String) {
        // `replace_selected_download_link` validates before replacing.
        let cleaned = url.trim();
        if let Err(error) = md_core::url_policy::validate_http_url(cleaned) {
            self.show_error_dialog(
                crate::widgets::ErrorDialog::new(
                    "Replace Link Error",
                    "The new direct link is not valid.",
                )
                .with_details(error)
                .with_suggestion(
                    "Enter a direct media/file URL beginning with http:// or https://.",
                ),
            );
            return;
        }
        if let Some(domain) = self.reject_url(cleaned) {
            self.show_error("Replace Link Error", domain);
            return;
        }
        self.apply_action(id, Action::Replace(cleaned.to_string()));
    }

    /// `queue_direct_download_url` — returns whether a record was queued.
    pub(crate) fn queue_direct(&mut self) -> bool {
        if let Some(error) = self.reject_url(&self.direct_url) {
            self.show_error("Invalid URL", error);
            return false;
        }
        match self.downloads.queue(&self.direct_url) {
            Ok(record) => {
                self.note("Queued direct download");
                self.direct_url.clear();
                self.selected_download = Some(record.id);
                true
            }
            Err(error) => {
                self.show_error("Download Busy", error);
                false
            }
        }
    }
}

/// Which toolbar button was pressed.
#[derive(Clone, Copy)]
enum Gated {
    AddCurrent,
    AddUrl,
    Resume,
    Pause,
    Cancel,
    Replace,
    OpenFile,
    OpenFolder,
    Delete,
    ClearFinished,
    Refresh,
}

/// Python's `update_download_list_action_states`.
fn action_states(app: &MediaApp, record: Option<&DirectRecord>) -> ActionStates {
    let Some(record) = record else {
        return ActionStates::default();
    };
    let active_busy = app.downloads.active_record().is_some_and(|active| {
        active.id == record.id && matches!(record.state.as_str(), "probing" | "downloading")
    });
    ActionStates {
        resume: md_core::direct::can_resume_state(&record.state),
        pause: active_busy,
        cancel: matches!(
            record.state.as_str(),
            "queued" | "probing" | "downloading" | "paused"
        ),
        replace: record.state != "completed",
        open_file: !record.final_path.is_empty()
            && std::path::Path::new(&record.final_path).exists(),
        open_folder: true,
        delete: true,
    }
}

fn compact_width(ui: &egui::Ui, text: &str) -> f32 {
    let font = egui::FontId::new(13.0, egui::FontFamily::Name("segoe-bold".into()));
    ui.fonts(|fonts| fonts.layout_no_wrap(text.to_owned(), font, egui::Color32::WHITE))
        .size()
        .x
        + 12.0
}

fn compact_button(
    ui: &mut egui::Ui,
    text: &str,
    fill: egui::Color32,
    enabled: bool,
) -> egui::Response {
    let width = compact_width(ui, text);
    theme::color_button_dim(
        ui,
        text,
        fill,
        theme::ON_ACCENT,
        theme::PRESSED,
        egui::vec2(width, 30.0),
        enabled,
        egui::Color32::from_rgb(0x1E, 0x29, 0x3B),
        egui::Color32::from_rgb(0xE2, 0xE8, 0xF0),
    )
}

fn cell_left(ui: &mut egui::Ui, text: &str, width: f32, color: egui::Color32) {
    ui.allocate_ui_with_layout(
        egui::vec2(width, 20.0),
        egui::Layout::left_to_right(egui::Align::Center),
        |ui| {
            ui.label(egui::RichText::new(text).size(12.0).color(color));
        },
    );
}

fn cell_center(ui: &mut egui::Ui, text: &str, width: f32) {
    ui.allocate_ui_with_layout(
        egui::vec2(width, 20.0),
        egui::Layout::centered_and_justified(egui::Direction::LeftToRight),
        |ui| {
            ui.label(egui::RichText::new(text).size(12.0).color(theme::TEXT));
        },
    );
}

enum Action {
    Pause,
    Resume,
    Cancel,
    #[allow(dead_code)]
    Delete(bool),
    Replace(String),
}

fn state_colors(state: &str) -> (egui::Color32, egui::Color32) {
    match state {
        "completed" => (theme::SUCCESS, theme::SUCCESS_SOFT),
        "error" => (theme::DANGER, theme::DANGER_SOFT),
        "paused" => (theme::WARNING, theme::SUNKEN),
        "downloading" => (theme::PRIMARY, theme::PRIMARY_SOFT),
        _ => (theme::MUTED, theme::SUNKEN),
    }
}

/// `friendly_download_name`: `final_name or filename or
/// Path(urlparse(url).path).name or url` — the URL path is de-queried first.
fn friendly_name(record: &DirectRecord) -> String {
    for candidate in [&record.final_name, &record.filename] {
        if !candidate.trim().is_empty() {
            return candidate.clone();
        }
    }
    let path = record
        .url
        .split(['?', '#'])
        .next()
        .unwrap_or(record.url.as_str());
    let name = path.rsplit('/').next().unwrap_or("").trim();
    if name.is_empty() {
        record.url.clone()
    } else {
        name.to_string()
    }
}

fn progress_text(record: &DirectRecord) -> String {
    if record.total_size > 0 {
        format!(
            "{} / {}",
            super::human_size(record.downloaded_bytes),
            super::human_size(record.total_size)
        )
    } else {
        super::human_size(record.downloaded_bytes)
    }
}

fn details_text(record: &DirectRecord) -> String {
    let mut lines = vec![
        format!("Name: {}", friendly_name(record)),
        format!("Status: {}", title_case(&record.state)),
        format!(
            "Progress: {:.1}% ({})",
            record.progress_percent(),
            progress_text(record)
        ),
        format!("Added: {}", format_timestamp(record.added_at)),
        format!("Updated: {}", format_timestamp(record.updated_at)),
        format!("URL: {}", record.url),
    ];
    if !record.final_path.is_empty() {
        lines.push(format!("File: {}", record.final_path));
    } else if !record.part_path.is_empty() {
        lines.push(format!("Partial file: {}", record.part_path));
    }
    if !record.error_message.is_empty() {
        lines.push(format!("Error: {}", record.error_message));
    } else if !record.last_message.is_empty() {
        lines.push(format!("Message: {}", record.last_message));
    }
    lines.join("\n")
}

/// Python's `record.state.title()` — first letter of each word upper-cased.
fn title_case(state: &str) -> String {
    let mut out = String::with_capacity(state.len());
    let mut start_of_word = true;
    for ch in state.chars() {
        if start_of_word {
            out.extend(ch.to_uppercase());
        } else {
            out.push(ch);
        }
        start_of_word = !ch.is_alphanumeric() && ch != '\'';
    }
    out
}

/// `format_download_timestamp` — local `YYYY-MM-DD HH:MM`, or `-` when missing.
fn format_timestamp(unix_seconds: f64) -> String {
    if unix_seconds <= 0.0 {
        return "-".to_string();
    }
    #[cfg(windows)]
    {
        local_timestamp(unix_seconds).unwrap_or_else(|| "-".to_string())
    }
    #[cfg(not(windows))]
    {
        "-".to_string()
    }
}

#[cfg(windows)]
fn local_timestamp(unix_seconds: f64) -> Option<String> {
    #[repr(C)]
    struct FileTime {
        low: u32,
        high: u32,
    }
    #[repr(C)]
    struct SystemTime {
        year: u16,
        month: u16,
        day_of_week: u16,
        day: u16,
        hour: u16,
        minute: u16,
        second: u16,
        milliseconds: u16,
    }
    extern "system" {
        fn FileTimeToLocalFileTime(input: *const FileTime, output: *mut FileTime) -> i32;
        fn FileTimeToSystemTime(input: *const FileTime, output: *mut SystemTime) -> i32;
    }
    let ticks = (unix_seconds as i64)
        .checked_mul(10_000_000)?
        .checked_add(116_444_736_000_000_000)?;
    if ticks < 0 {
        return None;
    }
    let file_time = FileTime {
        low: ticks as u32,
        high: (ticks >> 32) as u32,
    };
    unsafe {
        let mut local = FileTime { low: 0, high: 0 };
        if FileTimeToLocalFileTime(&file_time, &mut local) == 0 {
            return None;
        }
        let mut system = std::mem::zeroed::<SystemTime>();
        if FileTimeToSystemTime(&local, &mut system) == 0 {
            return None;
        }
        Some(format!(
            "{:04}-{:02}-{:02} {:02}:{:02}",
            system.year, system.month, system.day, system.hour, system.minute
        ))
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn title_case_handles_states() {
        assert_eq!(title_case("downloading"), "Downloading");
        assert_eq!(title_case(""), "");
    }

    #[test]
    fn friendly_name_strips_url_query_and_fragment() {
        let mut record = test_record();
        record.url = "https://example.com/path/movie.mp4?token=abc#frag".into();
        assert_eq!(friendly_name(&record), "movie.mp4");
        // Python prefers `final_name`, then `filename`, before the URL path.
        record.filename = "chosen.bin".into();
        assert_eq!(friendly_name(&record), "chosen.bin");
        record.final_name = "final.mp4".into();
        assert_eq!(friendly_name(&record), "final.mp4");
    }

    #[test]
    fn friendly_name_falls_back_to_bare_url() {
        let mut record = test_record();
        record.url = "https://example.com".into();
        assert_eq!(friendly_name(&record), "example.com");
    }

    /// `DirectRecord` has no `Default` impl (every field is meaningful), so the
    /// tests build one from the recovered-record shape.
    fn test_record() -> DirectRecord {
        DirectRecord {
            id: "test".into(),
            url: String::new(),
            added_at: 0.0,
            updated_at: 0.0,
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
            last_message: String::new(),
        }
    }

    #[test]
    fn timestamp_formats_local_date() {
        assert_eq!(format_timestamp(0.0), "-");
        let formatted = format_timestamp(1_700_000_000.0);
        assert_eq!(formatted.len(), 16, "{formatted}");
        assert_eq!(&formatted[4..5], "-");
        assert_eq!(&formatted[10..11], " ");
    }

    #[test]
    fn states_get_distinct_colors() {
        assert_ne!(state_colors("completed").0, state_colors("error").0);
        assert_eq!(state_colors("completed").0, theme::SUCCESS);
    }
}
