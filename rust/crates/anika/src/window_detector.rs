//! Visible-window detection for perching — a port of
//! `anika/app/window_detector.py` (Windows `EnumWindows`, polled every 500 ms).

use std::time::{Duration, Instant};

/// Window titles Anika ignores (our own windows).
const SKIP_TITLES: &[&str] = &[
    "Anika",
    "Anika — Settings",
    "Anika — Break Reminder",
    "Spell Book",
    "Settings",
    "Chaa Break",
    "Desktop Mate",
    "Media Downloader",
];

pub struct WindowDetector {
    surfaces: Vec<(i32, i32, i32, i32)>,
    last_poll: Instant,
}

impl Default for WindowDetector {
    fn default() -> Self {
        Self::new()
    }
}

impl WindowDetector {
    pub fn new() -> Self {
        Self {
            surfaces: Vec::new(),
            last_poll: Instant::now() - Duration::from_secs(1),
        }
    }

    pub fn poll(&mut self) {
        if self.last_poll.elapsed() >= Duration::from_millis(500) {
            self.refresh();
            self.last_poll = Instant::now();
        }
    }

    /// `find_landing_surface` — highest window top the pet can land on.
    pub fn find_landing_surface(
        &self,
        pet_cx: i32,
        pet_bottom: i32,
        pet_width: i32,
        floor_y: i32,
    ) -> i32 {
        let half_w = pet_width / 2;
        let pet_left = pet_cx - half_w;
        let pet_right = pet_cx + half_w;
        let mut best_y = floor_y;
        for (wl, wt, wr, _wb) in &self.surfaces {
            if *wt <= floor_y
                && *wt >= pet_bottom - 5
                && !(pet_right < *wl || pet_left > *wr)
                && *wt < best_y
            {
                best_y = *wt;
            }
        }
        best_y
    }

    #[cfg(windows)]
    fn refresh(&mut self) {
        use windows_sys::Win32::Foundation::{HWND, LPARAM, RECT};
        use windows_sys::Win32::UI::WindowsAndMessaging::{
            EnumWindows, GetWindowRect, GetWindowTextW, IsIconic, IsWindowVisible,
        };

        unsafe extern "system" fn callback(hwnd: HWND, lparam: LPARAM) -> i32 {
            let results = &mut *(lparam as *mut Vec<(i32, i32, i32, i32)>);
            if IsWindowVisible(hwnd) == 0 || IsIconic(hwnd) != 0 {
                return 1;
            }
            let mut buffer = [0u16; 256];
            let length = GetWindowTextW(hwnd, buffer.as_mut_ptr(), buffer.len() as i32);
            if length <= 0 {
                return 1;
            }
            let title = String::from_utf16_lossy(&buffer[..length as usize])
                .trim()
                .to_lowercase();
            if title.is_empty() {
                return 1;
            }
            for skip in SKIP_TITLES {
                if title.contains(&skip.to_lowercase()) {
                    return 1;
                }
            }
            let mut rect = RECT {
                left: 0,
                top: 0,
                right: 0,
                bottom: 0,
            };
            if GetWindowRect(hwnd, &mut rect) != 0 {
                let width = rect.right - rect.left;
                let height = rect.bottom - rect.top;
                if width > 100 && height > 60 {
                    results.push((rect.left, rect.top, rect.right, rect.bottom));
                }
            }
            1
        }

        let mut results: Vec<(i32, i32, i32, i32)> = Vec::new();
        unsafe {
            EnumWindows(Some(callback), &mut results as *mut _ as LPARAM);
        }
        self.surfaces = results;
    }

    #[cfg(not(windows))]
    fn refresh(&mut self) {
        self.surfaces.clear();
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn landing_surface_prefers_highest_overlapping_window() {
        let mut detector = WindowDetector::new();
        detector.surfaces = vec![
            (0, 800, 800, 900),     // overlaps, top 800
            (0, 750, 800, 900),     // overlaps, higher top 750
            (2000, 700, 2400, 900), // no horizontal overlap
        ];
        // Pet bottom at 700, floor 1000 -> highest window top below the pet is 750.
        assert_eq!(detector.find_landing_surface(400, 700, 200, 1000), 750);
    }

    #[test]
    fn landing_surface_falls_back_to_floor() {
        let mut detector = WindowDetector::new();
        detector.surfaces = vec![(0, 400, 800, 900)];
        // Window top (400) is above the pet bottom (500) -> the pet already passed it.
        assert_eq!(detector.find_landing_surface(400, 500, 200, 1000), 1000);
    }
}
