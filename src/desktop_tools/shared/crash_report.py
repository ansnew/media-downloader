"""Stdlib-only crash reporting and structured swallowed-exception logging.

Keeps zero third-party dependencies so it can be imported as the very first
module in ``run.py`` before Tkinter, PIL, or yt-dlp load.
"""

from __future__ import annotations

from datetime import datetime
import os
from pathlib import Path
import sys
import threading
import time
import traceback

_LOG_LOCK = threading.Lock()
_MAX_DEBUG_LOG_BYTES = 2 * 1024 * 1024  # 2 MB rolling cap
_HOOKS_INSTALLED = False
_LAST_LOGGED: dict[tuple[str, str], float] = {}
_LOG_COOLDOWN_SECONDS = 5.0


def get_log_dir() -> Path:
    """Return `%LOCALAPPDATA%\\Media Downloader` (or OS fallback), creating it if needed."""
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        base = Path(local_app_data) / "Media Downloader"
    else:
        base = Path.home() / ".media_downloader"
    try:
        base.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return base


def _rotate_if_oversized(log_path: Path) -> None:
    try:
        if log_path.exists() and log_path.stat().st_size >= _MAX_DEBUG_LOG_BYTES:
            backup = log_path.with_suffix(".log.1")
            if backup.exists():
                backup.unlink(missing_ok=True)
            log_path.replace(backup)
    except OSError:
        pass


def log_swallowed(context: str, exc: BaseException) -> None:
    """Record a non-fatal swallowed exception to the rolling `debug.log`."""
    try:
        key = (context, type(exc).__name__)
        now = time.monotonic()
        with _LOG_LOCK:
            last = _LAST_LOGGED.get(key)
            if last is not None and (now - last) < _LOG_COOLDOWN_SECONDS:
                return
            _LAST_LOGGED[key] = now
            log_path = get_log_dir() / "debug.log"
            stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            thread_name = threading.current_thread().name
            entry = (
                f"[{stamp}] [{thread_name}] {context}: "
                f"{type(exc).__name__}: {exc}\n"
            )
            _rotate_if_oversized(log_path)
            with open(log_path, "a", encoding="utf-8", errors="replace") as handle:
                handle.write(entry)
    except OSError:
        pass


def write_crash_report(exc_type, exc_value, exc_tb, *, source: str = "main") -> Path | None:
    """Write an unhandled exception traceback to `crash-YYYYMMDD-HHMMSS.log`."""
    try:
        log_dir = get_log_dir()
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        crash_path = log_dir / f"crash-{stamp}.log"
        formatted = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        header = (
            f"Media Downloader Crash Report\n"
            f"Timestamp: {datetime.now().isoformat(timespec='seconds')}\n"
            f"Source: {source}\n"
            f"Python: {sys.version}\n"
            f"Executable: {sys.executable}\n"
            f"Platform: {sys.platform}\n"
            f"{'-' * 60}\n"
        )
        with _LOG_LOCK:
            crash_path.write_text(header + formatted, encoding="utf-8", errors="replace")
        return crash_path
    except OSError:
        return None


def install_crash_hooks() -> None:
    """Install `sys.excepthook` and `threading.excepthook` (idempotent)."""
    global _HOOKS_INSTALLED
    if _HOOKS_INSTALLED:
        return
    _HOOKS_INSTALLED = True

    orig_sys_hook = sys.excepthook
    orig_thread_hook = getattr(threading, "excepthook", None)

    def _sys_hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            orig_sys_hook(exc_type, exc_value, exc_tb)
            return
        write_crash_report(exc_type, exc_value, exc_tb, source="sys.excepthook")
        orig_sys_hook(exc_type, exc_value, exc_tb)

    def _thread_hook(args):
        if issubclass(args.exc_type, (KeyboardInterrupt, SystemExit)):
            return
        thread_label = getattr(args.thread, "name", "worker")
        write_crash_report(
            args.exc_type,
            args.exc_value,
            args.exc_traceback,
            source=f"threading.excepthook ({thread_label})",
        )
        if orig_thread_hook is not None:
            orig_thread_hook(args)

    sys.excepthook = _sys_hook
    if hasattr(threading, "excepthook"):
        threading.excepthook = _thread_hook
