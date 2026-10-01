//! Visual system copied from the Python app.
//!
//! The main window uses `media_download.py` `THEME_DEFAULTS` (flat white, no
//! cards, no shadows). Converter, Background Remover, YScreenshot and
//! YScreenRecorder keep the dark palettes from their own Python modules.
//! `apply_skin` runs every frame so a desktop theme cannot wash the colors out.

use std::sync::{Arc, OnceLock};

use eframe::egui::{
    self, Color32, CornerRadius, FontData, FontFamily, FontId, Margin, Shadow, Stroke, TextStyle,
};

// ---------------------------------------------------------------------------
// Main window — THEME_DEFAULTS
// ---------------------------------------------------------------------------

/// `THEME['bg']`.
pub const BG: Color32 = Color32::from_rgb(0xFF, 0xFF, 0xFF);
/// `THEME['fg']`.
pub const TEXT: Color32 = Color32::from_rgb(0x33, 0x33, 0x33);
/// `THEME['primary']`.
pub const PRIMARY: Color32 = Color32::from_rgb(0x21, 0x96, 0xF3);
/// `THEME['secondary']`.
pub const SECONDARY: Color32 = Color32::from_rgb(0x19, 0x76, 0xD2);
/// `THEME['success']`.
pub const SUCCESS: Color32 = Color32::from_rgb(0x4C, 0xAF, 0x50);
/// `THEME['error']`.
pub const DANGER: Color32 = Color32::from_rgb(0xF4, 0x43, 0x36);
/// `THEME['warning']`.
#[allow(dead_code)]
pub const WARNING: Color32 = Color32::from_rgb(0xFF, 0xC1, 0x07);
/// Pause Direct button (`#FF9800`), distinct from `THEME['warning']`.
pub const PAUSE: Color32 = Color32::from_rgb(0xFF, 0x98, 0x00);
/// `THEME['gray']`.
pub const MUTED: Color32 = Color32::from_rgb(0x75, 0x75, 0x75);
/// `THEME['light_gray']`.
pub const LIGHT_GRAY: Color32 = Color32::from_rgb(0xF5, 0xF5, 0xF5);
/// `THEME['border']`.
pub const BORDER: Color32 = Color32::from_rgb(0xE0, 0xE0, 0xE0);
/// Pressed button fill (`activebackground='#424242'`).
pub const PRESSED: Color32 = Color32::from_rgb(0x42, 0x42, 0x42);
/// Online network label.
pub const ONLINE: Color32 = Color32::from_rgb(0x16, 0xA3, 0x4A);
pub const ON_ACCENT: Color32 = Color32::WHITE;

/// Aliases kept so existing call sites compile against the Python palette.
#[allow(dead_code)]
pub const PAGE: Color32 = BG;
#[allow(dead_code)]
pub const CARD: Color32 = BG;
pub const SUNKEN: Color32 = LIGHT_GRAY;
pub const PRIMARY_DARK: Color32 = SECONDARY;
pub const PRIMARY_SOFT: Color32 = Color32::from_rgb(0xE3, 0xF2, 0xFD);
#[allow(dead_code)]
pub const SUCCESS_SOFT: Color32 = Color32::from_rgb(0xE8, 0xF5, 0xE9);
pub const DANGER_SOFT: Color32 = Color32::from_rgb(0xFF, 0xEB, 0xEE);

#[allow(dead_code)]
pub const RADIUS: u8 = 0;
#[allow(dead_code)]
pub const RADIUS_CARD: u8 = 0;
#[allow(dead_code)]
pub const PAD_CARD: i8 = 0;
pub const BUTTON_HEIGHT: f32 = 40.0;
pub const LOGO_SIZE: f32 = 48.0;

/// Which Python window is being drawn. Each one has its own palette.
#[derive(Clone, Copy, PartialEq, Eq)]
pub enum Skin {
    Main,
    Converter,
    Remover,
    Screenshot,
    Recorder,
}

// Converter — `CONVERTER_THEME_DEFAULTS`
#[allow(dead_code)]
pub mod converter {
    use super::Color32;
    pub const BG: Color32 = Color32::from_rgb(0x02, 0x06, 0x17);
    pub const SURFACE: Color32 = Color32::from_rgb(0x08, 0x11, 0x21);
    pub const CARD: Color32 = Color32::from_rgb(0x0B, 0x16, 0x28);
    pub const SECTION: Color32 = Color32::from_rgb(0x10, 0x1C, 0x32);
    pub const INPUT: Color32 = Color32::from_rgb(0x0E, 0x1A, 0x2E);
    pub const INPUT_BORDER: Color32 = Color32::from_rgb(0x33, 0x41, 0x55);
    pub const ACCENT: Color32 = Color32::from_rgb(0x38, 0xBD, 0xF8);
    pub const ACCENT_BG: Color32 = Color32::from_rgb(0x0E, 0xA5, 0xE9);
    pub const DANGER: Color32 = Color32::from_rgb(0xF4, 0x3F, 0x5E);
    pub const SUCCESS: Color32 = Color32::from_rgb(0x22, 0xC5, 0x5E);
    pub const WARNING: Color32 = Color32::from_rgb(0xF5, 0x9E, 0x0B);
    pub const TEXT: Color32 = Color32::from_rgb(0xF8, 0xFA, 0xFC);
    pub const MUTED: Color32 = Color32::from_rgb(0xA5, 0xB4, 0xCC);
    pub const SOFT: Color32 = Color32::from_rgb(0x64, 0x74, 0x8B);
}

// Background remover — `BACKGROUND_REMOVER_THEME_DEFAULTS`
#[allow(dead_code)]
pub mod remover {
    use super::Color32;
    pub const BG: Color32 = Color32::from_rgb(0x07, 0x11, 0x1F);
    pub const SURFACE: Color32 = Color32::from_rgb(0x0F, 0x1C, 0x2E);
    pub const CARD: Color32 = Color32::from_rgb(0x13, 0x22, 0x38);
    pub const BORDER: Color32 = Color32::from_rgb(0x24, 0x3B, 0x5A);
    pub const CANVAS: Color32 = Color32::from_rgb(0x09, 0x14, 0x23);
    pub const ACCENT: Color32 = Color32::from_rgb(0x60, 0xA5, 0xFA);
    pub const ACCENT_HOVER: Color32 = Color32::from_rgb(0x3B, 0x82, 0xF6);
    pub const SUCCESS: Color32 = Color32::from_rgb(0x22, 0xC5, 0x5E);
    pub const DANGER: Color32 = Color32::from_rgb(0xEF, 0x44, 0x44);
    pub const BUTTON: Color32 = Color32::from_rgb(0x16, 0x26, 0x3B);
    pub const BUTTON_HOVER: Color32 = Color32::from_rgb(0x21, 0x35, 0x52);
    pub const TEXT: Color32 = Color32::from_rgb(0xF8, 0xFA, 0xFC);
    pub const MUTED: Color32 = Color32::from_rgb(0xB6, 0xC2, 0xD5);
    pub const SOFT: Color32 = Color32::from_rgb(0x7F, 0x91, 0xAB);
}

// YScreenshot — `SCREENSHOT_THEME_DEFAULTS`
#[allow(dead_code)]
pub mod screenshot {
    use super::Color32;
    pub const HUD_BG: Color32 = Color32::from_rgb(0x0B, 0x12, 0x20);
    pub const HUD_BORDER: Color32 = Color32::from_rgb(0x25, 0x33, 0x48);
    pub const HUD_ACTIVE: Color32 = Color32::from_rgb(0x38, 0xBD, 0xF8);
    pub const HUD_PANEL: Color32 = Color32::from_rgb(0x10, 0x18, 0x26);
    pub const HUD_TEXT: Color32 = Color32::from_rgb(0xF8, 0xFA, 0xFC);
    pub const HUD_MUTED: Color32 = Color32::from_rgb(0x94, 0xA3, 0xB8);
    pub const OUTLINE: Color32 = Color32::from_rgb(0x38, 0xBD, 0xF8);
    pub const SIZE_BG: Color32 = Color32::from_rgb(0x15, 0x22, 0x38);
}

// YScreenRecorder — `SCREENRECORDER_THEME_DEFAULTS`
#[allow(dead_code)]
pub mod recorder {
    use super::Color32;
    pub const TEXT: Color32 = Color32::from_rgb(0xF8, 0xFA, 0xFC);
    pub const MUTED: Color32 = Color32::from_rgb(0x94, 0xA3, 0xB8);
    pub const SOFT: Color32 = Color32::from_rgb(0x7F, 0x91, 0xAB);
    pub const PANEL: Color32 = Color32::from_rgb(0x0F, 0x17, 0x2A);
    pub const ALT: Color32 = Color32::from_rgb(0x13, 0x22, 0x38);
    pub const CHIP: Color32 = Color32::from_rgb(0x17, 0x22, 0x35);
    pub const BORDER: Color32 = Color32::from_rgb(0x2B, 0x40, 0x5E);
    pub const ACCENT: Color32 = Color32::from_rgb(0x38, 0xBD, 0xF8);
    pub const SUCCESS: Color32 = Color32::from_rgb(0x22, 0xC5, 0x5E);
    pub const DANGER: Color32 = Color32::from_rgb(0xF4, 0x3F, 0x5E);
    pub const PAUSED: Color32 = Color32::from_rgb(0xF5, 0x9E, 0x0B);
}

struct SkinColors {
    panel: Color32,
    text: Color32,
    input: Color32,
    border: Color32,
    accent: Color32,
    widget: Color32,
}

fn colors(skin: Skin) -> SkinColors {
    match skin {
        Skin::Main => SkinColors {
            panel: BG,
            text: TEXT,
            input: LIGHT_GRAY,
            border: BORDER,
            accent: PRIMARY,
            widget: LIGHT_GRAY,
        },
        Skin::Converter => SkinColors {
            panel: converter::BG,
            text: converter::TEXT,
            input: converter::INPUT,
            border: converter::INPUT_BORDER,
            accent: converter::ACCENT,
            widget: converter::SECTION,
        },
        Skin::Remover => SkinColors {
            panel: remover::BG,
            text: remover::TEXT,
            input: remover::BUTTON,
            border: remover::BORDER,
            accent: remover::ACCENT,
            widget: remover::BUTTON,
        },
        Skin::Screenshot => SkinColors {
            panel: screenshot::HUD_BG,
            text: screenshot::HUD_TEXT,
            input: screenshot::HUD_PANEL,
            border: screenshot::HUD_BORDER,
            accent: screenshot::HUD_ACTIVE,
            widget: screenshot::HUD_PANEL,
        },
        Skin::Recorder => SkinColors {
            panel: recorder::PANEL,
            text: recorder::TEXT,
            input: recorder::CHIP,
            border: recorder::BORDER,
            accent: recorder::ACCENT,
            widget: recorder::ALT,
        },
    }
}

/// Install the Python look for `skin`. Call this at the start of every frame
/// (and at the start of each tool viewport) so colors stay pinned.
pub fn apply_skin(ctx: &egui::Context, skin: Skin) {
    install_fonts(ctx);
    let colors = colors(skin);
    if skin == Skin::Main {
        ctx.set_theme(egui::ThemePreference::Light);
    } else {
        ctx.set_theme(egui::ThemePreference::Dark);
    }

    let mut style = (*ctx.style()).clone();
    let mut visuals = if skin == Skin::Main {
        egui::Visuals::light()
    } else {
        egui::Visuals::dark()
    };

    visuals.panel_fill = colors.panel;
    visuals.window_fill = colors.panel;
    visuals.extreme_bg_color = colors.input;
    visuals.faint_bg_color = colors.input;
    visuals.code_bg_color = colors.input;
    visuals.window_stroke = Stroke::new(1.0_f32, colors.border);
    visuals.window_corner_radius = CornerRadius::ZERO;
    visuals.window_shadow = Shadow::NONE;
    visuals.popup_shadow = Shadow::NONE;
    visuals.menu_corner_radius = CornerRadius::ZERO;
    visuals.selection.bg_fill = if skin == Skin::Main {
        PRIMARY_SOFT
    } else {
        colors.accent.gamma_multiply(0.35)
    };
    visuals.selection.stroke = Stroke::new(1.0_f32, colors.accent);
    visuals.hyperlink_color = colors.accent;
    visuals.override_text_color = Some(colors.text);
    visuals.striped = false;

    for widgets in [
        &mut visuals.widgets.noninteractive,
        &mut visuals.widgets.inactive,
        &mut visuals.widgets.hovered,
        &mut visuals.widgets.active,
        &mut visuals.widgets.open,
    ] {
        widgets.corner_radius = CornerRadius::ZERO;
        widgets.expansion = 0.0;
    }

    visuals.widgets.noninteractive.fg_stroke = Stroke::new(1.0_f32, colors.text);
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, colors.border);
    visuals.widgets.inactive.weak_bg_fill = colors.widget;
    visuals.widgets.inactive.bg_fill = colors.widget;
    visuals.widgets.inactive.bg_stroke = Stroke::NONE;
    visuals.widgets.inactive.fg_stroke = Stroke::new(1.0_f32, colors.text);
    visuals.widgets.hovered.weak_bg_fill = colors.border;
    visuals.widgets.hovered.bg_fill = colors.border;
    visuals.widgets.hovered.bg_stroke = Stroke::NONE;
    visuals.widgets.hovered.fg_stroke = Stroke::new(1.0_f32, colors.text);
    visuals.widgets.active.weak_bg_fill = PRESSED;
    visuals.widgets.active.bg_fill = PRESSED;
    visuals.widgets.active.bg_stroke = Stroke::NONE;
    visuals.widgets.active.fg_stroke = Stroke::new(1.0_f32, ON_ACCENT);
    visuals.widgets.open.weak_bg_fill = colors.widget;
    visuals.widgets.open.bg_fill = colors.widget;
    visuals.widgets.open.fg_stroke = Stroke::new(1.0_f32, colors.text);

    style.visuals = visuals;
    style.spacing.item_spacing = egui::vec2(8.0, 8.0);
    style.spacing.button_padding = egui::vec2(12.0, 6.0);
    style.spacing.menu_margin = Margin::same(4);
    style.spacing.window_margin = Margin::same(12);
    style.spacing.interact_size.y = 22.0;
    style.spacing.scroll.floating = false;
    style.text_styles = [
        (
            TextStyle::Heading,
            FontId::new(24.0, FontFamily::Proportional),
        ),
        (TextStyle::Body, FontId::new(13.0, FontFamily::Proportional)),
        (
            TextStyle::Button,
            FontId::new(13.0, FontFamily::Proportional),
        ),
        (
            TextStyle::Small,
            FontId::new(12.0, FontFamily::Proportional),
        ),
        (
            TextStyle::Monospace,
            FontId::new(13.0, FontFamily::Monospace),
        ),
    ]
    .into();
    ctx.set_style(style);
}

/// Main-window skin. Same as [`apply_skin`]`(Skin::Main)`.
pub fn apply(ctx: &egui::Context) {
    apply_skin(ctx, Skin::Main);
}

fn install_fonts(ctx: &egui::Context) {
    static FONTS: OnceLock<egui::FontDefinitions> = OnceLock::new();
    let fonts = FONTS.get_or_init(font_definitions);
    let key = egui::Id::new("md-fonts-installed");
    if ctx.data(|data| data.get_temp::<bool>(key).unwrap_or(false)) {
        return;
    }
    ctx.set_fonts(fonts.clone());
    ctx.data_mut(|data| data.insert_temp(key, true));
}

fn font_definitions() -> egui::FontDefinitions {
    let mut fonts = egui::FontDefinitions::default();
    insert_font(&mut fonts, "segoe", r"C:\Windows\Fonts\segoeui.ttf");
    insert_font(&mut fonts, "segoe-bold", r"C:\Windows\Fonts\segoeuib.ttf");
    insert_font(&mut fonts, "segoe-emoji", r"C:\Windows\Fonts\seguiemj.ttf");
    insert_font(&mut fonts, "consolas", r"C:\Windows\Fonts\consola.ttf");
    if let Some(family) = fonts.families.get_mut(&FontFamily::Proportional) {
        if fonts.font_data.contains_key("segoe") {
            family.insert(0, "segoe".to_owned());
        }
        if fonts.font_data.contains_key("segoe-emoji") {
            family.push("segoe-emoji".to_owned());
        }
    }
    let mut bold = Vec::new();
    if fonts.font_data.contains_key("segoe-bold") {
        bold.push("segoe-bold".to_owned());
    } else if fonts.font_data.contains_key("segoe") {
        bold.push("segoe".to_owned());
    }
    if fonts.font_data.contains_key("segoe-emoji") {
        bold.push("segoe-emoji".to_owned());
    }
    if bold.is_empty() {
        if let Some(fallback) = fonts
            .families
            .get(&FontFamily::Proportional)
            .and_then(|names| names.first())
        {
            bold.push(fallback.clone());
        }
    }
    if !bold.is_empty() {
        fonts
            .families
            .insert(FontFamily::Name("segoe-bold".into()), bold);
    }
    if fonts.font_data.contains_key("consolas") {
        if let Some(family) = fonts.families.get_mut(&FontFamily::Monospace) {
            family.insert(0, "consolas".to_owned());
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

// ---------------------------------------------------------------------------
// Widgets
// ---------------------------------------------------------------------------

/// Flat filled button. Colored actions use Segoe UI Bold, matching tk `font=('Segoe UI', 10, 'bold')`.
pub fn color_button(
    ui: &mut egui::Ui,
    text: &str,
    fill: Color32,
    fg: Color32,
    pressed: Color32,
    size: egui::Vec2,
    enabled: bool,
) -> egui::Response {
    paint_color_button(
        ui,
        text,
        fill,
        fg,
        pressed,
        size,
        enabled,
        true,
        Color32::from_rgb(0xBD, 0xBD, 0xBD),
        Color32::from_rgb(0xF5, 0xF5, 0xF5),
    )
}

/// Flat button whose disabled colors match a ttk style map (converter Stop).
#[allow(clippy::too_many_arguments)]
pub fn color_button_dim(
    ui: &mut egui::Ui,
    text: &str,
    fill: Color32,
    fg: Color32,
    pressed: Color32,
    size: egui::Vec2,
    enabled: bool,
    disabled_fill: Color32,
    disabled_fg: Color32,
) -> egui::Response {
    paint_color_button(
        ui,
        text,
        fill,
        fg,
        pressed,
        size,
        enabled,
        true,
        disabled_fill,
        disabled_fg,
    )
}

/// Same flat button without the bold face (`Change Folder`).
pub fn soft_button(
    ui: &mut egui::Ui,
    text: &str,
    fill: Color32,
    fg: Color32,
    pressed: Color32,
    size: egui::Vec2,
    enabled: bool,
) -> egui::Response {
    paint_color_button(
        ui,
        text,
        fill,
        fg,
        pressed,
        size,
        enabled,
        false,
        Color32::from_rgb(0xBD, 0xBD, 0xBD),
        Color32::from_rgb(0xF5, 0xF5, 0xF5),
    )
}

#[allow(clippy::too_many_arguments)]
fn paint_color_button(
    ui: &mut egui::Ui,
    text: &str,
    fill: Color32,
    fg: Color32,
    pressed: Color32,
    size: egui::Vec2,
    enabled: bool,
    strong: bool,
    disabled_fill: Color32,
    disabled_fg: Color32,
) -> egui::Response {
    let sense = if enabled {
        egui::Sense::click()
    } else {
        egui::Sense::hover()
    };
    let (rect, response) = ui.allocate_exact_size(size, sense);
    let paint = if !enabled {
        disabled_fill
    } else if response.is_pointer_button_down_on() {
        pressed
    } else {
        fill
    };
    let label = if enabled { fg } else { disabled_fg };
    ui.painter().rect_filled(rect, CornerRadius::ZERO, paint);
    let family = if strong {
        FontFamily::Name("segoe-bold".into())
    } else {
        FontFamily::Proportional
    };
    ui.painter().text(
        rect.center(),
        egui::Align2::CENTER_CENTER,
        text,
        FontId::new(13.0, family),
        label,
    );
    response
}

/// Tk label used as a link: no underline, hover shifts to `hover`.
pub fn clickable_text(
    ui: &mut egui::Ui,
    text: &str,
    color: Color32,
    hover: Color32,
    strong: bool,
    size: f32,
) -> egui::Response {
    let family = if strong {
        FontFamily::Name("segoe-bold".into())
    } else {
        FontFamily::Proportional
    };
    let font = FontId::new(size, family);
    let galley = ui.fonts(|fonts| fonts.layout_no_wrap(text.to_owned(), font.clone(), color));
    let (rect, response) = ui.allocate_exact_size(galley.size(), egui::Sense::click());
    let paint = if response.hovered() { hover } else { color };
    let galley = ui.fonts(|fonts| fonts.layout_no_wrap(text.to_owned(), font, paint));
    ui.painter().galley(rect.min, galley, paint);
    if response.hovered() {
        ui.ctx().set_cursor_icon(egui::CursorIcon::PointingHand);
    }
    response
}

pub fn filled_button(text: impl Into<String>, fill: Color32) -> egui::Button<'static> {
    egui::Button::new(egui::RichText::new(text.into()).color(ON_ACCENT).strong())
        .fill(fill)
        .stroke(Stroke::NONE)
        .corner_radius(CornerRadius::ZERO)
        .min_size(egui::vec2(0.0, BUTTON_HEIGHT))
}

pub fn primary_button(text: impl Into<String>) -> egui::Button<'static> {
    filled_button(text, PRIMARY)
}

#[allow(dead_code)]
pub fn success_button(text: impl Into<String>) -> egui::Button<'static> {
    filled_button(text, SUCCESS)
}

#[allow(dead_code)]
pub fn warning_button(text: impl Into<String>) -> egui::Button<'static> {
    filled_button(text, PAUSE)
}

#[allow(dead_code)]
pub fn danger_button(text: impl Into<String>) -> egui::Button<'static> {
    filled_button(text, DANGER)
}

/// Flat light-gray button (`Change Folder`, secondary dialog buttons).
pub fn ghost_button(text: impl Into<String>) -> egui::Button<'static> {
    egui::Button::new(egui::RichText::new(text.into()).color(TEXT))
        .fill(LIGHT_GRAY)
        .stroke(Stroke::NONE)
        .corner_radius(CornerRadius::ZERO)
        .min_size(egui::vec2(0.0, 28.0))
}

/// No chrome. Kept so older call sites do not grow a card.
#[allow(dead_code)]
pub fn card<R>(ui: &mut egui::Ui, add: impl FnOnce(&mut egui::Ui) -> R) -> egui::InnerResponse<R> {
    egui::Frame::new().show(ui, add)
}

#[allow(dead_code)]
pub fn section_card<R>(
    ui: &mut egui::Ui,
    title: &str,
    add: impl FnOnce(&mut egui::Ui) -> R,
) -> egui::InnerResponse<R> {
    card(ui, |ui| {
        ui.label(egui::RichText::new(title).size(13.0).strong().color(TEXT));
        ui.add_space(4.0);
        add(ui)
    })
}

#[allow(dead_code)]
pub fn section_label(ui: &mut egui::Ui, text: &str) {
    ui.label(egui::RichText::new(text).size(13.0).strong().color(TEXT));
}

#[allow(dead_code)]
pub fn hint(ui: &mut egui::Ui, text: &str) {
    ui.label(egui::RichText::new(text).size(12.0).color(MUTED));
}

/// Colored status text. Python does not use pills.
#[allow(dead_code)]
pub fn badge(ui: &mut egui::Ui, text: &str, color: Color32) {
    ui.label(egui::RichText::new(text).size(12.0).strong().color(color));
}

pub fn progress(ui: &mut egui::Ui, fraction: f32, width: f32, color: Color32) -> egui::Response {
    let bar = egui::ProgressBar::new(fraction.clamp(0.0, 1.0))
        .desired_width(width)
        .fill(color)
        .corner_radius(CornerRadius::ZERO)
        .animate(false);
    ui.add(bar)
}

/// Place `text` at the right edge of a row whose width is `width`.
///
/// Do not use `Layout::right_to_left` for this. Inside a vertical `ScrollArea`
/// that layout starts at the cursor and pushes the label past the window.
#[allow(dead_code)]
pub fn right_text(ui: &mut egui::Ui, text: &str, color: Color32, strong: bool, row_width: f32) {
    let font = FontId::new(13.0, FontFamily::Proportional);
    let galley = ui.fonts(|fonts| fonts.layout_no_wrap(text.to_owned(), font, color));
    let used = ui.cursor().min.x - ui.min_rect().min.x;
    let gap = (row_width - used - galley.size().x).max(0.0);
    ui.add_space(gap);
    let mut rich = egui::RichText::new(text).size(13.0).color(color);
    if strong {
        rich = rich.strong();
    }
    ui.label(rich);
}

pub fn load_logo(ctx: &egui::Context) -> Option<egui::TextureHandle> {
    let rgba = app_icon_image(LOGO_SIZE as u32)?;
    let color = egui::ColorImage::from_rgba_unmultiplied(
        [rgba.width() as usize, rgba.height() as usize],
        rgba.as_raw(),
    );
    Some(ctx.load_texture("app-logo", color, egui::TextureOptions::LINEAR))
}

pub fn window_icon() -> Option<egui::IconData> {
    let rgba = app_icon_image(64)?;
    Some(egui::IconData {
        rgba: rgba.as_raw().clone(),
        width: 64,
        height: 64,
    })
}

/// Python's header and window icon are `needyamin.ico` (a PNG stored in the ICO).
fn app_icon_image(size: u32) -> Option<image::RgbaImage> {
    let source = decode_icon().or_else(|| {
        let path = md_core::paths::asset_path("needyamin.jpg")?;
        image::open(path).ok().map(|image| image.to_rgba8())
    })?;
    Some(image::imageops::resize(
        &source,
        size,
        size,
        image::imageops::FilterType::Lanczos3,
    ))
}

fn decode_icon() -> Option<image::RgbaImage> {
    let path = md_core::paths::asset_path("needyamin.ico")?;
    let bytes = std::fs::read(path).ok()?;
    if bytes.len() < 22 || bytes[2] != 1 {
        return None;
    }
    let size = u32::from_le_bytes(bytes[14..18].try_into().ok()?) as usize;
    let offset = u32::from_le_bytes(bytes[18..22].try_into().ok()?) as usize;
    let blob = bytes.get(offset..offset.checked_add(size)?)?;
    if !blob.starts_with(b"\x89PNG\r\n\x1a\n") {
        return None;
    }
    image::load_from_memory(blob)
        .ok()
        .map(|image| image.to_rgba8())
}

pub fn window_icon_arc() -> Option<Arc<egui::IconData>> {
    static ICON: OnceLock<Option<Arc<egui::IconData>>> = OnceLock::new();
    ICON.get_or_init(|| window_icon().map(Arc::new)).clone()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn accent_matches_python_theme() {
        assert_eq!(PRIMARY, Color32::from_rgb(0x21, 0x96, 0xF3));
        assert_eq!(SUCCESS, Color32::from_rgb(0x4C, 0xAF, 0x50));
        assert_eq!(DANGER, Color32::from_rgb(0xF4, 0x43, 0x36));
        assert_eq!(BG, Color32::WHITE);
        assert_eq!(LIGHT_GRAY, Color32::from_rgb(0xF5, 0xF5, 0xF5));
        assert_eq!(BORDER, Color32::from_rgb(0xE0, 0xE0, 0xE0));
        assert_eq!(TEXT, Color32::from_rgb(0x33, 0x33, 0x33));
        assert_eq!(PAUSE, Color32::from_rgb(0xFF, 0x98, 0x00));
    }

    #[test]
    fn apply_sets_flat_white_theme() {
        let ctx = egui::Context::default();
        apply(&ctx);
        let style = ctx.style();
        assert_eq!(
            style.visuals.widgets.inactive.corner_radius,
            CornerRadius::ZERO
        );
        assert_eq!(style.visuals.panel_fill, BG);
        assert_eq!(style.visuals.window_shadow, Shadow::NONE);
    }

    #[test]
    fn tool_skins_use_their_python_backgrounds() {
        let ctx = egui::Context::default();
        apply_skin(&ctx, Skin::Converter);
        assert_eq!(ctx.style().visuals.panel_fill, converter::BG);
        apply_skin(&ctx, Skin::Remover);
        assert_eq!(ctx.style().visuals.panel_fill, remover::BG);
        apply_skin(&ctx, Skin::Screenshot);
        assert_eq!(ctx.style().visuals.panel_fill, screenshot::HUD_BG);
        apply_skin(&ctx, Skin::Recorder);
        assert_eq!(ctx.style().visuals.panel_fill, recorder::PANEL);
    }
}
