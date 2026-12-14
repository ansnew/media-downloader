"""Checks for LingoLearn Phonetics background lifecycle across GUI, system tray, and Settings."""

from __future__ import annotations

import os
import sys
import time
from pathlib import Path


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_lingolearn_tray_and_settings_lifecycle() -> None:
    os.environ["MEDIA_DOWNLOADER_ALLOW_MULTI_INSTANCE"] = "1"
    import desktop_tools.app.media_download as hub
    from desktop_tools.app.ui import lingolearn_app as ll

    settings_file = ll._settings_path()
    had_original = settings_file.exists()
    original_bytes = settings_file.read_bytes() if had_original else None

    try:
        # Clean starting state (enabled by default)
        ll.shutdown_lingolearn()
        if settings_file.exists():
            settings_file.unlink()

        ctrl = ll.start_lingolearn_background(parent=hub.root)
        hub.root.update()
        if not ctrl.is_enabled:
            raise SystemExit("LingoLearn should be enabled by default")
        if sys.platform == "win32" and not ctrl.listener.is_running:
            raise SystemExit("LingoLearn background listener did not start when enabled")
        print("OK lingolearn: enabled and listening on startup")

        # 1. Show main GUI -> listener must remain active
        hub.show_window()
        hub.root.update()
        if sys.platform == "win32" and not ctrl.listener.is_running:
            raise SystemExit("LingoLearn listener stopped when main GUI was shown")
        print("OK lingolearn: active while main GUI is visible")

        # 2. Open LingoLearn panel, then hide main GUI to system tray ->
        #    panel closes, background listener MUST STAY ACTIVE!
        panel = ctrl.open_window(parent=hub.root)
        hub.root.update()
        if panel is None or not panel.winfo_exists():
            raise SystemExit("LingoLearn control panel failed to open")

        hub.hide_window()
        hub.root.update()
        if hub.root.state() != "withdrawn":
            raise SystemExit(f"Expected main GUI withdrawn in tray, got {hub.root.state()!r}")
        if panel.winfo_exists():
            raise SystemExit("Expected LingoLearn control panel to close when hiding to tray")
        if not ctrl.is_enabled:
            raise SystemExit("Hiding to tray unexpectedly flipped LingoLearn enabled=False")
        if sys.platform == "win32" and not ctrl.listener.is_running:
            raise SystemExit("LingoLearn listener died when main GUI was minimized/closed to tray")
        if ctrl._poll_job is None:
            raise SystemExit("LingoLearn event poll loop stopped while minimized in tray")
        print("OK lingolearn: stays active while main GUI is minimized in system tray")

        # 3. Verify trigger works while main GUI is withdrawn in system tray
        ctrl._on_selection_triggered("hello", 160, 160)
        deadline = time.monotonic() + 1.0
        while time.monotonic() < deadline:
            hub.root.update()
            if ctrl._popup_win is not None and ctrl._popup_win.winfo_exists() and str(ctrl._popup_win.state()) != "withdrawn":
                break
            time.sleep(0.02)
        if ctrl._popup_win is None or not ctrl._popup_win.winfo_exists() or str(ctrl._popup_win.state()) == "withdrawn":
            raise SystemExit("LingoLearn Lens popup did not appear when triggered from system tray")
        ctrl._close_popup()
        hub.root.update()
        print("OK lingolearn: Lens popup triggers cleanly while main GUI is in tray")

        # 4. Disable from Settings -> must stop working behind the scenes across show/hide/hotkey/panel
        ll.set_lingolearn_enabled(False, parent=hub.root)
        hub.root.update()
        if ctrl.is_enabled or ctrl.listener.is_running:
            raise SystemExit("LingoLearn listener did not stop after disabling in settings")
        if ll.load_lingolearn_settings().get("enabled") is not False:
            raise SystemExit("Disabled state was not persisted to lingolearn_settings.json")

        hub.show_window()
        hub.root.update()
        hub.hide_window()
        hub.root.update()
        ll.trigger_lingolearn_hotkey(parent=hub.root)
        ctrl.open_window(parent=hub.root)
        hub.root.update()
        if ctrl.is_enabled or ctrl.listener.is_running:
            raise SystemExit("LingoLearn unexpectedly re-enabled itself while disabled in settings")
        ctrl._on_selection_triggered("ignored", 160, 160)
        hub.root.update()
        if not ctrl._event_queue.empty():
            raise SystemExit("Selection trigger was queued even though LingoLearn is disabled")
        print("OK lingolearn: stays completely off when disabled in settings")

        # 5. Re-enable from Settings -> starts again and persists across tray hide + full shutdown
        ll.set_lingolearn_enabled(True, parent=hub.root)
        hub.root.update()
        if not ctrl.is_enabled or (sys.platform == "win32" and not ctrl.listener.is_running):
            raise SystemExit("LingoLearn did not restart when re-enabled in settings")
        if ll.load_lingolearn_settings().get("enabled") is not True:
            raise SystemExit("Enabled state was not persisted to lingolearn_settings.json")

        hub.hide_window()
        hub.root.update()
        if sys.platform == "win32" and not ctrl.listener.is_running:
            raise SystemExit("LingoLearn stopped on tray hide after re-enabling")

        # 6. Full app shutdown stops hooks cleanly WITHOUT flipping saved enabled=False
        hub.shutdown_hub_tools(stop_background_services=True)
        hub.root.update()
        if ctrl.listener.is_running:
            raise SystemExit("LingoLearn listener stayed running after full app shutdown")
        if ll.load_lingolearn_settings().get("enabled") is not True:
            raise SystemExit("Full app shutdown overwrote saved enabled=True setting")
        print("OK lingolearn: re-enable, tray persistence, and clean full shutdown verified")
    finally:
        ll.shutdown_lingolearn()
        if hub.tray_icon is not None:
            try:
                hub.tray_icon.stop()
            except Exception as _exc:
                from desktop_tools.shared.crash_report import log_swallowed

                log_swallowed("lingolearn_checks.tray_stop", _exc)
        if had_original and original_bytes is not None:
            settings_file.parent.mkdir(parents=True, exist_ok=True)
            settings_file.write_bytes(original_bytes)
        elif settings_file.exists():
            settings_file.unlink()


def main() -> None:
    _ensure_src_on_path()
    check_lingolearn_tray_and_settings_lifecycle()
    print("LingoLearn checks passed.")


if __name__ == "__main__":
    main()
