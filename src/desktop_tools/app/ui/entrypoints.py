"""Stable app-internal entrypoints for individual desktop tool windows."""

from __future__ import annotations

from desktop_tools.app.ui.converter_app import open_converter_window as _open_converter_window
from desktop_tools.app.ui.audio_converter_app import open_audio_converter_window as _open_audio_converter_window
from desktop_tools.app.ui.image_converter_app import open_image_converter_window as _open_image_converter_window
from desktop_tools.app.ui.data_recovery_app import open_data_recovery
from desktop_tools.app.ui.pdf_migrator_app import open_pdf_migrator as _open_pdf_migrator
from desktop_tools.app.ui.ocr_app import open_screen_ocr
from desktop_tools.app.ui.lingolearn_app import open_lingolearn
from desktop_tools.app.ui.screenshot_app import open_screenshot_studio
from desktop_tools.app.ui.yscreenrecorder_app import open_yscreenrecorder
from desktop_tools.app.ui.anika_app import open_anika
from desktop_tools.app.ui.anika_settings_app import open_anika_settings

__all__ = [
    "open_converter_window",
    "open_audio_converter_window",
    "open_image_converter_window",
    "open_data_recovery",
    "open_pdf_migrator",
    "open_screen_ocr",
    "open_lingolearn",
    "open_screenshot_studio",
    "open_yscreenrecorder",
    "open_anika",
    "open_anika_settings",
]


def open_pdf_migrator(parent=None, default_output_dir=None):
    return _open_pdf_migrator(parent=parent, default_output_dir=default_output_dir)


def open_converter_window(parent=None, default_output_dir=None):
    return _open_converter_window(parent=parent, default_output_dir=default_output_dir)


def open_audio_converter_window(parent=None, default_output_dir=None):
    return _open_audio_converter_window(parent=parent, default_output_dir=default_output_dir)


def open_image_converter_window(parent=None, default_output_dir=None):
    return _open_image_converter_window(parent=parent, default_output_dir=default_output_dir)

