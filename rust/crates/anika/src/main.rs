//! Anika — the Media Downloader desktop assistant (Rust port of the Python
//! `anika` package). Break reminders, Today tasks and the Workday timer all
//! share their persisted state with the Python app under
//! `<user data>/Media Downloader/anika/`.

mod assets;
mod config;
mod edge_hide;
mod hotkey;
mod menu_actions;
mod particles;
mod pet;
mod rng;
mod theme;
mod tray;
mod window_detector;

fn main() -> eframe::Result {
    let _ = std::fs::create_dir_all(md_core::paths::anika_dir());
    let mut options = eframe::NativeOptions {
        viewport: egui::ViewportBuilder::default()
            .with_inner_size([360.0, 380.0])
            .with_decorations(false)
            .with_transparent(true)
            .with_always_on_top()
            .with_resizable(false)
            .with_title("Anika"),
        ..Default::default()
    };
    if let Some(icon) = theme::window_icon() {
        options.viewport = options.viewport.with_icon(std::sync::Arc::new(icon));
    }
    eframe::run_native(
        "Anika",
        options,
        Box::new(|cc| Ok(Box::new(pet::AnikaApp::new(cc)))),
    )
}
