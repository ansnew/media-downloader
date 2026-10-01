//! One module per window. The main page stays in the central panel; tools render
//! in their own viewports.

pub mod converter;
pub mod download_list;
pub mod main;
pub mod recorder;
pub mod remover;
pub mod screenshot;

/// Human-readable byte size used by the download list.
pub fn human_size(bytes: u64) -> String {
    const UNITS: [&str; 5] = ["B", "KB", "MB", "GB", "TB"];
    let mut value = bytes as f64;
    let mut unit = 0;
    while value >= 1024.0 && unit < UNITS.len() - 1 {
        value /= 1024.0;
        unit += 1;
    }
    if unit == 0 {
        format!("{bytes} B")
    } else {
        format!("{value:.1} {}", UNITS[unit])
    }
}
