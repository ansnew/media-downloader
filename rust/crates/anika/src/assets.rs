//! Sprite loading — a port of `anika/app/assets.py`.
//!
//! Python renders with PIL and thresholds the alpha channel to 1-bit to avoid
//! halos against the transparent window colour. We keep the same threshold so
//! sprites look identical, then upload the result as an egui texture.

use std::collections::HashMap;
use std::path::PathBuf;

use egui::{Context, TextureHandle, TextureOptions};
use image::imageops::FilterType;
use image::RgbaImage;

/// `BASE_SPRITE_HEIGHT` — rendered sprite height at scale 1.0.
pub const BASE_SPRITE_HEIGHT: f32 = 220.0;

/// `assets.image_files` from `assets.py`.
pub const IMAGE_FILES: &[(&str, &str)] = &[
    ("idle", "idle.png"),
    ("dragged", "dragged.png"),
    ("action", "action.png"),
    ("sleeping", "sleeping.png"),
    ("happy", "happy.png"),
    ("study", "study.png"),
    ("tea", "tea.png"),
    ("broom", "broom.png"),
    ("blush", "blush.png"),
    ("laugh", "laugh.png"),
    ("shocked", "shocked.png"),
    ("peek", "peek.png"),
    ("focus", "focus.png"),
    ("waving", "waving.png"),
    ("crying", "crying.png"),
    ("eating", "eating.png"),
    ("walk1", "walk1.png"),
    ("walk2", "walk2.png"),
    ("dance_0", "dance_0.png"),
    ("dance_1", "dance_1.png"),
    ("dance_2", "dance_2.png"),
    ("dance_3", "dance_3.png"),
    ("dance_static", "dance.png"),
];

#[derive(Debug, Clone, PartialEq, Eq, Hash)]
struct CacheKey {
    key: String,
    width: u32,
    height: u32,
    flip: bool,
}

/// Loads and caches scaled sprite textures.
pub struct AssetManager {
    raw: HashMap<String, RgbaImage>,
    textures: HashMap<CacheKey, TextureHandle>,
}

impl AssetManager {
    pub fn new() -> Self {
        let resources_dir = resolve_resources_dir();
        let mut raw = HashMap::new();
        for (key, filename) in IMAGE_FILES {
            let path = resources_dir.join(filename);
            if let Ok(image) = image::open(&path) {
                raw.insert((*key).to_string(), image.to_rgba8());
            }
        }
        Self {
            raw,
            textures: HashMap::new(),
        }
    }

    /// `AssetManager.get_image` — scale, threshold alpha, optionally flip.
    pub fn texture(
        &mut self,
        ctx: &Context,
        key: &str,
        scale: f32,
        flip_horizontal: bool,
        squash_x: f32,
        squash_y: f32,
    ) -> Option<TextureHandle> {
        let raw = self.raw.get(key).or_else(|| self.raw.values().next())?;
        let (raw_w, raw_h) = (raw.width() as f32, raw.height() as f32);
        let aspect = if raw_h > 0.0 { raw_w / raw_h } else { 1.0 };
        let target_height = (BASE_SPRITE_HEIGHT * scale * squash_y).round().max(10.0) as u32;
        let target_width = (BASE_SPRITE_HEIGHT * scale * aspect * squash_x)
            .round()
            .max(10.0) as u32;

        let cache_key = CacheKey {
            key: key.to_string(),
            width: target_width,
            height: target_height,
            flip: flip_horizontal,
        };
        if let Some(handle) = self.textures.get(&cache_key) {
            return Some(handle.clone());
        }

        let mut scaled =
            image::imageops::resize(raw, target_width, target_height, FilterType::Lanczos3);
        threshold_alpha(&mut scaled);
        if flip_horizontal {
            scaled = image::imageops::flip_horizontal(&scaled);
        }

        let color = egui::ColorImage::from_rgba_unmultiplied(
            [scaled.width() as usize, scaled.height() as usize],
            scaled.as_raw(),
        );
        let handle = ctx.load_texture(
            format!(
                "anika/{key}/{target_width}x{target_height}/{}",
                flip_horizontal
            ),
            color,
            TextureOptions::LINEAR,
        );
        self.textures.insert(cache_key, handle.clone());
        Some(handle)
    }

    /// `clear_cache`.
    pub fn clear_cache(&mut self) {
        self.textures.clear();
    }
}

impl Default for AssetManager {
    fn default() -> Self {
        Self::new()
    }
}

/// Threshold alpha to 1-bit (`>= 128 -> 255`), matching `assets.py`.
fn threshold_alpha(image: &mut RgbaImage) {
    for pixel in image.pixels_mut() {
        pixel.0[3] = if pixel.0[3] >= 128 { 255 } else { 0 };
    }
}

/// Locate the Anika sprite folder across dev and packaged layouts.
pub fn resolve_resources_dir() -> PathBuf {
    let mut candidates: Vec<PathBuf> = Vec::new();
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            candidates.push(dir.join("anika_resources"));
            candidates.push(dir.join("resources"));
            candidates.push(dir.join("anika"));
        }
    }
    let root = md_core::paths::project_root();
    candidates.push(
        root.join("src")
            .join("desktop_tools")
            .join("anika")
            .join("resources"),
    );
    candidates.push(root.join("rust").join("resources").join("anika"));
    for candidate in &candidates {
        if candidate.is_dir() {
            return candidate.clone();
        }
    }
    candidates
        .into_iter()
        .next()
        .unwrap_or_else(|| PathBuf::from("resources"))
}
