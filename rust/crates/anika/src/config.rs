//! Thin helpers that sit between the GUI and `md_core::anika`.
//!
//! The authoritative config/task/timer logic lives in `md_core::anika`; this
//! module only adds local-time acquisition and the option-label maps used by
//! the settings window (`gui.py`).

use md_core::anika::LocalDateTime;

/// `_LANG_LABELS` from `gui.py`.
pub const LANG_LABELS: &[(&str, &str)] = &[("en", "English"), ("bn", "Bengali"), ("mix", "Mixed")];

/// `_WEATHER_LABELS` from `gui.py`.
pub const WEATHER_LABELS: &[(&str, &str)] = &[
    ("none", "Off"),
    ("rain", "Rain"),
    ("snow", "Snow"),
    ("sunny", "Sunny"),
];

/// Local wall-clock time. Falls back to UTC if the platform refuses to report
/// the local offset (matching `datetime.now()` closely enough for reminders).
pub fn local_now() -> LocalDateTime {
    match time::OffsetDateTime::now_local() {
        Ok(dt) => from_offset(dt),
        Err(_) => {
            let offset = time::UtcOffset::current_local_offset().unwrap_or(time::UtcOffset::UTC);
            from_offset(time::OffsetDateTime::now_utc().to_offset(offset))
        }
    }
}

fn from_offset(dt: time::OffsetDateTime) -> LocalDateTime {
    LocalDateTime::new(
        dt.year(),
        u32::from(dt.month() as u8),
        u32::from(dt.day()),
        u32::from(dt.hour()),
        u32::from(dt.minute()),
        u32::from(dt.second()),
    )
}
