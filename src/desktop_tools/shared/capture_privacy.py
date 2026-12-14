"""Keep the app's own windows out of screen captures.

Windows 10 2004+ honors SetWindowDisplayAffinity(WDA_EXCLUDEFROMCAPTURE)
in every capture path this app uses — GDI BitBlt (PIL ImageGrab.grab),
ffmpeg gdigrab, and ddagrab (Desktop Duplication). Excluded windows stay
visible on the real screen; they simply never appear in captured pixels.

Shared module on purpose: it touches only ctypes and Tk widget geometry.
"""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import sys

WDA_EXCLUDEFROMCAPTURE = 0x00000011
WDA_NONE = 0x00000000
GA_ROOT = 2

# Safe non-erasing RedrawWindow flags for Tk 8.6/9.0 on Windows:
# - RDW_INVALIDATE (0x0001): invalidate the outer TkTopLevel wrapper
# - RDW_ALLCHILDREN (0x0080): also invalidate all TkChild descendants (required
#   because TkTopLevel sets WS_CLIPCHILDREN, which otherwise clips children out
#   of a plain InvalidateRect on the parent HWND)
# - RDW_FRAME (0x0400): repaint the non-client frame and native HMENU menubar
# NEVER pass RDW_ERASE (0x0004) or RDW_UPDATENOW (0x0100): Tk paints
# asynchronously via Tcl idle callbacks, so synchronous erase+validate leaves
# the HWND blank white.
RDW_INVALIDATE = 0x0001
RDW_ALLCHILDREN = 0x0080
RDW_FRAME = 0x0400
SAFE_TK_REDRAW_FLAGS = RDW_INVALIDATE | RDW_ALLCHILDREN | RDW_FRAME


def _user32():
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        u32 = ctypes.windll.user32
        if not getattr(u32, "_md_privacy_typed", False):
            u32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
            u32.GetAncestor.restype = wintypes.HWND
            u32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
            u32.SetWindowDisplayAffinity.restype = wintypes.BOOL
            u32.RedrawWindow.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.HRGN, wintypes.UINT]
            u32.RedrawWindow.restype = wintypes.BOOL
            u32.InvalidateRect.argtypes = [wintypes.HWND, ctypes.c_void_p, wintypes.BOOL]
            u32.InvalidateRect.restype = wintypes.BOOL
            u32.DrawMenuBar.argtypes = [wintypes.HWND]
            u32.DrawMenuBar.restype = wintypes.BOOL
            u32.GetMenu.argtypes = [wintypes.HWND]
            u32.GetMenu.restype = wintypes.HMENU
            u32.IsWindowVisible.argtypes = [wintypes.HWND]
            u32.IsWindowVisible.restype = wintypes.BOOL
            u32.IsIconic.argtypes = [wintypes.HWND]
            u32.IsIconic.restype = wintypes.BOOL
            u32.SetWindowPos.argtypes = [
                wintypes.HWND, wintypes.HWND,
                ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                wintypes.UINT,
            ]
            u32.SetWindowPos.restype = wintypes.BOOL
            u32._md_privacy_typed = True
        return u32
    except Exception:
        return None


def _root_hwnd(widget) -> int | None:
    """HWND of the native top-level window behind a Tk widget."""
    try:
        hwnd = int(widget.winfo_id())
    except Exception:
        return None
    user32 = _user32()
    if user32 is None:
        return None
    try:
        return user32.GetAncestor(hwnd, GA_ROOT) or hwnd
    except Exception:
        return hwnd


def set_widget_capture_exclusion(widget, exclude: bool) -> bool:
    """Toggle capture exclusion for one Tk window. True when applied."""
    user32 = _user32()
    if user32 is None or widget is None:
        return False
    hwnd = _root_hwnd(widget)
    if not hwnd:
        return False
    try:
        affinity = WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE
        return bool(user32.SetWindowDisplayAffinity(hwnd, affinity))
    except Exception:
        return False


def _walk_windows(widget):
    """Yield this window and every descendant Tk/Toplevel window."""
    try:
        yield widget
        for child in widget.winfo_children():
            yield from _walk_windows(child)
    except Exception:
        return


def force_window_repaint(widget) -> None:
    """Safely ask Windows + Tk to repaint a window, its child widgets, and its menubar.

    TkTopLevel on Windows sets WS_CLIPCHILDREN, so calling InvalidateRect on
    the outer wrapper HWND alone skips every TkChild widget AND skips the
    non-client native HMENU menubar. Passing RDW_INVALIDATE | RDW_ALLCHILDREN |
    RDW_FRAME (without RDW_ERASE or RDW_UPDATENOW) plus DrawMenuBar invalidates
    every child widget and the menubar without erasing the surface to white.
    """
    if widget is None:
        return
    try:
        if not widget.winfo_exists():
            return
        if hasattr(widget, "state") and str(widget.state()) in {"withdrawn", "iconic"}:
            return
    except Exception:
        return
    user32 = _user32()
    if user32 is not None:
        hwnd = _root_hwnd(widget)
        if hwnd:
            try:
                if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
                    return
                user32.RedrawWindow(hwnd, None, None, SAFE_TK_REDRAW_FLAGS)
                if user32.GetMenu(hwnd):
                    user32.DrawMenuBar(hwnd)
            except Exception as _exc:
                log_swallowed("capture_privacy.force_window_repaint", _exc)
    try:
        if widget.winfo_exists():
            widget.update_idletasks()
    except Exception as _exc:
        log_swallowed("capture_privacy.force_window_repaint.idletasks", _exc)


def set_app_windows_capture_exclusion(root_widget, exclude: bool) -> list:
    """Apply capture exclusion to an app root and all its child windows.

    Returns the list of windows that actually changed state, so a caller
    can restore exactly what it touched.
    """
    import tkinter as tk

    changed: list = []
    if root_widget is None:
        return changed
    for window in _walk_windows(root_widget):
        if isinstance(window, (tk.Tk, tk.Toplevel)):
            if set_widget_capture_exclusion(window, exclude):
                changed.append(window)
    return changed
