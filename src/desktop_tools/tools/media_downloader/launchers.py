"""Stable launcher functions for desktop tool windows."""

from __future__ import annotations

from desktop_tools.app.ui.entrypoints import (
    open_converter_window as _open_converter_window,
    open_audio_converter_window as _open_audio_converter_window,
    open_image_converter_window as _open_image_converter_window,
    open_data_recovery as _open_data_recovery,
    open_pdf_migrator as _open_pdf_migrator,
    open_screen_ocr as _open_screen_ocr,
    open_lingolearn as _open_lingolearn,
    open_screenshot_studio as _open_screenshot_studio,
    open_anika as _open_anika,
    open_anika_settings as _open_anika_settings,
    open_yscreenrecorder as _open_yscreenrecorder,
)


def open_converter(parent=None, default_output_dir=None):
    """Open the converter tool window."""
    return _open_converter_window(parent=parent, default_output_dir=default_output_dir)


def open_audio_converter(parent=None, default_output_dir=None):
    """Open the audio converter tool window."""
    return _open_audio_converter_window(parent=parent, default_output_dir=default_output_dir)


def open_image_converter(parent=None, default_output_dir=None):
    """Open the image converter tool window."""
    return _open_image_converter_window(parent=parent, default_output_dir=default_output_dir)


def open_data_recovery(parent=None):
    """Open the Data Recovery tool (prompts UAC for Administrator on Windows)."""
    return _open_data_recovery(parent)


def open_pdf_migrator(parent=None, default_output_dir=None):
    """Open the Migrate PDF tool window."""
    return _open_pdf_migrator(parent=parent, default_output_dir=default_output_dir)


def open_screen_ocr(parent=None):
    """Open Screen OCR (YScreenshot-style capture + OCR text GUI)."""
    return _open_screen_ocr(parent)


def open_lingolearn(parent=None):
    """Open LingoLearn Phonetics (Ctrl + Selected Text Lens popup)."""
    return _open_lingolearn(parent)


def open_screenshot_studio(parent=None):
    """Open the screenshot tool window."""
    return _open_screenshot_studio(parent)


def open_yscreenrecorder(parent=None):
    """Open the recorder tool window."""
    return _open_yscreenrecorder(parent)


def open_anika(parent=None):
    """Open the Anika desktop assistant."""
    return _open_anika(parent)


def open_anika_settings(parent=None):
    """Open Anika break reminder settings."""
    return _open_anika_settings(parent)

