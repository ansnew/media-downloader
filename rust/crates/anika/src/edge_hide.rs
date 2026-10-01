//! Pure edge-hide rules — a direct port of `anika/app/edge_hide.py`.

/// Return sprite left, top, right, bottom in screen coordinates.
pub fn sprite_screen_bounds(
    window_x: f32,
    window_y: f32,
    window_w: f32,
    window_h: f32,
    char_w: f32,
    char_h: f32,
) -> (f32, f32, f32, f32) {
    let cx = window_w / 2.0;
    let cy = window_h - (char_h / 2.0) - 10.0;
    (
        window_x + cx - (char_w / 2.0),
        window_y + cy - (char_h / 2.0),
        window_x + cx + (char_w / 2.0),
        window_y + cy + (char_h / 2.0),
    )
}

/// `(left_off, right_off, top_off, bottom_off)`.
#[allow(clippy::too_many_arguments)]
pub fn sprite_offscreen_amounts(
    sl: f32,
    st: f32,
    sr: f32,
    sb: f32,
    wl: f32,
    wt: f32,
    wr: f32,
    wb: f32,
) -> (f32, f32, f32, f32) {
    (
        (wl - sl).max(0.0),
        (sr - wr).max(0.0),
        (wt - st).max(0.0),
        (sb - wb).max(0.0),
    )
}

pub fn hide_threshold_px(sprite_h: f32, frac: f32) -> i32 {
    let frac = frac.clamp(0.75, 0.95);
    (sprite_h * frac) as i32
}

/// Which screen edge the cursor crossed (never bottom/taskbar).
pub fn pointer_exit_side(
    px: f32,
    py: f32,
    wl: f32,
    wt: f32,
    wr: f32,
    wb: f32,
) -> Option<&'static str> {
    let _ = wb;
    if px < wl {
        return Some("left");
    }
    if px > wr {
        return Some("right");
    }
    if py < wt {
        return Some("top");
    }
    None
}

/// Outcome of a drag-drop classification.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum EdgeHide {
    HideLeft,
    HideRight,
    HideTop,
    Taskbar,
}

#[allow(clippy::too_many_arguments)]
pub fn classify_edge_hide(
    edge_hide_enabled: bool,
    cursor_offscreen: bool,
    exit_side: Option<&str>,
    dist_moved: f32,
    min_drag_px: f32,
    left_off: f32,
    right_off: f32,
    top_off: f32,
    threshold_px: i32,
    at_taskbar: bool,
) -> Option<EdgeHide> {
    if !edge_hide_enabled {
        return if at_taskbar {
            Some(EdgeHide::Taskbar)
        } else {
            None
        };
    }
    let exit_side = exit_side.filter(|side| matches!(*side, "left" | "right" | "top"));
    let Some(exit_side) = exit_side else {
        return if at_taskbar {
            Some(EdgeHide::Taskbar)
        } else {
            None
        };
    };
    if !cursor_offscreen {
        return if at_taskbar {
            Some(EdgeHide::Taskbar)
        } else {
            None
        };
    }
    if dist_moved < min_drag_px {
        return None;
    }
    let threshold = threshold_px as f32;
    match exit_side {
        "left" if left_off >= threshold => Some(EdgeHide::HideLeft),
        "right" if right_off >= threshold => Some(EdgeHide::HideRight),
        "top" if top_off >= threshold => Some(EdgeHide::HideTop),
        _ if at_taskbar => Some(EdgeHide::Taskbar),
        _ => None,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn screen_bounds_centers_sprite() {
        let (sl, st, sr, sb) = sprite_screen_bounds(100.0, 50.0, 200.0, 300.0, 100.0, 100.0);
        // cx = 100, cy = 300 - 50 - 10 = 240
        assert_eq!((sl, st, sr, sb), (150.0, 240.0, 250.0, 340.0));
    }

    #[test]
    fn offscreen_amounts_are_non_negative() {
        // Sprite fully inside the work area -> no overflow.
        let (l, r, t, b) = sprite_offscreen_amounts(10.0, 10.0, 90.0, 90.0, 0.0, 0.0, 100.0, 100.0);
        assert_eq!((l, r, t, b), (0.0, 0.0, 0.0, 0.0));
        // Sprite pushed past the left/top edges.
        let (l, r, t, b) =
            sprite_offscreen_amounts(-30.0, -20.0, 50.0, 50.0, 0.0, 0.0, 100.0, 100.0);
        assert_eq!((l, t), (30.0, 20.0));
        assert_eq!((r, b), (0.0, 0.0));
    }

    #[test]
    fn hide_threshold_is_clamped() {
        assert_eq!(hide_threshold_px(220.0, 0.85), 187);
        // Below 0.75 clamps up, above 0.95 clamps down.
        assert_eq!(hide_threshold_px(220.0, 0.10), 165);
        assert_eq!(hide_threshold_px(220.0, 0.99), 209);
    }

    #[test]
    fn pointer_exit_side_never_bottom() {
        assert_eq!(
            pointer_exit_side(-1.0, 50.0, 0.0, 0.0, 100.0, 100.0),
            Some("left")
        );
        assert_eq!(
            pointer_exit_side(101.0, 50.0, 0.0, 0.0, 100.0, 100.0),
            Some("right")
        );
        assert_eq!(
            pointer_exit_side(50.0, -1.0, 0.0, 0.0, 100.0, 100.0),
            Some("top")
        );
        assert_eq!(pointer_exit_side(50.0, 101.0, 0.0, 0.0, 100.0, 100.0), None);
    }

    #[test]
    fn disabled_edge_hide_only_allows_taskbar() {
        assert_eq!(
            classify_edge_hide(
                false,
                true,
                Some("left"),
                200.0,
                80.0,
                200.0,
                0.0,
                0.0,
                150,
                false
            ),
            None
        );
        assert_eq!(
            classify_edge_hide(false, false, None, 0.0, 80.0, 0.0, 0.0, 0.0, 150, true),
            Some(EdgeHide::Taskbar)
        );
    }

    #[test]
    fn hides_only_when_sprite_follows_past_edge() {
        // Cursor off the left edge, sprite mostly off -> hide left.
        assert_eq!(
            classify_edge_hide(
                true,
                true,
                Some("left"),
                200.0,
                80.0,
                200.0,
                0.0,
                0.0,
                150,
                false
            ),
            Some(EdgeHide::HideLeft)
        );
        // Not enough distance moved -> nothing.
        assert_eq!(
            classify_edge_hide(
                true,
                true,
                Some("left"),
                10.0,
                80.0,
                200.0,
                0.0,
                0.0,
                150,
                false
            ),
            None
        );
        // Sprite did not follow the cursor -> nothing.
        assert_eq!(
            classify_edge_hide(
                true,
                true,
                Some("left"),
                200.0,
                80.0,
                20.0,
                0.0,
                0.0,
                150,
                false
            ),
            None
        );
        // At the taskbar wins when the edge check fails.
        assert_eq!(
            classify_edge_hide(
                true,
                true,
                Some("left"),
                200.0,
                80.0,
                20.0,
                0.0,
                0.0,
                150,
                true
            ),
            Some(EdgeHide::Taskbar)
        );
    }
}
