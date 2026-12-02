"""Reusable tool-launch actions used by the Media Downloader hub."""

from __future__ import annotations

from desktop_tools.shared.resources import present_tool_window
from desktop_tools.tools.media_downloader.launchers import (
    open_converter as launch_converter_tool,
    open_audio_converter as launch_audio_converter_tool,
    open_image_converter as launch_image_converter_tool,
    open_data_recovery as launch_data_recovery_tool,
    open_pdf_migrator as launch_pdf_migrator_tool,
    open_screen_ocr as launch_screen_ocr_tool,
    open_lingolearn as launch_lingolearn_tool,
    open_screenshot_studio as launch_screenshot_tool,
    open_anika as launch_anika_tool,
    open_anika_settings as launch_anika_settings_tool,
    open_yscreenrecorder as launch_screenrecorder_tool,
)


def open_tool_window(*, launcher, root, log, messagebox_module, success_log_message, error_title, error_message):
    """Open a desktop tool and consistently handle logging, foregrounding, and errors."""
    try:
        opened_window = launcher(root)
        if opened_window is not None:
            present_tool_window(opened_window)
            log(success_log_message)
        elif success_log_message:
            log(success_log_message)
    except Exception as exc:
        log(f"Error opening desktop tool ({success_log_message}): {exc}")
        messagebox_module.showerror(error_title, f"{error_message}:\n{exc}")


def open_converter(*, root, log, messagebox_module, default_output_dir=None):
    open_tool_window(
        launcher=lambda parent: launch_converter_tool(parent=parent, default_output_dir=default_output_dir),
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened Media Converter",
        error_title="Converter Error",
        error_message="Could not open the converter",
    )


def open_audio_converter(*, root, log, messagebox_module, default_output_dir=None):
    open_tool_window(
        launcher=lambda parent: launch_audio_converter_tool(parent=parent, default_output_dir=default_output_dir),
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened Audio Converter",
        error_title="Audio Converter Error",
        error_message="Could not open the audio converter",
    )


def open_image_converter(*, root, log, messagebox_module, default_output_dir=None):
    open_tool_window(
        launcher=lambda parent: launch_image_converter_tool(parent=parent, default_output_dir=default_output_dir),
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened Image Converter",
        error_title="Image Converter Error",
        error_message="Could not open the image converter",
    )


def open_data_recovery(*, root, log, messagebox_module):
    open_tool_window(
        launcher=launch_data_recovery_tool,
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened Data Recovery",
        error_title="Data Recovery Error",
        error_message="Could not open Data Recovery",
    )


def open_pdf_migrator(*, root, log, messagebox_module, default_output_dir=None):
    open_tool_window(
        launcher=lambda parent: launch_pdf_migrator_tool(parent=parent, default_output_dir=default_output_dir),
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened Migrate PDF",
        error_title="Migrate PDF Error",
        error_message="Could not open Migrate PDF",
    )


def open_screen_ocr(*, root, log, messagebox_module):
    open_tool_window(
        launcher=launch_screen_ocr_tool,
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened Screen OCR",
        error_title="Screen OCR Error",
        error_message="Could not open Screen OCR",
    )


def open_lingolearn(*, root, log, messagebox_module):
    open_tool_window(
        launcher=launch_lingolearn_tool,
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened LingoLearn",
        error_title="LingoLearn Error",
        error_message="Could not open LingoLearn",
    )


def open_screenshot_studio(*, root, log, messagebox_module):
    open_tool_window(
        launcher=launch_screenshot_tool,
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened YScreenshot",
        error_title="YScreenshot Error",
        error_message="Could not open YScreenshot",
    )


def open_yscreenrecorder(*, root, log, messagebox_module):
    open_tool_window(
        launcher=launch_screenrecorder_tool,
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened YScreenRecorder",
        error_title="YScreenRecorder Error",
        error_message="Could not open YScreenRecorder",
    )


def open_anika_settings(*, root, log, messagebox_module):
    open_tool_window(
        launcher=launch_anika_settings_tool,
        root=root,
        log=log,
        messagebox_module=messagebox_module,
        success_log_message="Opened Anika Break Settings",
        error_title="Anika Settings Error",
        error_message="Could not open Anika settings",
    )


def open_anika(*, root, log, messagebox_module):
    try:
        result = launch_anika_tool(root)
        if result == "already_running":
            log("Anika is already running — brought her window to the front")
        elif result == "failed":
            log("Anika failed to start")
        else:
            log("Opened Anika")
    except Exception as exc:
        log(f"Error opening desktop tool (Opened Anika): {exc}")
        messagebox_module.showerror("Anika Error", f"Could not open Anika:\n{exc}")

