//! Anika themes — a direct port of `anika/app/config.py` `THEMES` plus the
//! hub-aligned palette from `anika/app/ui_theme.py`.

use std::sync::{Arc, OnceLock};

use egui::{Color32, FontData, FontFamily};

#[derive(Debug, Clone, Copy)]
#[allow(dead_code)] // Full Python `THEMES` table kept for parity; not every key is drawn yet.
pub struct Theme {
    pub bg: Color32,
    pub frame: Color32,
    pub accent: Color32,
    pub accent_hover: Color32,
    pub text: Color32,
    pub text_dim: Color32,
    pub bubble_fill: Color32,
    pub bubble_text: Color32,
    pub gold: Color32,
    pub danger: Color32,
    pub danger_hover: Color32,
    pub success: Color32,
    pub border: Color32,
    pub name: &'static str,
}

/// Parse `#rrggbb` (falls back to opaque black).
fn hex(value: &str) -> Color32 {
    let value = value.trim_start_matches('#');
    if value.len() != 6 {
        return Color32::BLACK;
    }
    let parse = |range: std::ops::Range<usize>| u8::from_str_radix(&value[range], 16).unwrap_or(0);
    Color32::from_rgb(parse(0..2), parse(2..4), parse(4..6))
}

/// `hub_match` — matches `ui_theme.HUB_MATCHED_THEME`.
pub fn hub_matched() -> Theme {
    Theme {
        bg: hex("#ffffff"),
        frame: hex("#ECEFF1"),
        accent: hex("#2196F3"),
        accent_hover: hex("#1565C0"),
        text: hex("#1a1a1a"),
        text_dim: hex("#424242"),
        bubble_fill: hex("#ffffff"),
        bubble_text: hex("#1a1a1a"),
        gold: hex("#F57F17"),
        danger: hex("#D32F2F"),
        danger_hover: hex("#B71C1C"),
        success: hex("#2E7D32"),
        border: hex("#90A4AE"),
        name: "Media Downloader",
    }
}

/// `config.get_theme()` — `THEMES.get(name, THEMES["hub_match"])`.
///
/// In Python this is only reached as the fallback of `get_gui_theme()` when the
/// hub palette cannot be loaded; the port always has the hub palette available,
/// so this stays for parity and to back the `theme` config key.
#[allow(dead_code)]
pub fn theme(name: &str) -> Theme {
    match name {
        "purple_night" => Theme {
            bg: hex("#1a0a2e"),
            frame: hex("#2d1b5e"),
            accent: hex("#8a2be2"),
            accent_hover: hex("#6a1b9a"),
            text: hex("#e9d5ff"),
            text_dim: hex("#b39ddb"),
            bubble_fill: hex("#ffffff"),
            bubble_text: hex("#2d1b5e"),
            gold: hex("#ffd700"),
            danger: hex("#991b1b"),
            danger_hover: hex("#7f1d1d"),
            success: hex("#1a472a"),
            border: hex("#2d1b5e"),
            name: "🌙 Purple Night",
        },
        "dark" => Theme {
            bg: hex("#111827"),
            frame: hex("#1f2937"),
            accent: hex("#3b82f6"),
            accent_hover: hex("#1d4ed8"),
            text: hex("#f9fafb"),
            text_dim: hex("#9ca3af"),
            bubble_fill: hex("#ffffff"),
            bubble_text: hex("#111827"),
            gold: hex("#fbbf24"),
            danger: hex("#991b1b"),
            danger_hover: hex("#7f1d1d"),
            success: hex("#065f46"),
            border: hex("#1f2937"),
            name: "🌑 Dark Blue",
        },
        "light" => Theme {
            bg: hex("#f5f3ff"),
            frame: hex("#ede9fe"),
            accent: hex("#7c3aed"),
            accent_hover: hex("#5b21b6"),
            text: hex("#1e1b4b"),
            text_dim: hex("#4c1d95"),
            bubble_fill: hex("#ffffff"),
            bubble_text: hex("#1e1b4b"),
            gold: hex("#d97706"),
            danger: hex("#dc2626"),
            danger_hover: hex("#991b1b"),
            success: hex("#065f46"),
            border: hex("#ede9fe"),
            name: "☀️ Light Lavender",
        },
        "forest" => Theme {
            bg: hex("#0f1f0a"),
            frame: hex("#1a3310"),
            accent: hex("#4ade80"),
            accent_hover: hex("#16a34a"),
            text: hex("#d1fae5"),
            text_dim: hex("#6ee7b7"),
            bubble_fill: hex("#f0fdf4"),
            bubble_text: hex("#0f1f0a"),
            gold: hex("#fde68a"),
            danger: hex("#991b1b"),
            danger_hover: hex("#7f1d1d"),
            success: hex("#14532d"),
            border: hex("#1a3310"),
            name: "🌿 Enchanted Forest",
        },
        _ => hub_matched(),
    }
}

/// `get_gui_theme()` — the settings/tasks/timer windows always use the hub
/// palette in this port (the hub-theme lookup has no Rust equivalent).
pub fn gui_theme() -> Theme {
    hub_matched()
}

/// Segoe UI for English, Vrinda (or Nirmala UI) for Bengali, and Segoe UI
/// Emoji for the speech-bubble pictographs. Without a Bangla font, those
/// letters draw as empty boxes.
pub fn install_fonts(ctx: &egui::Context) {
    static FONTS: OnceLock<egui::FontDefinitions> = OnceLock::new();
    let fonts = FONTS.get_or_init(font_definitions);
    let key = egui::Id::new("anika-fonts-installed");
    if ctx.data(|data| data.get_temp::<bool>(key).unwrap_or(false)) {
        return;
    }
    ctx.set_fonts(fonts.clone());
    ctx.data_mut(|data| data.insert_temp(key, true));
}

fn font_definitions() -> egui::FontDefinitions {
    let mut fonts = egui::FontDefinitions::default();
    insert_font(&mut fonts, "segoe", r"C:\Windows\Fonts\segoeui.ttf");
    insert_font(&mut fonts, "segoe-emoji", r"C:\Windows\Fonts\seguiemj.ttf");
    insert_font(&mut fonts, "nirmala", r"C:\Windows\Fonts\Nirmala.ttf");
    if !fonts.font_data.contains_key("nirmala") {
        insert_font(&mut fonts, "nirmala", r"C:\Windows\Fonts\nirmala.ttf");
    }
    if !fonts.font_data.contains_key("nirmala") {
        insert_font(&mut fonts, "nirmala", r"C:\Windows\Fonts\vrinda.ttf");
    }
    if let Some(family) = fonts.families.get_mut(&FontFamily::Proportional) {
        if fonts.font_data.contains_key("segoe") {
            family.insert(0, "segoe".to_owned());
        }
        if fonts.font_data.contains_key("nirmala") {
            family.push("nirmala".to_owned());
        }
        if fonts.font_data.contains_key("segoe-emoji") {
            family.push("segoe-emoji".to_owned());
        }
    }
    fonts
}

fn insert_font(fonts: &mut egui::FontDefinitions, name: &str, path: &str) {
    if let Ok(bytes) = std::fs::read(path) {
        fonts
            .font_data
            .insert(name.to_owned(), Arc::new(FontData::from_owned(bytes)));
    }
}

/// Window / taskbar icon from the shared app asset.
///
/// Note: Anika's pet window is transparent and undecorated, so no global egui
/// style is installed here — setting `panel_fill` would make it opaque. The pet
/// draws its own themed visuals from [`hub_matched`].
pub fn window_icon() -> Option<egui::IconData> {
    let path = md_core::paths::asset_path("needyamin.jpg")?;
    let image = image::open(&path).ok()?;
    let resized = image.resize_exact(64, 64, image::imageops::FilterType::Lanczos3);
    let rgba = resized.to_rgba8();
    Some(egui::IconData {
        rgba: rgba.as_raw().clone(),
        width: 64,
        height: 64,
    })
}
