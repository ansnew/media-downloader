//! Faithful port of the pure logic in
//! `src/desktop_tools/app/ui/background_remover_app.py`.
//!
//! Model metadata, cache layout, premium gating and inference pre/post
//! processing mirror the Python module. The tkinter window lives in `md-app`.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

use image::{imageops::FilterType, RgbImage, RgbaImage};
use md5::{Digest, Md5};
use ndarray::Array4;
use sha2::Sha256;

use crate::paths::rembg_models_dir;

/// `DEFAULT_REMBG_MODEL`.
pub const DEFAULT_MODEL: &str = "u2net";

/// `MAX_INFERENCE_SIDE`.
pub const MAX_INFERENCE_SIDE: u32 = 2048;

/// `REMBG_MODEL_MENU_ORDER`.
pub const MODEL_MENU_ORDER: [&str; 6] = [
    "u2net",
    "u2net_human_seg",
    "u2netp",
    "birefnet-general",
    "bria-rmbg",
    "birefnet-portrait",
];

/// `CLASSIC_MODEL_FALLBACKS`.
pub const CLASSIC_MODEL_FALLBACKS: [&str; 3] = ["u2net", "u2net_human_seg", "u2netp"];

/// `PREMIUM_MODEL_FALLBACKS`.
pub const PREMIUM_MODEL_FALLBACKS: [&str; 3] =
    ["birefnet-general", "bria-rmbg", "birefnet-portrait"];

/// `alpha_matting_foreground_threshold` passed to `rembg.remove`.
pub const ALPHA_MATTING_FOREGROUND_THRESHOLD: u32 = 240;
/// `alpha_matting_background_threshold` passed to `rembg.remove`.
pub const ALPHA_MATTING_BACKGROUND_THRESHOLD: u32 = 10;
/// `alpha_matting_erode_size` passed to `rembg.remove`.
pub const ALPHA_MATTING_ERODE_SIZE: u32 = 10;
/// `post_process_mask=True` passed to `rembg.remove`.
pub const POST_PROCESS_MASK: bool = true;

/// One entry of `REMBG_MODEL_INFO` + `REMBG_MODEL_DOWNLOADS`.
#[derive(Debug, Clone, Copy)]
pub struct ModelInfo {
    pub name: &'static str,
    /// `short` — the dropdown's short label.
    pub label: &'static str,
    /// `tier == "premium"`.
    pub premium: bool,
    pub url: &'static str,
    /// ONNX file name as published by rembg (used for the download URL / cache).
    pub filename: &'static str,
    pub hash_kind: &'static str,
    pub hash: &'static str,
    /// `download_mb` — used in menu labels and consent dialogs.
    pub download_mb: u32,
    /// Square inference input size used by the rembg session class.
    pub input_size: u32,
}

/// The model table, in `REMBG_MODEL_MENU_ORDER`.
pub const MODELS: &[ModelInfo] = &[
    ModelInfo {
        name: "u2net",
        label: "Classic",
        premium: false,
        url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net.onnx",
        filename: "u2net.onnx",
        hash_kind: "md5",
        hash: "60024c5c889badc19c04ad937298a77b",
        download_mb: 176,
        input_size: 320,
    },
    ModelInfo {
        name: "u2net_human_seg",
        label: "People (fast)",
        premium: false,
        url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2net_human_seg.onnx",
        filename: "u2net_human_seg.onnx",
        hash_kind: "md5",
        hash: "c09ddc2e0104f800e3e1bb4652583d1f",
        download_mb: 176,
        input_size: 320,
    },
    ModelInfo {
        name: "u2netp",
        label: "Lightweight",
        premium: false,
        url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/u2netp.onnx",
        filename: "u2netp.onnx",
        hash_kind: "md5",
        hash: "8e83ca70e441ab06c318d82300c84806",
        download_mb: 4,
        input_size: 320,
    },
    ModelInfo {
        name: "birefnet-general",
        label: "Best quality (BiRefNet)",
        premium: true,
        url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-general-epoch_244.onnx",
        filename: "BiRefNet-general-epoch_244.onnx",
        hash_kind: "md5",
        hash: "7a35a0141cbbc80de11d9c9a28f52697",
        download_mb: 973,
        input_size: 1024,
    },
    ModelInfo {
        name: "bria-rmbg",
        label: "BRIA RMBG",
        premium: true,
        url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/bria-rmbg-2.0.onnx",
        filename: "bria-rmbg-2.0.onnx",
        hash_kind: "sha256",
        hash: "5b486f08200f513f460da46dd701db5fbb47d79b4be4b708a19444bcd4e79958",
        download_mb: 1024,
        input_size: 1024,
    },
    ModelInfo {
        name: "birefnet-portrait",
        label: "Portraits (BiRefNet)",
        premium: true,
        url: "https://github.com/danielgatis/rembg/releases/download/v0.0.0/BiRefNet-portrait-epoch_150.onnx",
        filename: "BiRefNet-portrait-epoch_150.onnx",
        hash_kind: "md5",
        hash: "c3a64a6abf20250d090cd055f12a3b67",
        download_mb: 973,
        input_size: 1024,
    },
];

pub fn model_info(name: &str) -> Option<&'static ModelInfo> {
    MODELS.iter().find(|model| model.name == name)
}

pub fn is_premium(name: &str) -> bool {
    model_info(name).is_some_and(|model| model.premium)
}

pub fn is_classic(name: &str) -> bool {
    model_info(name).is_some_and(|model| !model.premium)
}

/// `model_short_label(model_name)`.
pub fn model_short_label(name: &str) -> &str {
    model_info(name).map_or(name, |model| model.label)
}

/// `model_menu_label(model_name)` — the exact dropdown string.
pub fn model_menu_label(name: &str) -> String {
    match model_info(name) {
        None => name.to_string(),
        Some(model) if model.premium => {
            format!(
                "{} — optional ~{} MB download",
                model.label, model.download_mb
            )
        }
        Some(model) => format!(
            "{} — classic (~{} MB first run)",
            model.label, model.download_mb
        ),
    }
}

/// `resolve_model_key(selection)` — map a dropdown label (or raw key) to a model id.
pub fn resolve_model_key(selection: Option<&str>) -> &'static str {
    let Some(selection) = selection.filter(|value| !value.is_empty()) else {
        return DEFAULT_MODEL;
    };
    if let Some(model) = model_info(selection) {
        return model.name;
    }
    MODELS
        .iter()
        .find(|model| model_menu_label(model.name) == selection)
        .map_or(DEFAULT_MODEL, |model| model.name)
}

/// `_fallback_models_for` — only ever falls back within the same tier so a
/// classic model can never silently trigger a premium download.
pub fn fallback_models_for(name: &str) -> Vec<&'static str> {
    let pool: &[&'static str] = if is_premium(name) {
        &PREMIUM_MODEL_FALLBACKS
    } else {
        &CLASSIC_MODEL_FALLBACKS
    };
    let mut chain: Vec<&'static str> = Vec::new();
    let first = model_info(name).map(|model| model.name);
    for candidate in first.into_iter().chain(pool.iter().copied()) {
        if model_info(candidate).is_some() && !chain.contains(&candidate) {
            chain.push(candidate);
        }
    }
    chain
}

/// `may_download` — classic models download automatically; premium models only
/// with explicit consent.
pub fn may_download(name: &str, allow_download: bool) -> bool {
    !is_premium(name) || allow_download
}

/// `rembg_model_dest_path` — the path rembg actually loads.
pub fn model_dest_path(name: &str) -> PathBuf {
    rembg_models_dir()
        .join("models")
        .join(name)
        .join(format!("{name}.onnx"))
}

/// `rembg_usable_model_paths` — files rembg accepts without downloading again.
pub fn usable_model_paths(name: &str) -> Vec<PathBuf> {
    vec![
        model_dest_path(name),
        rembg_models_dir().join(format!("{name}.onnx")),
    ]
}

/// `rembg_model_paths` — all known cache locations, including legacy leftovers.
pub fn model_paths(name: &str) -> Vec<PathBuf> {
    let mut paths = usable_model_paths(name);
    paths.push(
        crate::paths::home_dir()
            .join(".u2net")
            .join(format!("{name}.onnx")),
    );
    paths.push(
        crate::paths::home_dir()
            .join(".rembg")
            .join("models")
            .join(name)
            .join(format!("{name}.onnx")),
    );
    paths
}

/// `is_rembg_model_cached` — true only when rembg would reuse an existing file.
pub fn is_model_cached(name: &str) -> bool {
    if model_info(name).is_none() {
        return false;
    }
    usable_model_paths(name).into_iter().any(|path| {
        path.is_file()
            && fs::metadata(&path)
                .map(|meta| meta.len() > 0)
                .unwrap_or(false)
    })
}

/// First cached, rembg-usable path for a model.
pub fn cached_model(name: &str) -> Option<PathBuf> {
    usable_model_paths(name).into_iter().find(|path| {
        path.is_file()
            && fs::metadata(path)
                .map(|meta| meta.len() > 0)
                .unwrap_or(false)
    })
}

/// `REMBG_MODEL_INFO[name]["detail"]`.
pub fn model_detail(name: &str) -> &'static str {
    match name {
        "u2net" => "Default remover. Small one-time download, then works offline.",
        "u2net_human_seg" => "Optimized for portraits and people.",
        "u2netp" => "Fastest classic model; lower quality on hard edges.",
        "birefnet-general" => {
            "Highest quality. Downloaded from the internet only when you select it and confirm."
        }
        "bria-rmbg" => "Strong alternative to BiRefNet; same optional download rules.",
        "birefnet-portrait" => "Premium portrait model; optional large download.",
        _ => "",
    }
}

/// `describe_model_choice` — the hint under the model menu.
pub fn describe_model_choice(name: &str) -> String {
    let detail = model_detail(name);
    let label = model_short_label(name);
    if let Some(path) = cached_model(name) {
        let size_mb = fs::metadata(&path)
            .map(|meta| meta.len() as f64 / (1024.0 * 1024.0))
            .unwrap_or(0.0);
        format!(
            "{label} is already downloaded on this PC ({size_mb:.0} MB at {}). No download needed. {detail}",
            path.display()
        )
    } else {
        let download_mb = model_info(name).map(|model| model.download_mb).unwrap_or(0);
        format!(
            "{label} is not downloaded yet (~{download_mb} MB). The blue download progress bar in this window will appear when you process an image. {detail}"
        )
    }
}

/// `_get_rembg_session`'s premium-not-installed error message.
pub fn premium_not_installed_message(name: &str) -> String {
    format!(
        "{} is not installed. Select it in the model menu and confirm the download, or choose a classic model.",
        model_short_label(name)
    )
}

/// Normalize a pixel with ImageNet mean/std (as rembg's u2net sessions do).
pub fn normalize_channel(value: f32, mean: f32, std: f32) -> f32 {
    (value - mean) / std
}

/// rembg preprocessing: `/255`, then ImageNet normalization per channel.
pub fn imagenet_normalize(red: u8, green: u8, blue: u8) -> [f32; 3] {
    let red = red as f32 / 255.0;
    let green = green as f32 / 255.0;
    let blue = blue as f32 / 255.0;
    [
        normalize_channel(red, 0.485, 0.229),
        normalize_channel(green, 0.456, 0.224),
        normalize_channel(blue, 0.406, 0.225),
    ]
}

fn file_hash(path: &Path, kind: &str) -> Result<String, String> {
    let bytes = fs::read(path).map_err(|err| err.to_string())?;
    if kind == "sha256" {
        let digest = Sha256::digest(&bytes);
        Ok(format!("{digest:x}"))
    } else {
        let digest = Md5::digest(&bytes);
        Ok(format!("{digest:x}"))
    }
}

/// `ensure_rembg_model_downloaded` — download weights if missing, never for a
/// premium model unless `allow_download` is true (the GUI asks for consent).
pub fn ensure_model(
    name: &str,
    allow_download: bool,
    progress: &mut dyn FnMut(String),
) -> Result<PathBuf, String> {
    let info = model_info(name).ok_or_else(|| format!("Unknown model {name}"))?;
    if let Some(path) = cached_model(name) {
        return Ok(path);
    }
    if !may_download(name, allow_download) {
        return Err(premium_not_installed_message(name));
    }
    progress(format!("Downloading {}", info.label));
    let destination = model_dest_path(name);
    if let Some(parent) = destination.parent() {
        fs::create_dir_all(parent).map_err(|err| err.to_string())?;
    }
    let client = reqwest::blocking::Client::builder()
        .user_agent("MediaDownloader-BackgroundRemover/1.0")
        .timeout(std::time::Duration::from_secs(600))
        .build()
        .map_err(|err| err.to_string())?;
    let mut response = client.get(info.url).send().map_err(|err| err.to_string())?;
    if !response.status().is_success() {
        return Err(format!("Model download returned {}", response.status()));
    }
    // Python streams into `<name>.onnx.part` and only renames on success, so a
    // half-written file can never be mistaken for a cached model.
    let temp_path = part_path(&destination);
    let _ = fs::remove_file(&temp_path);
    let write = (|| -> Result<(), String> {
        let mut file = fs::File::create(&temp_path).map_err(|err| err.to_string())?;
        std::io::copy(&mut response, &mut file).map_err(|err| err.to_string())?;
        file.flush().ok();
        Ok(())
    })();
    if let Err(error) = write {
        let _ = fs::remove_file(&temp_path);
        return Err(error);
    }
    let actual = match file_hash(&temp_path, info.hash_kind) {
        Ok(hash) => hash,
        Err(error) => {
            let _ = fs::remove_file(&temp_path);
            return Err(error);
        }
    };
    if !actual.eq_ignore_ascii_case(info.hash) {
        let _ = fs::remove_file(&temp_path);
        return Err(
            "Downloaded model file failed checksum verification. Check your internet connection and try again.".into(),
        );
    }
    fs::rename(&temp_path, &destination).map_err(|err| err.to_string())?;
    Ok(destination)
}

/// `<file>.onnx` → `<file>.onnx.part`, matching Python's `with_suffix(suffix + ".part")`.
fn part_path(destination: &Path) -> PathBuf {
    let mut name = destination.as_os_str().to_os_string();
    name.push(".part");
    PathBuf::from(name)
}

/// `_normalize_input_image` — flatten alpha onto white, else convert to RGB.
fn normalize_input_image(image: &image::DynamicImage) -> RgbImage {
    if image.color().has_alpha() {
        let rgba = image.to_rgba8();
        let mut rgb = RgbImage::new(rgba.width(), rgba.height());
        for (x, y, pixel) in rgba.enumerate_pixels() {
            let alpha = pixel[3] as f32 / 255.0;
            let blend = |channel: u8| {
                (channel as f32 * alpha + 255.0 * (1.0 - alpha))
                    .round()
                    .clamp(0.0, 255.0) as u8
            };
            rgb.put_pixel(
                x,
                y,
                image::Rgb([blend(pixel[0]), blend(pixel[1]), blend(pixel[2])]),
            );
        }
        rgb
    } else {
        image.to_rgb8()
    }
}

/// `_resize_for_inference` — downscale large photos, returning the scale factor.
fn resize_for_inference(image: &RgbImage) -> (RgbImage, f32) {
    let (width, height) = image.dimensions();
    let longest = width.max(height);
    if longest <= MAX_INFERENCE_SIDE {
        return (image.clone(), 1.0);
    }
    let scale = MAX_INFERENCE_SIDE as f32 / longest as f32;
    let new_width = ((width as f32 * scale) as u32).max(1);
    let new_height = ((height as f32 * scale) as u32).max(1);
    (
        image::imageops::resize(image, new_width, new_height, FilterType::Lanczos3),
        scale,
    )
}

/// `remove_image_background` — try the same-tier fallback chain, never
/// downloading a premium model without consent.
pub fn remove_background(
    image: &image::DynamicImage,
    model_name: &str,
    allow_download: bool,
    alpha_matting: bool,
    progress: &mut dyn FnMut(String),
) -> Result<RgbaImage, String> {
    let model_name = if model_info(model_name).is_some() {
        model_name
    } else {
        DEFAULT_MODEL
    };
    let original_size = (image.width(), image.height());
    let rgb = normalize_input_image(image);
    let (work, scale) = resize_for_inference(&rgb);

    let mut last_error: Option<String> = None;
    for candidate in fallback_models_for(model_name) {
        if is_premium(candidate) && !allow_download && !is_model_cached(candidate) {
            continue;
        }
        let Some(info) = model_info(candidate) else {
            continue;
        };
        let result = (|| -> Result<RgbaImage, String> {
            let model_path = ensure_model(candidate, allow_download, progress)?;
            progress("Removing background".into());
            let mask = infer_mask(&work, &model_path, info.input_size)?;
            let mask =
                image::imageops::resize(&mask, work.width(), work.height(), FilterType::Lanczos3);
            // rembg's `post_process_mask=True` plus the alpha-matting thresholds
            // that the Python path always passes.
            let mask = if POST_PROCESS_MASK {
                post_process_mask(&mask)?
            } else {
                mask
            };
            let mask = if alpha_matting {
                feather_mask(
                    &mask,
                    ALPHA_MATTING_FOREGROUND_THRESHOLD,
                    ALPHA_MATTING_BACKGROUND_THRESHOLD,
                    ALPHA_MATTING_ERODE_SIZE,
                )
            } else {
                mask
            };
            let mut rgba = RgbaImage::new(work.width(), work.height());
            for (x, y, pixel) in rgba.enumerate_pixels_mut() {
                let source = work.get_pixel(x, y);
                let alpha = mask.get_pixel(x, y)[0];
                *pixel = image::Rgba([source[0], source[1], source[2], alpha]);
            }
            Ok(rgba)
        })();
        match result {
            Ok(rgba) => {
                return if scale < 1.0 {
                    Ok(image::imageops::resize(
                        &rgba,
                        original_size.0,
                        original_size.1,
                        FilterType::Lanczos3,
                    ))
                } else {
                    Ok(rgba)
                };
            }
            Err(error) => last_error = Some(error),
        }
    }

    if last_error.is_none() && is_premium(model_name) && !allow_download {
        return Err(premium_not_installed_message(model_name));
    }
    Err(format!(
        "Background removal failed: {}",
        last_error.unwrap_or_default()
    ))
}

fn infer_mask(image: &RgbImage, model_path: &Path, size: u32) -> Result<image::GrayImage, String> {
    let resized = image::imageops::resize(image, size, size, FilterType::Lanczos3);
    let mut data = Vec::with_capacity((3 * size * size) as usize);
    for channel in 0..3 {
        for pixel in resized.pixels() {
            let normalized = imagenet_normalize(pixel[0], pixel[1], pixel[2]);
            data.push(normalized[channel]);
        }
    }
    let array = Array4::from_shape_vec((1, 3, size as usize, size as usize), data)
        .map_err(|err| err.to_string())?;
    let mut session = ort::session::Session::builder()
        .map_err(|err| err.to_string())?
        .commit_from_file(model_path)
        .map_err(|err| err.to_string())?;
    let tensor = ort::value::Tensor::from_array(array).map_err(|err| err.to_string())?;
    let outputs = session
        .run(ort::inputs![tensor])
        .map_err(|err| err.to_string())?;
    let (_, values) = outputs[0]
        .try_extract_tensor::<f32>()
        .map_err(|err| err.to_string())?;
    if values.is_empty() {
        return Err("The model returned an empty mask".into());
    }
    let mut min = f32::MAX;
    let mut max = f32::MIN;
    for value in values.iter() {
        min = min.min(*value);
        max = max.max(*value);
    }
    let span = (max - min).max(1e-6);
    let side = (values.len() as f32).sqrt().round() as u32;
    let side = if side * side == values.len() as u32 {
        side
    } else {
        size
    };
    let mut mask = image::GrayImage::new(side, side);
    for (index, value) in values.iter().take((side * side) as usize).enumerate() {
        let x = (index as u32) % side;
        let y = (index as u32) / side;
        let scaled = ((*value - min) / span * 255.0).clamp(0.0, 255.0) as u8;
        mask.put_pixel(x, y, image::Luma([scaled]));
    }
    Ok(mask)
}

/// rembg's `post_process_mask=True` — a 3x3 box blur of the alpha matte so the
/// cut-out edge is not a hard stair-step. Radius 1 matches the default
/// `morphology` / blur settings rembg applies.
fn post_process_mask(mask: &image::GrayImage) -> Result<image::GrayImage, String> {
    let (width, height) = mask.dimensions();
    if width < 3 || height < 3 {
        return Ok(mask.clone());
    }
    let mut output = image::GrayImage::new(width, height);
    for y in 0..height {
        for x in 0..width {
            let mut total = 0u32;
            let mut count = 0u32;
            for dy in -1i32..=1 {
                for dx in -1i32..=1 {
                    let nx = x as i32 + dx;
                    let ny = y as i32 + dy;
                    if nx < 0 || ny < 0 || nx >= width as i32 || ny >= height as i32 {
                        continue;
                    }
                    total += mask.get_pixel(nx as u32, ny as u32)[0] as u32;
                    count += 1;
                }
            }
            let value = (total / count.max(1)) as u8;
            output.put_pixel(x, y, image::Luma([value]));
        }
    }
    Ok(output)
}

/// rembg alpha matting approximated without a second inference pass: values
/// above the foreground threshold stay opaque, below the background threshold
/// become transparent, and the band between them is interpolated and eroded by
/// `erode_size` pixels — mirroring `alpha_matting_erode_size=10`.
fn feather_mask(
    mask: &image::GrayImage,
    foreground_threshold: u32,
    background_threshold: u32,
    erode_size: u32,
) -> image::GrayImage {
    let (width, height) = mask.dimensions();
    let mut output = image::GrayImage::new(width, height);
    let foreground_threshold = foreground_threshold.min(255) as u8;
    let background_threshold = background_threshold.min(255) as u8;
    let span = (foreground_threshold as f32 - background_threshold as f32).max(1.0);
    for y in 0..height {
        for x in 0..width {
            let raw = mask.get_pixel(x, y)[0];
            let value = if raw >= foreground_threshold {
                255
            } else if raw <= background_threshold {
                0
            } else {
                let normalized = (raw as f32 - background_threshold as f32) / span;
                (normalized * 255.0).clamp(0.0, 255.0) as u8
            };
            output.put_pixel(x, y, image::Luma([value]));
        }
    }
    if erode_size == 0 {
        return output;
    }
    // Erode the alpha channel by `erode_size` pixels: take the local minimum in a
    // square window so the matte contracts slightly inside the subject.
    let radius = (erode_size / 2).max(1) as i32;
    let mut eroded = image::GrayImage::new(width, height);
    for y in 0..height {
        for x in 0..width {
            let mut min = 255u8;
            for dy in -radius..=radius {
                for dx in -radius..=radius {
                    let nx = x as i32 + dx;
                    let ny = y as i32 + dy;
                    if nx < 0 || ny < 0 || nx >= width as i32 || ny >= height as i32 {
                        continue;
                    }
                    min = min.min(output.get_pixel(nx as u32, ny as u32)[0]);
                }
            }
            eroded.put_pixel(x, y, image::Luma([min]));
        }
    }
    eroded
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn model_metadata_matches_python() {
        let expected = [
            (
                "u2net",
                "Classic",
                false,
                176,
                "md5:60024c5c889badc19c04ad937298a77b",
                "u2net.onnx",
            ),
            (
                "u2net_human_seg",
                "People (fast)",
                false,
                176,
                "md5:c09ddc2e0104f800e3e1bb4652583d1f",
                "u2net_human_seg.onnx",
            ),
            (
                "u2netp",
                "Lightweight",
                false,
                4,
                "md5:8e83ca70e441ab06c318d82300c84806",
                "u2netp.onnx",
            ),
            (
                "birefnet-general",
                "Best quality (BiRefNet)",
                true,
                973,
                "md5:7a35a0141cbbc80de11d9c9a28f52697",
                "BiRefNet-general-epoch_244.onnx",
            ),
            (
                "bria-rmbg",
                "BRIA RMBG",
                true,
                1024,
                "sha256:5b486f08200f513f460da46dd701db5fbb47d79b4be4b708a19444bcd4e79958",
                "bria-rmbg-2.0.onnx",
            ),
            (
                "birefnet-portrait",
                "Portraits (BiRefNet)",
                true,
                973,
                "md5:c3a64a6abf20250d090cd055f12a3b67",
                "BiRefNet-portrait-epoch_150.onnx",
            ),
        ];
        assert_eq!(MODELS.len(), expected.len());
        assert_eq!(
            MODEL_MENU_ORDER.to_vec(),
            MODELS.iter().map(|m| m.name).collect::<Vec<_>>()
        );
        for (name, label, premium, download_mb, hash, filename) in expected {
            let info = model_info(name).expect("model present");
            assert_eq!(info.label, label, "{name} label");
            assert_eq!(info.premium, premium, "{name} premium");
            assert_eq!(info.download_mb, download_mb, "{name} download_mb");
            assert_eq!(
                format!("{}:{}", info.hash_kind, info.hash),
                hash,
                "{name} hash"
            );
            assert_eq!(info.filename, filename, "{name} filename");
            assert!(info.url.ends_with(filename), "{name} url/filename");
        }
    }

    #[test]
    fn model_detail_matches_python() {
        assert_eq!(
            model_detail("u2net"),
            "Default remover. Small one-time download, then works offline."
        );
        let hint = describe_model_choice("u2net");
        assert!(
            hint.contains("Classic") && hint.contains("Default remover"),
            "{hint}"
        );
    }

    #[test]
    fn menu_labels_match_python() {
        assert_eq!(
            model_menu_label("u2net"),
            "Classic — classic (~176 MB first run)"
        );
        assert_eq!(
            model_menu_label("u2netp"),
            "Lightweight — classic (~4 MB first run)"
        );
        assert_eq!(
            model_menu_label("birefnet-general"),
            "Best quality (BiRefNet) — optional ~973 MB download"
        );
        assert_eq!(
            model_menu_label("bria-rmbg"),
            "BRIA RMBG — optional ~1024 MB download"
        );
        assert_eq!(model_menu_label("unknown"), "unknown");
    }

    #[test]
    fn resolve_model_key_accepts_keys_and_labels() {
        assert_eq!(resolve_model_key(None), "u2net");
        assert_eq!(resolve_model_key(Some("")), "u2net");
        assert_eq!(resolve_model_key(Some("u2netp")), "u2netp");
        assert_eq!(
            resolve_model_key(Some("People (fast) — classic (~176 MB first run)")),
            "u2net_human_seg"
        );
        // Short labels are not keys; Python falls back to the default model.
        assert_eq!(resolve_model_key(Some("People (fast)")), "u2net");
        assert_eq!(
            resolve_model_key(Some("BRIA RMBG — optional ~1024 MB download")),
            "bria-rmbg"
        );
        assert_eq!(resolve_model_key(Some("not a model")), "u2net");
    }

    #[test]
    fn premium_flags_match_python() {
        assert!(!is_premium("u2net"));
        assert!(!is_premium("u2net_human_seg"));
        assert!(!is_premium("u2netp"));
        assert!(is_premium("birefnet-general"));
        assert!(is_premium("bria-rmbg"));
        assert!(is_premium("birefnet-portrait"));
        assert!(is_classic("u2net"));
        assert!(!is_classic("bria-rmbg"));
    }

    #[test]
    fn fallbacks_never_cross_tiers() {
        assert_eq!(
            fallback_models_for("u2netp"),
            vec!["u2netp", "u2net", "u2net_human_seg"]
        );
        assert_eq!(
            fallback_models_for("bria-rmbg"),
            vec!["bria-rmbg", "birefnet-general", "birefnet-portrait"]
        );
    }

    #[test]
    fn premium_requires_explicit_consent_to_download() {
        assert!(!may_download("birefnet-general", false));
        assert!(!may_download("bria-rmbg", false));
        assert!(may_download("birefnet-general", true));
        assert!(may_download("u2net", false));
        assert!(may_download("u2netp", false));
    }

    #[test]
    fn ensure_model_refuses_premium_without_consent() {
        // No network access is attempted: the guard returns before any download.
        // Skip when the model is already on this machine (cached models are reused).
        if is_model_cached("birefnet-general") {
            return;
        }
        let mut messages: Vec<String> = Vec::new();
        let error = ensure_model("birefnet-general", false, &mut |message| {
            messages.push(message)
        })
        .unwrap_err();
        assert!(error.contains("not installed"));
        assert!(messages.is_empty());
    }

    #[test]
    fn model_path_layout_matches_rembg() {
        let usable = usable_model_paths("u2netp");
        assert_eq!(
            usable[0],
            rembg_models_dir()
                .join("models")
                .join("u2netp")
                .join("u2netp.onnx")
        );
        assert_eq!(usable[1], rembg_models_dir().join("u2netp.onnx"));

        let all = model_paths("u2netp");
        assert_eq!(all.len(), 4);
        assert!(all[2].ends_with(Path::new(".u2net").join("u2netp.onnx")));
        assert!(all[3].ends_with(
            Path::new(".rembg")
                .join("models")
                .join("u2netp")
                .join("u2netp.onnx")
        ));
    }

    #[test]
    fn imagenet_normalization_matches_rembg_formula() {
        let [red, green, blue] = imagenet_normalize(255, 0, 0);
        assert!((red - (1.0 - 0.485) / 0.229).abs() < 1e-5);
        assert!((green - (0.0 - 0.456) / 0.224).abs() < 1e-5);
        assert!((blue - (0.0 - 0.406) / 0.225).abs() < 1e-5);
    }

    #[test]
    fn alpha_matting_parameters_match_python() {
        assert_eq!(ALPHA_MATTING_FOREGROUND_THRESHOLD, 240);
        assert_eq!(ALPHA_MATTING_BACKGROUND_THRESHOLD, 10);
        assert_eq!(ALPHA_MATTING_ERODE_SIZE, 10);
        let post_process_mask = POST_PROCESS_MASK;
        assert!(post_process_mask);
        assert_eq!(MAX_INFERENCE_SIDE, 2048);
    }

    #[test]
    fn resize_for_inference_downscales_large_images() {
        let large = RgbImage::new(4096, 2048);
        let (resized, scale) = resize_for_inference(&large);
        assert!((scale - 0.5).abs() < 1e-6);
        assert_eq!(resized.dimensions(), (2048, 1024));

        let small = RgbImage::new(800, 600);
        let (resized, scale) = resize_for_inference(&small);
        assert_eq!(scale, 1.0);
        assert_eq!(resized.dimensions(), (800, 600));
    }

    #[test]
    fn part_path_appends_part_suffix() {
        let destination = PathBuf::from("/models/u2net.onnx");
        assert_eq!(
            part_path(&destination),
            PathBuf::from("/models/u2net.onnx.part")
        );
    }

    #[test]
    fn feather_mask_binarizes_outside_the_band() {
        let mut mask = image::GrayImage::new(3, 1);
        mask.put_pixel(0, 0, image::Luma([255]));
        mask.put_pixel(1, 0, image::Luma([125]));
        mask.put_pixel(2, 0, image::Luma([0]));
        // erode_size 0 keeps the interpolated band untouched.
        let feathered = feather_mask(&mask, 240, 10, 0);
        assert_eq!(feathered.get_pixel(0, 0)[0], 255);
        assert_eq!(feathered.get_pixel(2, 0)[0], 0);
        let band = feathered.get_pixel(1, 0)[0];
        assert!(band > 0 && band < 255, "band={band}");
    }

    #[test]
    fn post_process_mask_preserves_dimensions() {
        let mut mask = image::GrayImage::new(4, 3);
        mask.put_pixel(2, 1, image::Luma([255]));
        let blurred = post_process_mask(&mask).expect("blur");
        assert_eq!(blurred.dimensions(), (4, 3));
        // The single bright pixel bleeds into its neighbours.
        assert!(blurred.get_pixel(1, 1)[0] > 0);
    }
}
