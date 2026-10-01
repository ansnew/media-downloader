//! Video Converter window. Dark palette from `converter_app.py`.

use std::io::BufRead;
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;

use eframe::egui;
use md_core::converter::{self, QUALITY_OPTIONS};

use crate::app::{ConfirmAction, MediaApp};
use crate::msg::AppMsg;
use crate::theme;
use crate::widgets::ConfirmDialog;

/// Python's `VIDEO_FILETYPES` in `filedialog.askopenfilenames`.
const VIDEO_EXTENSIONS: [&str; 11] = [
    "mp4", "mkv", "webm", "mov", "avi", "m4v", "ts", "flv", "wmv", "mts", "m2ts",
];

pub struct ConvertItem {
    pub input: PathBuf,
    pub status: String,
    /// Third tree column: `""`, `"0%"`, `"37%"`, `"100%"`.
    pub progress: String,
    pub selected: bool,
}

impl MediaApp {
    pub fn converter_ui(&mut self, ui: &mut egui::Ui) {
        let mut add = false;
        let mut remove = false;
        let mut clear_done = false;
        let mut browse = false;
        let mut start = false;
        let mut stop = false;

        ui.label(
            egui::RichText::new("Video Converter")
                .size(18.0)
                .strong()
                .color(theme::converter::TEXT),
        );
        let status = self.converter_status_line();
        ui.label(
            egui::RichText::new(status)
                .size(12.0)
                .color(theme::converter::MUTED),
        );
        ui.add_space(8.0);
        ui.horizontal(|ui| {
            if theme::color_button(
                ui,
                "Add",
                theme::converter::ACCENT_BG,
                theme::ON_ACCENT,
                theme::converter::ACCENT,
                egui::vec2(72.0, 30.0),
                true,
            )
            .clicked()
            {
                add = true;
            }
            ui.add_space(6.0);
            if theme::color_button(
                ui,
                "Remove",
                theme::converter::SECTION,
                theme::converter::TEXT,
                theme::converter::INPUT_BORDER,
                egui::vec2(80.0, 30.0),
                true,
            )
            .clicked()
            {
                remove = true;
            }
            ui.add_space(6.0);
            if theme::color_button(
                ui,
                "Clear done",
                theme::converter::SECTION,
                theme::converter::TEXT,
                theme::converter::INPUT_BORDER,
                egui::vec2(96.0, 30.0),
                true,
            )
            .clicked()
            {
                clear_done = true;
            }
        });
        ui.add_space(8.0);

        let list_height = (ui.available_height() - 168.0).clamp(140.0, 280.0);
        let table_width = self.content_width.max(320.0);
        egui::Frame::new()
            .fill(theme::converter::SURFACE)
            .stroke(egui::Stroke::new(1.0_f32, theme::converter::INPUT_BORDER))
            .inner_margin(egui::Margin::same(1))
            .show(ui, |ui| {
                ui.set_min_width(table_width);
                let width = table_width;
                let progress_w = 60.0;
                let status_w = 110.0;
                let name_w = (width - progress_w - status_w).max(80.0);
                egui::Frame::new()
                    .fill(egui::Color32::from_rgb(0x16, 0x23, 0x3A))
                    .inner_margin(egui::Margin::symmetric(6, 4))
                    .show(ui, |ui| {
                        let (rect, _) = ui.allocate_exact_size(
                            egui::vec2((width - 12.0).max(80.0), 18.0),
                            egui::Sense::hover(),
                        );
                        let font = egui::FontId::new(11.0, egui::FontFamily::Proportional);
                        let mut x = rect.left();
                        for (label, column) in
                            [("File", name_w), ("Status", status_w), ("", progress_w)]
                        {
                            if !label.is_empty() {
                                ui.painter().text(
                                    egui::pos2(x + 4.0, rect.center().y),
                                    egui::Align2::LEFT_CENTER,
                                    label,
                                    font.clone(),
                                    theme::converter::TEXT,
                                );
                            }
                            x += column;
                        }
                    });
                egui::ScrollArea::vertical()
                    .id_salt("convert-list")
                    .max_height(list_height)
                    .auto_shrink([false, false])
                    .show(ui, |ui| {
                        if self.convert_items.is_empty() {
                            ui.add_space(list_height - 8.0);
                        }
                        for item in &mut self.convert_items {
                            let name = item
                                .input
                                .file_name()
                                .and_then(|name| name.to_str())
                                .unwrap_or("(file)")
                                .to_string();
                            let status = item.status.clone();
                            let progress = item.progress.clone();
                            let selected = item.selected;
                            let fill = if selected {
                                egui::Color32::from_rgb(0x16, 0x23, 0x3A)
                            } else {
                                theme::converter::SECTION
                            };
                            let response = egui::Frame::new()
                                .fill(fill)
                                .inner_margin(egui::Margin::symmetric(6, 3))
                                .show(ui, |ui| {
                                    ui.horizontal(|ui| {
                                        ui.spacing_mut().item_spacing.x = 0.0;
                                        ui.allocate_ui_with_layout(
                                            egui::vec2(name_w, 20.0),
                                            egui::Layout::left_to_right(egui::Align::Center),
                                            |ui| {
                                                ui.label(
                                                    egui::RichText::new(name)
                                                        .size(12.0)
                                                        .color(theme::converter::TEXT),
                                                );
                                            },
                                        );
                                        // Python centres both the status and
                                        // progress columns (`anchor="center"`).
                                        ui.allocate_ui_with_layout(
                                            egui::vec2(status_w, 20.0),
                                            egui::Layout::centered_and_justified(
                                                egui::Direction::LeftToRight,
                                            ),
                                            |ui| {
                                                ui.label(
                                                    egui::RichText::new(&status)
                                                        .size(12.0)
                                                        .color(status_color(&item.status)),
                                                );
                                            },
                                        );
                                        ui.allocate_ui_with_layout(
                                            egui::vec2(progress_w, 20.0),
                                            egui::Layout::centered_and_justified(
                                                egui::Direction::LeftToRight,
                                            ),
                                            |ui| {
                                                ui.label(
                                                    egui::RichText::new(&progress)
                                                        .size(12.0)
                                                        .color(theme::converter::MUTED),
                                                );
                                            },
                                        );
                                    });
                                });
                            let id = ui.id().with(item.input.as_os_str());
                            if ui
                                .interact(response.response.rect, id, egui::Sense::click())
                                .clicked()
                            {
                                item.selected = !item.selected;
                            }
                        }
                    });
            });

        ui.add_space(8.0);
        let progress = self.convert_progress;
        let running = self.convert_running;
        let mut out_dir = self.convert_output_dir.display().to_string();
        egui::Frame::new()
            .fill(theme::converter::SECTION)
            .inner_margin(egui::Margin::same(10))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new("Format")
                            .strong()
                            .color(theme::converter::TEXT),
                    );
                    let combo_width = ((self.content_width - 150.0) / 2.0).max(90.0);
                    egui::ComboBox::from_id_salt("convert-format")
                        .width(combo_width)
                        .selected_text(converter::normalize_output_ext(&self.convert_format))
                        .show_ui(ui, |ui| {
                            for ext in converter::OUTPUT_EXTENSIONS {
                                if ui
                                    .selectable_label(self.convert_format == ext, ext)
                                    .clicked()
                                {
                                    self.convert_format = ext.to_string();
                                }
                            }
                        });
                    ui.label(
                        egui::RichText::new("Quality")
                            .strong()
                            .color(theme::converter::TEXT),
                    );
                    egui::ComboBox::from_id_salt("convert-quality")
                        .width(ui.available_width())
                        .selected_text(&self.convert_quality)
                        .show_ui(ui, |ui| {
                            for quality in QUALITY_OPTIONS {
                                ui.selectable_value(
                                    &mut self.convert_quality,
                                    quality.to_string(),
                                    quality,
                                );
                            }
                        });
                });
                ui.add_space(8.0);
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new("Save to")
                            .strong()
                            .color(theme::converter::TEXT),
                    );
                    let edited = ui.add(
                        egui::TextEdit::singleline(&mut out_dir)
                            .desired_width(ui.available_width() - 88.0)
                            .margin(egui::Margin::symmetric(8, 6)),
                    );
                    if edited.changed() {
                        self.convert_output_dir = PathBuf::from(&out_dir);
                    }
                    if theme::color_button(
                        ui,
                        "Browse",
                        theme::converter::CARD,
                        theme::converter::TEXT,
                        theme::converter::INPUT_BORDER,
                        egui::vec2(80.0, 28.0),
                        true,
                    )
                    .clicked()
                    {
                        browse = true;
                    }
                });
                ui.add_space(10.0);
                ui.horizontal(|ui| {
                    let button_width = ((ui.available_width() - 8.0) / 2.0).max(80.0);
                    if theme::color_button(
                        ui,
                        "Convert",
                        theme::converter::ACCENT_BG,
                        theme::ON_ACCENT,
                        theme::converter::ACCENT,
                        egui::vec2(button_width, 32.0),
                        !running,
                    )
                    .clicked()
                    {
                        start = true;
                    }
                    if theme::color_button_dim(
                        ui,
                        "Stop",
                        theme::converter::DANGER,
                        theme::ON_ACCENT,
                        theme::PRESSED,
                        egui::vec2(button_width, 32.0),
                        running,
                        egui::Color32::from_rgb(0x37, 0x41, 0x51),
                        egui::Color32::from_rgb(0x9C, 0xA3, 0xAF),
                    )
                    .clicked()
                    {
                        stop = true;
                    }
                });
                if running {
                    ui.add_space(8.0);
                    // `convert_progress` is a real 0..=100 percent (Python's
                    // per-file `min(99, seconds / duration * 100)`), not a
                    // seconds counter rendered as a frozen bar.
                    ui.add(
                        egui::ProgressBar::new(((progress as f32) / 100.0).clamp(0.0, 1.0))
                            .desired_width((self.content_width - 40.0).clamp(200.0, 460.0))
                            .text(format!("Converting… {progress:.0}%"))
                            .fill(theme::converter::ACCENT)
                            .corner_radius(egui::CornerRadius::ZERO),
                    );
                }
            });

        if add {
            if let Some(paths) = rfd::FileDialog::new()
                .add_filter("Video files", &VIDEO_EXTENSIONS)
                .add_filter("All files", &["*"])
                .pick_files()
            {
                let mut added = 0usize;
                for path in paths {
                    if self.convert_items.iter().any(|item| item.input == path) {
                        continue;
                    }
                    self.convert_items.push(ConvertItem {
                        input: path,
                        status: "Ready".into(),
                        progress: String::new(),
                        selected: false,
                    });
                    added += 1;
                }
                let plural = if added == 1 { "" } else { "s" };
                self.convert_status = format!("Added {added} file{plural}.");
            }
        }
        if remove {
            if self
                .convert_items
                .iter()
                .any(|item| item.selected && item.status == "Converting...")
            {
                self.show_info("Busy", "Cannot remove a file that is converting.");
            }
            self.convert_items
                .retain(|item| !item.selected || item.status == "Converting...");
        }
        if clear_done {
            self.convert_items.retain(|item| item.status != "Done");
        }
        if browse {
            if let Some(path) = rfd::FileDialog::new()
                .set_directory(&self.convert_output_dir)
                .pick_folder()
            {
                self.convert_output_dir = path;
            }
        }
        if start {
            self.start_convert_queue();
        }
        if stop {
            self.stop_convert_queue();
        }
    }

    fn converter_status_line(&self) -> String {
        if self.convert_running {
            let ext = converter::normalize_output_ext(&self.convert_format);
            return format!("Converting to {ext}...");
        }
        if !self.convert_status.is_empty() {
            return self.convert_status.clone();
        }
        if self.ffmpeg.is_some() {
            "FFmpeg is ready.".to_string()
        } else {
            "Add videos, pick a format, then convert".to_string()
        }
    }

    /// `stop_queue` — Python raises the shutdown event; the worker then kills
    /// FFmpeg mid-file and marks the remaining rows `Cancelled`.
    pub fn stop_convert_queue(&mut self) {
        if !self.convert_running {
            return;
        }
        if let Some(flag) = &self.convert_stop {
            flag.store(true, Ordering::Relaxed);
        }
        self.convert_cancel = true;
        self.convert_status = "Stopping...".to_string();
    }

    /// `start_queue` — convert every "Ready"/"Failed" item in order, on a worker
    /// thread. Gate order matches Python: empty queue, then FFmpeg, then folder.
    pub fn start_convert_queue(&mut self) {
        if self.convert_running {
            return;
        }
        let jobs: Vec<PathBuf> = self
            .convert_items
            .iter()
            .filter(|item| item.status == "Ready" || item.status == "Failed")
            .map(|item| item.input.clone())
            .collect();
        if jobs.is_empty() {
            self.show_info("Video Converter", "Add videos first.");
            return;
        }
        let Some(pair) = self.ffmpeg.clone() else {
            let searched = md_core::ffmpeg::candidate_ffmpeg_paths(&[])
                .iter()
                .map(|path| path.display().to_string())
                .collect::<Vec<_>>()
                .join("\n");
            self.show_error_dialog(
                crate::widgets::ErrorDialog::new(
                    "Dependency download",
                    "FFmpeg is required and could not be downloaded.",
                )
                .with_details(format!("Locations searched:\n{searched}"))
                .with_suggestion(md_core::ffmpeg::install_help()),
            );
            return;
        };
        if !self.convert_output_dir.is_dir() {
            self.confirm_dialog = Some(ConfirmDialog {
                title: "Create folder".into(),
                message: "Output folder does not exist. Create it?".into(),
                with_cancel: false,
            });
            self.confirm_action = Some(ConfirmAction::CreateConvertOutputDir);
            self.confirm_has_cancel = false;
            return;
        }
        // A retried row starts from a clean percentage, like Python.
        for item in &mut self.convert_items {
            if item.status == "Failed" {
                item.progress.clear();
            }
        }

        let out_dir = self.convert_output_dir.clone();
        let ext = converter::normalize_output_ext(&self.convert_format);
        let quality = converter::normalize_quality(&self.convert_quality).to_string();
        let stop = Arc::new(AtomicBool::new(false));
        self.convert_stop = Some(stop.clone());
        self.convert_running = true;
        self.convert_cancel = false;
        self.convert_progress = 0.0;
        self.convert_status = format!("Converting to {ext}...");
        self.ffmpeg_log("Starting conversion queue");
        let tx = self.tx.clone();
        std::thread::spawn(move || {
            let mut done = 0usize;
            let mut failed = 0usize;
            for input in jobs {
                if stop.load(Ordering::Relaxed) {
                    set_status(&tx, &input, "Cancelled", "");
                    continue;
                }
                // Python `_run_queue`: each row starts as "Queued 0%".
                set_status(&tx, &input, "Queued", "0%");
                match convert_one(&pair, &input, &out_dir, &ext, &quality, &stop, &tx) {
                    ConvertOutcome::Done(output) => {
                        done += 1;
                        set_status(&tx, &input, "Done", "100%");
                        let _ = tx.send(AppMsg::Convert(Ok(format!(
                            "Converted {} → {}",
                            input.display(),
                            output.display()
                        ))));
                    }
                    ConvertOutcome::Cancelled => set_status(&tx, &input, "Cancelled", ""),
                    ConvertOutcome::Failed(error) => {
                        failed += 1;
                        set_status(&tx, &input, "Failed", "");
                        let _ = tx.send(AppMsg::Convert(Err(error)));
                    }
                }
            }
            let _ = tx.send(AppMsg::Convert(Ok(format!(
                "Conversion queue finished ({done} done, {failed} failed)"
            ))));
            let _ = tx.send(AppMsg::ConvertFinished);
        });
    }
}

/// What Python's `_convert_file` decided for one row.
enum ConvertOutcome {
    Done(PathBuf),
    Cancelled,
    Failed(String),
}

fn set_status(
    tx: &std::sync::mpsc::Sender<AppMsg>,
    input: &std::path::Path,
    status: &str,
    progress: &str,
) {
    let _ = tx.send(AppMsg::ConvertStatus {
        input: input.to_path_buf(),
        status: Some(status.to_string()),
        progress: Some(progress.to_string()),
    });
}

/// Rewind the window's progress bar for a fresh attempt.
fn reset_bar(tx: &std::sync::mpsc::Sender<AppMsg>) {
    let _ = tx.send(AppMsg::ConvertProgress(0.0));
}

/// `_convert_file` — one queue row: name the output, probe the duration, then
/// encode (retrying a failed "Fast copy" remux as "Balanced").
fn convert_one(
    pair: &md_core::ffmpeg::FfmpegPair,
    input: &std::path::Path,
    out_dir: &std::path::Path,
    ext: &str,
    quality: &str,
    stop: &AtomicBool,
    tx: &std::sync::mpsc::Sender<AppMsg>,
) -> ConvertOutcome {
    if stop.load(Ordering::Relaxed) {
        return ConvertOutcome::Cancelled;
    }
    set_status(tx, input, "Converting...", "0%");
    reset_bar(tx);
    // Python names the output *here*, one file at a time. Precomputing the
    // whole queue's paths up front makes later rows overwrite earlier ones.
    let output = converter::next_output_path(out_dir, input, ext);
    let duration = converter::probe_duration(&pair.ffprobe, input);

    let mut quality = quality.to_string();
    if quality == "Fast copy" {
        let command = converter::build_convert_command(&pair.ffmpeg, input, &output, "Fast copy");
        match run_ffmpeg(&command, duration, stop, input, tx) {
            Ok(()) => return ConvertOutcome::Done(output),
            Err(_) if stop.load(Ordering::Relaxed) => return ConvertOutcome::Cancelled,
            Err(error) => {
                let Some(retry) = converter::retry_quality(&quality) else {
                    return ConvertOutcome::Failed(error);
                };
                set_status(tx, input, "Retrying encode...", "0%");
                reset_bar(tx);
                let _ = tx.send(AppMsg::Convert(Err(format!(
                    "Fast copy failed for {}, retrying as {retry}",
                    input.display()
                ))));
                quality = retry.to_string();
            }
        }
    }
    let command = converter::build_convert_command(&pair.ffmpeg, input, &output, &quality);
    match run_ffmpeg(&command, duration, stop, input, tx) {
        Ok(()) => ConvertOutcome::Done(output),
        Err(_) if stop.load(Ordering::Relaxed) => ConvertOutcome::Cancelled,
        Err(error) => ConvertOutcome::Failed(error),
    }
}

/// Python runs FFmpeg with `stderr=STDOUT`, i.e. one pipe it actually drains.
/// Piping both and reading only one blocks FFmpeg forever on a full 64 KB pipe.
fn spawn_convert(command: &[String]) -> Result<std::process::Child, String> {
    let mut process = std::process::Command::new(&command[0]);
    process
        .args(&command[1..])
        .stdin(std::process::Stdio::null())
        .stdout(std::process::Stdio::piped())
        .stderr(std::process::Stdio::null());
    md_core::ffmpeg::no_window(&mut process);
    process.spawn().map_err(|error| error.to_string())
}

/// `_run_ffmpeg` — publish `min(99, elapsed / duration * 100)` per progress line
/// and terminate FFmpeg the moment Stop is raised.
fn run_ffmpeg(
    command: &[String],
    duration: Option<f64>,
    stop: &AtomicBool,
    input: &std::path::Path,
    tx: &std::sync::mpsc::Sender<AppMsg>,
) -> Result<(), String> {
    let mut child = spawn_convert(command)?;
    if let Some(stdout) = child.stdout.take() {
        let reader = std::io::BufReader::new(stdout);
        for line in reader.lines() {
            // Python checks the shutdown event on every progress line and then
            // calls `process.terminate()`.
            if stop.load(Ordering::Relaxed) {
                let _ = child.kill();
                let _ = child.wait();
                return Err("Cancelled by user".to_string());
            }
            let Ok(line) = line else { break };
            if let Some(percent) = converter::convert_progress_percent(&line, duration) {
                let _ = tx.send(AppMsg::ConvertProgress(percent));
                let _ = tx.send(AppMsg::ConvertStatus {
                    input: input.to_path_buf(),
                    status: None,
                    progress: Some(format!("{percent:.0}%")),
                });
            }
        }
    }
    let status = child.wait().map_err(|error| error.to_string())?;
    if status.success() {
        Ok(())
    } else {
        Err(format!("FFmpeg exited with {status}"))
    }
}

/// Python's `_status_tag`: lower-case prefix match, default `status_default`.
fn status_color(status: &str) -> egui::Color32 {
    let normalized = status.to_ascii_lowercase();
    if normalized.starts_with("converting") {
        theme::converter::ACCENT
    } else if normalized.starts_with("done") {
        theme::converter::SUCCESS
    } else if normalized.starts_with("failed") {
        theme::converter::DANGER
    } else if normalized.starts_with("queued") || normalized.starts_with("retry") {
        theme::converter::WARNING
    } else if normalized.starts_with("cancelled") {
        theme::converter::SOFT
    } else {
        theme::converter::TEXT
    }
}
