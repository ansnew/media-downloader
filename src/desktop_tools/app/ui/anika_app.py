"""Launch the Anika desktop assistant in an isolated subprocess."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import os
import subprocess
import sys
from pathlib import Path

_ANIKA_PROCESS: subprocess.Popen | None = None
_ANIKA_ALERT_WINDOW = None
_ANIKA_EXE_NAMES = ("Anika.exe", "Anika", "anika.exe")


def _is_frozen() -> bool:
    if getattr(sys, "frozen", False) or globals().get("__compiled__") is not None:
        return True
    if sys.platform == "win32":
        executable_name = Path(sys.executable).name.lower()
        return executable_name.endswith(".exe") and executable_name not in {"python.exe", "pythonw.exe"}
    return False


def _bundle_root() -> Path | None:
    try:
        from desktop_tools.shared.resources import get_project_root

        return get_project_root()
    except Exception:
        return None


def _resolve_anika_dir() -> Path:
    """Locate the anika package directory in development or packaged layouts."""
    candidates: list[Path] = [
        Path(__file__).resolve().parents[2] / "anika",
    ]
    bundle_root = _bundle_root()
    if bundle_root is not None:
        candidates.extend(
            [
                bundle_root / "desktop_tools" / "anika",
                bundle_root / "anika",
                bundle_root / "src" / "desktop_tools" / "anika",
            ]
        )

    for candidate in candidates:
        if (candidate / "main.py").is_file():
            return candidate
    return candidates[0]


def _find_packaged_anika_exe() -> Path | None:
    """Return Anika.exe shipped beside the hub binary in packaged Windows builds."""
    if not _is_frozen():
        return None

    search_roots: list[Path] = []
    if getattr(sys, "executable", None):
        search_roots.append(Path(sys.executable).resolve().parent)

    seen: set[Path] = set()
    for root in search_roots:
        if root in seen:
            continue
        seen.add(root)
        for name in _ANIKA_EXE_NAMES:
            candidate = root / name
            if candidate.is_file():
                return candidate
    return None


def _launch_command(anika_dir: Path) -> list[str]:
    if sys.platform == "win32":
        packaged_exe = _find_packaged_anika_exe()
        if packaged_exe is not None:
            return [str(packaged_exe)]
    if _is_frozen():
        raise FileNotFoundError(
            "Anika assistant executable was not found in this packaged build. "
            "Rebuild the installer so Anika.exe is included beside Media-Downloader.exe."
        )

    main_script = anika_dir / "main.py"
    if not main_script.is_file():
        raise FileNotFoundError(f"Anika entry script not found: {main_script}")
    return [sys.executable, "-u", str(main_script)]


def _animate_alert_in(dialog, *, duration_ms: int = 180, steps: int = 9) -> None:
    """Smoothly fade the SweetAlert-style dialog in without triggering OS sounds."""
    try:
        delay = max(15, duration_ms // steps)

        def _step(index: int) -> None:
            if not dialog.winfo_exists():
                return
            alpha = min(1.0, index / steps)
            try:
                dialog.attributes("-alpha", alpha)
            except Exception:
                return
            if index < steps:
                dialog.after(delay, lambda: _step(index + 1))

        _step(1)
    except Exception:
        try:
            dialog.attributes("-alpha", 1.0)
        except Exception as _exc:
            log_swallowed("anika_app._animate_alert_in", _exc)


def _show_message(parent, title: str, message: str, *, kind: str = "info") -> None:
    """Show a silent, SweetAlert-style card matching the main GUI theme."""
    global _ANIKA_ALERT_WINDOW
    if parent is None:
        return
    try:
        import tkinter as tk
        from desktop_tools.shared.resources import apply_window_icon

        if _ANIKA_ALERT_WINDOW is not None:
            try:
                if _ANIKA_ALERT_WINDOW.winfo_exists():
                    _ANIKA_ALERT_WINDOW.destroy()
            except Exception as _exc:
                log_swallowed("anika_app._show_message", _exc)
            _ANIKA_ALERT_WINDOW = None

        is_error = kind == "error"
        accent = "#F44336" if is_error else "#2196F3"
        accent_hover = "#D32F2F" if is_error else "#1976D2"
        badge_bg = "#FFEBEE" if is_error else "#E3F2FD"
        badge_ring = "#FFCDD2" if is_error else "#BBDEFB"
        badge_glyph = "✕" if is_error else "✓"

        dialog = tk.Toplevel(parent)
        _ANIKA_ALERT_WINDOW = dialog
        dialog.title(title)
        dialog.configure(bg="#ffffff")
        dialog.resizable(False, False)
        dialog.overrideredirect(True)
        dialog.attributes("-topmost", True)
        try:
            dialog.attributes("-alpha", 0.0)
        except Exception as _exc:
            log_swallowed("anika_app._show_message", _exc)
        try:
            apply_window_icon(dialog, app_id="needyamin.media_downloader")
        except Exception as _exc:
            log_swallowed("anika_app._show_message", _exc)

        def _close(_event=None) -> None:
            global _ANIKA_ALERT_WINDOW
            if _ANIKA_ALERT_WINDOW is dialog:
                _ANIKA_ALERT_WINDOW = None
            try:
                dialog.destroy()
            except Exception as _exc:
                log_swallowed("anika_app._show_message._close", _exc)

        card = tk.Frame(
            dialog,
            bg="#ffffff",
            highlightbackground="#e0e0e0",
            highlightcolor="#e0e0e0",
            highlightthickness=1,
            bd=0,
        )
        card.pack(fill="both", expand=True)

        tk.Frame(card, bg=accent, height=4).pack(fill="x")

        body = tk.Frame(card, bg="#ffffff", padx=28, pady=22)
        body.pack(fill="both", expand=True)

        icon_canvas = tk.Canvas(body, width=64, height=64, bg="#ffffff", highlightthickness=0, bd=0)
        icon_canvas.pack(pady=(0, 12))
        icon_canvas.create_oval(4, 4, 60, 60, fill=badge_bg, outline=badge_ring, width=2)
        icon_canvas.create_text(32, 32, text=badge_glyph, fill=accent, font=("Segoe UI", 24, "bold"))

        tk.Label(
            body,
            text=title,
            font=("Segoe UI", 14, "bold"),
            bg="#ffffff",
            fg="#333333",
            justify="center",
        ).pack(pady=(0, 8))

        tk.Label(
            body,
            text=message,
            font=("Segoe UI", 10),
            bg="#ffffff",
            fg="#757575",
            justify="center",
            wraplength=320,
        ).pack(pady=(0, 20))

        ok_btn = tk.Button(
            body,
            text="OK" if is_error else "Got it",
            command=_close,
            font=("Segoe UI", 10, "bold"),
            bg=accent,
            fg="#ffffff",
            activebackground=accent_hover,
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=28,
            pady=8,
            highlightthickness=0,
        )
        ok_btn.pack()
        ok_btn.bind("<Enter>", lambda _e: ok_btn.configure(bg=accent_hover))
        ok_btn.bind("<Leave>", lambda _e: ok_btn.configure(bg=accent))

        dialog.bind("<Escape>", _close)
        dialog.bind("<Return>", _close)
        dialog.protocol("WM_DELETE_WINDOW", _close)

        parent.update_idletasks()
        dialog.update_idletasks()
        dw = max(dialog.winfo_reqwidth(), 340)
        dh = max(dialog.winfo_reqheight(), 200)
        try:
            if parent.winfo_exists() and parent.winfo_viewable():
                px = parent.winfo_rootx()
                py = parent.winfo_rooty()
                pw = parent.winfo_width() or parent.winfo_reqwidth()
                ph = parent.winfo_height() or parent.winfo_reqheight()
                x = px + (pw - dw) // 2
                y = py + (ph - dh) // 2
            else:
                x = (dialog.winfo_screenwidth() - dw) // 2
                y = (dialog.winfo_screenheight() - dh) // 2
        except Exception:
            x = (dialog.winfo_screenwidth() - dw) // 2
            y = (dialog.winfo_screenheight() - dh) // 2
        dialog.geometry(f"{dw}x{dh}+{int(x)}+{int(y)}")
        dialog.after(15, lambda: _animate_alert_in(dialog))
    except Exception as _exc:
        log_swallowed("anika_app._show_message", _exc)


def _bring_process_to_front(pid: int) -> bool:
    """Try to focus any top-level window owned by the Anika process."""
    if sys.platform != "win32" or pid <= 0:
        return False

    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def callback(hwnd, _lparam):
            window_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(window_pid))
            if int(window_pid.value) != pid:
                return True
            if not user32.IsWindowVisible(hwnd):
                return True
            found.append(int(hwnd))
            return True

        user32.EnumWindows(callback, 0)
        if not found:
            return False

        hwnd = found[-1]
        user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def _active_anika_process() -> subprocess.Popen | None:
    global _ANIKA_PROCESS
    proc = _ANIKA_PROCESS
    if proc is None:
        return None
    if proc.poll() is not None:
        _ANIKA_PROCESS = None
        return None
    return proc


def _verify_anika_started(parent, proc: subprocess.Popen) -> None:
    """If Anika exits immediately, show the subprocess error to the user."""
    if proc.poll() is not None:
        detail = ""
        if proc.stderr is not None:
            try:
                detail = proc.stderr.read().decode("utf-8", errors="replace").strip()
            except Exception:
                detail = ""
        message = "Anika closed right after launch."
        if detail:
            message = f"{message}\n\n{detail[:1200]}"
        _show_message(parent, "Anika Error", message, kind="error")
        return

    _bring_process_to_front(proc.pid)
    _show_message(
        parent,
        "Anika",
        "Anika is running.\n\n"
        "She will roam around your screen and peek out to play hide-and-seek.",
    )


def open_anika(parent=None) -> str:
    """Start Anika in a separate process (avoids `app` package name clashes with desktop_tools.app).

    Returns:
        ``started`` — new process launched
        ``already_running`` — existing Anika process was focused
        ``failed`` — launch failed after verification
    """
    global _ANIKA_PROCESS

    if sys.platform != "win32":
        _show_message(
            parent,
            "Anika",
            "Anika is available on Windows desktop builds.\n"
            "This Linux build ships her assets, but the desktop assistant runs on Windows only.",
        )
        return "failed"

    existing = _active_anika_process()
    if existing is not None:
        _bring_process_to_front(existing.pid)
        _show_message(
            parent,
            "Anika",
            "Anika is already running.\n\n"
            "Look around your screen edges — she might be roaming or peeking out!",
        )
        return "already_running"

    anika_dir = _resolve_anika_dir()
    command = _launch_command(anika_dir)

    env = os.environ.copy()
    capture_output = len(command) > 1
    if capture_output:
        path_parts = [str(anika_dir)]
        src_dir = anika_dir.parents[1]
        if (src_dir / "desktop_tools").is_dir():
            path_parts.append(str(src_dir))
        existing = env.get("PYTHONPATH", "")
        if existing:
            path_parts.append(existing)
        env["PYTHONPATH"] = os.pathsep.join(path_parts)
    env.setdefault("ANIKA_NO_TRAY", "1")

    cwd = str(anika_dir)
    packaged_exe = _find_packaged_anika_exe()
    if packaged_exe is not None and command[0] == str(packaged_exe):
        cwd = str(packaged_exe.parent)

    popen_kwargs: dict = {
        "cwd": cwd,
        "env": env,
    }
    if capture_output:
        popen_kwargs["stderr"] = subprocess.PIPE

    _ANIKA_PROCESS = subprocess.Popen(command, **popen_kwargs)

    if parent is not None:
        try:
            parent.after(1500, lambda: _verify_anika_started(parent, _ANIKA_PROCESS))
        except Exception:
            _verify_anika_started(parent, _ANIKA_PROCESS)
    else:
        _verify_anika_started(parent, _ANIKA_PROCESS)

    if _ANIKA_PROCESS.poll() is not None:
        _verify_anika_started(parent, _ANIKA_PROCESS)
        _ANIKA_PROCESS = None
        return "failed"

    return "started"


def terminate_anika() -> None:
    """Stop the Anika assistant process if the hub launched it."""
    global _ANIKA_PROCESS
    proc = _ANIKA_PROCESS
    _ANIKA_PROCESS = None
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
    except Exception as _exc:
        log_swallowed("anika_app.terminate_anika", _exc)
