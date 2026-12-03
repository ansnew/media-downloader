"""Checks for capture exclusion of app windows (capture_privacy helper)."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

import tkinter as tk

WDA_EXCLUDEFROMCAPTURE = 0x00000011


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def _read_affinity(hwnd: int) -> int | None:
    value = ctypes.c_uint(0)
    if ctypes.windll.user32.GetWindowDisplayAffinity(hwnd, ctypes.byref(value)):
        return value.value
    return None


def check_affinity_round_trip() -> None:
    from desktop_tools.shared.capture_privacy import (
        set_app_windows_capture_exclusion,
        set_widget_capture_exclusion,
    )

    root = tk.Tk()
    root.withdraw()
    try:
        child = tk.Toplevel(root)
        child.withdraw()
        if not sys.platform == "win32":
            print("SKIP capture_privacy: windows-only")
            return

        changed = set_app_windows_capture_exclusion(root, True)
        names = {w.__class__.__name__ for w in changed}
        for window in (root, child):
            hwnd = int(window.frame(), 16) if hasattr(window, "frame") else window.winfo_id()
            affinity = _read_affinity(hwnd)
            if affinity != WDA_EXCLUDEFROMCAPTURE:
                raise SystemExit(f"{window.__class__.__name__} affinity is {affinity}, expected WDA_EXCLUDEFROMCAPTURE")
        if "Toplevel" not in names and "Tk" not in names:
            raise SystemExit(f"Recursive walk missed windows: {changed}")

        set_app_windows_capture_exclusion(root, False)
        for window in (root, child):
            hwnd = int(window.frame(), 16) if hasattr(window, "frame") else window.winfo_id()
            if _read_affinity(hwnd) not in (0, None):
                raise SystemExit("Affinity was not restored")
        print("OK capture_privacy: affinity set, walk, and restore (read-back verified)")

        # Single-widget API still works standalone.
        if not set_widget_capture_exclusion(root, True):
            raise SystemExit("set_widget_capture_exclusion returned False")
        set_widget_capture_exclusion(root, False)
        print("OK capture_privacy: single-window toggle")
    finally:
        root.destroy()


def check_real_grab_excludes_window() -> None:
    """Place a colored topmost window, grab with exclusion on/off, sample the pixel."""
    import time

    import ctypes
    from ctypes import wintypes
    from PIL import ImageGrab

    from desktop_tools.shared.capture_privacy import set_widget_capture_exclusion

    root = tk.Tk()
    root.withdraw()
    try:
        probe = tk.Toplevel(root)
        probe.configure(bg="#0AFF21")
        probe.geometry("120x80+120+120")
        probe.overrideredirect(True)
        probe.attributes("-topmost", True)
        probe.update_idletasks()
        probe.deiconify()
        probe.lift()
        probe.update()
        time.sleep(0.3)

        # Physical-pixel rect of the window (DPI scaling independent).
        user32 = ctypes.windll.user32
        user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
        user32.GetWindowRect.restype = wintypes.BOOL
        hwnd = user32.GetAncestor(probe.winfo_id(), 2)
        rect = wintypes.RECT()
        if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            raise SystemExit("Could not read probe window rect")
        bbox = (rect.left + 10, rect.top + 10, rect.left + 30, rect.top + 30)

        def pixel_at(grab, x, y):
            return grab.convert("RGB").getpixel((x, y))[:3]

        # Restored first: the grab must show the window (sanity baseline).
        try:
            grab_restored = ImageGrab.grab(bbox=bbox)
        except OSError as exc:
            print(f"SKIP capture_privacy: live screen grab unavailable ({exc})")
            return
        restored_color = pixel_at(grab_restored, 5, 5)

        # Excluded: the grab must not contain the window's background color.
        set_widget_capture_exclusion(probe, True)
        probe.update()
        time.sleep(0.3)
        try:
            grab_excluded = ImageGrab.grab(bbox=bbox)
        except OSError as exc:
            print(f"SKIP capture_privacy: live screen grab unavailable ({exc})")
            return
        excluded_color = pixel_at(grab_excluded, 5, 5)

        if restored_color != (10, 255, 33):
            raise SystemExit(f"Probe window not visible in baseline grab: {restored_color}")
        if excluded_color == (10, 255, 33):
            raise SystemExit("Excluded window still appeared in the grab")
        print(f"OK capture_privacy: live grab shows when normal ({restored_color}) and excludes when set ({excluded_color})")
    finally:
        root.destroy()


def main() -> None:
    _ensure_src_on_path()
    if sys.platform != "win32":
        print("SKIP capture_privacy checks: windows-only")
        return
    check_affinity_round_trip()
    check_real_grab_excludes_window()
    print("Capture privacy checks passed.")


if __name__ == "__main__":
    main()
