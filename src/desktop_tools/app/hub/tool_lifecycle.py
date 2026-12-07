"""Close desktop tools launched from the Media Downloader hub."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed


def close_all_hub_tools() -> None:
    """Shut down Anika and every hub tool window/process."""
    from desktop_tools.app.ui.anika_app import terminate_anika
    from desktop_tools.app.ui.anika_settings_app import force_close_anika_settings_if_open
    from desktop_tools.app.ui.audio_converter_app import force_close_audio_converter_if_open
    from desktop_tools.app.ui.converter_app import force_close_converter_if_open
    from desktop_tools.app.ui.data_recovery_app import force_close_data_recovery_if_open
    from desktop_tools.app.ui.image_converter_app import force_close_image_converter_if_open
    from desktop_tools.app.ui.ocr_app import force_close_screen_ocr_if_open
    from desktop_tools.app.ui.pdf_migrator_app import force_close_pdf_migrator_if_open
    from desktop_tools.app.ui.screenshot_app import force_close_screenshot_if_open
    from desktop_tools.app.ui.yscreenrecorder_app import force_close_yscreenrecorder_if_open

    for closer in (
        terminate_anika,
        force_close_anika_settings_if_open,
        force_close_converter_if_open,
        force_close_audio_converter_if_open,
        force_close_image_converter_if_open,
        force_close_data_recovery_if_open,
        force_close_pdf_migrator_if_open,
        force_close_screen_ocr_if_open,
        force_close_screenshot_if_open,
        force_close_yscreenrecorder_if_open,
    ):
        try:
            closer()
        except Exception as _exc:
            log_swallowed("tool_lifecycle.close_all_hub_tools", _exc)
