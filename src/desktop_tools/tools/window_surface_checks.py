"""Regression checks for Tk/Windows DWM white-screen prevention and surface recovery."""

from __future__ import annotations

import ctypes
import sys
import threading
import time
import tkinter as tk
from ctypes import wintypes
from pathlib import Path


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_msix_startup_detection_safe() -> None:
    from desktop_tools.shared.window_surface_guard import is_msix_startup_task_launch

    launched = is_msix_startup_task_launch()
    if launched is not False:
        raise SystemExit(f"Expected False outside MSIX StartupTask, got {launched!r}")
    print("OK window_surface: is_msix_startup_task_launch() safe outside MSIX")


def check_system_watcher_broadcasts() -> None:
    if sys.platform != "win32":
        print("SKIP window_surface: system watcher is Windows-only")
        return

    from desktop_tools.shared.window_surface_guard import (
        PBT_APMRESUMEAUTOMATIC,
        WM_DISPLAYCHANGE,
        WM_DWMCOMPOSITIONCHANGED,
        WM_POWERBROADCAST,
        WindowsSurfaceEventWatcher,
    )

    events: list[str] = []
    required = {
        "WM_DISPLAYCHANGE",
        f"WM_POWERBROADCAST:{PBT_APMRESUMEAUTOMATIC}",
        "WM_DWMCOMPOSITIONCHANGED",
    }
    got_all = threading.Event()

    def _on_event(reason: str) -> None:
        events.append(reason)
        if required.issubset(events):
            got_all.set()

    watcher = WindowsSurfaceEventWatcher(_on_event)
    try:
        started = watcher.start(wait_timeout=2.0)
        if not started or not watcher.hwnd:
            raise SystemExit("WindowsSurfaceEventWatcher failed to create hidden HWND")

        user32 = ctypes.windll.user32
        user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
        user32.PostMessageW.restype = wintypes.BOOL
        user32.PostMessageW(watcher.hwnd, WM_DISPLAYCHANGE, 32, (1080 << 16) | 1920)
        user32.PostMessageW(watcher.hwnd, WM_POWERBROADCAST, PBT_APMRESUMEAUTOMATIC, 0)
        user32.PostMessageW(watcher.hwnd, WM_DWMCOMPOSITIONCHANGED, 0, 0)

        if not got_all.wait(timeout=2.0):
            raise SystemExit(f"Expected 3 watcher surface events, received: {events}")
        print(f"OK window_surface: system watcher dispatched {events}")
    finally:
        watcher.stop()
        if watcher.is_running:
            raise SystemExit("WindowsSurfaceEventWatcher did not stop cleanly")


def check_blank_surface_repaint_recovery() -> None:
    """Verify force_window_repaint recovers BOTH menubar and child widgets from a blanked white surface."""
    if sys.platform != "win32":
        print("SKIP window_surface: live surface repaint check is Windows-only")
        return

    from desktop_tools.shared.capture_privacy import force_window_repaint
    from desktop_tools.shared.window_surface_guard import WindowSurfaceGuardian, inspect_window_surface

    user32 = ctypes.windll.user32
    gdi32 = ctypes.windll.gdi32

    root = tk.Tk()
    root.withdraw()
    guardian = None
    try:
        root.title("Surface Repaint Probe")
        root.geometry("420x320+120+120")
        root.configure(bg="#ffffff")

        menubar = tk.Menu(root)
        root.config(menu=menubar)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="Open")
        menubar.add_cascade(label="File", menu=file_menu)

        panel = tk.Frame(root, bg="#2196F3")
        panel.pack(fill="both", expand=True, padx=16, pady=16)
        tk.Label(panel, text="PROBE", bg="#2196F3", fg="white", font=("Segoe UI", 20)).pack(expand=True)

        healed = []
        guardian = WindowSurfaceGuardian(
            root,
            on_desync_heal=lambda: healed.append("healed"),
            enable_system_watcher=False,
            watchdog_interval_ms=250,
        )
        guardian.start()

        root.deiconify()
        root.attributes("-topmost", True)
        root.lift()
        root.update()
        time.sleep(0.2)
        root.update()

        info = inspect_window_surface(root)
        if not info["is_visible"] or info["visible_child_count"] < 2 or info["desynced"]:
            raise SystemExit(f"Unexpected initial surface state: {info}")
        hwnd = info["hwnd"]

        # Blank client + menubar directly on the window DC (simulating DWM white surface)
        rect = wintypes.RECT()
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        w = max(1, rect.right - rect.left)
        h = max(1, rect.bottom - rect.top)
        wdc = user32.GetWindowDC(hwnd)
        old_brush = gdi32.SelectObject(wdc, gdi32.GetStockObject(0))  # WHITE_BRUSH
        gdi32.PatBlt(wdc, 8, 31, max(1, w - 16), max(1, h - 39), 0x00F00021)
        gdi32.SelectObject(wdc, old_brush)
        user32.ReleaseDC(hwnd, wdc)
        user32.ValidateRect(hwnd, None)

        def _sample_surface():
            hdc_scr = user32.GetDC(0)
            hdc_mem = gdi32.CreateCompatibleDC(hdc_scr)
            hbmp = gdi32.CreateCompatibleBitmap(hdc_scr, 55, 22)
            old_bmp = gdi32.SelectObject(hdc_mem, hbmp)
            gdi32.BitBlt(hdc_mem, 0, 0, 55, 22, hdc_scr, rect.left + 8, rect.top + 31, 0x00CC0020)
            dark_menu_px = 0
            for yy in range(22):
                for xx in range(55):
                    col = gdi32.GetPixel(hdc_mem, xx, yy)
                    if (col & 0xFF) < 180 or ((col >> 8) & 0xFF) < 180 or ((col >> 16) & 0xFF) < 180:
                        dark_menu_px += 1
            gdi32.SelectObject(hdc_mem, old_bmp)
            gdi32.DeleteObject(hbmp)
            gdi32.DeleteDC(hdc_mem)
            mid_col = gdi32.GetPixel(hdc_scr, (rect.left + rect.right) // 2, (rect.top + rect.bottom) // 2)
            user32.ReleaseDC(0, hdc_scr)
            mid_rgb = (mid_col & 0xFF, (mid_col >> 8) & 0xFF, (mid_col >> 16) & 0xFF)
            return dark_menu_px, mid_rgb

        force_window_repaint(root)
        root.update()
        time.sleep(0.2)
        root.update()

        menu_dark, mid_rgb = _sample_surface()
        # Headless CI sessions may return black/unchanged screen grabs; skip pixel assertion only if grab is dead.
        if mid_rgb == (0, 0, 0) and menu_dark == 0:
            print("SKIP window_surface: headless desktop grab unavailable")
            return
        if mid_rgb != (33, 150, 243):
            raise SystemExit(f"Client area failed to recover after force_window_repaint: mid={mid_rgb}")
        if menu_dark <= 0:
            raise SystemExit(f"Menubar failed to recover after force_window_repaint: menu_dark={menu_dark}")
        print(f"OK window_surface: blanked surface recovered (menu_dark={menu_dark}, mid={mid_rgb})")

        # Verify iconic -> withdraw -> inspect detects hybrid iconic/offscreen, then deiconify+state('normal') recovers cleanly.
        root.iconify()
        root.update()
        time.sleep(0.1)
        root.withdraw()
        root.update()
        hidden_info = inspect_window_surface(root)
        if hidden_info["is_visible"]:
            raise SystemExit(f"Window should be hidden after withdraw: {hidden_info}")
        root.deiconify()
        if root.state() != "normal" or hidden_info["is_iconic"]:
            root.state("normal")
        force_window_repaint(root)
        root.update()
        time.sleep(0.15)
        root.update()
        restored_info = inspect_window_surface(root)
        if not restored_info["is_visible"] or restored_info["is_iconic"] or restored_info["offscreen"] or restored_info["desynced"]:
            raise SystemExit(f"Window did not restore cleanly after iconic+withdraw: {restored_info}")
        print("OK window_surface: iconic -> withdraw -> deiconify recovery verified")
    finally:
        if guardian is not None:
            guardian.stop()
        try:
            root.destroy()
        except Exception as _exc:
            from desktop_tools.shared.crash_report import log_swallowed

            log_swallowed("window_surface_checks.check_blank_surface_repaint_recovery", _exc)


def check_icon_photo_multi_root() -> None:
    """Verify apply_window_icon works cleanly across recreated Tk interpreters."""
    from desktop_tools.shared.resources import apply_window_icon, refresh_win32_window_icon

    for _ in range(2):
        root = tk.Tk()
        root.withdraw()
        try:
            ico = apply_window_icon(root)
            refresh_win32_window_icon(root, ico)
            root.update_idletasks()
        finally:
            root.destroy()
    print("OK window_surface: apply_window_icon multi-root PhotoImage cache safe")


def main() -> None:
    _ensure_src_on_path()
    check_msix_startup_detection_safe()
    check_system_watcher_broadcasts()
    check_blank_surface_repaint_recovery()
    check_icon_photo_multi_root()
    print("Window surface checks passed.")


if __name__ == "__main__":
    main()
