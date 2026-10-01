//! System tray — a port of `anika/app/tray.py` using `tray-icon`.
//!
//! Python skips the tray when the hub launched Anika (`ANIKA_NO_TRAY=1`); we
//! honour the same environment variable.

use tray_icon::menu::{Menu, MenuItem, PredefinedMenuItem};
use tray_icon::{Icon, TrayIcon, TrayIconBuilder};

pub struct AnikaTray {
    _tray: TrayIcon,
}

impl AnikaTray {
    /// Install the tray unless `ANIKA_NO_TRAY` is set (hub already has a tray).
    pub fn install() -> Option<Self> {
        if tray_disabled() {
            return None;
        }
        let icon = Icon::from_rgba(witch_hat_icon(), 64, 64).ok()?;
        let menu = Menu::new();
        let show = MenuItem::with_id("show", "Show Anika", true, None);
        let hide = MenuItem::with_id("hide", "Hide Anika", true, None);
        let separator = PredefinedMenuItem::separator();
        let today = MenuItem::with_id("today", "Today", true, None);
        let workday = MenuItem::with_id("workday", "Workday", true, None);
        let settings = MenuItem::with_id("settings", "Settings", true, None);
        let separator2 = PredefinedMenuItem::separator();
        let quit = MenuItem::with_id("quit", "Quit", true, None);
        let _ = menu.append_items(&[
            &show,
            &hide,
            &separator,
            &today,
            &workday,
            &settings,
            &separator2,
            &quit,
        ]);

        let tray = TrayIconBuilder::new()
            .with_menu(Box::new(menu))
            .with_tooltip("Anika — Bangladeshi Witch Desktop Assistant")
            .with_icon(icon)
            .build()
            .ok()?;
        Some(Self { _tray: tray })
    }
}

/// `_tray_disabled`.
pub fn tray_disabled() -> bool {
    matches!(
        std::env::var("ANIKA_NO_TRAY")
            .unwrap_or_default()
            .trim()
            .to_lowercase()
            .as_str(),
        "1" | "true" | "yes"
    )
}

/// `_make_tray_icon_image` — the witch-hat glyph drawn into RGBA.
fn witch_hat_icon() -> Vec<u8> {
    const SIZE: i32 = 64;
    let mut rgba = vec![0u8; (SIZE * SIZE * 4) as usize];
    let brim = (90u8, 20u8, 160u8);
    let cone = (70u8, 10u8, 130u8);
    let band = (255u8, 200u8, 0u8);
    let star = (255u8, 220u8, 50u8);

    let put = |buffer: &mut [u8], x: i32, y: i32, color: (u8, u8, u8)| {
        if x < 0 || y < 0 || x >= SIZE || y >= SIZE {
            return;
        }
        let index = ((y * SIZE + x) * 4) as usize;
        buffer[index] = color.0;
        buffer[index + 1] = color.1;
        buffer[index + 2] = color.2;
        buffer[index + 3] = 255;
    };

    // Hat brim: ellipse [4,44]..[60,58].
    let (cx, cy, rx, ry) = (32.0f32, 51.0f32, 28.0f32, 7.0f32);
    for y in 44..=58 {
        for x in 4..=60 {
            let dx = (x as f32 - cx) / rx;
            let dy = (y as f32 - cy) / ry;
            if dx * dx + dy * dy <= 1.0 {
                put(&mut rgba, x, y, brim);
            }
        }
    }
    // Hat cone: triangle (32,4),(8,46),(56,46).
    for y in 4..=46 {
        let t = (y - 4) as f32 / 42.0;
        let left = 32.0 + (8.0 - 32.0) * t;
        let right = 32.0 + (56.0 - 32.0) * t;
        for x in left as i32..=right as i32 {
            put(&mut rgba, x, y, cone);
        }
    }
    // Hat band: rect [10,40]..[54,47].
    for y in 40..=47 {
        for x in 10..=54 {
            put(&mut rgba, x, y, band);
        }
    }
    // Star on hat: ellipse [27,18]..[37,28].
    let (scx, scy, srx, sry) = (32.0f32, 23.0f32, 5.0f32, 5.0f32);
    for y in 18..=28 {
        for x in 27..=37 {
            let dx = (x as f32 - scx) / srx;
            let dy = (y as f32 - scy) / sry;
            if dx * dx + dy * dy <= 1.0 {
                put(&mut rgba, x, y, star);
            }
        }
    }
    rgba
}
