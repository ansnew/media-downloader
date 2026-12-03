"""Checks for the Windows auto-start registration logic."""

from __future__ import annotations

import sys
from pathlib import Path


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_run_value_names() -> None:
    from desktop_tools.app.media_download import (
        AUTOSTART_LEGACY_RUN_NAMES,
        AUTOSTART_RUN_KEY,
        AUTOSTART_RUN_NAME,
    )

    if AUTOSTART_RUN_NAME != "Media Downloader":
        raise SystemExit(f"Unexpected canonical Run value name: {AUTOSTART_RUN_NAME!r}")
    if AUTOSTART_RUN_KEY != r"Software\Microsoft\Windows\CurrentVersion\Run":
        raise SystemExit(f"Unexpected Run key: {AUTOSTART_RUN_KEY!r}")
    if "Video Downloader" not in AUTOSTART_LEGACY_RUN_NAMES:
        raise SystemExit("Legacy 'Video Downloader' Run name missing from migration list")
    print("OK autostart: Run key and value names (incl. legacy migration)")


def check_command_source_mode() -> None:
    import desktop_tools.app.media_download as hub

    command = hub._autostart_command()
    if hub.is_packaged_runtime():
        raise SystemExit("Checks must run in source mode")
    if "media_download" not in command.lower() and "run.py" not in command.lower():
        raise SystemExit(f"Source command should reference the app script: {command}")
    if Path(sys.executable).name.lower() == "python.exe" and "pythonw.exe" not in command.lower():
        print("WARN autostart: pythonw.exe not found; falling back to console python")
    print(f"OK autostart: source command -> {command}")


def check_command_packaged_mode() -> None:
    import desktop_tools.app.media_download as hub

    fake_exe = Path(sys.executable).parent / "Media-Downloader.exe"
    original_executable = sys.executable
    original_is_packaged = hub.is_packaged_runtime
    try:
        sys.executable = str(fake_exe)
        hub.is_packaged_runtime = lambda: True
        command = hub._autostart_command()
    finally:
        sys.executable = original_executable
        hub.is_packaged_runtime = original_is_packaged

    import shlex

    parts = shlex.split(command, posix=False)
    exe_token = (parts[0] if parts else "").strip().strip('"')
    if not exe_token.lower().endswith(".exe"):
        raise SystemExit(f"Packaged command must launch the installed exe, got: {command}")
    if "media_download.py" in command.lower() or "_internal" in command.lower():
        raise SystemExit(f"Packaged command must not reference internal scripts: {command}")
    print(f"OK autostart: packaged command -> {command}")


def main() -> None:
    _ensure_src_on_path()
    check_run_value_names()
    check_command_source_mode()
    check_command_packaged_mode()
    print("Auto-start checks passed.")


if __name__ == "__main__":
    main()
