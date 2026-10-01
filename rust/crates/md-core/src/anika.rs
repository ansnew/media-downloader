//! Anika desktop-assistant core logic (GUI-free).
//!
//! This module is a faithful port of the pure logic found in the Python oracle
//! (`src/desktop_tools/anika/app/config.py`, `pet.py`, `edge_hide.py`) plus the
//! launcher glue (`app/services/anika_config.py`). It intentionally contains no
//! GUI code so that both the `anika` crate and `md-app` can share it.
//!
//! Python wins on every behavioral question; see the module tests for the
//! config migration, task CRUD, break scheduling and workday-timer contracts.

use std::fs;
use std::path::PathBuf;
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

use serde_json::{json, Map, Value};

use crate::paths::anika_dir;

// ─── Paths ───────────────────────────────────────────────────────────────

pub fn config_path() -> PathBuf {
    anika_dir().join("config.json")
}

pub fn todo_path() -> PathBuf {
    anika_dir().join("todo.json")
}

pub fn session_path() -> PathBuf {
    anika_dir().join("session.json")
}

pub fn focus_path() -> PathBuf {
    anika_dir().join("focus.request")
}

pub fn pid_path() -> PathBuf {
    anika_dir().join("anika.pid")
}

// ─── Constants (config.py) ───────────────────────────────────────────────

pub const MIN_BREAK_INTERVAL_MINS: i64 = 1;
pub const MAX_BREAK_INTERVAL_MINS: i64 = 120;
pub const MIN_BREAK_STAY_SECS: i64 = 10;
pub const MAX_BREAK_STAY_SECS: i64 = 300;
pub const POMODORO_WORK_SECS: i64 = 25 * 60;
pub const POMODORO_BREAK_SECS: i64 = 5 * 60;
pub const TASK_REMIND_REPEAT_SECS: i64 = 30 * 60;
pub const WORKDAY_START_HOUR: u32 = 9;
pub const WORKDAY_LUNCH_HOUR: u32 = 12;
pub const WORKDAY_AFTERNOON_HOUR: u32 = 13;
pub const WORKDAY_END_HOUR: u32 = 18;
pub const CUSTOM_TIMER_MIN_MINS: i64 = 1;
pub const CUSTOM_TIMER_MAX_MINS: i64 = 180;

/// `DUE_PRESETS` — ordered list of (key, label).
pub const DUE_PRESETS: &[(&str, &str)] = &[
    ("now", "Now"),
    ("morning", "Morning"),
    ("afternoon", "Afternoon"),
    ("eod", "End of day"),
    ("later", "Tomorrow"),
];

/// `WORKDAY_BUCKETS` — ordered list of (key, title).
pub const WORKDAY_BUCKETS: &[(&str, &str)] = &[
    ("morning", "Morning"),
    ("afternoon", "Afternoon"),
    ("eod", "End of day"),
    ("later", "Tomorrow"),
    ("done", "Done"),
];

/// `WORKDAY_TIMER_PRESETS` — (name, secs, break_secs, auto_break).
pub const WORKDAY_TIMER_PRESETS: &[(&str, i64, i64, bool)] = &[
    ("Focus", 25 * 60, 5 * 60, true),
    ("Deep", 50 * 60, 10 * 60, true),
    ("Lunch", 45 * 60, 0, false),
    ("Wrap-up", 15 * 60, 0, false),
];

/// `DEFAULT_CONFIG` from `anika/app/config.py` — every key and default.
pub fn default_config() -> Map<String, Value> {
    let mut map = Map::new();
    map.insert("scale".into(), json!(1.4));
    map.insert("opacity".into(), json!(1.0));
    map.insert("volume".into(), json!(0.8));
    map.insert("speech_rate".into(), json!(0.5));
    map.insert("gravity_enabled".into(), json!(true));
    map.insert("boundary_keep".into(), json!(true));
    map.insert("language".into(), json!("en"));
    map.insert("sound_enabled".into(), json!(false));
    map.insert("theme".into(), json!("hub_match"));
    map.insert("personality".into(), json!("playful"));
    map.insert("weather_mode".into(), json!("none"));
    map.insert("hotkey".into(), json!("ctrl+shift+m"));
    map.insert("pomodoro_count".into(), json!(0));
    map.insert("fairy_dust_enabled".into(), json!(true));
    map.insert("magic_trail_enabled".into(), json!(true));
    map.insert("clock_announce".into(), json!(true));
    map.insert("last_custom_timer_mins".into(), json!(20));
    map.insert("break_interval_mins".into(), json!(30));
    map.insert("break_stay_secs".into(), json!(10));
    map.insert("edge_hide_enabled".into(), json!(true));
    map.insert("edge_hide_mins".into(), json!(5));
    map.insert("edge_hide_offscreen_frac".into(), json!(0.85));
    map
}

// ─── Small value coercions ───────────────────────────────────────────────

/// `int(value)` with Python's tolerance for floats and numeric strings.
pub fn json_to_int(value: &Value) -> Option<i64> {
    match value {
        Value::Number(number) => number
            .as_i64()
            .or_else(|| number.as_f64().map(|float| float as i64)),
        Value::String(text) => {
            let trimmed = text.trim();
            trimmed
                .parse::<i64>()
                .ok()
                .or_else(|| trimmed.parse::<f64>().ok().map(|float| float as i64))
        }
        Value::Bool(flag) => Some(i64::from(*flag)),
        _ => None,
    }
}

pub fn config_i64(config: &Map<String, Value>, key: &str, default: i64) -> i64 {
    config.get(key).and_then(json_to_int).unwrap_or(default)
}

pub fn config_f64(config: &Map<String, Value>, key: &str, default: f64) -> f64 {
    config
        .get(key)
        .and_then(|value| match value {
            Value::Number(number) => number.as_f64(),
            Value::String(text) => text.trim().parse::<f64>().ok(),
            _ => None,
        })
        .unwrap_or(default)
}

pub fn config_bool(config: &Map<String, Value>, key: &str, default: bool) -> bool {
    config.get(key).and_then(Value::as_bool).unwrap_or(default)
}

pub fn config_str(config: &Map<String, Value>, key: &str, default: &str) -> String {
    config
        .get(key)
        .and_then(Value::as_str)
        .unwrap_or(default)
        .to_string()
}

// ─── Config load / save / migration ──────────────────────────────────────

/// `clamp_break_stay_secs` — 0/None becomes the minimum.
pub fn clamp_break_stay_secs(value: i64) -> i64 {
    if value == 0 {
        MIN_BREAK_STAY_SECS
    } else {
        value.clamp(MIN_BREAK_STAY_SECS, MAX_BREAK_STAY_SECS)
    }
}

/// `clamp_break_interval_mins` — returns 0 when reminders are disabled.
pub fn clamp_break_interval_mins(value: i64) -> i64 {
    if value <= 0 {
        0
    } else {
        value.clamp(MIN_BREAK_INTERVAL_MINS, MAX_BREAK_INTERVAL_MINS)
    }
}

pub fn clamp_custom_timer_mins(value: f64) -> i64 {
    let minutes = if value.is_finite() { value as i64 } else { 20 };
    minutes.clamp(CUSTOM_TIMER_MIN_MINS, CUSTOM_TIMER_MAX_MINS)
}

/// The migration `ConfigManager.load` applies to a freshly parsed file:
/// tiny scales are bumped to the new default and break-stay is clamped.
pub fn apply_config_migration(config: &mut Map<String, Value>) {
    if let Some(scale) = config.get("scale").and_then(|value| value.as_f64()) {
        if scale < 1.2 {
            config.insert("scale".into(), json!(1.4));
        }
    }
    if let Some(stay) = config.get("break_stay_secs").cloned() {
        let stay_i = json_to_int(&stay).unwrap_or(MIN_BREAK_STAY_SECS);
        if stay_i > 0 {
            config.insert(
                "break_stay_secs".into(),
                json!(clamp_break_stay_secs(stay_i)),
            );
        }
    }
}

pub fn load_config_from(path: &std::path::Path) -> Map<String, Value> {
    let mut config = default_config();
    let Ok(text) = fs::read_to_string(path) else {
        return config;
    };
    let Ok(Value::Object(mut saved)) = serde_json::from_str::<Value>(&text) else {
        return config;
    };
    apply_config_migration(&mut saved);
    for (key, value) in saved {
        config.insert(key, value);
    }
    config
}

pub fn save_config_to(path: &std::path::Path, config: &Map<String, Value>) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|err| err.to_string())?;
    }
    let text = serde_json::to_string_pretty(config).unwrap_or_else(|_| "{}".into());
    fs::write(path, text).map_err(|err| err.to_string())
}

pub fn load_config() -> Map<String, Value> {
    load_config_from(&config_path())
}

pub fn save_config(config: &Map<String, Value>) -> Result<(), String> {
    save_config_to(&config_path(), config)
}

// ─── Local date/time (pure, no external crates) ──────────────────────────

/// A minimal civil date-time used for workday/due calculations.
///
/// Values are interpreted in the user's local time; the caller supplies the
/// UTC offset (seconds) when converting from an epoch timestamp.
#[derive(Debug, Clone, Copy, PartialEq, Eq, PartialOrd, Ord)]
pub struct LocalDateTime {
    pub year: i32,
    pub month: u32,
    pub day: u32,
    pub hour: u32,
    pub minute: u32,
    pub second: u32,
}

impl LocalDateTime {
    pub fn new(year: i32, month: u32, day: u32, hour: u32, minute: u32, second: u32) -> Self {
        Self {
            year,
            month,
            day,
            hour,
            minute,
            second,
        }
    }

    /// Build from a Unix timestamp and a local UTC offset in seconds.
    pub fn from_unix_local(seconds: i64, offset_secs: i64) -> Self {
        Self::from_seconds(seconds + offset_secs)
    }

    /// Build from "seconds since the local epoch" (no offset applied).
    pub fn from_seconds(total: i64) -> Self {
        let days = total.div_euclid(86_400);
        let rem = total.rem_euclid(86_400);
        let (year, month, day) = civil_from_days(days);
        Self {
            year,
            month,
            day,
            hour: (rem / 3600) as u32,
            minute: ((rem % 3600) / 60) as u32,
            second: (rem % 60) as u32,
        }
    }

    /// Seconds since the local epoch (offset is not applied).
    pub fn to_seconds(self) -> i64 {
        days_from_civil(self.year, self.month, self.day) * 86_400
            + self.hour as i64 * 3600
            + self.minute as i64 * 60
            + self.second as i64
    }

    pub fn date(self) -> (i32, u32, u32) {
        (self.year, self.month, self.day)
    }

    pub fn with_time(self, hour: u32, minute: u32, second: u32) -> Self {
        Self {
            hour,
            minute,
            second,
            ..self
        }
    }

    pub fn add_days(self, days: i64) -> Self {
        Self::from_seconds(self.to_seconds() + days * 86_400)
    }

    pub fn add_minutes(self, minutes: i64) -> Self {
        Self::from_seconds(self.to_seconds() + minutes * 60)
    }

    /// `now.strftime("%A")` — full weekday name.
    pub fn weekday_name(self) -> &'static str {
        const NAMES: [&str; 7] = [
            "Monday",
            "Tuesday",
            "Wednesday",
            "Thursday",
            "Friday",
            "Saturday",
            "Sunday",
        ];
        let days = days_from_civil(self.year, self.month, self.day);
        NAMES[(days + 3).rem_euclid(7) as usize]
    }

    /// `strftime("%I:%M[:%S] %p").lstrip("0")`.
    pub fn format_clock_label(self, seconds: bool) -> String {
        let mer = if self.hour < 12 { "AM" } else { "PM" };
        let hour12 = match self.hour % 12 {
            0 => 12,
            other => other,
        };
        let stamp = if seconds {
            format!(
                "{:02}:{:02}:{:02} {}",
                hour12, self.minute, self.second, mer
            )
        } else {
            format!("{:02}:{:02} {}", hour12, self.minute, mer)
        };
        stamp.trim_start_matches('0').to_string()
    }

    /// `strftime("%I:%M %p")` (12-hour stamp, leading zero trimmed).
    pub fn format_time(self) -> String {
        self.format_clock_label(false)
    }

    /// `(hour % 12) or 12` and the meridian, as `("9:05", "AM")`.
    pub fn clock_display_parts(self) -> (String, String) {
        let mer = if self.hour < 12 { "AM" } else { "PM" };
        let hour = match self.hour % 12 {
            0 => 12,
            other => other,
        };
        (format!("{}:{:02}", hour, self.minute), mer.to_string())
    }

    /// `datetime.isoformat(timespec="minutes")` — `YYYY-MM-DDTHH:MM`.
    pub fn iso_minutes(self) -> String {
        format!(
            "{:04}-{:02}-{:02}T{:02}:{:02}",
            self.year, self.month, self.day, self.hour, self.minute
        )
    }
}

/// Howard Hinnant's `days_from_civil`.
pub fn days_from_civil(year: i32, month: u32, day: u32) -> i64 {
    let year = if month <= 2 { year - 1 } else { year };
    let era = (if year >= 0 { year } else { year - 399 }) / 400;
    let yoe = year - era * 400;
    let month = month as i64;
    let doy = (153 * (if month > 2 { month - 3 } else { month + 9 }) + 2) / 5 + day as i64 - 1;
    let doe = yoe as i64 * 365 + (yoe / 4) as i64 - (yoe / 100) as i64 + doy;
    era as i64 * 146_097 + doe - 719_468
}

/// Inverse of [`days_from_civil`].
pub fn civil_from_days(days: i64) -> (i32, u32, u32) {
    let z = days + 719_468;
    let era = (if z >= 0 { z } else { z - 146_096 }) / 146_097;
    let doe = z - era * 146_097;
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    let year = if m <= 2 { y + 1 } else { y };
    (year as i32, m as u32, d as u32)
}

/// `datetime.fromisoformat` for the formats Anika writes.
pub fn parse_iso(text: &str) -> Option<LocalDateTime> {
    let text = text.trim();
    if text.is_empty() {
        return None;
    }
    let mut parts = text.splitn(2, ['T', ' ']);
    let date = parts.next()?;
    let time = parts.next().unwrap_or("");
    let mut date_parts = date.split('-');
    let year: i32 = date_parts.next()?.parse().ok()?;
    let month: u32 = date_parts.next()?.parse().ok()?;
    let day: u32 = date_parts.next()?.parse().ok()?;
    if !(1..=12).contains(&month) || !(1..=31).contains(&day) {
        return None;
    }
    let (mut hour, mut minute, mut second) = (0u32, 0u32, 0u32);
    if !time.is_empty() {
        let time = time.split('.').next().unwrap_or("");
        let mut time_parts = time.split(':');
        hour = time_parts.next().unwrap_or("0").parse().unwrap_or(0);
        minute = time_parts.next().unwrap_or("0").parse().unwrap_or(0);
        second = time_parts.next().unwrap_or("0").parse().unwrap_or(0);
        if hour > 23 || minute > 59 || second > 59 {
            return None;
        }
    }
    Some(LocalDateTime::new(year, month, day, hour, minute, second))
}

/// Unix timestamp (seconds) for "now".
pub fn unix_now() -> i64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|duration| duration.as_secs() as i64)
        .unwrap_or(0)
}

/// Build a local [`LocalDateTime`] from "now" and a UTC offset in seconds.
pub fn local_now(offset_secs: i64) -> LocalDateTime {
    LocalDateTime::from_unix_local(unix_now(), offset_secs)
}

// ─── Due / workday helpers (config.py) ───────────────────────────────────

pub fn parse_due(due: &str) -> Option<LocalDateTime> {
    if due.trim().is_empty() {
        None
    } else {
        parse_iso(due)
    }
}

fn at_hour(now: LocalDateTime, hour: u32, minute: u32) -> LocalDateTime {
    now.with_time(hour, minute, 0)
}

fn today_or_tomorrow(target: LocalDateTime, now: LocalDateTime) -> LocalDateTime {
    if target <= now {
        target.add_days(1)
    } else {
        target
    }
}

pub fn workday_period(now: LocalDateTime) -> &'static str {
    let hour = now.hour;
    if hour < WORKDAY_LUNCH_HOUR {
        "morning"
    } else if hour < WORKDAY_AFTERNOON_HOUR {
        "lunch"
    } else if hour < WORKDAY_END_HOUR {
        "afternoon"
    } else {
        "wrapup"
    }
}

pub fn default_task_slot(now: LocalDateTime) -> &'static str {
    match workday_period(now) {
        "morning" => "morning",
        "lunch" | "afternoon" => "afternoon",
        _ => "eod",
    }
}

pub fn workday_hours_left(now: LocalDateTime) -> i64 {
    let end = at_hour(now, WORKDAY_END_HOUR, 0);
    let leftover = (end.to_seconds() - now.to_seconds()) as f64;
    if leftover <= 0.0 {
        0
    } else {
        (((leftover + 1799.0) / 3600.0) as i64).max(1)
    }
}

pub fn workday_headline(now: LocalDateTime) -> String {
    let labels = match workday_period(now) {
        "morning" => "Morning",
        "lunch" => "Lunch",
        "afternoon" => "Afternoon",
        "wrapup" => "Wrap-up",
        _ => "Today",
    };
    format!("{}  ·  {}", now.weekday_name(), labels)
}

pub fn workday_subline(now: LocalDateTime) -> String {
    let hours = workday_hours_left(now);
    match workday_period(now) {
        "wrapup" => "Workday is done. Park leftover tasks for tomorrow.".to_string(),
        "lunch" => "Lunch window. Keep the afternoon list short.".to_string(),
        _ if hours == 1 => "About 1 hour left today".to_string(),
        _ => format!("About {hours} hours left today"),
    }
}

pub fn due_from_preset(preset: &str, now: LocalDateTime) -> String {
    let mut key = preset.trim().to_lowercase();
    if key.is_empty() || key == "none" || key == "no due" {
        key = default_task_slot(now).to_string();
    }
    match key.as_str() {
        "15m" => now.add_minutes(15).iso_minutes(),
        "30m" => now.add_minutes(30).iso_minutes(),
        "1h" => now.add_minutes(60).iso_minutes(),
        "2h" => now.add_minutes(120).iso_minutes(),
        "now" => now.add_minutes(20).iso_minutes(),
        "morning" => today_or_tomorrow(at_hour(now, 11, 30), now).iso_minutes(),
        "afternoon" => today_or_tomorrow(at_hour(now, 16, 0), now).iso_minutes(),
        "eod" | "evening" | "end of day" => {
            today_or_tomorrow(at_hour(now, 17, 30), now).iso_minutes()
        }
        "later" | "tomorrow" => at_hour(now, 9, 30).add_days(1).iso_minutes(),
        _ => now.add_minutes(20).iso_minutes(),
    }
}

pub fn default_meridian(now: LocalDateTime, slot: &str) -> &'static str {
    let key = slot.trim().to_lowercase();
    if key == "morning" {
        return "AM";
    }
    if key == "afternoon" || key == "eod" || key == "evening" {
        return "PM";
    }
    if workday_period(now) == "morning" {
        "AM"
    } else {
        "PM"
    }
}

/// `parse_clock_text` — accepts `3:30`, `15:30`, `3pm`, `1530`, `3`.
pub fn parse_clock_text(text: &str, now: LocalDateTime, meridian: &str) -> Option<LocalDateTime> {
    let mut raw = text.trim().to_lowercase();
    if raw.is_empty() {
        return None;
    }
    let mut mer: Option<&str> = None;
    if raw.contains("pm") {
        mer = Some("pm");
    } else if raw.contains("am") {
        mer = Some("am");
    } else if meridian.trim().to_uppercase() == "PM" {
        mer = Some("pm");
    } else if meridian.trim().to_uppercase() == "AM" {
        mer = Some("am");
    }
    raw = raw
        .replace("a.m.", "")
        .replace("p.m.", "")
        .replace("am", "")
        .replace("pm", "");
    raw = raw.replace('.', ":");
    let raw = raw.trim();

    let (mut hour, minute);
    if let Some((left, right)) = raw.split_once(':') {
        if right.len() != 2 || !left.chars().all(|c| c.is_ascii_digit()) {
            return None;
        }
        hour = left.parse::<u32>().ok()?;
        minute = right.parse::<u32>().ok()?;
    } else if raw.len() == 3 || raw.len() == 4 {
        if !raw.chars().all(|c| c.is_ascii_digit()) {
            return None;
        }
        let digits = raw;
        if digits.len() == 3 {
            hour = digits[0..1].parse().ok()?;
            minute = digits[1..3].parse().ok()?;
        } else {
            hour = digits[0..2].parse().ok()?;
            minute = digits[2..4].parse().ok()?;
        }
    } else if !raw.is_empty() && raw.len() <= 2 && raw.chars().all(|c| c.is_ascii_digit()) {
        hour = raw.parse::<u32>().ok()?;
        minute = 0;
    } else {
        return None;
    }

    if minute > 59 {
        return None;
    }
    if hour > 12 {
        mer = None;
    }
    match mer {
        Some("pm") if (1..=11).contains(&hour) => hour += 12,
        Some("am") if hour == 12 => hour = 0,
        Some("pm") if hour == 12 => hour = 12,
        None if (1..=7).contains(&hour) => hour += 12,
        _ => {}
    }
    if hour > 23 {
        return None;
    }
    Some(now.with_time(hour, minute, 0))
}

/// Returns `(due_iso, slot_key)`.
pub fn due_from_slot_and_clock(
    slot: &str,
    clock_text: &str,
    now: LocalDateTime,
    meridian: &str,
) -> (String, String) {
    let mut key = if slot.trim().is_empty() {
        default_task_slot(now).to_string()
    } else {
        slot.trim().to_lowercase()
    };
    if key == "tomorrow" {
        key = "later".to_string();
    }
    let Some(parsed) = parse_clock_text(clock_text, now, meridian) else {
        return (due_from_preset(&key, now), key);
    };
    let mut target = parsed;
    if key == "later" {
        if target.date() <= now.date() {
            target = target.add_days(1);
        }
        return (target.iso_minutes(), "later".to_string());
    }
    if target <= now {
        target = target.add_days(1);
        return (target.iso_minutes(), "later".to_string());
    }
    let resolved = if target.hour < 13 {
        "morning"
    } else if target.hour < 17 {
        "afternoon"
    } else {
        "eod"
    };
    (target.iso_minutes(), resolved.to_string())
}

pub fn format_task_when(task: &Map<String, Value>, now: LocalDateTime) -> String {
    let due_at = parse_due(task.get("due").and_then(Value::as_str).unwrap_or(""));
    let Some(due_at) = due_at else {
        return format_due_label(
            "",
            now,
            task.get("slot").and_then(Value::as_str).unwrap_or(""),
        );
    };
    let stamp = due_at.format_time();
    if due_at <= now {
        format!("Overdue {stamp}")
    } else if due_at.date() > now.date() {
        format!("Tomorrow {stamp}")
    } else {
        stamp
    }
}

pub fn task_workday_bucket(task: &Map<String, Value>, now: LocalDateTime) -> String {
    if task.get("done").and_then(Value::as_bool).unwrap_or(false) {
        return "done".to_string();
    }
    let due_at = parse_due(task.get("due").and_then(Value::as_str).unwrap_or(""));
    if let Some(due) = due_at {
        if due.date() > now.date() {
            return "later".to_string();
        }
    }
    let slot = task
        .get("slot")
        .and_then(Value::as_str)
        .unwrap_or("")
        .trim()
        .to_lowercase();
    if slot == "now" {
        let period = workday_period(now);
        return match period {
            "lunch" | "afternoon" => "afternoon".to_string(),
            "morning" => "morning".to_string(),
            _ => "eod".to_string(),
        };
    }
    if slot == "morning" || slot == "afternoon" || slot == "eod" || slot == "later" {
        return slot;
    }
    let Some(due) = due_at else {
        return default_task_slot(now).to_string();
    };
    if due.hour < 13 {
        "morning".to_string()
    } else if due.hour < 17 {
        "afternoon".to_string()
    } else {
        "eod".to_string()
    }
}

pub fn task_is_due(task: &Map<String, Value>, now: LocalDateTime) -> bool {
    if task.get("done").and_then(Value::as_bool).unwrap_or(false) {
        return false;
    }
    match parse_due(task.get("due").and_then(Value::as_str).unwrap_or("")) {
        Some(due) => due <= now,
        None => false,
    }
}

pub fn should_remind_task(task: &Map<String, Value>, now: LocalDateTime) -> bool {
    if !task_is_due(task, now) {
        return false;
    }
    match parse_due(
        task.get("reminded_at")
            .and_then(Value::as_str)
            .unwrap_or(""),
    ) {
        None => true,
        Some(last) => (now.to_seconds() - last.to_seconds()) >= TASK_REMIND_REPEAT_SECS,
    }
}

pub fn due_tasks_to_remind(tasks: &[Task], now: LocalDateTime) -> Vec<&Task> {
    tasks
        .iter()
        .filter(|task| should_remind_task(&task.raw, now))
        .collect()
}

pub fn format_due_label(due: &str, now: LocalDateTime, slot: &str) -> String {
    let due_at = parse_due(due);
    if let Some(due_at) = due_at {
        if due_at <= now {
            return "Overdue".to_string();
        }
        if due_at.date() > now.date() {
            return "Tomorrow".to_string();
        }
        let delta = due_at.to_seconds() - now.to_seconds();
        if (0..=45 * 60).contains(&delta) {
            return "Now".to_string();
        }
    }
    let key = slot.trim().to_lowercase();
    let label = match key.as_str() {
        "now" => Some("Now"),
        "morning" => Some("Morning"),
        "afternoon" => Some("Afternoon"),
        "eod" => Some("End of day"),
        "later" => Some("Tomorrow"),
        _ => None,
    };
    if let Some(label) = label {
        return label.to_string();
    }
    let Some(due_at) = due_at else {
        return String::new();
    };
    if due_at.hour < 13 {
        "Morning".to_string()
    } else if due_at.hour < 17 {
        "Afternoon".to_string()
    } else {
        "End of day".to_string()
    }
}

pub fn due_preview_label(due: &str, now: LocalDateTime) -> String {
    let Some(due_at) = parse_due(due) else {
        return String::new();
    };
    let stamp = due_at.format_time();
    if due_at.date() > now.date() {
        format!("Tomorrow, {stamp}")
    } else if due_at <= now {
        format!("Overdue if left as {stamp}")
    } else {
        format!("Today, {stamp}")
    }
}

pub fn ends_at_label(remaining_secs: i64, now: LocalDateTime) -> String {
    let remaining = remaining_secs.max(0);
    let finish = LocalDateTime::from_seconds(now.to_seconds() + remaining);
    format!("Ends at {}", finish.format_clock_label(false))
}

pub fn next_half_hour_parts(now: LocalDateTime) -> (String, String) {
    let target = if now.minute >= 30 {
        LocalDateTime::from_seconds(now.to_seconds() + 3600).with_time(
            now.hour.wrapping_add(1) % 24,
            0,
            0,
        )
    } else {
        now.with_time(now.hour, 30, 0)
    };
    target.clock_display_parts()
}

pub fn suggested_workday_block(now: LocalDateTime) -> &'static str {
    match workday_period(now) {
        "morning" => "Focus",
        "lunch" => "Lunch",
        "afternoon" => "Deep",
        _ => "Wrap-up",
    }
}

/// `task_sort_key` — undated tasks sort last.
pub fn task_sort_key(task: &Map<String, Value>) -> (u8, i64) {
    match parse_due(task.get("due").and_then(Value::as_str).unwrap_or("")) {
        Some(due) => (0, due.to_seconds()),
        None => (1, i64::MAX),
    }
}

pub fn slot_key_from_label(label: &str, fallback: &str) -> String {
    for (key, name) in DUE_PRESETS {
        if *name == label {
            return (*key).to_string();
        }
    }
    fallback.to_string()
}

/// `DUE_PRESETS` label for a slot key.
pub fn due_label_for(key: &str) -> Option<&'static str> {
    DUE_PRESETS
        .iter()
        .find(|(preset_key, _)| *preset_key == key)
        .map(|(_, label)| *label)
}

pub fn get_clock_speech(lang: &str, now: LocalDateTime) -> String {
    let time_str = now.format_time();
    let hour = now.hour;
    let (period_en, period_bn) = if (5..12).contains(&hour) {
        ("Good morning", "সুপ্রভাত")
    } else if (12..17).contains(&hour) {
        ("Good afternoon", "শুভ অপরাহ্ন")
    } else if (17..21).contains(&hour) {
        ("Good evening", "শুভ সন্ধ্যা")
    } else {
        ("It's late", "রাত হয়েছে")
    };
    match lang {
        "en" => format!("{period_en}! It's {time_str}."),
        "bn" => format!("{period_bn}! এখন {time_str}।"),
        _ => format!("{period_bn}! এখন {time_str}।\n({period_en}! It's {time_str}.)"),
    }
}

// ─── Tasks ───────────────────────────────────────────────────────────────

#[derive(Debug, Clone)]
pub struct Task {
    pub raw: Map<String, Value>,
}

impl Task {
    pub fn normalize(mut raw: Map<String, Value>) -> Self {
        raw.entry("text").or_insert(json!(""));
        raw.entry("done").or_insert(json!(false));
        raw.entry("done_today").or_insert(json!(false));
        raw.entry("priority").or_insert(json!("normal"));
        raw.entry("category").or_insert(json!("work"));
        raw.entry("due").or_insert(json!(""));
        raw.entry("reminded_at").or_insert(json!(""));
        raw.entry("created").or_insert(json!(""));
        Self { raw }
    }

    pub fn text(&self) -> String {
        self.raw
            .get("text")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string()
    }

    pub fn done(&self) -> bool {
        self.raw
            .get("done")
            .and_then(Value::as_bool)
            .unwrap_or(false)
    }

    pub fn set_done(&mut self, done: bool) {
        self.raw.insert("done".into(), json!(done));
    }

    pub fn slot(&self) -> String {
        self.raw
            .get("slot")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string()
    }

    pub fn due(&self) -> String {
        self.raw
            .get("due")
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string()
    }
}

pub fn load_tasks_from(path: &std::path::Path) -> Vec<Task> {
    let Ok(text) = fs::read_to_string(path) else {
        return Vec::new();
    };
    let Ok(Value::Array(items)) = serde_json::from_str::<Value>(&text) else {
        return Vec::new();
    };
    items
        .into_iter()
        .filter_map(|item| match item {
            Value::Object(map) => Some(Task::normalize(map)),
            _ => None,
        })
        .collect()
}

pub fn save_tasks_to(path: &std::path::Path, tasks: &[Task]) -> Result<(), String> {
    if let Some(parent) = path.parent() {
        fs::create_dir_all(parent).map_err(|err| err.to_string())?;
    }
    let values: Vec<Value> = tasks
        .iter()
        .map(|task| Value::Object(task.raw.clone()))
        .collect();
    let text = serde_json::to_string_pretty(&values).unwrap_or_else(|_| "[]".into());
    fs::write(path, text).map_err(|err| err.to_string())
}

pub fn load_tasks() -> Vec<Task> {
    load_tasks_from(&todo_path())
}

pub fn save_tasks(tasks: &[Task]) -> Result<(), String> {
    save_tasks_to(&todo_path(), tasks)
}

pub fn pending_count(tasks: &[Task]) -> usize {
    tasks.iter().filter(|task| !task.done()).count()
}

pub fn pending_task_count(tasks: &[Task]) -> usize {
    pending_count(tasks)
}

/// Build a task exactly like the Today window's `add_task`.
pub fn build_task(
    text: &str,
    slot: &str,
    clock_text: &str,
    meridian: &str,
    due: &str,
    created: &str,
) -> Task {
    let mut raw = Map::new();
    raw.insert("text".into(), json!(text));
    raw.insert("done".into(), json!(false));
    raw.insert("done_today".into(), json!(false));
    raw.insert("priority".into(), json!("normal"));
    raw.insert("category".into(), json!("work"));
    raw.insert("slot".into(), json!(slot));
    raw.insert("clock".into(), json!(!clock_text.is_empty()));
    raw.insert("clock_text".into(), json!(clock_text));
    raw.insert("meridian".into(), json!(meridian));
    raw.insert("due".into(), json!(due));
    raw.insert("reminded_at".into(), json!(""));
    raw.insert("created".into(), json!(created));
    Task { raw }
}

/// Append a task, returning its index.
pub fn add_task(tasks: &mut Vec<Task>, task: Task) -> usize {
    tasks.push(task);
    tasks.len() - 1
}

/// Toggle `done`/`done_today`. Returns the new done state, or `None` if out of range.
pub fn toggle_task(tasks: &mut [Task], index: usize) -> Option<bool> {
    let task = tasks.get_mut(index)?;
    let now_done = !task.done();
    task.raw.insert("done".into(), json!(now_done));
    task.raw.insert("done_today".into(), json!(now_done));
    Some(now_done)
}

/// Remove a task. Returns `true` when something was removed.
pub fn delete_task(tasks: &mut Vec<Task>, index: usize) -> bool {
    if index < tasks.len() {
        tasks.remove(index);
        true
    } else {
        false
    }
}

/// Drop completed tasks.
pub fn clear_done(tasks: &mut Vec<Task>) {
    tasks.retain(|task| !task.done());
}

/// Re-slot a task using its stored clock text, mirroring `move_task`.
pub fn move_task(
    tasks: &mut [Task],
    index: usize,
    slot_key: &str,
    now: LocalDateTime,
) -> Option<()> {
    let task = tasks.get_mut(index)?;
    let clock_text = task
        .raw
        .get("clock_text")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();
    let meridian = task
        .raw
        .get("meridian")
        .and_then(Value::as_str)
        .unwrap_or("")
        .to_string();
    let meridian = if meridian.is_empty() {
        default_meridian(now, slot_key).to_string()
    } else {
        meridian
    };
    let (due, slot) = due_from_slot_and_clock(slot_key, &clock_text, now, &meridian);
    task.raw.insert("slot".into(), json!(slot));
    task.raw.insert("due".into(), json!(due));
    if clock_text.is_empty() {
        task.raw
            .insert("meridian".into(), json!(default_meridian(now, &slot)));
    }
    task.raw.insert("reminded_at".into(), json!(""));
    Some(())
}

// ─── Workday timer state machine (pet.py `_user_timer`) ──────────────────

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct WorkdayPreset {
    pub secs: i64,
    pub break_secs: i64,
    pub auto_break: bool,
}

pub fn workday_timer_preset(name: &str) -> WorkdayPreset {
    for (preset_name, secs, break_secs, auto_break) in WORKDAY_TIMER_PRESETS {
        if *preset_name == name {
            return WorkdayPreset {
                secs: *secs,
                break_secs: *break_secs,
                auto_break: *auto_break,
            };
        }
    }
    let (_, secs, break_secs, auto_break) = WORKDAY_TIMER_PRESETS[0];
    WorkdayPreset {
        secs,
        break_secs,
        auto_break,
    }
}

/// What happened when a tick crossed zero.
#[derive(Debug, Clone, PartialEq, Eq)]
pub enum TimerEvent {
    /// A pomodoro work block finished; a break was started automatically.
    PomodoroWorkDone,
    /// A pomodoro break finished; the next work block was queued.
    PomodoroBreakDone,
    /// A plain/custom block finished.
    Finished { label: String },
}

/// The `_user_timer` dictionary from `pet.py`, minus the Tk job handle.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct UserTimer {
    pub remaining: i64,
    pub total: i64,
    pub running: bool,
    pub pomodoro: bool,
    pub is_break: bool,
    pub label: String,
    pub break_secs: i64,
    pub work_secs: i64,
    pub work_label: String,
}

impl Default for UserTimer {
    fn default() -> Self {
        Self {
            remaining: POMODORO_WORK_SECS,
            total: POMODORO_WORK_SECS,
            running: false,
            pomodoro: true,
            is_break: false,
            label: "Focus".to_string(),
            break_secs: POMODORO_BREAK_SECS,
            work_secs: POMODORO_WORK_SECS,
            work_label: "Focus".to_string(),
        }
    }
}

impl UserTimer {
    pub fn new() -> Self {
        Self::default()
    }

    /// `set_user_timer_duration`.
    pub fn set_duration(
        &mut self,
        seconds: i64,
        pomodoro: bool,
        is_break: bool,
        label: Option<&str>,
        break_secs: Option<i64>,
    ) {
        let seconds = seconds.max(1);
        self.remaining = seconds;
        self.total = seconds;
        self.running = false;
        self.pomodoro = pomodoro;
        self.is_break = is_break;
        if let Some(label) = label {
            self.label = label.to_string();
            if !is_break {
                self.work_label = label.to_string();
                self.work_secs = seconds;
            }
        }
        if let Some(break_secs) = break_secs {
            self.break_secs = break_secs.max(0);
        }
    }

    /// `apply_workday_timer`.
    pub fn apply_workday(&mut self, name: &str) {
        let preset = workday_timer_preset(name);
        self.set_duration(
            preset.secs,
            preset.auto_break,
            false,
            Some(name),
            Some(preset.break_secs),
        );
    }

    /// `apply_custom_timer`; returns the clamped minutes that were applied.
    pub fn apply_custom(&mut self, minutes: f64) -> i64 {
        let minutes = clamp_custom_timer_mins(minutes);
        self.set_duration(
            minutes * 60,
            false,
            false,
            Some(&format!("{minutes}m")),
            Some(0),
        );
        minutes
    }

    /// `start_user_timer`.
    pub fn start(&mut self, seconds: Option<i64>, pomodoro: Option<bool>, is_break: Option<bool>) {
        if let Some(seconds) = seconds {
            let seconds = seconds.max(1);
            self.remaining = seconds;
            self.total = seconds;
        }
        if let Some(pomodoro) = pomodoro {
            self.pomodoro = pomodoro;
        }
        if let Some(is_break) = is_break {
            self.is_break = is_break;
        }
        if self.remaining <= 0 {
            let mut default = if self.work_secs > 0 {
                self.work_secs
            } else {
                POMODORO_WORK_SECS
            };
            if self.is_break {
                default = if self.break_secs > 0 {
                    self.break_secs
                } else {
                    POMODORO_BREAK_SECS
                };
            }
            self.remaining = default;
            self.total = default;
        }
        self.running = true;
    }

    pub fn pause(&mut self) {
        self.running = false;
    }

    pub fn toggle(&mut self) {
        if self.running {
            self.pause();
        } else {
            self.start(None, None, None);
        }
    }

    /// One `after(1000, ...)` tick. `pomodoro_count` is bumped by the caller
    /// when the returned event is [`TimerEvent::PomodoroWorkDone`].
    pub fn tick(&mut self) -> Option<TimerEvent> {
        if !self.running {
            return None;
        }
        let remaining = (self.remaining - 1).max(0);
        self.remaining = remaining;
        if remaining > 0 {
            return None;
        }
        self.running = false;
        Some(self.fire())
    }

    /// `_fire_user_timer` — returns the event and performs the auto-transition.
    pub fn fire(&mut self) -> TimerEvent {
        if self.pomodoro && !self.is_break {
            let break_secs = if self.break_secs > 0 {
                self.break_secs
            } else {
                POMODORO_BREAK_SECS
            };
            self.label = "Break".to_string();
            self.start(Some(break_secs), Some(true), Some(true));
            return TimerEvent::PomodoroWorkDone;
        }
        if self.pomodoro && self.is_break {
            let work_secs = if self.work_secs > 0 {
                self.work_secs
            } else {
                POMODORO_WORK_SECS
            };
            let work_label = if self.work_label.is_empty() {
                "Focus".to_string()
            } else {
                self.work_label.clone()
            };
            let break_secs = if self.break_secs > 0 {
                self.break_secs
            } else {
                POMODORO_BREAK_SECS
            };
            self.set_duration(work_secs, true, false, Some(&work_label), Some(break_secs));
            return TimerEvent::PomodoroBreakDone;
        }
        TimerEvent::Finished {
            label: self.label.clone(),
        }
    }

    /// `user_timer_snapshot`.
    pub fn snapshot(&self, pomodoro_count: i64) -> Map<String, Value> {
        let mut map = Map::new();
        map.insert("remaining".into(), json!(self.remaining));
        map.insert("total".into(), json!(self.total));
        map.insert("running".into(), json!(self.running));
        map.insert("pomodoro".into(), json!(self.pomodoro));
        map.insert("is_break".into(), json!(self.is_break));
        map.insert("label".into(), json!(self.label));
        map.insert("break_secs".into(), json!(self.break_secs));
        map.insert("pomodoro_count".into(), json!(pomodoro_count));
        map
    }
}

// ─── Break reminder scheduling (pet.py) ──────────────────────────────────

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum BreakEvent {
    /// Show the centre-screen break reminder.
    Show,
    /// The stay window elapsed; schedule the next interval.
    Hide,
}

/// The `_start_break_timer` / `_trigger_break_reminder` / `_finish_break_popup`
/// cycle, expressed as a deterministic state machine over `Instant`.
#[derive(Debug, Clone)]
pub struct BreakScheduler {
    interval_mins: i64,
    stay_secs: i64,
    next_fire: Option<Instant>,
    stay_until: Option<Instant>,
}

impl BreakScheduler {
    pub fn new(interval_mins: i64, stay_secs: i64) -> Self {
        let mut scheduler = Self {
            interval_mins: 0,
            stay_secs: clamp_break_stay_secs(stay_secs),
            next_fire: None,
            stay_until: None,
        };
        scheduler.configure_at(interval_mins, stay_secs, Instant::now());
        scheduler
    }

    pub fn configure(&mut self, interval_mins: i64, stay_secs: i64) {
        self.configure_at(interval_mins, stay_secs, Instant::now());
    }

    /// Configure with an explicit "now" (deterministic tests).
    pub fn configure_at(&mut self, interval_mins: i64, stay_secs: i64, now: Instant) {
        self.interval_mins = clamp_break_interval_mins(interval_mins);
        self.stay_secs = clamp_break_stay_secs(stay_secs);
        self.stay_until = None;
        self.next_fire = if self.interval_mins > 0 {
            Some(now + Duration::from_secs(self.interval_mins as u64 * 60))
        } else {
            None
        };
    }

    /// `_break_settings_tuple` — the clamped `(interval_mins, stay_secs)`.
    pub fn settings(&self) -> (i64, i64) {
        (self.interval_mins, self.stay_secs)
    }

    pub fn enabled(&self) -> bool {
        self.interval_mins > 0
    }

    pub fn poll(&mut self, now: Instant) -> Option<BreakEvent> {
        if let Some(until) = self.stay_until {
            if now >= until {
                self.stay_until = None;
                if self.interval_mins > 0 {
                    self.next_fire =
                        Some(now + Duration::from_secs(self.interval_mins as u64 * 60));
                }
                return Some(BreakEvent::Hide);
            }
            return None;
        }
        if let Some(fire) = self.next_fire {
            if now >= fire {
                self.next_fire = None;
                self.stay_until = Some(now + Duration::from_secs(self.stay_secs as u64));
                return Some(BreakEvent::Show);
            }
        }
        None
    }
}

// ─── Session memory (config.py `SessionMemory`) ──────────────────────────

#[derive(Debug, Clone, Default)]
pub struct SessionMemory {
    pub interaction_count: i64,
    click_times: Vec<Instant>,
}

impl SessionMemory {
    pub fn load() -> Self {
        let mut memory = Self::default();
        if let Ok(text) = fs::read_to_string(session_path()) {
            if let Ok(Value::Object(data)) = serde_json::from_str::<Value>(&text) {
                memory.interaction_count = data
                    .get("total_interactions")
                    .and_then(json_to_int)
                    .unwrap_or(0);
            }
        }
        memory
    }

    pub fn save(&self) -> Result<(), String> {
        let mut map = Map::new();
        map.insert("total_interactions".into(), json!(self.interaction_count));
        save_session(&map)
    }

    pub fn record_interaction(&mut self, now: Instant) {
        self.interaction_count += 1;
        self.click_times.push(now);
        let cutoff = now.checked_sub(Duration::from_secs(5)).unwrap_or(now);
        self.click_times.retain(|time| *time >= cutoff);
    }

    /// 5+ clicks in the last 3 seconds.
    pub fn is_rapid_clicking(&self, now: Instant) -> bool {
        let cutoff = now.checked_sub(Duration::from_secs(3)).unwrap_or(now);
        self.click_times
            .iter()
            .filter(|time| **time >= cutoff)
            .count()
            >= 5
    }
}

/// `session_reminder_milestone`.
pub fn session_reminder_milestone(mins: i64) -> i64 {
    if mins < 60 {
        0
    } else {
        (mins / 60) * 60
    }
}

/// `should_send_session_reminder`.
pub fn should_send_session_reminder(mins: i64, last_milestone: i64) -> bool {
    let milestone = session_reminder_milestone(mins);
    milestone >= 60 && milestone > last_milestone
}

pub fn load_session() -> Map<String, Value> {
    fs::read_to_string(session_path())
        .ok()
        .and_then(|text| serde_json::from_str(&text).ok())
        .and_then(|value| match value {
            Value::Object(map) => Some(map),
            _ => None,
        })
        .unwrap_or_default()
}

pub fn save_session(session: &Map<String, Value>) -> Result<(), String> {
    let dir = anika_dir();
    fs::create_dir_all(&dir).map_err(|err| err.to_string())?;
    let text = serde_json::to_string_pretty(session).unwrap_or_else(|_| "{}".into());
    fs::write(session_path(), text).map_err(|err| err.to_string())
}

// ─── Personality presets (config.py) ─────────────────────────────────────

#[derive(Debug, Clone, Copy)]
pub struct Personality {
    pub speech_rate_mult: f64,
    pub dance_prob: f64,
    pub idle_prob: f64,
    pub particle_mult: f64,
    pub description: &'static str,
}

pub fn personality_preset(name: &str) -> Personality {
    match name {
        "energetic" => Personality {
            speech_rate_mult: 1.8,
            dance_prob: 0.15,
            idle_prob: 0.05,
            particle_mult: 1.5,
            description: "Hyper and enthusiastic, lots of movement and particles",
        },
        "calm" => Personality {
            speech_rate_mult: 0.5,
            dance_prob: 0.03,
            idle_prob: 0.60,
            particle_mult: 0.5,
            description: "Peaceful and serene, mostly stays idle and watches",
        },
        "shy" => Personality {
            speech_rate_mult: 0.3,
            dance_prob: 0.02,
            idle_prob: 0.50,
            particle_mult: 0.7,
            description: "Bashful and quiet, hides often and blushes a lot",
        },
        "mischievous" => Personality {
            speech_rate_mult: 1.2,
            dance_prob: 0.08,
            idle_prob: 0.15,
            particle_mult: 1.2,
            description: "Sneaky and playful, hides and chases more often",
        },
        _ => Personality {
            speech_rate_mult: 1.0,
            dance_prob: 0.08,
            idle_prob: 0.30,
            particle_mult: 1.0,
            description: "Balanced and fun — the default Anika",
        },
    }
}

// ─── Speech lines (config.py `SPEECH_LINES`) ─────────────────────────────

/// `(bengali, english)` pairs for a speech category.
pub fn speech_lines(category: &str) -> &'static [(&'static str, &'static str)] {
    match category {
        "idle" => &[
            ("আজকে একটু নতুন জাদু শিখবো নাকি?", "Should I learn some new magic today?"),
            ("উফ! কী গরম! একটু লেবুর শরবত পেলে ভালো হতো...", "Ugh, so hot! Lemon juice would be nice..."),
            ("তুমি শুধু কাজই করছো, আমার সাথে খেলবে না?", "You're only working, won't you play with me?"),
            ("চা খাবে নাকি? এক কাপ লাল চা বানিয়ে দিই?", "Want some tea? Let me make a cup of black tea!"),
            ("আমার ঝাড়ুটা কোথায় রাখলাম বলতো?", "Where did I leave my broom?"),
            ("জাদুর কলসি রেডি, একটু জাদু দেখাবো?", "Magic pot is ready, want to see a spell?"),
            ("কেমন আছো? ফাঁকি দিচ্ছ না তো?", "How are you? Not slacking off, are you?"),
            ("আমার জাদুর মন্ত্রগুলো সব গুলিয়ে যাচ্ছে!", "My magic spells are all getting mixed up!"),
            ("Hey! Need some magical help?", "Hey! Need some magical help?"),
            ("Just floating around, watching you work.", "Just floating around, watching you work."),
            ("Focus is magic. Keep it up!", "Focus is magic. Keep it up!"),
        ],
        "idle_morning" => &[
            ("সুপ্রভাত! আজকের দিনটা জাদুর মতো হবে!\n(Good morning! Today will be magical!)", "Good morning! Today will be magical!"),
            ("ঘুম থেকে উঠে গেছো? চলো মিলে কাজ শুরু করি!\n(You're up? Let's get to work together!)", "You're up? Let's get to work together!"),
            ("☀️ সকালের মন্ত্র পাঠ করে নিই... প্রতিদিন একটু ভালো হই!\n(Morning spell done... getting better every day!)", "Morning spell done! Getting better every day!"),
        ],
        "idle_night" => &[
            ("🌙 রাত অনেক হয়েছে... তুমি এখনো জাগছো?\n(It's late... you're still awake?)", "It's late... you're still awake?"),
            ("তারাগুলো কিন্তু ঘুমিয়ে পড়েছে... তুমিও ঘুমাও!\n(Even the stars are asleep... you should sleep too!)", "Even the stars are asleep... you should sleep too!"),
            ("🌟 রাতের জাদু সবচেয়ে শক্তিশালী... কিন্তু ঘুম দরকার!\n(Night magic is the strongest... but sleep is needed!)", "Night magic is strongest... but sleep is needed!"),
        ],
        "idle_afternoon" => &[
            ("☀️ দুপুরের রোদ একটু বেশিই গরম! একটু বিশ্রাম নেবে?\n(Afternoon sun is hot! Want to rest a bit?)", "Afternoon sun is too hot! Want to rest?"),
            ("ভাত ঘুম দিলে কেমন হয়? মানে... না না, কাজ করো!\n(How about a nap? No no, keep working!)", "How about a nap? No no, keep working!"),
            ("দুপুরে একটু শরবত খেলে মাথা ঠান্ডা থাকে!\n(A cold drink in the afternoon keeps you fresh!)", "A cold drink keeps you fresh!"),
        ],
        "idle_evening" => &[
            ("🌆 সন্ধ্যা হয়েছে! এক কাপ গরম চা দিই?\n(Evening time! Want a hot cup of tea?)", "Evening time! Want a hot cup of tea?"),
            ("সূর্য ডুবছে... দিন শেষ হলো। কেমন গেলো আজকে?\n(Sun is setting... how was your day?)", "Sun is setting... how was your day?"),
        ],
        "long_session" => &[
            ("তুমি অনেকক্ষণ ধরে কাজ করছো! একটু বিরতি নাও!\n(You've been working for so long! Take a break!)", "You've been working for so long! Take a break!"),
            ("এত কাজ করলে মাথা গরম হয়ে যাবে! চা খাও!\n(Working this much will overheat your brain! Drink tea!)", "Working this much will overheat you! Drink tea!"),
            ("🧙‍♀️ ম্যাজিশিয়ানরাও বিরতি নেয়! তুমিও নাও!\n(Even wizards take breaks! You should too!)", "Even wizards take breaks! You should too!"),
        ],
        "annoyed" => &[
            ("😤 এতবার ক্লিক করলে কেন?! আমি মানুষ নাকি বাটন?!\n(Why clicking so many times?! Am I a button?!)", "Why clicking so many times?! I'm not a button!"),
            ("⚡ আর ক্লিক করলে বিদ্যুৎ মারবো কিন্তু!\n(One more click and I'll zap you with lightning!)", "One more click and I'll zap you with lightning!"),
            ("বাজ পড়বে! সাবধান! 😡\n(Thunder will strike! Be careful!)", "Thunder will strike! Be careful!"),
        ],
        "click" => &[
            ("আরে! ধাক্কা দিলে কেন? জাদুর কলসি ফেটে যেত!", "Hey! Why did you poke me? You could break my magic pot!"),
            ("কি খবর? কোনো সাহায্য লাগবে নাকি?", "What's up? Need some help?"),
            ("হাহা, ওভাবে ধরলে আমার চুল এলোমেলো হয়ে যায়!", "Haha, touching me like that messes up my hair!"),
            ("আব্রাকাডাব্রা! না না... ওটা তো অন্য দেশের মন্ত্র!", "Abracadabra! Wait, no... that's a foreign spell!"),
            ("আমাকে বেশি বিরক্ত করলে ব্যাঙ বানিয়ে দেব কিন্তু!", "If you annoy me too much, I will turn you into a frog!"),
        ],
        "drag" => &[
            ("ছেড়ে দাও! আমি পড়ে যাচ্ছি!", "Let go! I am falling!"),
            ("ওরে বাবা! মাথা ঘুরছে!", "Oh my! My head is spinning!"),
            ("ঝাড়ু ছাড়া উড়া বেশ কঠিন!", "Flying without a broom is pretty hard!"),
            ("বাঁচাও! জাদুর নিয়ন্ত্রণ হারিয়েছি!", "Help! I've lost control of my magic!"),
        ],
        "pet" => &[
            ("উফফ, অনেক আদর পেয়েছি! হিহিহি!", "Oh, so much affection! Hehehe!"),
            ("খুব ভালো লাগছে... লক্ষ্মী সোনা!", "Feels so good... sweet soul!"),
            ("তোমার হাতটা কি নরম! জাদুর ছোঁয়া আছে মনে হয়!", "Your hand is so soft! Feels like a magical touch!"),
            ("আমি কিন্তু বিড়াল নই, ডাইনি! তবে আদর নিতে আপত্তি নেই...", "I'm a witch, not a cat! But I don't mind the head pats..."),
        ],
        "cast_spell" => &[
            ("হুশ হুশ! সব জটলা কেটে যাক!", "Hush hush! Let all constraints vanish!"),
            ("ঝাড়ু আর মন্ত্রের জোর, সাফ হোক মেমরির চোর!", "Broom and spell align, clear the memory pipeline!"),
            ("চোখ বন্ধ করো, ম্যাজিক হচ্ছে!", "Close your eyes, magic in progress!"),
            ("হিলিপিলিপতু! এবার কাজে মন দাও!", "Hilipilipatu! Now focus on your work!"),
        ],
        "sleep" => &[
            ("ঘুম আসছে... ফু দিয়ে প্রদীপ নেভাও...", "Feeling sleepy... blow out the lamp..."),
            ("জাদুর স্বপ্ন দেখছি... ডিস্টার্ব করবে না...", "Dreaming magical dreams... do not disturb..."),
            ("ঘুমে চোখ লেগে আসছে... চা খেতে হবে জাগতে হলে...", "Sleeping... need some tea to wake up..."),
        ],
        "alarm" => &[
            ("চা পানের সময় হয়েছে! গরম গরম লাল চা!", "Time for tea! Hot black tea is ready!"),
            ("অ্যালার্ম বাজছে! উঠো জলদি!", "Alarm ringing! Get up quickly!"),
            ("কাজ বন্ধ করো! এবার একটু জিরিয়ে নাও!", "Stop working! Take a little break now!"),
        ],
        "todo_complete" => &[
            ("সাবাশ! কাজটা শেষ করে ফেলেছ!", "Well done! You've finished the task!"),
            ("বাহ! তুমি তো জাদুকরের চেয়েও ফাস্ট!", "Wow! You are faster than a wizard!"),
            ("🎉 অসাধারণ! আরো একটা মন্ত্র জয় করেছো!\n(Amazing! You've conquered another spell!)", "Amazing! You've conquered another spell!"),
        ],
        "pomodoro_done" => &[
            ("⏰ পোমোডোরো শেষ! এবার ৫ মিনিট বিশ্রাম নাও!\n(Pomodoro done! Rest for 5 minutes!)", "Pomodoro done! Rest for 5 minutes!"),
            ("🍅 একটা টমেটো শেষ! দারুণ কাজ করেছো!\n(One tomato done! Great work!)", "One tomato done! Great work!"),
        ],
        "break_suggestion" => &[
            ("👁️ চোখে একটু পানি দাও আর দূরে তাকাও!\n(Splash water on your eyes and look far!)", "Splash water on your eyes and look far away!"),
            ("🙆‍♀️ হাত-পা একটু ছড়িয়ে দাও! স্ট্রেচ করো!\n(Stretch your arms and legs!)", "Stretch your arms and legs!"),
            ("💧 এক গ্লাস পানি খাও! শরীর ঠান্ডা রাখো!\n(Drink a glass of water! Keep your body cool!)", "Drink a glass of water!"),
            ("🚶 একটু হেঁটে আসো! রক্ত চলাচল ভালো হবে!\n(Take a short walk! Improve circulation!)", "Take a short walk to improve circulation!"),
        ],
        "task_due" => &[
            ("কাজ মনে আছে? সময় হয়ে গেছে!", "Don't forget your task — it's time!"),
            ("একটা কাজ বাকি আছে! চলো শেষ করি!", "A task is waiting! Let's finish it!"),
            ("রিমাইন্ডার! তোমার টাস্ক এখন করার সময়!", "Reminder! That task is due now!"),
        ],
        "crying" => &[
            ("😭 উঁহুহু... কেউ আমাকে ভালোবাসে না!\n(Sniff... nobody loves me!)", "Sniff... nobody loves me!"),
            ("💧 কান্না পাচ্ছে... কেন জানি না...\n(Feeling like crying... don't know why...)", "Feeling like crying... don't know why..."),
            ("😢 একটু আদর করো... মন খারাপ আছে!\n(Give me a hug... I'm feeling sad!)", "Give me a hug... I'm feeling sad!"),
        ],
        "eating" => &[
            ("🥪 ম্মম! এই স্যান্ডউইচটা অনেক মজাদার!\n(Mmm! This sandwich is so tasty!)", "Mmm! This sandwich is so tasty!"),
            ("খিদা পেয়েছিল! একটু খেয়ে নিই...\n(I was hungry! Let me eat a bit...)", "I was hungry! Let me eat a bit..."),
            ("🍔 তুমিও খেয়েছো তো? না খেলে শক্তি পাবে না!\n(Have you eaten too? You need energy!)", "Have you eaten too? You need energy!"),
        ],
        "waving" => &[
            ("👋 হ্যালো হ্যালো! কেমন আছো বলো?\n(Hello hello! How are you doing?)", "Hello hello! How are you doing?"),
            ("হাই! আমি এখানেই আছি! ভুলে যাওনি তো?\n(Hi! I'm right here! You haven't forgotten me?)", "Hi! I'm right here! You haven't forgotten me?"),
            ("👋 হাত নাড়াচ্ছি... তুমিও নাড়াও!\n(I'm waving... you wave back!)", "I'm waving... you wave back!"),
        ],
        "shocked" => &[
            ("😲 এইটা কী হলো?! আমি ভয় পেয়ে গেছি!\n(What just happened?! You startled me!)", "What just happened?! You startled me!"),
            ("⚡ আরে বাবা! চমকে দিলে কেন?!\n(Oh my! Why did you scare me?!)", "Oh my! Why did you scare me?!"),
            ("😱 হার্ট অ্যাটাক হয়ে যেত! কী ভয়!\n(I almost had a heart attack! So scary!)", "I almost had a heart attack! So scary!"),
        ],
        _ => &[],
    }
}

/// `get_time_aware_speech` category for an hour of day.
pub fn time_aware_speech_category(hour: u32) -> &'static str {
    if (6..12).contains(&hour) {
        "idle_morning"
    } else if (12..18).contains(&hour) {
        "idle_afternoon"
    } else if (18..22).contains(&hour) {
        "idle_evening"
    } else if !(6..22).contains(&hour) {
        "idle_night"
    } else {
        "idle"
    }
}

// ─── IPC pid / focus ─────────────────────────────────────────────────────

pub fn write_pid(pid: u32) -> Result<(), String> {
    let dir = anika_dir();
    fs::create_dir_all(&dir).map_err(|err| err.to_string())?;
    fs::write(pid_path(), pid.to_string()).map_err(|err| err.to_string())
}

pub fn running_pid() -> Option<u32> {
    let text = fs::read_to_string(pid_path()).ok()?;
    let pid = text.trim().parse().ok()?;
    if process_is_running(pid) {
        Some(pid)
    } else {
        None
    }
}

pub fn request_focus() -> Result<(), String> {
    let dir = anika_dir();
    fs::create_dir_all(&dir).map_err(|err| err.to_string())?;
    fs::write(focus_path(), "1").map_err(|err| err.to_string())
}

pub fn take_focus_request() -> bool {
    if focus_path().is_file() {
        let _ = fs::remove_file(focus_path());
        true
    } else {
        false
    }
}

pub fn process_is_running(pid: u32) -> bool {
    if pid == 0 {
        return false;
    }
    #[cfg(windows)]
    {
        unsafe {
            let handle = windows_sys::Win32::System::Threading::OpenProcess(
                windows_sys::Win32::System::Threading::PROCESS_QUERY_LIMITED_INFORMATION,
                0,
                pid,
            );
            if handle.is_null() {
                return false;
            }
            let mut code = 0;
            let ok = windows_sys::Win32::System::Threading::GetExitCodeProcess(handle, &mut code);
            windows_sys::Win32::Foundation::CloseHandle(handle);
            ok != 0 && code == 259
        }
    }
    #[cfg(not(windows))]
    {
        let status = std::process::Command::new("kill")
            .args(["-0", &pid.to_string()])
            .status();
        status.map(|status| status.success()).unwrap_or(false)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn temp_dir(tag: &str) -> PathBuf {
        let mut dir = std::env::temp_dir();
        let unique = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .map(|duration| duration.as_nanos())
            .unwrap_or(0);
        dir.push(format!("md_anika_test_{tag}_{unique}"));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    // ── defaults ─────────────────────────────────────────────────────────

    #[test]
    fn defaults_match_python() {
        let config = default_config();
        assert_eq!(config_f64(&config, "scale", 0.0), 1.4);
        assert_eq!(config_f64(&config, "opacity", 0.0), 1.0);
        assert_eq!(config_str(&config, "language", ""), "en");
        assert_eq!(config_str(&config, "personality", ""), "playful");
        assert_eq!(config_str(&config, "theme", ""), "hub_match");
        assert_eq!(config_str(&config, "hotkey", ""), "ctrl+shift+m");
        assert_eq!(config_i64(&config, "break_interval_mins", 0), 30);
        assert_eq!(config_i64(&config, "break_stay_secs", 0), 10);
        assert_eq!(config_i64(&config, "edge_hide_mins", 0), 5);
        assert_eq!(config_f64(&config, "edge_hide_offscreen_frac", 0.0), 0.85);
        assert!(config_bool(&config, "fairy_dust_enabled", false));
        assert!(config_bool(&config, "edge_hide_enabled", false));
        assert!(!config_bool(&config, "sound_enabled", true));
    }

    // ── config load/save/migration round-trip ────────────────────────────

    #[test]
    fn config_round_trips_through_disk() {
        let dir = temp_dir("config_roundtrip");
        let path = dir.join("config.json");
        let mut config = default_config();
        config.insert("scale".into(), json!(2.1));
        config.insert("language".into(), json!("bn"));
        config.insert("pomodoro_count".into(), json!(7));
        save_config_to(&path, &config).unwrap();

        let loaded = load_config_from(&path);
        assert_eq!(config_f64(&loaded, "scale", 0.0), 2.1);
        assert_eq!(config_str(&loaded, "language", ""), "bn");
        assert_eq!(config_i64(&loaded, "pomodoro_count", 0), 7);
        // Defaults still present for keys the file omitted.
        assert_eq!(config_i64(&loaded, "edge_hide_mins", 0), 5);
        fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn config_migration_bumps_tiny_scale_and_clamps_stay() {
        let dir = temp_dir("config_migration");
        let path = dir.join("config.json");
        fs::write(
            &path,
            r#"{"scale": 0.9, "break_stay_secs": 5000, "language": "en"}"#,
        )
        .unwrap();

        let loaded = load_config_from(&path);
        assert_eq!(config_f64(&loaded, "scale", 0.0), 1.4, "tiny scale -> 1.4");
        assert_eq!(
            config_i64(&loaded, "break_stay_secs", 0),
            300,
            "stay clamped"
        );
        assert_eq!(config_str(&loaded, "language", ""), "en");

        // A scale of exactly 1.2 is left untouched (Python: < 1.2).
        fs::write(&path, r#"{"scale": 1.2}"#).unwrap();
        assert_eq!(config_f64(&load_config_from(&path), "scale", 0.0), 1.2);
        fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn config_migration_only_clamps_positive_stay() {
        let mut config = Map::new();
        config.insert("break_stay_secs".into(), json!(0));
        apply_config_migration(&mut config);
        // Python only rewrites when int(stay) > 0, so 0 stays 0 here.
        assert_eq!(config_i64(&config, "break_stay_secs", -1), 0);

        let mut config = Map::new();
        config.insert("break_stay_secs".into(), json!(5));
        apply_config_migration(&mut config);
        assert_eq!(config_i64(&config, "break_stay_secs", 0), 10);
    }

    // ── clamp helpers ────────────────────────────────────────────────────

    #[test]
    fn clamp_matches_python() {
        assert_eq!(clamp_break_interval_mins(0), 0);
        assert_eq!(clamp_break_interval_mins(-3), 0);
        assert_eq!(clamp_break_interval_mins(1), 1);
        assert_eq!(clamp_break_interval_mins(500), 120);

        assert_eq!(clamp_break_stay_secs(0), 10);
        assert_eq!(clamp_break_stay_secs(5), 10);
        assert_eq!(clamp_break_stay_secs(60), 60);
        assert_eq!(clamp_break_stay_secs(500), 300);

        assert_eq!(clamp_custom_timer_mins(0.0), 1);
        assert_eq!(clamp_custom_timer_mins(20.0), 20);
        assert_eq!(clamp_custom_timer_mins(500.0), 180);
    }

    // ── break-reminder scheduling ────────────────────────────────────────

    #[test]
    fn break_scheduler_disabled_when_interval_zero() {
        let start = Instant::now();
        let mut scheduler = BreakScheduler::new(0, 10);
        assert!(!scheduler.enabled());
        assert_eq!(scheduler.settings(), (0, 10));
        assert_eq!(scheduler.poll(start + Duration::from_secs(10_000)), None);
    }

    #[test]
    fn break_scheduler_shows_then_hides_then_repeats() {
        let start = Instant::now();
        let mut scheduler = BreakScheduler::new(1, 10);
        scheduler.configure_at(1, 10, start);
        assert_eq!(scheduler.settings(), (1, 10));

        assert_eq!(scheduler.poll(start + Duration::from_secs(59)), None);
        assert_eq!(
            scheduler.poll(start + Duration::from_secs(60)),
            Some(BreakEvent::Show)
        );
        // While staying, nothing else fires.
        assert_eq!(scheduler.poll(start + Duration::from_secs(65)), None);
        assert_eq!(
            scheduler.poll(start + Duration::from_secs(70)),
            Some(BreakEvent::Hide)
        );
        // Next interval is measured from the hide.
        assert_eq!(scheduler.poll(start + Duration::from_secs(129)), None);
        assert_eq!(
            scheduler.poll(start + Duration::from_secs(130)),
            Some(BreakEvent::Show)
        );
    }

    #[test]
    fn break_scheduler_clamps_configuration() {
        let mut scheduler = BreakScheduler::new(-5, 3);
        // interval -5 -> disabled; stay 3 -> clamped to 10.
        assert_eq!(scheduler.settings(), (0, 10));
        scheduler.configure(-5, 3);
        assert_eq!(scheduler.settings(), (0, 10));
        scheduler.configure(500, 5000);
        assert_eq!(scheduler.settings(), (120, 300));
    }

    #[test]
    fn break_settings_tuple_matches_python() {
        // Python `_break_settings_tuple` uses the clamp helpers.
        let mut scheduler = BreakScheduler::new(30, 10);
        assert_eq!(scheduler.settings(), (30, 10));
        scheduler.configure(0, 0);
        assert_eq!(scheduler.settings(), (0, 10));
    }

    // ── today-tasks CRUD + persistence ───────────────────────────────────

    #[test]
    fn task_normalization_fills_defaults() {
        let task = Task::normalize(Map::new());
        assert_eq!(task.text(), "");
        assert!(!task.done());
        assert!(task.raw.contains_key("priority"));
        assert!(task.raw.contains_key("category"));
        assert!(task.raw.contains_key("due"));
        assert!(task.raw.contains_key("reminded_at"));
        assert!(task.raw.contains_key("created"));
    }

    #[test]
    fn task_crud_and_persistence_round_trip() {
        let dir = temp_dir("tasks");
        let path = dir.join("todo.json");
        let now = LocalDateTime::new(2026, 10, 1, 10, 0, 0);

        let mut tasks: Vec<Task> = Vec::new();
        let first = build_task(
            "Write report",
            "morning",
            "11:30",
            "AM",
            &due_from_preset("morning", now),
            &now.iso_minutes(),
        );
        let second = build_task(
            "Buy milk",
            "eod",
            "",
            "PM",
            &due_from_preset("eod", now),
            "",
        );
        add_task(&mut tasks, first);
        add_task(&mut tasks, second);
        assert_eq!(pending_count(&tasks), 2);

        save_tasks_to(&path, &tasks).unwrap();
        let mut loaded = load_tasks_from(&path);
        assert_eq!(loaded.len(), 2);
        assert_eq!(loaded[0].text(), "Write report");
        assert_eq!(loaded[0].slot(), "morning");

        // Toggle completes a task.
        assert_eq!(toggle_task(&mut loaded, 0), Some(true));
        assert_eq!(pending_count(&loaded), 1);
        assert!(loaded[0]
            .raw
            .get("done_today")
            .and_then(Value::as_bool)
            .unwrap());
        // Toggling back clears both flags.
        assert_eq!(toggle_task(&mut loaded, 0), Some(false));
        assert!(!loaded[0]
            .raw
            .get("done_today")
            .and_then(Value::as_bool)
            .unwrap());

        // Delete removes one.
        assert!(delete_task(&mut loaded, 1));
        assert_eq!(loaded.len(), 1);
        assert!(!delete_task(&mut loaded, 5));

        // Clear-done drops completed entries.
        toggle_task(&mut loaded, 0);
        clear_done(&mut loaded);
        assert!(loaded.is_empty());

        save_tasks_to(&path, &loaded).unwrap();
        assert!(load_tasks_from(&path).is_empty());
        fs::remove_dir_all(&dir).ok();
    }

    #[test]
    fn move_task_reslots_and_clears_reminder() {
        let now = LocalDateTime::new(2026, 10, 1, 10, 0, 0);
        let mut tasks = vec![build_task("Thing", "morning", "14:00", "PM", "", "")];
        tasks[0]
            .raw
            .insert("reminded_at".into(), json!("2026-10-01T09:00"));
        move_task(&mut tasks, 0, "afternoon", now).unwrap();
        assert_eq!(tasks[0].slot(), "afternoon");
        assert_eq!(
            tasks[0].raw.get("reminded_at").and_then(Value::as_str),
            Some("")
        );
    }

    #[test]
    fn due_helpers_follow_python_rules() {
        let now = LocalDateTime::new(2026, 10, 1, 10, 0, 0); // Thursday 10:00
        assert_eq!(workday_period(now), "morning");
        assert_eq!(default_task_slot(now), "morning");
        assert_eq!(workday_hours_left(now), 8);
        assert_eq!(workday_headline(now), "Thursday  ·  Morning");
        assert_eq!(now.weekday_name(), "Thursday");

        // 10:00 + 20m -> "Now" preview.
        let now_due = due_from_preset("now", now);
        assert_eq!(now_due, "2026-10-01T10:20");
        assert_eq!(format_due_label(&now_due, now, "now"), "Now");
        // Overdue detection.
        let past = "2026-10-01T09:00";
        assert_eq!(format_due_label(past, now, ""), "Overdue");
        assert_eq!(format_task_when(&Map::new(), now), "");
    }

    #[test]
    fn parse_clock_text_handles_meridians() {
        let now = LocalDateTime::new(2026, 10, 1, 10, 0, 0);
        assert_eq!(
            parse_clock_text("3:30", now, "PM"),
            Some(LocalDateTime::new(2026, 10, 1, 15, 30, 0))
        );
        assert_eq!(
            parse_clock_text("15:30", now, "AM"),
            Some(LocalDateTime::new(2026, 10, 1, 15, 30, 0))
        );
        assert_eq!(
            parse_clock_text("3pm", now, ""),
            Some(LocalDateTime::new(2026, 10, 1, 15, 0, 0))
        );
        assert_eq!(parse_clock_text("nope", now, ""), None);
        assert_eq!(parse_clock_text("3:75", now, ""), None);
    }

    #[test]
    fn due_tasks_to_remind_respects_repeat_window() {
        let now = LocalDateTime::new(2026, 10, 1, 10, 0, 0);
        let mut overdue = Map::new();
        overdue.insert("due".into(), json!("2026-10-01T09:00"));
        overdue.insert("done".into(), json!(false));
        let task = Task::normalize(overdue.clone());
        assert_eq!(
            due_tasks_to_remind(std::slice::from_ref(&task), now).len(),
            1
        );

        // Reminded 10 minutes ago -> still inside the 30 minute window.
        overdue.insert("reminded_at".into(), json!("2026-10-01T09:50"));
        let task = Task::normalize(overdue.clone());
        assert!(due_tasks_to_remind(std::slice::from_ref(&task), now).is_empty());

        // Reminded 31 minutes ago -> remind again.
        overdue.insert("reminded_at".into(), json!("2026-10-01T09:29"));
        let task = Task::normalize(overdue);
        assert_eq!(
            due_tasks_to_remind(std::slice::from_ref(&task), now).len(),
            1
        );
    }

    // ── workday timer state machine ──────────────────────────────────────

    #[test]
    fn timer_defaults_match_python() {
        let timer = UserTimer::new();
        assert_eq!(timer.remaining, POMODORO_WORK_SECS);
        assert_eq!(timer.total, POMODORO_WORK_SECS);
        assert!(!timer.running);
        assert!(timer.pomodoro);
        assert!(!timer.is_break);
        assert_eq!(timer.label, "Focus");
        assert_eq!(timer.break_secs, POMODORO_BREAK_SECS);
    }

    #[test]
    fn timer_pause_resume_transitions() {
        let mut timer = UserTimer::new();
        timer.start(None, None, None);
        assert!(timer.running);
        timer.toggle();
        assert!(!timer.running);
        timer.toggle();
        assert!(timer.running);
        timer.pause();
        assert!(!timer.running);
    }

    #[test]
    fn timer_tick_counts_down_and_fires() {
        let mut timer = UserTimer::new();
        timer.set_duration(3, false, false, Some("Custom"), Some(0));
        timer.start(None, None, None);
        assert_eq!(timer.tick(), None);
        assert_eq!(timer.remaining, 2);
        assert_eq!(timer.tick(), None);
        assert_eq!(timer.remaining, 1);
        let event = timer.tick();
        assert_eq!(
            event,
            Some(TimerEvent::Finished {
                label: "Custom".into()
            })
        );
        assert!(!timer.running);
        assert_eq!(timer.remaining, 0);
        // A stopped timer no longer ticks.
        assert_eq!(timer.tick(), None);
    }

    #[test]
    fn pomodoro_work_transitions_into_break_and_back() {
        let mut timer = UserTimer::new();
        // Short work block (auto-break on, 2s break).
        timer.set_duration(2, true, false, Some("Focus"), Some(2));
        timer.start(None, None, None);
        assert_eq!(timer.tick(), None);
        let event = timer.tick();
        assert_eq!(event, Some(TimerEvent::PomodoroWorkDone));
        // Auto-started the break.
        assert!(timer.running);
        assert!(timer.is_break);
        assert_eq!(timer.label, "Break");
        assert_eq!(timer.remaining, 2);
        assert_eq!(timer.total, 2);

        assert_eq!(timer.tick(), None);
        let event = timer.tick();
        assert_eq!(event, Some(TimerEvent::PomodoroBreakDone));
        // Back to a fresh work block, not running (matches set_user_timer_duration).
        assert!(!timer.running);
        assert!(!timer.is_break);
        assert_eq!(timer.label, "Focus");
        assert_eq!(timer.work_secs, 2);
        assert_eq!(timer.remaining, 2);
    }

    #[test]
    fn custom_and_preset_timers() {
        let mut timer = UserTimer::new();
        timer.apply_workday("Deep");
        assert_eq!(timer.total, 50 * 60);
        assert_eq!(timer.label, "Deep");
        assert!(timer.pomodoro);
        assert_eq!(timer.break_secs, 10 * 60);

        let minutes = timer.apply_custom(500.0);
        assert_eq!(minutes, 180);
        assert_eq!(timer.total, 180 * 60);
        assert_eq!(timer.label, "180m");
        assert!(!timer.pomodoro);

        // Unknown preset falls back to Focus.
        let preset = workday_timer_preset("Nope");
        assert_eq!(preset.secs, 25 * 60);
    }

    #[test]
    fn timer_snapshot_exposes_pomodoro_count() {
        let timer = UserTimer::new();
        let snapshot = timer.snapshot(4);
        assert_eq!(
            snapshot.get("pomodoro_count").and_then(Value::as_i64),
            Some(4)
        );
        assert_eq!(snapshot.get("label").and_then(Value::as_str), Some("Focus"));
    }

    // ── session reminders ────────────────────────────────────────────────

    #[test]
    fn session_reminder_milestones() {
        assert_eq!(session_reminder_milestone(59), 0);
        assert_eq!(session_reminder_milestone(60), 60);
        assert_eq!(session_reminder_milestone(125), 120);
        assert!(!should_send_session_reminder(30, 0));
        assert!(should_send_session_reminder(60, 0));
        assert!(!should_send_session_reminder(60, 60));
        assert!(should_send_session_reminder(125, 60));
    }

    #[test]
    fn rapid_click_detection() {
        let mut memory = SessionMemory::default();
        let start = Instant::now();
        for i in 0..5 {
            memory.record_interaction(start + Duration::from_millis(i * 100));
        }
        assert!(memory.is_rapid_clicking(start + Duration::from_millis(500)));
        // After the 3-second window the clicks age out.
        assert!(!memory.is_rapid_clicking(start + Duration::from_secs(5)));
        assert_eq!(memory.interaction_count, 5);
    }

    // ── misc helpers ─────────────────────────────────────────────────────

    #[test]
    fn clock_formatting_matches_strftime() {
        let afternoon = LocalDateTime::new(2026, 10, 1, 15, 5, 30);
        assert_eq!(afternoon.format_clock_label(true), "3:05:30 PM");
        assert_eq!(afternoon.format_clock_label(false), "3:05 PM");
        assert_eq!(
            afternoon.clock_display_parts(),
            ("3:05".into(), "PM".into())
        );

        let midnight = LocalDateTime::new(2026, 10, 1, 0, 7, 0);
        assert_eq!(midnight.format_clock_label(false), "12:07 AM");

        let next = next_half_hour_parts(LocalDateTime::new(2026, 10, 1, 10, 20, 0));
        assert_eq!(next, ("10:30".into(), "AM".into()));
    }

    #[test]
    fn civil_date_round_trips() {
        for days in [-10_000i64, -1, 0, 1, 19_000, 100_000] {
            let (y, m, d) = civil_from_days(days);
            assert_eq!(days_from_civil(y, m, d), days);
        }
        assert_eq!(civil_from_days(0), (1970, 1, 1));
    }

    #[test]
    fn due_from_slot_and_clock_resolves_slot() {
        let now = LocalDateTime::new(2026, 10, 1, 10, 0, 0);
        let (due, slot) = due_from_slot_and_clock("morning", "14:00", now, "PM");
        assert_eq!(slot, "afternoon");
        assert_eq!(due, "2026-10-01T14:00");
        // No clock text -> preset-based due.
        let (due, slot) = due_from_slot_and_clock("morning", "", now, "AM");
        assert_eq!(slot, "morning");
        assert_eq!(due, "2026-10-01T11:30");
    }
}
