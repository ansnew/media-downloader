//! Logging (WP1).
//!
//! Ported from `src/desktop_tools/app/media_download.py`:
//! `log`, `debug_print`, `debug_log`, `ffmpeg_log`, `setup_debugging`.
//!
//! Note (recorded in PARITY.md): the shipped 3.0.0 Python app does **not** write
//! a debug log *file*. `debug_print`/`debug_log` only emit to the console and the
//! in-app log box when `debug_logging` is enabled in `app_flags.json`, and
//! `log()` keeps at most `max_log_lines` entries in memory for the UI. This
//! module reproduces exactly that behavior.

use std::collections::VecDeque;

/// In-memory log with the same semantics as the Python `log()` helper.
#[derive(Debug, Clone)]
pub struct Logger {
    debug: bool,
    max_lines: usize,
    lines: VecDeque<String>,
    last_visible: Option<String>,
}

impl Logger {
    pub fn new(debug: bool, max_lines: usize) -> Self {
        Self {
            debug,
            max_lines: max_lines.max(50),
            lines: VecDeque::new(),
            last_visible: None,
        }
    }

    pub fn debug_enabled(&self) -> bool {
        self.debug
    }

    pub fn set_debug(&mut self, debug: bool) {
        self.debug = debug;
    }

    pub fn max_lines(&self) -> usize {
        self.max_lines
    }

    pub fn lines(&self) -> impl Iterator<Item = &String> {
        self.lines.iter()
    }

    /// Most recent line, mirroring the Python status label.
    pub fn status(&self) -> Option<&str> {
        self.lines.back().map(String::as_str)
    }

    /// `log(message, show_console=True)`: strip, skip empty, keep a bounded tail.
    /// Returns the accepted message so callers can mirror it into the status bar.
    pub fn log(&mut self, message: impl AsRef<str>) -> Option<String> {
        let normalized = message.as_ref().trim().to_string();
        if normalized.is_empty() {
            return None;
        }
        if self.debug {
            println!("[Yamin Downloader] {normalized}");
        }
        if self.last_visible.as_deref() == Some(normalized.as_str()) {
            return Some(normalized);
        }
        self.last_visible = Some(normalized.clone());
        self.lines.push_back(normalized.clone());
        while self.lines.len() > self.max_lines {
            self.lines.pop_front();
        }
        Some(normalized)
    }

    /// `debug_print`: console output only when debug logging is enabled.
    pub fn debug_print(&self, message: impl AsRef<str>) {
        if self.debug {
            println!("{}", message.as_ref());
        }
    }

    /// `debug_log`: log only when debug logging is enabled.
    pub fn debug_log(&mut self, message: impl AsRef<str>) {
        if self.debug {
            self.log(message);
        }
    }

    /// `ffmpeg_log`: always record FFmpeg activity with the `[FFmpeg]` prefix.
    pub fn ffmpeg_log(&mut self, message: impl AsRef<str>) {
        let normalized = message.as_ref().trim();
        if !normalized.is_empty() {
            self.log(format!("[FFmpeg] {normalized}"));
        }
    }
}

/// Equivalent of the Python `global_exception_handler`: report, then continue.
pub fn install_panic_hook(debug: bool) {
    let previous = std::panic::take_hook();
    std::panic::set_hook(Box::new(move |info| {
        if debug {
            eprintln!("[CRITICAL ERROR]: {info}");
        } else {
            eprintln!("An unexpected error occurred. See console for details.");
        }
        previous(info);
    }));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn skips_empty_and_dedupes_consecutive() {
        let mut logger = Logger::new(false, 50);
        assert!(logger.log("  ").is_none());
        assert_eq!(logger.log("hello").as_deref(), Some("hello"));
        assert_eq!(logger.log("hello").as_deref(), Some("hello"));
        assert_eq!(logger.lines().count(), 1);
    }

    #[test]
    fn respects_max_lines() {
        let mut logger = Logger::new(false, 50);
        for index in 0..200 {
            logger.log(format!("line {index}"));
        }
        assert_eq!(logger.lines().count(), 50);
    }

    #[test]
    fn ffmpeg_prefix_and_debug_gate() {
        let mut logger = Logger::new(false, 50);
        logger.debug_log("hidden");
        logger.ffmpeg_log("working");
        assert_eq!(logger.lines().count(), 1);
        assert_eq!(logger.status(), Some("[FFmpeg] working"));
    }
}
