import tkinter as tk
from tkinter import ttk, messagebox, BooleanVar, filedialog, simpledialog
import hashlib
import os
import sys
import urllib.parse
from pathlib import Path
from collections import deque

# In packaged (.exe) builds, load any user-updated pure-Python yt-dlp wheel
# from %LOCALAPPDATA%\Media Downloader\yt-dlp\override BEFORE importing yt_dlp.
if getattr(sys, "frozen", False):
    try:
        from desktop_tools.shared.pip_updater import (
            activate_packaged_ytdlp_override,
            clear_broken_ytdlp_override,
        )

        _ytdlp_override = activate_packaged_ytdlp_override()
    except Exception:
        _ytdlp_override = None
        clear_broken_ytdlp_override = None
else:
    _ytdlp_override = None
    clear_broken_ytdlp_override = None

try:
    import yt_dlp
except Exception:
    if _ytdlp_override is not None and clear_broken_ytdlp_override is not None:
        clear_broken_ytdlp_override()
    import yt_dlp
import threading
import webbrowser
import pyperclip
import pystray
from pystray import MenuItem as item
from PIL import Image, ImageTk, ImageDraw
import sys
import ctypes
from ctypes import wintypes
import re
from urllib.parse import parse_qsl, unquote, urlencode, urlparse, urlunparse
import validators
import yt_dlp.postprocessor.ffmpeg
import queue
import shutil
import requests
import json
import subprocess
import time
import io
import traceback
from datetime import datetime

try:
    import winreg
except ImportError:
    winreg = None

APP_DIR = Path(__file__).resolve().parent
try:
    from desktop_tools.app.app_windowing import ensure_src_on_path
except Exception:
    from app_windowing import ensure_src_on_path
SRC_DIR = ensure_src_on_path(__file__)

if __name__ == "__main__" and "--tool=data-recovery" in sys.argv:
    from desktop_tools.app.ui.data_recovery_app import run_standalone_data_recovery

    run_standalone_data_recovery()
    sys.exit(0)

IS_WINDOWS = sys.platform.startswith("win")

try:
    from desktop_tools.shared.resources import (
        apply_window_icon,
        center_window,
        get_asset_path,
        get_project_root,
        get_user_data_dir,
        present_tool_window,
        refresh_win32_window_icon,
        set_windows_app_user_model_id,
    )
    from desktop_tools.shared.window_surface_guard import (
        WindowSurfaceGuardian,
        inspect_window_surface,
        is_msix_startup_task_launch,
    )
    from desktop_tools.app.hub import tool_actions as hub_tool_actions
    from desktop_tools.app.platform.hotkeys import (
        AUDIO_CONVERTER_HOTKEY_ID,
        CONVERTER_HOTKEY_ID,
        CONVERTER_HOTKEY_MODIFIERS,
        CONVERTER_HOTKEY_VK,
        CONVERTER_HOTKEY_LABEL,
        DATA_RECOVERY_HOTKEY_ID,
        DATA_RECOVERY_HOTKEY_LABEL,
        IMAGE_CONVERTER_HOTKEY_ID,
        PDF_MIGRATOR_HOTKEY_ID,
        PDF_MIGRATOR_HOTKEY_LABEL,
        SCREEN_OCR_HOTKEY_ID,
        SCREEN_OCR_HOTKEY_LABEL,
        SCREENRECORDER_HOTKEY_ID,
        SCREENRECORDER_HOTKEY_MODIFIERS,
        SCREENRECORDER_HOTKEY_VK,
        SCREENRECORDER_HOTKEY_LABEL,
        ANIKA_HOTKEY_ID,
        ANIKA_HOTKEY_MODIFIERS,
        ANIKA_HOTKEY_VK,
        ANIKA_HOTKEY_LABEL,
        LINGOLEARN_HOTKEY_ID,
        LINGOLEARN_HOTKEY_LABEL,
        SCREENSHOT_HOTKEY_ID,
        SCREENSHOT_HOTKEY_MODIFIERS,
        SCREENSHOT_HOTKEY_VK,
        SCREENSHOT_HOTKEY_LABEL,
        WM_HOTKEY,
        WM_QUIT,
        parse_hotkey,
    )
    from desktop_tools.app.services.url_policy import get_blocked_domain
    from desktop_tools.app.config.runtime_flags import (
        APP_FLAGS,
        APP_VERSION_MAIN,
        CLIPBOARD_POLL_MS_ACTIVE,
        CLIPBOARD_POLL_MS_BACKGROUND,
        CLIPBOARD_RECENT_LIMIT,
        DEBUG_MODE,
        DOWNLOAD_ROOT_DIRNAME,
        DISABLED_DOMAINS,
        MAX_LOG_LINES,
        PROGRESS_LOG_MIN_INTERVAL_MS,
        PROGRESS_UI_MIN_INTERVAL_MS,
        UI_QUEUE_POLL_MS,
        get_tool_theme,
        normalize_domain_name,
    )
    from desktop_tools.shared.ffmpeg import (
        FFMPEG_DOWNLOAD_PAGE,
        FFMPEG_WINGET_PACKAGE,
        clear_custom_ffmpeg_paths,
        download_managed_ffmpeg,
        find_existing_ffmpeg,
        get_custom_ffmpeg_paths,
        get_ffmpeg_install_help,
        get_ffmpeg_version_line,
        install_ffmpeg_with_winget,
        set_custom_ffmpeg_paths,
        update_managed_ffmpeg_if_needed,
    )
    from desktop_tools.shared.direct_download import (
        DirectDownloadError,
        check_disk_space_for_download,
        open_validated_stream,
    )
    from desktop_tools.shared.direct_download_manager import DirectDownloadManager
    from desktop_tools.shared.dependency_progress import DependencyProgressPanel, parse_progress_percent
    from desktop_tools.shared.url_guard import RELEASE_HOSTS, URLBlockedError, validate_http_url
    from desktop_tools.shared.crash_report import install_crash_hooks, log_swallowed, write_crash_report
    from desktop_tools.shared import pip_updater
    install_crash_hooks()
    pip_updater_available = True
except Exception:
    WM_HOTKEY = 0x0312
    WM_QUIT = 0x0012
    MOD_CONTROL = 0x0002
    MOD_SHIFT = 0x0004
    MOD_NOREPEAT = 0x4000
    CONVERTER_HOTKEY_ID = 0x5943
    AUDIO_CONVERTER_HOTKEY_ID = 0x5944
    IMAGE_CONVERTER_HOTKEY_ID = 0x5945
    CONVERTER_HOTKEY_MODIFIERS = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
    CONVERTER_HOTKEY_VK = ord("V")
    CONVERTER_HOTKEY_LABEL = "Ctrl+Shift+V"
    DATA_RECOVERY_HOTKEY_ID = 0x5946
    DATA_RECOVERY_HOTKEY_LABEL = "Ctrl+Shift+D"
    PDF_MIGRATOR_HOTKEY_ID = 0x5947
    PDF_MIGRATOR_HOTKEY_LABEL = "Ctrl+Shift+G"
    SCREEN_OCR_HOTKEY_ID = 0x5948
    SCREEN_OCR_HOTKEY_LABEL = "Ctrl+Shift+O"
    SCREENSHOT_HOTKEY_ID = 0x594D
    SCREENSHOT_HOTKEY_MODIFIERS = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
    SCREENSHOT_HOTKEY_VK = ord("Y")
    SCREENSHOT_HOTKEY_LABEL = "Ctrl+Shift+Y"
    SCREENRECORDER_HOTKEY_ID = 0x5952
    SCREENRECORDER_HOTKEY_MODIFIERS = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
    SCREENRECORDER_HOTKEY_VK = ord("R")
    SCREENRECORDER_HOTKEY_LABEL = "Ctrl+Shift+R"
    ANIKA_HOTKEY_ID = 0x5955
    ANIKA_HOTKEY_MODIFIERS = MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT
    ANIKA_HOTKEY_VK = ord("U")
    ANIKA_HOTKEY_LABEL = "Ctrl+Shift+A"
    LINGOLEARN_HOTKEY_ID = 0x5956
    LINGOLEARN_HOTKEY_LABEL = "Ctrl+Shift+L"

    def parse_hotkey(combo, fallback_label=""):
        text = str(combo or fallback_label or "").strip()
        if not text:
            return 0, 0, ""
        return MOD_CONTROL | MOD_SHIFT | MOD_NOREPEAT, ord(text[-1].upper()), text

    pip_updater = None
    pip_updater_available = False

    def apply_window_icon(window, app_id="needyamin.media_downloader"):
        return APP_DIR / "assets" / "needyamin.ico"

    def refresh_win32_window_icon(window, icon_path=None):
        return None

    def set_windows_app_user_model_id(app_id="needyamin.media_downloader"):
        return None

    def inspect_window_surface(widget):
        return {"exists": False, "is_visible": False, "is_iconic": False, "offscreen": False, "desynced": False}

    def is_msix_startup_task_launch():
        return False

    class WindowSurfaceGuardian:
        def __init__(self, *args, **kwargs):
            pass

        def start(self):
            return None

        def stop(self):
            return None

        def schedule_repaint(self, delays_ms=(0,)):
            return None

        def _cancel_repaint_jobs(self):
            return None

    def center_window(window, parent=None):
        return None

    def get_asset_path(asset_name):
        return APP_DIR / "assets" / asset_name

    def get_project_root():
        return APP_DIR.parents[2]

    def get_user_data_dir(app_name="Media Downloader"):
        base_dir = Path.home() / ".local" / "share" / app_name
        base_dir.mkdir(parents=True, exist_ok=True)
        return base_dir

    class DirectDownloadError(Exception):
        pass

    class DirectDownloadManager:
        def __init__(self, *args, **kwargs):
            self.error_message = "Direct download manager is unavailable."

        def get_records(self):
            return []

        def get_record(self, record_id):
            return None

        def get_active_record(self):
            return None

        def has_active_download(self):
            return False

        def queue_download(self, url):
            raise DirectDownloadError(self.error_message)

        def resume_record(self, record_id):
            return False

        def pause_record(self, record_id):
            return False

        def cancel_record(self, record_id):
            return False

        def replace_record_url(self, record_id, new_url):
            return False

        def delete_record(self, record_id, delete_files=False):
            return False

        def clear_finished(self, delete_files=False):
            return 0

        def start_next_download(self):
            return False

    def download_managed_ffmpeg(logger=None, progress_callback=None):
        return None, None

    def update_managed_ffmpeg_if_needed(logger=None, progress_callback=None, force=False, extra_paths=None):
        return None, None, False

    def find_existing_ffmpeg(extra_paths=None, logger=None):
        return None, None

    def get_custom_ffmpeg_paths():
        return None, None

    def set_custom_ffmpeg_paths(ffmpeg_path, ffprobe_path=None):
        raise RuntimeError("FFmpeg path settings are unavailable.")

    def clear_custom_ffmpeg_paths():
        return None

    def get_ffmpeg_install_help():
        return (
            "Install FFmpeg if needed:\n\n"
            "    Windows: winget install Gyan.FFmpeg\n"
            "    Or download from https://ffmpeg.org and add bin to PATH"
        )

    def get_ffmpeg_version_line(ffmpeg_path):
        return ""

    def install_ffmpeg_with_winget(logger=None):
        raise RuntimeError(get_ffmpeg_install_help())

    class DependencyProgressPanel:
        def __init__(self, *args, **kwargs):
            self.frame = None
            self.visible = False

        def show(self, *args, **kwargs):
            return None

        def update(self, *args, **kwargs):
            return None

        def hide(self):
            return None

        def threadsafe_callback(self, *args, **kwargs):
            return lambda *cb_args, **cb_kwargs: None

    def parse_progress_percent(message=None, percent=None):
        return percent

    FFMPEG_WINGET_PACKAGE = "Gyan.FFmpeg"
    FFMPEG_DOWNLOAD_PAGE = "https://ffmpeg.org/download.html"

    APP_FLAGS = {}
    APP_VERSION_MAIN = "4.2.7"
    DEBUG_MODE = False
    DOWNLOAD_ROOT_DIRNAME = "AnsNewTech Downloads"
    UI_QUEUE_POLL_MS = 150
    CLIPBOARD_POLL_MS_ACTIVE = 1200
    CLIPBOARD_POLL_MS_BACKGROUND = 2500
    CLIPBOARD_RECENT_LIMIT = 1
    PROGRESS_LOG_MIN_INTERVAL_MS = 1500
    PROGRESS_UI_MIN_INTERVAL_MS = 250
    MAX_LOG_LINES = 400
    DISABLED_DOMAINS = []

    def normalize_domain_name(domain):
        if not domain:
            return ""
        normalized = str(domain).strip().lower().rstrip(".")
        while normalized.startswith("."):
            normalized = normalized[1:]
        if normalized.startswith("www."):
            normalized = normalized[4:]
        return normalized

    def _get_disabled_domain_match(url, disabled_domains):
        try:
            hostname = normalize_domain_name(urlparse(url).hostname)
            if not hostname:
                return None
            for blocked_domain in disabled_domains:
                if hostname == blocked_domain or hostname.endswith(f".{blocked_domain}"):
                    return blocked_domain
        except Exception:
            return None
        return None

    def get_blocked_domain(url, disabled_domains):
        return _get_disabled_domain_match(url, disabled_domains)

    def get_tool_theme(tool_name, defaults):
        return defaults

    class _HubToolActionsFallback:
        @staticmethod
        def open_converter(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_audio_converter(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_image_converter(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_data_recovery(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_pdf_migrator(*, root, log, messagebox_module, default_output_dir=None):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_screen_ocr(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_lingolearn(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_screenshot_studio(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_yscreenrecorder(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_anika(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

        @staticmethod
        def open_anika_settings(*, root, log, messagebox_module):
            raise RuntimeError("Desktop tool launchers are unavailable.")

    hub_tool_actions = _HubToolActionsFallback()

def get_disabled_domain_match(url):
    """Return the blocked domain that matches a URL, if any."""
    return get_blocked_domain(url, DISABLED_DOMAINS)

def debug_print(*args, **kwargs):
    """Print only when debug logging is enabled."""
    if DEBUG_MODE:
        print(*args, **kwargs)

def debug_log(message):
    """Log only when debug logging is enabled."""
    if DEBUG_MODE:
        log(message)


def ffmpeg_log(message):
    """Always show FFmpeg activity in the main log."""
    normalized_message = str(message).strip()
    if normalized_message:
        log(f"[FFmpeg] {normalized_message}")

# Set up debugging and error handling
def setup_debugging():
    """Configure debugging and error handling"""
    if DEBUG_MODE:
        debug_print("\n=== SYSTEM INFORMATION ===")
        debug_print(f"Python version: {sys.version}")
        debug_print(f"Operating system: {sys.platform}")
        debug_print(f"Current directory: {os.getcwd()}")
        
        try:
            debug_print(f"yt-dlp version: {yt_dlp.version.__version__}")
        except Exception as e:
            debug_print(f"Error getting yt-dlp version: {e}")
        
        required_modules = [
            "tkinter", "PIL", "yt_dlp", "pyperclip", "pystray", 
            "validators", "win32com", "requests"
        ]
        
        debug_print("\n=== MODULE CHECKS ===")
        for module_name in required_modules:
            try:
                module = __import__(module_name)
                if hasattr(module, "__version__"):
                    debug_print(f"{module_name}: OK (version {module.__version__})")
                else:
                    debug_print(f"{module_name}: OK")
            except ImportError as e:
                debug_print(f"{module_name}: MISSING - {e}")
            except Exception as e:
                debug_print(f"{module_name}: ERROR - {e}")
    
    # Set up global exception handler
    def global_exception_handler(exc_type, exc_value, exc_traceback):
        """Handle uncaught exceptions"""
        if issubclass(exc_type, KeyboardInterrupt):
            sys.__excepthook__(exc_type, exc_value, exc_traceback)
            return
            
        error_msg = "".join(traceback.format_exception(exc_type, exc_value, exc_traceback))
        try:
            write_crash_report(exc_type, exc_value, exc_traceback, source="media_download.excepthook")
        except Exception as _exc:
            log_swallowed("media_download.setup_debugging.global_exception_handler", _exc)
        if DEBUG_MODE:
            debug_print(f"\n[CRITICAL ERROR]:\n{error_msg}")
        
        # Always print to stderr so CLI/test failures are visible, and only show
        # a modal dialog when the main Tk window is actually mapped and visible.
        try:
            sys.__stderr__.write(error_msg)
        except Exception as _exc:
            log_swallowed("media_download.setup_debugging.global_exception_handler", _exc)
        try:
            if (
                'messagebox' in globals()
                and 'root' in globals()
                and root.winfo_exists()
                and root.winfo_viewable()
            ):
                messagebox.showerror("Critical Error", 
                    f"An unexpected error occurred: {exc_value}\n\nSee crash log in %LOCALAPPDATA%\\Media Downloader for details.")
        except Exception as _exc:
            log_swallowed("media_download.setup_debugging.global_exception_handler", _exc)
    
    # Install the exception handler
    sys.excepthook = global_exception_handler
    debug_print("\n=== DEBUG SETUP COMPLETE ===\n")

# Run debugging setup
setup_debugging()

# GUI Theme and Styles
THEME_DEFAULTS = {
    'bg': '#ffffff',
    'fg': '#333333',
    'primary': '#2196F3',
    'secondary': '#1976D2',
    'success': '#4CAF50',
    'error': '#F44336',
    'warning': '#FFC107',
    'gray': '#757575',
    'light_gray': '#f5f5f5',
    'border': '#e0e0e0'
}
THEME = get_tool_theme("media_downloader", THEME_DEFAULTS)

# Path configuration
ICON_PATH = get_asset_path("needyamin.ico")

# Installation directory (using AppData by default for better compatibility)
INSTALL_DIR = get_user_data_dir("Media Downloader")
INSTALL_DIR.mkdir(parents=True, exist_ok=True)
DIRECT_DOWNLOAD_HISTORY_FILE = INSTALL_DIR / "direct_download_history.json"

# Persistent settings and output directories.
# Downloads land straight in the Windows default Downloads folder (or any
# folder the user chooses) — the app never invents its own subfolders.
DEFAULT_DOWNLOADS_PATH = Path.home() / "Downloads"
SETTINGS_FILE = INSTALL_DIR / "settings.json"
VALID_VIDEO_QUALITIES = {"best", "1080", "720", "480", "360"}
VALID_AUDIO_QUALITIES = {"320", "256", "192", "128", "96"}
VALID_FORMATS = {"mp4", "webm", "mkv"}

# Auto-update configuration
REPO_OWNER = "needyamin"
REPO_NAME = "media-downloader"
CURRENT_VERSION = APP_VERSION_MAIN
GITHUB_API_URL = f"https://api.github.com/repos/{REPO_OWNER}/{REPO_NAME}/releases/latest"
UPDATE_CHECK_FILE = INSTALL_DIR / "last_update_check.txt"
APP_UPDATE_DIR = INSTALL_DIR / "updates"
AUTHOR_PROFILE = {
    'name': 'Md. Yamin Hossain',
    'role': 'Senior Software Engineer',
    'location': 'Dhaka, Bangladesh',
    'github': 'https://github.com/needyamin',
    'website': 'https://needyamin.github.io',
    'orcid': 'https://orcid.org/0009-0009-1184-6005',
    'facebook': 'https://facebook.com/needyaminofficial',
    'avatar_url': 'https://github.com/needyamin.png?size=240',
    'bio': 'Software Engineer focused on scalable systems, infrastructure automation, and intuitive user experiences.',
}

# Add a force check flag to check for updates regardless of the time since last check
FORCE_UPDATE_CHECK = False

# Global variables
ffmpeg_path = None
ffprobe_path = None
ffmpeg_sync_thread = None
ffmpeg_sync_lock = threading.Lock()
app_update_thread = None
app_update_lock = threading.Lock()
pip_sync_thread = None
pip_sync_lock = threading.Lock()
early_log_queue = queue.Queue()
loading_gif = None
loading_label = None
about_window = None
about_me_window = None
debug_update_window = None
error_dialog_window = None
_update_system_state = {
    "release_info": None,
    "auto_apply": False,
    "checking": False,
    "applying": False,
}
_update_system_progress = None
_pending_update_installer = None

def default_app_settings():
    """Return default application settings."""
    return {
        'download_root': str(DEFAULT_DOWNLOADS_PATH),
        'video_quality': 'best',
        'audio_quality': '320',
        'format': 'mp4',
        'download_playlist': False,
        'max_files': '100',
        'auto_update_packages': True,
        'auto_catch_direct_links': True,
        'ffmpeg_auto_download_consent': None,
    }

def normalize_bool(value):
    """Convert common truthy/falsey values into a boolean."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {'1', 'true', 'yes', 'on'}
    return bool(value)

def sanitize_max_files(value):
    """Normalize max file count to a safe positive integer string."""
    try:
        return str(max(1, int(str(value).strip())))
    except (TypeError, ValueError):
        return '100'

def normalize_download_root(path_value):
    """Return a valid download root path.

    Old app defaults (a branded subfolder inside Downloads) migrate to the
    plain Windows Downloads folder; anything the user chose is kept as-is.
    Traversal segments (`..`) are collapsed by resolving, and non-absolute
    or escaping paths are rejected in favor of the default folder.
    """
    try:
        path = Path(path_value).expanduser() if path_value else DEFAULT_DOWNLOADS_PATH
    except Exception:
        return DEFAULT_DOWNLOADS_PATH
    if path.name in {"Yamin Downloader", DOWNLOAD_ROOT_DIRNAME} and path.parent == Path.home() / "Downloads":
        return Path.home() / "Downloads"
    # Reject relative paths and any raw traversal segments outright; the
    # folder picker always hands over absolute paths.
    if not path.is_absolute() or ".." in path.parts:
        return DEFAULT_DOWNLOADS_PATH
    try:
        resolved = path.resolve()
    except Exception:
        return DEFAULT_DOWNLOADS_PATH
    return resolved

def load_app_settings():
    """Load persisted settings from disk."""
    settings = default_app_settings()
    try:
        if SETTINGS_FILE.exists():
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as settings_file:
                loaded_settings = json.load(settings_file)
            if isinstance(loaded_settings, dict):
                settings.update(loaded_settings)
    except Exception as e:
        print(f"Error loading settings: {e}")

    previous_root = str(settings.get('download_root') or '')
    settings['download_root'] = str(normalize_download_root(settings.get('download_root')))
    if previous_root and previous_root != settings['download_root']:
        try:
            SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
            settings_path = Path(SETTINGS_FILE).resolve()
            settings_path.write_text(json.dumps(settings, indent=2), encoding='utf-8')
        except Exception as _exc:
            log_swallowed("media_download.load_app_settings", _exc)
    settings['video_quality'] = settings.get('video_quality') if settings.get('video_quality') in VALID_VIDEO_QUALITIES else 'best'
    settings['audio_quality'] = settings.get('audio_quality') if settings.get('audio_quality') in VALID_AUDIO_QUALITIES else '320'
    settings['format'] = settings.get('format') if settings.get('format') in VALID_FORMATS else 'mp4'
    settings['download_playlist'] = normalize_bool(settings.get('download_playlist'))
    settings['max_files'] = sanitize_max_files(settings.get('max_files'))
    settings['auto_catch_direct_links'] = normalize_bool(settings.get('auto_catch_direct_links', True))
    consent_val = settings.get('ffmpeg_auto_download_consent')
    settings['ffmpeg_auto_download_consent'] = consent_val if consent_val in ('allow', 'later') else None
    return settings

app_settings = load_app_settings()
downloads_path = normalize_download_root(app_settings.get('download_root'))
# All downloads save directly into the chosen folder — no app-made subfolders.
video_output_dir = downloads_path
audio_output_dir = downloads_path
playlist_output_dir = downloads_path
direct_output_dir = downloads_path

quality_settings = {
    'video_quality': app_settings['video_quality'],  # best, 1080p, 720p, 480p, 360p
    'audio_quality': app_settings['audio_quality'],  # 320, 256, 192, 128, 96
    'format': app_settings['format']                 # mp4, webm, mkv
}

def download_ffmpeg():
    """Download and install FFmpeg (safe from both UI and worker threads)."""
    on_main = threading.current_thread() is threading.main_thread()

    def _run_ui(fn):
        if on_main:
            fn()
        elif "ui_queue" in globals():
            ui_queue.put(fn)

    try:
        begin_dep_job("ffmpeg", "FFmpeg download / update", "Downloading FFmpeg...", indeterminate=True)
        _run_ui(lambda: show_loading("Downloading FFmpeg..."))

        def update_status(message, percent=None):
            ffmpeg_download_progress(message, percent)
            _run_ui(lambda msg=message: loading_label.config(text=msg) if loading_label is not None else None)

        ffmpeg_path, ffprobe_path = download_managed_ffmpeg(logger=ffmpeg_log, progress_callback=update_status)
        if ffmpeg_path and ffprobe_path:
            ffmpeg_log("FFmpeg installation successful.")
            return str(ffmpeg_path)

        ffmpeg_log("All FFmpeg download attempts failed.")
        help_text = "FFmpeg could not be installed automatically.\n\n" + get_ffmpeg_install_help()
        _run_ui(lambda msg=help_text: messagebox.showerror("FFmpeg Required", msg))
        return None

    except Exception as e:
        log(f"Error downloading FFmpeg: {str(e)}")
        return None
    finally:
        end_dep_job("ffmpeg")
        _run_ui(hide_loading)

def show_loading(message="Loading..."):
    """Show a loading animation with a message (thread-safe)."""
    global loading_gif, loading_label
    if threading.current_thread() is not threading.main_thread():
        if "ui_queue" in globals():
            ui_queue.put(lambda msg=message: show_loading(msg))
        return None
    try:
        if loading_gif is None:
            loading_gif = create_loading_icon()
        
        if loading_label is None:
            loading_label = tk.Label(root, bg=THEME['bg'])
            loading_label.place(relx=0.5, rely=0.5, anchor='center')
        
        loading_label.config(text=message)
        update_loading_animation()
        return loading_label
    except Exception as exc:
        log_swallowed("ui.show_loading", exc)
        return None

def hide_loading(label=None):
    """Hide the loading animation (thread-safe)."""
    global loading_label
    if threading.current_thread() is not threading.main_thread():
        if "ui_queue" in globals():
            ui_queue.put(hide_loading)
        return
    try:
        if label:
            label.place_forget()
        elif loading_label:
            loading_label.place_forget()
        loading_label = None
    except Exception as exc:
        log_swallowed("ui.hide_loading", exc)

def create_progress_hook():
    """Create a progress hook for yt-dlp."""
    hook_state = {
        'last_log_at': 0.0,
        'last_ui_at': 0.0,
        'finished_logged': False,
    }

    def progress_hook(d):
        if download_cancelled or cancel_event.is_set():
            # Raise an exception to stop the download
            raise yt_dlp.utils.DownloadError("Download cancelled by user")
            
        if d['status'] == 'downloading':
            try:
                # Calculate download progress
                total = d.get('total_bytes', 0) or d.get('total_bytes_estimate', 0)
                downloaded = d.get('downloaded_bytes', 0)
                
                if total > 0:
                    percent = (downloaded / total) * 100
                    speed = d.get('speed', 0)
                    if speed:
                        eta = d.get('eta', 0)
                        speed_str = f"{speed/1024/1024:.1f} MB/s"
                        eta_str = f"ETA: {eta//60}m {eta%60}s"
                        message = f"Downloading: {percent:.1f}% | Speed: {speed_str} | {eta_str}"
                    else:
                        message = f"Downloading: {percent:.1f}%"
                    
                    now = time.monotonic()
                    if (now - hook_state['last_ui_at']) * 1000 >= PROGRESS_UI_MIN_INTERVAL_MS:
                        ui_queue.put(lambda: update_progress(percent, message))
                        hook_state['last_ui_at'] = now
                    if DEBUG_MODE and (now - hook_state['last_log_at']) * 1000 >= PROGRESS_LOG_MIN_INTERVAL_MS:
                        debug_log(message)
                        hook_state['last_log_at'] = now
            except Exception as e:
                if DEBUG_MODE:
                    debug_log(f"Progress error: {str(e)}")
        
        elif d['status'] == 'finished':
            if not download_cancelled and not hook_state['finished_logged']:
                ui_queue.put(lambda: update_progress(100, "Download complete! Processing..."))
                hook_state['finished_logged'] = True
        
        elif d['status'] == 'error':
            if not download_cancelled:
                error_msg = d.get('error', 'Unknown error')
                ui_queue.put(lambda: update_progress(0, f"Error occurred: {error_msg}"))
                log(f"Download error: {error_msg}")
    
    return progress_hook

AUTOSTART_RUN_NAME = "Media Downloader"
AUTOSTART_LEGACY_RUN_NAMES = ("Video Downloader",)
AUTOSTART_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
MSIX_STARTUP_TASK_ID = "MediaDownloaderStartup"


def _is_msix_packaged() -> bool:
    """Return True when running inside a Windows MSIX / Microsoft Store package."""
    if not IS_WINDOWS:
        return False
    try:
        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        # 15700 = APPMODEL_ERROR_NO_PACKAGE; 122 = ERROR_INSUFFICIENT_BUFFER (packaged!)
        return rc == 122 and length.value > 0
    except Exception:
        return False


def _get_msix_package_family_name() -> str:
    """Return the current MSIX PackageFamilyName, or '' when unpackaged."""
    if not IS_WINDOWS:
        return ""
    try:
        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFamilyName(ctypes.byref(length), None)
        if rc != 122 or length.value <= 0:
            return ""
        buf = ctypes.create_unicode_buffer(length.value)
        rc = ctypes.windll.kernel32.GetCurrentPackageFamilyName(ctypes.byref(length), buf)
        return buf.value.strip() if rc == 0 else ""
    except Exception:
        return ""


def _read_msix_startup_task_state_registry() -> str | None:
    """Instant 0ms read of MSIX StartupTask state from Windows SystemAppData registry.

    Windows StartupTaskState enum values:
      0 = Disabled, 1 = DisabledByUser, 2 = Enabled, 3 = DisabledByPolicy, 4 = EnabledByPolicy
    """
    if not IS_WINDOWS or winreg is None:
        return None
    pfn = _get_msix_package_family_name()
    if not pfn:
        return None
    reg_path = (
        rf"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
        rf"\AppModel\SystemAppData\{pfn}\{MSIX_STARTUP_TASK_ID}"
    )
    state_map = {
        0: "Disabled",
        1: "DisabledByUser",
        2: "Enabled",
        3: "DisabledByPolicy",
        4: "EnabledByPolicy",
    }
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_READ)
        try:
            val, _ = winreg.QueryValueEx(key, "State")
            return state_map.get(int(val))
        finally:
            key.Close()
    except Exception:
        return None


def _write_msix_startup_task_state(enabled: bool) -> bool:
    """Write the MSIX StartupTask state directly to the registry (authoritative store).

    Why not WinRT via spawned PowerShell: on Windows builds where child processes
    do NOT inherit the parent's package identity (verified on Win11 24H2+),
    powershell.exe spawned from the packaged app runs WITHOUT identity, so
    StartupTask.GetAsync fails with 0x80070490 (Element not found) and the toggle
    silently no-ops while the checkbox is forced back to the stale registry state.

    The State value under
      HKCU\\Software\\Classes\\Local Settings\\Software\\Microsoft\\Windows\\
      CurrentVersion\\AppModel\\SystemAppData\\{PFN}\\{TaskId}
    is what Windows itself persists for StartupTask state (0=Disabled,
    1=DisabledByUser, 2=Enabled, 3=DisabledByPolicy, 4=EnabledByPolicy).
    Verified empirically: writing 2 or 0 here is immediately reflected by
    WinRT StartupTask queries in-package and honoured at logon.
    """
    if not IS_WINDOWS or winreg is None:
        return False
    pfn = _get_msix_package_family_name()
    if not pfn:
        return False
    reg_path = (
        rf"Software\Classes\Local Settings\Software\Microsoft\Windows\CurrentVersion"
        rf"\AppModel\SystemAppData\{pfn}\{MSIX_STARTUP_TASK_ID}"
    )
    try:
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, reg_path)
        try:
            winreg.SetValueEx(key, "State", 0, winreg.REG_DWORD, 2 if enabled else 0)
        finally:
            key.Close()
        return True
    except OSError as e:
        print(f"Error writing MSIX startup task state: {e}")
        return False


def _run_msix_startup_task_ps(action: str) -> str:
    """Query or toggle the MSIX Windows StartupTask via PowerShell 5.1 WinRT AsTask."""
    if not IS_WINDOWS:
        return ""
    task_id = MSIX_STARTUP_TASK_ID
    # Windows PowerShell 5.1 returns System.__ComObject for WinRT IAsyncOperation<T>
    # (no .GetAwaiter()), so we MUST bridge via System.WindowsRuntimeSystemExtensions.AsTask.
    preamble = (
        "Add-Type -AssemblyName System.Runtime.WindowsRuntime; "
        "$tTask = [Windows.ApplicationModel.StartupTask,Windows.ApplicationModel,ContentType=WindowsRuntime]; "
        "$tState = [Windows.ApplicationModel.StartupTaskState,Windows.ApplicationModel,ContentType=WindowsRuntime]; "
        "$asTask = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object { "
        "$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' "
        "})[0]; "
        f"$op = $tTask::GetAsync('{task_id}'); "
        "$w1 = $asTask.MakeGenericMethod($tTask).Invoke($null, @($op)); $w1.Wait(); $t = $w1.Result; "
    )
    if action == "status":
        body = preamble + "Write-Output $t.State.ToString()"
    elif action == "enable":
        body = (
            preamble
            + "$op2 = $t.RequestEnableAsync(); "
            + "$w2 = $asTask.MakeGenericMethod($tState).Invoke($null, @($op2)); $w2.Wait(); "
            + "Write-Output $w2.Result.ToString()"
        )
    else:
        body = preamble + "$t.Disable(); Write-Output $t.State.ToString()"
    try:
        creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        proc = subprocess.run(
            ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", body],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
            creationflags=creation_flags,
        )
        lines = [line.strip() for line in (proc.stdout or "").splitlines() if line.strip()]
        return lines[-1] if lines else ""
    except Exception:
        return ""


def _is_startup_approved_disabled(name: str) -> bool:
    """Return True if Task Manager / Windows Startup Apps disabled this HKCU Run entry."""
    if not IS_WINDOWS or winreg is None:
        return False
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_APPROVED_KEY, 0, winreg.KEY_READ)
        try:
            data, _reg_type = winreg.QueryValueEx(key, name)
            if isinstance(data, (bytes, bytearray)) and len(data) >= 1:
                # 0x02 or 0x06 = enabled; 0x03 or odd = disabled by user/policy
                return (data[0] & 0x01) == 1
        except OSError:
            return False
        finally:
            key.Close()
    except Exception as _exc:
        log_swallowed("media_download._is_startup_approved_disabled", _exc)
    return False


def _clear_startup_approved_override(name: str) -> None:
    """Remove any Task Manager disabled override for the Run entry when re-enabling."""
    if not IS_WINDOWS or winreg is None:
        return
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_APPROVED_KEY, 0, winreg.KEY_SET_VALUE)
        try:
            winreg.DeleteValue(key, name)
        except OSError:
            pass
        finally:
            key.Close()
    except Exception as _exc:
        log_swallowed("media_download._clear_startup_approved_override", _exc)


def _autostart_command():
    """Command line used for the Windows auto-start Run entry.

    Packaged runtime: launch the installed executable itself with --autostart.
    Source runtime: launch run.py via pythonw.exe so PYTHONPATH/src is configured
    and no console window flashes on logon.
    """
    if is_packaged_runtime():
        return f'"{sys.executable}" --autostart'
    run_py = get_project_root() / "run.py"
    script_path = str(run_py) if run_py.is_file() else os.path.abspath(__file__)
    python_dir = Path(sys.executable).parent
    windowed_python = python_dir / "pythonw.exe"
    python_path = windowed_python if windowed_python.is_file() else Path(sys.executable)
    return f'"{python_path}" "{script_path}" --autostart'


def is_auto_start_enabled():
    """Check if the application is actually enabled to start with Windows."""
    if not IS_WINDOWS:
        return False
    if _is_msix_packaged():
        reg_state = _read_msix_startup_task_state_registry()
        if reg_state is not None:
            return reg_state in {"Enabled", "EnabledByPolicy"}
        state = _run_msix_startup_task_ps("status")
        return state in {"Enabled", "EnabledByPolicy"}
    if winreg is None:
        return False
    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_RUN_KEY, 0, winreg.KEY_READ)
        try:
            for name in (AUTOSTART_RUN_NAME, *AUTOSTART_LEGACY_RUN_NAMES):
                try:
                    val, _ = winreg.QueryValueEx(key, name)
                    if val and not _is_startup_approved_disabled(name):
                        return True
                except OSError:
                    continue
            return False
        finally:
            key.Close()
    except Exception as e:
        print(f"Error checking auto-start: {e}")
        return False


# For MSIX installs, avoid blocking module startup with WinRT PowerShell; refreshed async below.
auto_start_enabled = False if _is_msix_packaged() else is_auto_start_enabled()


def toggle_auto_start():
    """Toggle auto-start with Windows (supports MSIX StartupTask and Win32 HKCU Run)."""
    global auto_start_enabled
    if not IS_WINDOWS:
        auto_start_enabled = False
        if 'auto_start_var' in globals():
            auto_start_var.set(False)
        messagebox.showinfo("Not Supported", "Auto-start is available on Windows only.")
        return

    desired = bool(auto_start_var.get()) if 'auto_start_var' in globals() else not auto_start_enabled

    if _is_msix_packaged():
        # Direct registry write: spawned powershell has no package identity on
        # many Windows builds, so WinRT toggle calls silently fail (see
        # _write_msix_startup_task_state docstring). This is instant (<1ms).
        ok = _write_msix_startup_task_state(desired)
        if ok:
            # Confirm what Windows actually recorded before trusting the UI.
            state = _read_msix_startup_task_state_registry() or ""
            actual = state in {"Enabled", "EnabledByPolicy"} if state else desired
            auto_start_enabled = actual
            if 'auto_start_var' in globals():
                auto_start_var.set(actual)
            log(f"Auto-start with Windows: {state or ('Enabled' if actual else 'Disabled')}")
        else:
            auto_start_enabled = is_auto_start_enabled()
            if 'auto_start_var' in globals():
                auto_start_var.set(auto_start_enabled)
            log("Auto-start with Windows: could not change (registry write failed)")
        return

    if winreg is None:
        auto_start_enabled = False
        if 'auto_start_var' in globals():
            auto_start_var.set(False)
        return

    try:
        key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, AUTOSTART_RUN_KEY, 0, winreg.KEY_SET_VALUE)
        if desired:
            winreg.SetValueEx(key, AUTOSTART_RUN_NAME, 0, winreg.REG_SZ, _autostart_command())
            _clear_startup_approved_override(AUTOSTART_RUN_NAME)
            for legacy_name in AUTOSTART_LEGACY_RUN_NAMES:
                try:
                    winreg.DeleteValue(key, legacy_name)
                except OSError:
                    pass
            print("Auto-start enabled")
        else:
            for name in (AUTOSTART_RUN_NAME, *AUTOSTART_LEGACY_RUN_NAMES):
                try:
                    winreg.DeleteValue(key, name)
                except OSError:
                    pass
            print("Auto-start disabled")
        key.Close()
        auto_start_enabled = desired
    except Exception as e:
        print(f"Error toggling auto-start: {e}")
        auto_start_enabled = is_auto_start_enabled()
        if 'auto_start_var' in globals():
            auto_start_var.set(auto_start_enabled)

def is_packaged_runtime():
    """Return True when running as a packaged Windows executable (PyInstaller)."""
    executable_name = Path(sys.executable).name.lower()
    if not IS_WINDOWS or executable_name in {'python.exe', 'pythonw.exe'}:
        return False
    if getattr(sys, 'frozen', False):
        return True
    if globals().get('__compiled__') is not None:
        return True
    return executable_name.endswith('.exe')


def runtime_kind() -> str:
    """Return 'msix', 'exe', or 'source' so Store builds never run NSIS self-updates."""
    if _is_msix_packaged():
        return "msix"
    if is_packaged_runtime():
        return "exe"
    return "source"


_SINGLE_INSTANCE_MUTEX = None
_SHOW_REQUEST_EVENT = None

_SHOW_REQUEST_EVENT_NAME = "Local\\AnsNewTech.MediaDownloader.ShowRequest"
_WAIT_OBJECT_0 = 0
_EVENT_MODIFY_STATE = 0x0002


def _setup_single_instance_win32_prototypes() -> None:
    """Declare the Win32 prototypes used by the single-instance handshake."""
    from ctypes import wintypes

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.GetLastError.argtypes = []
    kernel32.GetLastError.restype = wintypes.DWORD
    kernel32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.OpenEventW.restype = wintypes.HANDLE
    kernel32.SetEvent.argtypes = [wintypes.HANDLE]
    kernel32.SetEvent.restype = wintypes.BOOL
    kernel32.ResetEvent.argtypes = [wintypes.HANDLE]
    kernel32.ResetEvent.restype = wintypes.BOOL
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL


def _acquire_single_instance_or_focus() -> bool:
    """Ensure only one Media Downloader instance runs.

    Returns True when this process is the primary instance. A second launch
    signals the primary through a named Win32 event and returns False; the
    primary then reveals its window through the normal Tk path (show_window()),
    which lets Tk/DWM map and composite the surface correctly.

    Never use raw ShowWindow/SetForegroundWindow to reveal a withdrawn Tk
    window: it bypasses Tk's window-manager machinery, so the window maps
    internally but DWM never composites it — leaving a blank white client
    area with dead clicks (the "blank window on launch" bug).
    """
    global _SINGLE_INSTANCE_MUTEX, _SHOW_REQUEST_EVENT
    if not IS_WINDOWS:
        return True
    if os.environ.get("MEDIA_DOWNLOADER_ALLOW_MULTI_INSTANCE") == "1":
        return True
    try:
        _setup_single_instance_win32_prototypes()
        kernel32 = ctypes.windll.kernel32

        mutex = kernel32.CreateMutexW(None, False, "Local\\AnsNewTech.MediaDownloader.SingleInstance")
        if mutex:
            _SINGLE_INSTANCE_MUTEX = mutex
            if int(kernel32.GetLastError()) == 183:  # ERROR_ALREADY_EXISTS
                # Another instance owns the mutex: grant foreground rights and
                # signal it to show its window via the show-request event, then exit.
                try:
                    user32 = ctypes.windll.user32
                    user32.AllowSetForegroundWindow.argtypes = [wintypes.DWORD]
                    user32.AllowSetForegroundWindow.restype = wintypes.BOOL
                    user32.AllowSetForegroundWindow(0xFFFFFFFF)  # ASFW_ANY
                except Exception as _exc:
                    log_swallowed("media_download._acquire_single_instance_or_focus", _exc)
                try:
                    event = kernel32.OpenEventW(_EVENT_MODIFY_STATE, False, _SHOW_REQUEST_EVENT_NAME)
                    if event:
                        kernel32.SetEvent(event)
                        kernel32.CloseHandle(event)
                except Exception as _exc:
                    log_swallowed("media_download._acquire_single_instance_or_focus", _exc)
                return False

            # Primary instance: create the show-request event later launches
            # will signal.
            try:
                event = kernel32.CreateEventW(None, True, False, _SHOW_REQUEST_EVENT_NAME)
                if event:
                    _SHOW_REQUEST_EVENT = event
            except Exception as _exc:
                log_swallowed("media_download._acquire_single_instance_or_focus", _exc)
    except Exception as _exc:
        log_swallowed("media_download._acquire_single_instance_or_focus", _exc)
    return True


def _release_single_instance_handles() -> None:
    """Release the Win32 single-instance mutex and show-request event on exit."""
    global _SINGLE_INSTANCE_MUTEX, _SHOW_REQUEST_EVENT
    if not IS_WINDOWS:
        return
    try:
        kernel32 = ctypes.windll.kernel32
        for handle in (_SHOW_REQUEST_EVENT, _SINGLE_INSTANCE_MUTEX):
            if handle:
                try:
                    kernel32.CloseHandle(handle)
                except Exception as _exc:
                    log_swallowed("media_download._release_single_instance_handles", _exc)
    except Exception as _exc:
        log_swallowed("media_download._release_single_instance_handles", _exc)
    _SHOW_REQUEST_EVENT = None
    _SINGLE_INSTANCE_MUTEX = None


def _poll_show_request():
    """Show the main window when a second launch signals the show-request event."""
    if _SHOW_REQUEST_EVENT:
        try:
            kernel32 = ctypes.windll.kernel32
            if int(kernel32.WaitForSingleObject(_SHOW_REQUEST_EVENT, 0)) == _WAIT_OBJECT_0:
                kernel32.ResetEvent(_SHOW_REQUEST_EVENT)
                show_window()
        except Exception as _exc:
            log_swallowed("media_download._poll_show_request", _exc)
    try:
        if root.winfo_exists():
            root.after(150, _poll_show_request)
    except Exception as _exc:
        log_swallowed("media_download._poll_show_request", _exc)

def get_update_headers():
    """Common headers for GitHub release requests."""
    return {
        'Accept': 'application/vnd.github.v3+json',
        'User-Agent': f'Yamin-media-downloader/{CURRENT_VERSION}'
    }

def get_runtime_update_mode():
    """Describe how updates behave in the current runtime."""
    return "packaged-exe" if is_packaged_runtime() else "source-python"

def get_preferred_update_asset(release, require_installer=False):
    """Pick the safest release asset for the updater."""
    assets = release.get('assets', [])
    exe_assets = [asset for asset in assets if asset.get('name', '').lower().endswith('.exe')]
    installer_assets = [
        asset for asset in exe_assets
        if any(keyword in asset.get('name', '').lower() for keyword in ('setup', 'installer'))
    ]

    if require_installer:
        return installer_assets[0] if installer_assets else None
    if installer_assets:
        return installer_assets[0]
    return exe_assets[0] if exe_assets else None

def close_debug_update_window():
    """Close the Update System window."""
    global debug_update_window, _update_system_progress
    _update_system_progress = None
    if debug_update_window and debug_update_window.winfo_exists():
        debug_update_window.destroy()
    debug_update_window = None

def copy_debug_report(report_text):
    """Copy the debug update report to the clipboard."""
    try:
        root.clipboard_clear()
        root.clipboard_append(report_text)
        root.update()
        messagebox.showinfo("Copied", "The debug update report has been copied to the clipboard.")
    except Exception as e:
        messagebox.showerror("Copy Failed", f"Could not copy the report:\n{e}")

def normalize_error_details(details, remove_prefix=None):
    """Clean repetitive exception text for display."""
    if details is None:
        return ""

    cleaned = str(details).strip()
    if remove_prefix and cleaned.lower().startswith(remove_prefix.lower()):
        cleaned = cleaned[len(remove_prefix):].lstrip(": -")
    return cleaned

def close_error_dialog():
    """Close the custom error dialog."""
    global error_dialog_window
    if error_dialog_window and error_dialog_window.winfo_exists():
        error_dialog_window.destroy()
    error_dialog_window = None

def copy_error_details(details):
    """Copy error details to the clipboard."""
    try:
        root.clipboard_clear()
        root.clipboard_append(details)
        root.update()
        messagebox.showinfo("Copied", "Error details copied to the clipboard.")
    except Exception as e:
        messagebox.showerror("Copy Failed", f"Could not copy the error details:\n{e}")

def show_error_dialog(title, summary, details="", suggestion=""):
    """Show a nicer custom error dialog instead of a raw messagebox (thread-safe)."""
    global error_dialog_window
    if threading.current_thread() is not threading.main_thread():
        if "ui_queue" in globals():
            ui_queue.put(
                lambda t=title, s=summary, d=details, g=suggestion: show_error_dialog(t, s, d, g)
            )
        return

    if error_dialog_window and error_dialog_window.winfo_exists():
        error_dialog_window.destroy()

    error_dialog_window = tk.Toplevel(root)
    error_dialog_window.title(title)
    error_dialog_window.geometry("640x420")
    error_dialog_window.minsize(580, 360)
    error_dialog_window.configure(bg=THEME['bg'])
    error_dialog_window.transient(root)
    error_dialog_window.protocol("WM_DELETE_WINDOW", close_error_dialog)
    apply_window_icon(error_dialog_window, app_id="needyamin.media_downloader")

    outer = tk.Frame(error_dialog_window, bg=THEME['bg'])
    outer.pack(fill='both', expand=True, padx=20, pady=20)

    header_card = tk.Frame(
        outer,
        bg='#fff3f3',
        bd=0,
        relief='flat',
        highlightthickness=1,
        highlightbackground=THEME['border'],
        highlightcolor=THEME['border'],
    )
    header_card.pack(fill='x', pady=(0, 14))

    icon_box = tk.Label(
        header_card,
        text="!",
        font=('Segoe UI', 26, 'bold'),
        bg='#F44336',
        fg='white',
        width=2,
        height=1,
    )
    icon_box.pack(side='left', padx=18, pady=18)

    header_text = tk.Frame(header_card, bg='#fff3f3')
    header_text.pack(fill='both', expand=True, padx=(0, 18), pady=18)

    tk.Label(
        header_text,
        text=title,
        font=('Segoe UI', 16, 'bold'),
        bg='#fff3f3',
        fg=THEME['error'],
        anchor='w',
    ).pack(anchor='w')

    tk.Label(
        header_text,
        text=summary,
        font=('Segoe UI', 10),
        bg='#fff3f3',
        fg=THEME['fg'],
        anchor='w',
        justify='left',
        wraplength=470,
    ).pack(anchor='w', pady=(6, 0))

    body_card = tk.Frame(
        outer,
        bg='white',
        bd=0,
        relief='flat',
        highlightthickness=1,
        highlightbackground=THEME['border'],
        highlightcolor=THEME['border'],
    )
    body_card.pack(fill='both', expand=True)
    body_card.grid_rowconfigure(1, weight=1)
    body_card.grid_columnconfigure(0, weight=1)

    if suggestion:
        tk.Label(
            body_card,
            text=suggestion,
            font=('Segoe UI', 10),
            bg='white',
            fg=THEME['fg'],
            justify='left',
            wraplength=580,
        ).grid(row=0, column=0, sticky='w', padx=18, pady=(16, 10))

    details_text = tk.Text(
        body_card,
        wrap='word',
        font=('Consolas', 10),
        bg=THEME['light_gray'],
        fg=THEME['fg'],
        relief='flat',
        padx=12,
        pady=12,
        height=8,
    )
    details_text.grid(row=1, column=0, sticky='nsew', padx=(18, 0), pady=(0, 16))

    details_scroll = ttk.Scrollbar(body_card, orient='vertical', command=details_text.yview)
    details_scroll.grid(row=1, column=1, sticky='ns', padx=(0, 18), pady=(0, 16))
    details_text.configure(yscrollcommand=details_scroll.set)
    details_text.insert('1.0', details if details else "No additional details available.")
    details_text.config(state='disabled')

    button_row = tk.Frame(outer, bg=THEME['bg'])
    button_row.pack(fill='x', pady=(14, 0))

    tk.Button(
        button_row,
        text="Copy Details",
        bg=THEME['light_gray'],
        fg=THEME['fg'],
        activebackground=THEME['border'],
        activeforeground=THEME['fg'],
        relief='flat',
        cursor='hand2',
        padx=16,
        pady=7,
        command=lambda: copy_error_details(details if details else "No additional details available."),
    ).pack(side='left')

    tk.Button(
        button_row,
        text="Close",
        bg=THEME['primary'],
        fg='white',
        activebackground=THEME['secondary'],
        activeforeground='white',
        relief='flat',
        cursor='hand2',
        padx=16,
        pady=7,
        command=close_error_dialog,
    ).pack(side='right')

    error_dialog_window.after_idle(lambda: center_window(error_dialog_window, root))


def focus_url_entry(select_existing=False):
    """Bring focus back to the main URL field."""
    try:
        if "show_window" in globals():
            show_window()
        else:
            root.deiconify()
            root.lift()
            root.focus_force()
    except Exception as _exc:
        log_swallowed("media_download.focus_url_entry", _exc)

    if 'url_entry' not in globals():
        return

    try:
        url_entry.focus_set()
        if select_existing:
            url_entry.selection_range(0, tk.END)
        url_entry.icursor(tk.END)
    except Exception as _exc:
        log_swallowed("media_download.focus_url_entry", _exc)


def close_url_dialog_and_focus():
    """Close the active dialog and move the user back to the URL field."""
    close_error_dialog()
    focus_url_entry(select_existing=True)


def paste_clipboard_into_url_entry():
    """Paste the clipboard into the main URL field when possible."""
    clipboard_text = ""
    try:
        clipboard_text = pyperclip.paste().strip()
    except Exception:
        clipboard_text = ""

    if 'url_entry' in globals() and clipboard_text:
        try:
            url_entry.delete(0, tk.END)
            url_entry.insert(0, clipboard_text)
            schedule_url_preview_refresh()
        except Exception as _exc:
            log_swallowed("media_download.paste_clipboard_into_url_entry", _exc)

    close_url_dialog_and_focus()


def show_url_validation_dialog(current_text=""):
    """Show a styled URL guidance dialog instead of a plain warning popup."""
    global error_dialog_window

    if error_dialog_window and error_dialog_window.winfo_exists():
        error_dialog_window.destroy()

    current_text = str(current_text or "").strip()
    is_invalid = bool(current_text)
    title = "Paste a Media URL" if not is_invalid else "Check the URL Format"
    summary = (
        "Add a video or audio link to start the download."
        if not is_invalid
        else "The text in the URL box is not a complete web link yet."
    )
    helper_text = (
        "Copy a full media page link from your browser, then paste it into the main URL field."
        if not is_invalid
        else "A valid media link must begin with http:// or https:// before the downloader can use it."
    )
    details_text = (
        "The URL field is currently empty."
        if not is_invalid
        else f"Current text:\n{current_text}"
    )

    error_dialog_window = tk.Toplevel(root)
    error_dialog_window.title(title)
    error_dialog_window.geometry("620x360")
    error_dialog_window.minsize(560, 320)
    error_dialog_window.configure(bg=THEME['bg'])
    error_dialog_window.transient(root)
    error_dialog_window.protocol("WM_DELETE_WINDOW", close_error_dialog)
    apply_window_icon(error_dialog_window, app_id="needyamin.media_downloader")

    outer = tk.Frame(error_dialog_window, bg=THEME['bg'])
    outer.pack(fill='both', expand=True, padx=20, pady=20)

    header_card = tk.Frame(
        outer,
        bg='#EEF6FF',
        bd=0,
        relief='flat',
        highlightthickness=1,
        highlightbackground=THEME['border'],
        highlightcolor=THEME['border'],
    )
    header_card.pack(fill='x', pady=(0, 14))

    icon_box = tk.Label(
        header_card,
        text="URL",
        font=('Segoe UI', 11, 'bold'),
        bg=THEME['secondary'],
        fg='white',
        padx=14,
        pady=12,
    )
    icon_box.pack(side='left', padx=18, pady=18)

    header_text = tk.Frame(header_card, bg='#EEF6FF')
    header_text.pack(fill='both', expand=True, padx=(0, 18), pady=18)

    tk.Label(
        header_text,
        text=title,
        font=('Segoe UI', 16, 'bold'),
        bg='#EEF6FF',
        fg=THEME['secondary'],
        anchor='w',
    ).pack(anchor='w')

    tk.Label(
        header_text,
        text=summary,
        font=('Segoe UI', 10),
        bg='#EEF6FF',
        fg=THEME['fg'],
        anchor='w',
        justify='left',
        wraplength=440,
    ).pack(anchor='w', pady=(6, 0))

    body_card = tk.Frame(
        outer,
        bg='white',
        bd=0,
        relief='flat',
        highlightthickness=1,
        highlightbackground=THEME['border'],
        highlightcolor=THEME['border'],
    )
    body_card.pack(fill='both', expand=True)

    tk.Label(
        body_card,
        text="What to do",
        font=('Segoe UI', 11, 'bold'),
        bg='white',
        fg=THEME['fg'],
        anchor='w',
    ).pack(anchor='w', padx=18, pady=(16, 6))

    tk.Label(
        body_card,
        text=helper_text,
        font=('Segoe UI', 10),
        bg='white',
        fg=THEME['gray'],
        justify='left',
        wraplength=560,
    ).pack(anchor='w', padx=18)

    detail_card = tk.Frame(
        body_card,
        bg=THEME['light_gray'],
        bd=0,
        relief='flat',
        highlightthickness=1,
        highlightbackground=THEME['border'],
        highlightcolor=THEME['border'],
    )
    detail_card.pack(fill='x', padx=18, pady=14)

    tk.Label(
        detail_card,
        text=details_text,
        font=('Segoe UI', 10),
        bg=THEME['light_gray'],
        fg=THEME['fg'],
        justify='left',
        anchor='w',
        padx=12,
        pady=12,
        wraplength=530,
    ).pack(fill='x')

    tk.Label(
        body_card,
        text="Example: https://www.youtube.com/watch?v=example",
        font=('Consolas', 10),
        bg='white',
        fg=THEME['secondary'],
        anchor='w',
    ).pack(anchor='w', padx=18, pady=(0, 16))

    button_row = tk.Frame(outer, bg=THEME['bg'])
    button_row.pack(fill='x')

    tk.Button(
        button_row,
        text="Paste Clipboard",
        bg=THEME['light_gray'],
        fg=THEME['fg'],
        activebackground=THEME['border'],
        activeforeground=THEME['fg'],
        relief='flat',
        cursor='hand2',
        padx=16,
        pady=7,
        command=paste_clipboard_into_url_entry,
    ).pack(side='left')

    tk.Button(
        button_row,
        text="Go to URL Box",
        bg=THEME['primary'],
        fg='white',
        activebackground=THEME['secondary'],
        activeforeground='white',
        relief='flat',
        cursor='hand2',
        padx=16,
        pady=7,
        command=close_url_dialog_and_focus,
    ).pack(side='right')

    error_dialog_window.after_idle(lambda: center_window(error_dialog_window, root))


def show_url_validation_dialog_threadsafe(current_text=""):
    """Show the styled URL guidance dialog from any thread."""
    if threading.current_thread() is threading.main_thread():
        show_url_validation_dialog(current_text)
    elif 'ui_queue' in globals():
        ui_queue.put(lambda text=current_text: show_url_validation_dialog(text))


def validate_main_download_url():
    """Validate the main URL box before starting a site download."""
    url = url_entry.get().strip() if 'url_entry' in globals() else ""
    if not url:
        show_url_validation_dialog("")
        return None
    if not url.startswith(('http://', 'https://')):
        log(f"URL validation failed: {url}")
        show_url_validation_dialog(url)
        return None
    return url

def _last_update_check_label():
    try:
        if UPDATE_CHECK_FILE.exists():
            last_check = float(UPDATE_CHECK_FILE.read_text(encoding="utf-8").strip())
            return time.ctime(last_check)
    except Exception as _exc:
        log_swallowed("media_download._last_update_check_label", _exc)
    return "Not checked yet"


def _update_system_widgets():
    window = debug_update_window
    if window is None or not window.winfo_exists():
        return None
    return getattr(window, "_update_widgets", None)


def refresh_update_system_ui(info=None, status=None, apply_enabled=None):
    """Refresh the Update System window from any thread."""
    info = info if info is not None else _update_system_state.get("release_info")

    def apply():
        widgets = _update_system_widgets()
        if widgets is None:
            return
        widgets["current"].set(f"v{CURRENT_VERSION}")
        widgets["runtime"].set("Installed app" if is_packaged_runtime() else "Source (python run.py)")
        widgets["last_check"].set(_last_update_check_label())
        if info:
            widgets["latest"].set(f"v{info.get('latest_version') or '—'}")
            if info.get("ok"):
                if info.get("is_newer"):
                    widgets["status"].set(f"New version {info.get('latest_version')} is available.")
                    widgets["status_color"](THEME.get("success") or "#16A34A")
                else:
                    widgets["status"].set("You already have the latest version.")
                    widgets["status_color"](THEME.get("primary"))
            else:
                widgets["status"].set(info.get("error") or "Could not check for updates.")
                widgets["status_color"](THEME.get("error"))
            widgets["note"].set(info.get("comparison") or info.get("error") or "")
        if status:
            widgets["status"].set(status)
        if apply_enabled is not None:
            widgets["apply_btn"].configure(
                state="normal" if apply_enabled else "disabled",
                bg=THEME["primary"] if apply_enabled else "#90A4AE",
            )

    if "_run_on_ui" in globals():
        _run_on_ui(apply)
    elif threading.current_thread() is threading.main_thread():
        apply()
    elif "ui_queue" in globals():
        ui_queue.put(apply)


def open_update_system(start_check=True, auto_apply=False):
    """Open the live updater window without blocking the main UI."""
    global debug_update_window, _update_system_progress

    _update_system_state["auto_apply"] = bool(auto_apply)

    if debug_update_window is not None and debug_update_window.winfo_exists():
        debug_update_window.lift()
        debug_update_window.focus_force()
        if start_check:
            start_app_update_check(user_initiated=True)
        return debug_update_window

    win = tk.Toplevel(root)
    debug_update_window = win
    win.title("Check for Updates")
    win.geometry("520x400")
    win.minsize(480, 360)
    win.configure(bg=THEME["bg"])
    win.transient(root)
    win.protocol("WM_DELETE_WINDOW", close_debug_update_window)
    win.bind("<Escape>", lambda _e: close_debug_update_window())
    apply_window_icon(win, app_id="needyamin.media_downloader")

    outer = tk.Frame(win, bg=THEME["bg"])
    outer.pack(fill="both", expand=True, padx=20, pady=18)

    tk.Label(outer, text="Update System", font=("Segoe UI", 16, "bold"), bg=THEME["bg"], fg=THEME["primary"]).pack(anchor="w")
    tk.Label(
        outer,
        text="Checks GitHub in the background. The app stays usable while an update downloads.",
        font=("Segoe UI", 9),
        bg=THEME["bg"],
        fg=THEME["gray"],
        wraplength=470,
        justify="left",
    ).pack(anchor="w", pady=(2, 14))

    card = tk.Frame(outer, bg=THEME["light_gray"], highlightthickness=1, highlightbackground=THEME["border"])
    card.pack(fill="x")
    current_var = tk.StringVar(value=f"v{CURRENT_VERSION}")
    latest_var = tk.StringVar(value="Checking…")
    runtime_var = tk.StringVar(value="Installed app" if is_packaged_runtime() else "Source (python run.py)")
    last_check_var = tk.StringVar(value=_last_update_check_label())
    status_var = tk.StringVar(value="Checking for updates…")
    note_var = tk.StringVar(value="")

    rows = (
        ("Current version", current_var),
        ("Latest version", latest_var),
        ("Runtime", runtime_var),
        ("Last check", last_check_var),
    )
    for index, (label, variable) in enumerate(rows):
        tk.Label(card, text=label, font=("Segoe UI", 9, "bold"), bg=THEME["light_gray"], fg=THEME["fg"]).grid(
            row=index, column=0, sticky="w", padx=14, pady=(10 if index == 0 else 4, 4)
        )
        tk.Label(card, textvariable=variable, font=("Segoe UI", 9), bg=THEME["light_gray"], fg=THEME["fg"]).grid(
            row=index, column=1, sticky="w", padx=(8, 14), pady=(10 if index == 0 else 4, 4)
        )
    card.grid_columnconfigure(1, weight=1)

    status_label_widget = tk.Label(
        outer,
        textvariable=status_var,
        font=("Segoe UI", 10, "bold"),
        bg=THEME["bg"],
        fg=THEME["primary"],
        wraplength=470,
        justify="left",
    )
    status_label_widget.pack(anchor="w", pady=(14, 2))
    tk.Label(outer, textvariable=note_var, font=("Segoe UI", 9), bg=THEME["bg"], fg=THEME["gray"], wraplength=470, justify="left").pack(anchor="w")

    _update_system_progress = DependencyProgressPanel(
        outer,
        background=THEME["bg"],
        foreground=THEME["fg"],
        muted=THEME["gray"],
        bar_style="Modern.Horizontal.TProgressbar",
        wraplength=470,
        use_ttk=False,
        layout="pack",
        layout_kwargs={"fill": "x", "pady": (12, 0)},
    )

    button_row = tk.Frame(outer, bg=THEME["bg"])
    button_row.pack(fill="x", pady=(16, 0))

    def _small_btn(parent, text, command, *, primary=False):
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=("Segoe UI", 9, "bold" if primary else "normal"),
            bg=THEME["primary"] if primary else "#ffffff",
            fg="#ffffff" if primary else THEME["fg"],
            disabledforeground="#ffffff" if primary else "#9E9E9E",
            activebackground=THEME["secondary"] if primary else THEME["border"],
            activeforeground="#ffffff" if primary else THEME["fg"],
            relief="flat",
            bd=0,
            highlightthickness=0 if primary else 1,
            highlightbackground=THEME["border"],
            cursor="hand2",
            padx=12,
            pady=7,
        )

    apply_btn = _small_btn(button_row, "Install Update", lambda: apply_available_update(user_initiated=True), primary=True)
    apply_btn.pack(side="left")
    apply_btn.configure(state="disabled", bg="#90A4AE")
    _small_btn(button_row, "Check Again", lambda: start_app_update_check(user_initiated=True)).pack(side="left", padx=(8, 0))
    _small_btn(button_row, "Open Release", lambda: webbrowser.open(
        (_update_system_state.get("release_info") or {}).get("release_url")
        or f"https://github.com/{REPO_OWNER}/{REPO_NAME}/releases/latest"
    )).pack(side="left", padx=(8, 0))
    _small_btn(button_row, "Close", close_debug_update_window).pack(side="right")

    def status_color(color):
        status_label_widget.configure(fg=color)

    win._update_widgets = {
        "current": current_var,
        "latest": latest_var,
        "runtime": runtime_var,
        "last_check": last_check_var,
        "status": status_var,
        "note": note_var,
        "apply_btn": apply_btn,
        "status_color": status_color,
    }

    win.after_idle(lambda: center_window(win, root))
    win.lift()
    win.focus_force()
    if start_check:
        start_app_update_check(user_initiated=True)
    return win


def debug_update_check():
    """Same as Check for Updates — kept as an alias."""
    set_status_threadsafe("Checking for app updates in background...")
    open_update_system(start_check=True, auto_apply=True)

# Create main window (stay withdrawn until all widgets, menus & icons are fully built
# so Windows DWM never flashes a blank white surface during startup)

# Acquire the single-instance mutex BEFORE creating any Tk window (only when
# launched as __main__, never when imported by tests/tools): a losing second
# instance must exit without ever creating a same-titled "Media Downloader"
# window that could confuse cross-process window lookups.
if __name__ == "__main__" and not _acquire_single_instance_or_focus():
    sys.exit(0)

# Set Windows taskbar AppUserModelID BEFORE creating tk.Tk() so Windows never
# binds the taskbar icon to python.exe.
try:
    set_windows_app_user_model_id("needyamin.media_downloader")
except Exception as _exc:
    log_swallowed("media_download.module", _exc)

root = tk.Tk()
root.withdraw()
root.title("Media Downloader")
root.geometry("880x840")
root.minsize(760, 740)
root.configure(bg=THEME['bg'])

# Watch for show requests from later launches and reveal the window through
# the clean Tk path (deiconify/lift/focus/repaint) instead of raw Win32 calls.
if _SHOW_REQUEST_EVENT:
    root.after(150, _poll_show_request)

# Quality settings variables
video_quality_var = tk.StringVar(value=quality_settings['video_quality'])
audio_quality_var = tk.StringVar(value=quality_settings['audio_quality'])
format_var = tk.StringVar(value=quality_settings['format'])
download_path_var = tk.StringVar(value=str(downloads_path))

# Auto-start with Windows (on by default for fresh installs via the installer;
# this checkbox mirrors and controls the registry Run entry).
auto_start_var = tk.BooleanVar(value=auto_start_enabled)

def refresh_output_directories(selected_root=None):
    """Point every download type at the chosen folder (no subfolders)."""
    global downloads_path, video_output_dir, audio_output_dir, playlist_output_dir, direct_output_dir

    if selected_root is not None:
        downloads_path = normalize_download_root(selected_root)

    video_output_dir = downloads_path
    audio_output_dir = downloads_path
    playlist_output_dir = downloads_path
    direct_output_dir = downloads_path

def current_max_files_value():
    """Read the current max-files value from the UI or saved settings."""
    if 'max_files_entry' in globals():
        return sanitize_max_files(max_files_entry.get())
    return sanitize_max_files(app_settings.get('max_files', '100'))

def is_youtube_url(url):
    """Return True when a URL points at YouTube."""
    try:
        hostname = normalize_domain_name(urlparse(url).hostname)
    except Exception:
        return False
    return hostname in {"youtube.com", "youtu.be", "www.youtube.com", "m.youtube.com"}

def strip_youtube_playlist_context(url):
    """Remove playlist-related query params so a single YouTube video stays a single video."""
    try:
        parsed = urlparse(url)
        query_pairs = [
            (key, value)
            for key, value in parse_qsl(parsed.query, keep_blank_values=True)
            if key.lower() not in {"list", "index", "start_radio"}
        ]
        return urlunparse(parsed._replace(query=urlencode(query_pairs, doseq=True)))
    except Exception:
        return url

def get_available_ytdlp_js_runtimes():
    """Detect supported yt-dlp JavaScript runtimes available on this system."""
    runtimes = {}
    runtime_binaries = {
        "node": ["node"],
        "deno": ["deno"],
        "bun": ["bun"],
    }
    for runtime, binary_names in runtime_binaries.items():
        if any(shutil.which(binary_name) for binary_name in binary_names):
            runtimes[runtime] = {}
    return runtimes

def get_available_browser_cookie_sources():
    """Return browser names that likely have cookie databases available."""
    candidates = []
    if IS_WINDOWS:
        local_appdata = Path(os.environ.get("LOCALAPPDATA", ""))
        roaming_appdata = Path(os.environ.get("APPDATA", ""))
        browser_paths = [
            ("firefox", roaming_appdata / "Mozilla" / "Firefox" / "Profiles"),
            ("edge", local_appdata / "Microsoft" / "Edge" / "User Data"),
            ("chrome", local_appdata / "Google" / "Chrome" / "User Data"),
            ("brave", local_appdata / "BraveSoftware" / "Brave-Browser" / "User Data"),
        ]
    elif sys.platform.startswith("linux"):
        home = Path.home()
        browser_paths = [
            ("firefox", home / ".mozilla" / "firefox"),
            ("chromium", home / ".config" / "chromium"),
            ("chrome", home / ".config" / "google-chrome"),
            ("edge", home / ".config" / "microsoft-edge"),
            ("brave", home / ".config" / "BraveSoftware" / "Brave-Browser"),
        ]
    else:
        browser_paths = []

    for browser_name, browser_path in browser_paths:
        if browser_path.exists() and browser_name not in candidates:
            candidates.append(browser_name)
    return candidates

def is_youtube_bot_or_login_error(error):
    """Detect common anti-bot, cookie, and sign-in challenge failures."""
    error_text = str(error).lower()
    indicators = [
        "http error 429",
        "http error 403",
        "sign in to confirm you’re not a bot",
        "sign in to confirm you're not a bot",
        "login_required",
        "cookies-from-browser",
        "use --cookies",
        "sign in",
        "logged-in",
        "logged in",
        "no supported javascript runtime",
    ]
    return any(indicator in error_text for indicator in indicators)


def _is_browser_cookie_read_error(error):
    """Return True when a cookie fallback failed locally reading/decrypting a browser DB."""
    error_text = str(error).lower()
    cookie_db_indicators = [
        "could not copy",
        "cookie database",
        "failed to decrypt",
        "dpapi",
        "could not find",
        "permission denied",
        "keyring",
    ]
    return any(indicator in error_text for indicator in cookie_db_indicators)


def try_extract_info_with_youtube_fallbacks(url, ydl_opts, extract_error):
    """Retry extraction with browser cookies when anti-bot or login protection triggers."""
    if not is_youtube_bot_or_login_error(extract_error):
        return None, None, extract_error

    browser_sources = get_available_browser_cookie_sources()
    if not browser_sources:
        return None, None, extract_error

    last_error = extract_error
    for browser_name in browser_sources:
        retry_opts = dict(ydl_opts)
        retry_opts['ignoreerrors'] = False
        retry_opts['cookiesfrombrowser'] = (browser_name,)
        try:
            log(f"Trying browser-cookie fallback with {browser_name}...")
            candidate_ydl = yt_dlp.YoutubeDL(retry_opts)
            info = candidate_ydl.extract_info(url, download=False)
            if info:
                log(f"Extraction succeeded using {browser_name} browser cookies.")
                return candidate_ydl, info, None
        except Exception as cookie_error:
            debug_log(f"{browser_name} cookie fallback failed: {cookie_error}")
            # Preserve the real site/extractor error instead of replacing it with
            # local Chrome DPAPI or locked Edge cookie DB read errors.
            if not _is_browser_cookie_read_error(cookie_error):
                last_error = cookie_error

    return None, None, last_error

def collect_app_settings():
    """Collect current application settings for persistence."""
    settings = default_app_settings()
    settings['download_root'] = str(downloads_path)
    settings['video_quality'] = video_quality_var.get() if 'video_quality_var' in globals() else quality_settings['video_quality']
    settings['audio_quality'] = audio_quality_var.get() if 'audio_quality_var' in globals() else quality_settings['audio_quality']
    settings['format'] = format_var.get() if 'format_var' in globals() else quality_settings['format']
    settings['download_playlist'] = bool(download_playlist.get()) if 'download_playlist' in globals() else app_settings.get('download_playlist', False)
    settings['max_files'] = current_max_files_value()
    settings['auto_update_packages'] = bool(auto_update_packages_var.get()) if 'auto_update_packages_var' in globals() else app_settings.get('auto_update_packages', True)
    settings['auto_catch_direct_links'] = bool(auto_catch_direct_links_var.get()) if 'auto_catch_direct_links_var' in globals() else app_settings.get('auto_catch_direct_links', True)
    if isinstance(app_settings.get('tool_hotkeys'), dict):
        settings['tool_hotkeys'] = dict(app_settings['tool_hotkeys'])
    return settings

def save_app_settings():
    """Persist current application settings to disk."""
    global app_settings
    try:
        app_settings = collect_app_settings()
        settings_path = Path(SETTINGS_FILE).resolve()
        settings_path.write_text(json.dumps(app_settings, indent=2), encoding='utf-8')
    except Exception as e:
        print(f"Error saving settings: {e}")

def update_download_path_display():
    """Keep the visible download path label in sync."""
    if 'download_path_var' in globals():
        download_path_var.set(str(downloads_path))

def check_internet_connection():
    """Return True when internet appears reachable."""
    test_urls = (
        "https://clients3.google.com/generate_204",
        "https://www.cloudflare.com/cdn-cgi/trace",
    )
    for test_url in test_urls:
        try:
            response = requests.get(test_url, timeout=3)
            if response.status_code < 500:
                return True
        except Exception:
            continue
    return False

def apply_download_root(selected_root, persist=True):
    """Apply a new root download folder and refresh dependent state."""
    refresh_output_directories(selected_root)
    verify_output_directories()
    update_download_path_display()
    if 'status_label' in globals():
        status_label.config(text=f"Download folder: {downloads_path}")
    if persist:
        save_app_settings()

def open_path_in_file_manager(path_value):
    """Open a file or directory using the current platform file manager."""
    path_str = str(Path(path_value).resolve())
    if IS_WINDOWS:
        os.startfile(path_str)
        return

    opener = "open" if sys.platform == "darwin" else "xdg-open"
    subprocess.Popen([opener, path_str])

def open_download_folder():
    """Open the active download folder."""
    try:
        verify_output_directories()
        open_path_in_file_manager(downloads_path)
    except Exception as e:
        log(f"Error opening download folder: {e}")
        messagebox.showerror("Folder Error", f"Could not open the download folder:\n{e}")

def choose_download_folder():
    """Let the user choose a custom download folder."""
    selected_directory = filedialog.askdirectory(
        title="Choose Download Folder",
        initialdir=str(downloads_path),
        mustexist=False
    )
    if selected_directory:
        apply_download_root(selected_directory, persist=True)
        log(f"Download folder updated to: {selected_directory}")

def create_default_profile_avatar(size=144):
    """Create a simple fallback avatar when the profile photo is unavailable."""
    avatar = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(avatar)
    draw.ellipse((0, 0, size - 1, size - 1), fill=THEME['primary'])

    initials = "MY"
    text_bbox = draw.textbbox((0, 0), initials)
    text_width = text_bbox[2] - text_bbox[0]
    text_height = text_bbox[3] - text_bbox[1]
    draw.text(
        ((size - text_width) / 2, (size - text_height) / 2 - 4),
        initials,
        fill='white',
    )
    return avatar

def prepare_profile_avatar(image, size=144):
    """Resize an image into a circular avatar."""
    image = image.convert('RGBA').resize((size, size), Image.Resampling.LANCZOS)
    mask = Image.new('L', (size, size), 0)
    mask_draw = ImageDraw.Draw(mask)
    mask_draw.ellipse((0, 0, size - 1, size - 1), fill=255)

    avatar = Image.new('RGBA', (size, size), (0, 0, 0, 0))
    avatar.paste(image, (0, 0), mask)
    return avatar

def load_profile_avatar(size=144):
    """Load the local About-page profile image from bundled assets."""
    try:
        avatar_path = get_asset_path("needyamin.jpg")
        if avatar_path.exists():
            return prepare_profile_avatar(Image.open(avatar_path), size=size)
    except Exception as _exc:
        log_swallowed("media_download.load_profile_avatar", _exc)
    return create_default_profile_avatar(size=size)

def create_link_label(master, text, url, bg):
    """Create a clickable link label."""
    link = tk.Label(
        master,
        text=text,
        font=('Segoe UI', 10),
        fg=THEME['primary'],
        bg=bg,
        cursor='hand2',
        anchor='w',
        justify='left',
    )
    link.bind('<Button-1>', lambda _event: webbrowser.open(url))
    return link

ANSNEW_PRODUCTS = [
    (
        "prod_pdf",
        "Advanced PDF Reader",
        "Fast, modern PDF viewing & document workflow",
        "#E53935",
        "https://apps.microsoft.com/detail/9NDHCZFVQ4CG?hl=en-us&gl=BD&ocid=pdpshare",
    ),
    (
        "prod_video",
        "Project YX - Video Editor",
        "Creative desktop video editing suite",
        "#1E88E5",
        "https://apps.microsoft.com/detail/9P99DRWBSHJW?hl=en-us&gl=BD&ocid=pdpshare",
    ),
    (
        "prod_lingo",
        "LingoLearn Phonetics",
        "Interactive pronunciation & phonetics trainer",
        "#00897B",
        "https://apps.microsoft.com/detail/9NM5FFT57B7G?hl=en-us&gl=BD&ocid=pdpshare",
    ),
    (
        "prod_spid3r",
        "Spid3r Programming Language",
        "Developer language & modern toolchain",
        "#7E57C2",
        "https://apps.microsoft.com/detail/9NPH5XX0F6KF?hl=en&gl=BD&ocid=pdpshare",
    ),
]

ANSNEW_PILLARS = (
    ("Desktop Apps", "#EFF6FF", "#1D4ED8"),
    ("Browser Extensions", "#F0FDF4", "#15803D"),
    ("AI Tools", "#FAF5FF", "#7E22CE"),
    ("Developer Tech", "#FFF7ED", "#C2410C"),
    ("Cloud Platforms", "#ECFEFF", "#0E7490"),
)


def close_about_window():
    """Close the About Us (ANSNEW TECH.) dialog."""
    global about_window
    if about_window and about_window.winfo_exists():
        about_window.destroy()
    about_window = None


def close_about_me_window():
    """Close the About Me (author profile) dialog."""
    global about_me_window
    if about_me_window and about_me_window.winfo_exists():
        about_me_window.destroy()
    about_me_window = None


def show_about_window():
    """Show the About Us window for ANSNEW TECH. and its featured products."""
    global about_window

    if about_window and about_window.winfo_exists():
        about_window.deiconify()
        center_window(about_window, root)
        about_window.lift()
        about_window.focus_force()
        return

    about_window = tk.Toplevel(root)
    about_window.title("About Us — ANSNEW TECH.")
    about_window.geometry("820x630")
    about_window.minsize(740, 560)
    about_window.configure(bg=THEME['bg'])
    about_window.protocol("WM_DELETE_WINDOW", close_about_window)
    apply_window_icon(about_window, app_id="needyamin.media_downloader")

    try:
        from desktop_tools.shared.menu_icons import build_about_us_icons
        about_icons = build_about_us_icons(master=about_window)
    except Exception:
        about_icons = {}
    about_window._about_icons = about_icons

    outer = tk.Frame(about_window, bg=THEME['bg'])
    outer.pack(fill='both', expand=True, padx=22, pady=18)

    shell_card = tk.Frame(
        outer,
        bg='white',
        bd=0,
        highlightthickness=1,
        highlightbackground=THEME['border'],
        highlightcolor=THEME['border'],
    )
    shell_card.pack(fill='both', expand=True)

    # ─ Hero Header Strip ─
    hero = tk.Frame(shell_card, bg='#F8FAFC')
    hero.pack(fill='x')

    hero_inner = tk.Frame(hero, bg='#F8FAFC')
    hero_inner.pack(fill='x', padx=26, pady=(20, 16))

    if "brand" in about_icons:
        tk.Label(hero_inner, image=about_icons["brand"], bg='#F8FAFC').pack(side='left', padx=(0, 16))
    else:
        badge = tk.Frame(hero_inner, bg=THEME['primary'], width=56, height=56)
        badge.pack_propagate(False)
        badge.pack(side='left', padx=(0, 16))
        tk.Label(badge, text="AT", font=('Segoe UI', 18, 'bold'), bg=THEME['primary'], fg='white').pack(expand=True)

    title_col = tk.Frame(hero_inner, bg='#F8FAFC')
    title_col.pack(side='left', fill='x', expand=True)

    title_row = tk.Frame(title_col, bg='#F8FAFC')
    title_row.pack(anchor='w', fill='x')

    tk.Label(
        title_row,
        text="ANSNEW TECH.",
        font=('Segoe UI', 20, 'bold'),
        bg='#F8FAFC',
        fg=THEME['fg'],
    ).pack(side='left')

    tk.Label(
        title_row,
        text="SOFTWARE COMPANY",
        font=('Segoe UI', 8, 'bold'),
        bg='#DBEAFE',
        fg='#1D4ED8',
        padx=8,
        pady=3,
    ).pack(side='left', padx=(12, 0), pady=(4, 0))

    tk.Label(
        title_col,
        text=(
            "Building innovative, reliable, and high-performance digital products "
            "that solve real-world problems."
        ),
        font=('Segoe UI', 10),
        bg='#F8FAFC',
        fg=THEME['gray'],
        anchor='w',
        justify='left',
        wraplength=610,
    ).pack(anchor='w', pady=(4, 8))

    # Compact category chips
    chips_row = tk.Frame(title_col, bg='#F8FAFC')
    chips_row.pack(anchor='w')
    for chip_text, chip_bg, chip_fg in ANSNEW_PILLARS:
        tk.Label(
            chips_row,
            text=chip_text,
            font=('Segoe UI', 8, 'bold'),
            bg=chip_bg,
            fg=chip_fg,
            padx=9,
            pady=3,
        ).pack(side='left', padx=(0, 6))

    tk.Frame(shell_card, bg=THEME['border'], height=1).pack(fill='x')

    # ─ Main Body ─
    body = tk.Frame(shell_card, bg='white')
    body.pack(fill='both', expand=True, padx=26, pady=(16, 14))

    # ─ Mission Callout with Icon ─
    mission_wrap = tk.Frame(body, bg='#EFF6FF', highlightthickness=1, highlightbackground='#BFDBFE')
    mission_wrap.pack(fill='x', pady=(0, 16))

    tk.Frame(mission_wrap, bg=THEME['primary'], width=4).pack(side='left', fill='y')
    mission_inner = tk.Frame(mission_wrap, bg='#EFF6FF')
    mission_inner.pack(side='left', fill='both', expand=True, padx=14, pady=10)

    if "mission" in about_icons:
        tk.Label(mission_inner, image=about_icons["mission"], bg='#EFF6FF').pack(side='left', padx=(0, 12))

    mission_text_col = tk.Frame(mission_inner, bg='#EFF6FF')
    mission_text_col.pack(side='left', fill='x', expand=True)

    tk.Label(
        mission_text_col,
        text="OUR MISSION",
        font=('Segoe UI', 8, 'bold'),
        bg='#EFF6FF',
        fg=THEME['primary'],
        anchor='w',
    ).pack(anchor='w')

    tk.Label(
        mission_text_col,
        text="Make technology smarter, simpler, and more accessible.",
        font=('Segoe UI', 11, 'bold'),
        bg='#EFF6FF',
        fg=THEME['fg'],
        anchor='w',
    ).pack(anchor='w', pady=(1, 0))

    # ─ Featured Products Grid ─
    section_row = tk.Frame(body, bg='white')
    section_row.pack(fill='x', pady=(0, 10))

    tk.Label(
        section_row,
        text="Featured Products",
        font=('Segoe UI', 12, 'bold'),
        bg='white',
        fg=THEME['fg'],
    ).pack(side='left')

    tk.Label(
        section_row,
        text="Available on Microsoft Store",
        font=('Segoe UI', 9),
        bg='white',
        fg=THEME['gray'],
    ).pack(side='right', pady=(2, 0))

    grid = tk.Frame(body, bg='white')
    grid.pack(fill='both', expand=True)
    grid.columnconfigure(0, weight=1, uniform='prod')
    grid.columnconfigure(1, weight=1, uniform='prod')

    for idx, (icon_key, prod_name, prod_desc, accent, prod_url) in enumerate(ANSNEW_PRODUCTS):
        row_i = idx // 2
        col_i = idx % 2
        pad_x = (0, 8) if col_i == 0 else (8, 0)
        pad_y = (0, 10) if row_i == 0 else (0, 4)

        card_bg = '#F8FAFC'
        hover_bg = '#F1F5F9'

        card = tk.Frame(
            grid,
            bg=card_bg,
            highlightthickness=1,
            highlightbackground=THEME['border'],
            cursor='hand2',
        )
        card.grid(row=row_i, column=col_i, sticky='nsew', padx=pad_x, pady=pad_y)

        inner = tk.Frame(card, bg=card_bg, cursor='hand2')
        inner.pack(fill='both', expand=True, padx=14, pady=13)

        icon_lbl = None
        if icon_key in about_icons:
            icon_lbl = tk.Label(inner, image=about_icons[icon_key], bg=card_bg, cursor='hand2')
            icon_lbl.pack(side='left', anchor='n', padx=(0, 12), pady=(2, 0))

        text_col = tk.Frame(inner, bg=card_bg, cursor='hand2')
        text_col.pack(side='left', fill='both', expand=True)

        title_lbl = tk.Label(
            text_col,
            text=prod_name,
            font=('Segoe UI', 10, 'bold'),
            bg=card_bg,
            fg=THEME['fg'],
            anchor='w',
            cursor='hand2',
        )
        title_lbl.pack(anchor='w', fill='x')

        desc_lbl = tk.Label(
            text_col,
            text=prod_desc,
            font=('Segoe UI', 9),
            bg=card_bg,
            fg=THEME['gray'],
            anchor='w',
            justify='left',
            wraplength=240,
            cursor='hand2',
        )
        desc_lbl.pack(anchor='w', fill='x', pady=(2, 8))

        store_lbl = tk.Label(
            text_col,
            text="Microsoft Store  ↗",
            font=('Segoe UI', 8, 'bold'),
            bg='#E0F2FE',
            fg='#0369A1',
            padx=8,
            pady=2,
            cursor='hand2',
        )
        store_lbl.pack(anchor='w')

        hover_targets = [card, inner, text_col, title_lbl, desc_lbl]
        if icon_lbl is not None:
            hover_targets.append(icon_lbl)
        click_targets = hover_targets + [store_lbl]

        def _open_product(_event=None, url=prod_url):
            webbrowser.open(url)

        def _on_enter(_event=None, c=card, acc=accent, targets=hover_targets):
            c.configure(highlightbackground=acc)
            for w in targets:
                w.configure(bg=hover_bg)

        def _on_leave(_event=None, c=card, targets=hover_targets):
            c.configure(highlightbackground=THEME['border'])
            for w in targets:
                w.configure(bg=card_bg)

        for widget in click_targets:
            widget.bind('<Button-1>', _open_product)
            widget.bind('<Enter>', _on_enter)
            widget.bind('<Leave>', _on_leave)

    # ─ Footer Buttons ─
    tk.Frame(shell_card, bg=THEME['border'], height=1).pack(fill='x')

    footer = tk.Frame(shell_card, bg='#F8FAFC')
    footer.pack(fill='x', padx=26, pady=12)

    tk.Button(
        footer,
        text="About Me (Creator)",
        bg=THEME['primary'],
        fg='white',
        activebackground=THEME['secondary'],
        activeforeground='white',
        font=('Segoe UI', 9, 'bold'),
        relief='flat',
        cursor='hand2',
        padx=16,
        pady=7,
        command=show_about_me_window,
    ).pack(side='left')

    tk.Button(
        footer,
        text="Close",
        bg='#E2E8F0',
        fg=THEME['fg'],
        activebackground=THEME['border'],
        activeforeground=THEME['fg'],
        font=('Segoe UI', 9),
        relief='flat',
        bd=0,
        cursor='hand2',
        padx=18,
        pady=7,
        command=close_about_window,
    ).pack(side='right')

    present_tool_window(about_window)


def show_about_me_window():
    """Show a rich About Me window using the author's public profile information."""
    global about_me_window

    if about_me_window and about_me_window.winfo_exists():
        about_me_window.deiconify()
        center_window(about_me_window, root)
        about_me_window.lift()
        about_me_window.focus_force()
        return

    about_me_window = tk.Toplevel(root)
    about_me_window.title("About Me")
    about_me_window.geometry("780x560")
    about_me_window.minsize(700, 500)
    about_me_window.configure(bg=THEME['bg'])
    about_me_window.protocol("WM_DELETE_WINDOW", close_about_me_window)
    apply_window_icon(about_me_window, app_id="needyamin.media_downloader")

    outer = tk.Frame(about_me_window, bg=THEME['bg'])
    outer.pack(fill='both', expand=True, padx=24, pady=22)

    shell_card = tk.Frame(
        outer,
        bg='white',
        bd=0,
        highlightthickness=1,
        highlightbackground=THEME['border'],
        highlightcolor=THEME['border'],
    )
    shell_card.pack(fill='both', expand=True)

    header_card = tk.Frame(shell_card, bg='white')
    header_card.pack(fill='x', padx=24, pady=(22, 14))

    avatar_source = load_profile_avatar()
    avatar_photo = ImageTk.PhotoImage(avatar_source)
    avatar_label = tk.Label(header_card, image=avatar_photo, bg='white')
    avatar_label.image = avatar_photo
    avatar_label.pack(side='left', padx=20, pady=20)

    info_frame = tk.Frame(header_card, bg='white')
    info_frame.pack(fill='both', expand=True, padx=(0, 20), pady=20)

    tk.Label(
        info_frame,
        text=AUTHOR_PROFILE['name'],
        font=('Segoe UI', 21, 'bold'),
        bg='white',
        fg=THEME['fg'],
        anchor='w',
    ).pack(anchor='w')

    tk.Label(
        info_frame,
        text=AUTHOR_PROFILE['role'],
        font=('Segoe UI', 11),
        bg='white',
        fg=THEME['secondary'],
        anchor='w',
    ).pack(anchor='w', pady=(5, 2))

    tk.Label(
        info_frame,
        text=AUTHOR_PROFILE['location'],
        font=('Segoe UI', 10),
        bg='white',
        fg=THEME['gray'],
        anchor='w',
    ).pack(anchor='w', pady=(0, 10))

    tk.Label(
        info_frame,
        text=AUTHOR_PROFILE['bio'],
        font=('Segoe UI', 10),
        bg='white',
        fg=THEME['fg'],
        anchor='w',
        justify='left',
        wraplength=470,
    ).pack(anchor='w')

    tk.Frame(shell_card, bg=THEME['border'], height=1).pack(fill='x', padx=24, pady=(0, 0))

    details_card = tk.Frame(shell_card, bg='white')
    details_card.pack(fill='both', expand=True, padx=24, pady=(14, 18))

    tk.Label(
        details_card,
        text="Profile Links",
        font=('Segoe UI', 13, 'bold'),
        bg='white',
        fg=THEME['fg'],
    ).pack(anchor='w', padx=20, pady=(18, 10))

    links_frame = tk.Frame(details_card, bg='white')
    links_frame.pack(fill='x', padx=20, pady=(0, 6))

    for label, url in [
        ("GitHub", AUTHOR_PROFILE['github']),
        ("Website", AUTHOR_PROFILE['website']),
        ("ORCID", AUTHOR_PROFILE['orcid']),
        ("Facebook", AUTHOR_PROFILE['facebook']),
    ]:
        row = tk.Frame(links_frame, bg='white')
        row.pack(fill='x', pady=3)
        tk.Label(
            row,
            text=f"{label}:",
            font=('Segoe UI', 10, 'bold'),
            bg='white',
            fg=THEME['fg'],
            width=10,
            anchor='w',
        ).pack(side='left')
        create_link_label(row, url, url, 'white').pack(side='left', fill='x', expand=True)

    description = tk.Label(
        details_card,
        text=(
            "Media Downloader is created and maintained by Md. Yamin Hossain. "
            "This open-source desktop app focuses on simple media tools with a clean user experience."
        ),
        font=('Segoe UI', 10),
        bg='white',
        fg=THEME['fg'],
        justify='left',
        wraplength=620,
    )
    description.pack(anchor='w', padx=20, pady=(16, 14))

    button_row = tk.Frame(details_card, bg='white')
    button_row.pack(fill='x', padx=20, pady=(2, 4))

    tk.Button(
        button_row,
        text="Visit GitHub",
        bg=THEME['primary'],
        fg='white',
        activebackground=THEME['secondary'],
        activeforeground='white',
        relief='flat',
        cursor='hand2',
        padx=18,
        pady=8,
        command=lambda: webbrowser.open(AUTHOR_PROFILE['github']),
    ).pack(side='left')

    tk.Button(
        button_row,
        text="Close",
        bg='white',
        fg=THEME['fg'],
        activebackground=THEME['border'],
        activeforeground=THEME['fg'],
        relief='flat',
        bd=0,
        cursor='hand2',
        padx=18,
        pady=8,
        command=close_about_me_window,
    ).pack(side='right')

    present_tool_window(about_me_window)

def open_converter():
    """Open the converter from the downloader menu bar."""
    hub_tool_actions.open_converter(
        root=root,
        log=log,
        messagebox_module=messagebox,
        default_output_dir=str(downloads_path),
    )

def open_audio_converter():
    """Open the audio converter from the downloader menu bar."""
    hub_tool_actions.open_audio_converter(
        root=root,
        log=log,
        messagebox_module=messagebox,
        default_output_dir=str(downloads_path),
    )

def open_image_converter():
    """Open the image converter from the downloader menu bar."""
    hub_tool_actions.open_image_converter(
        root=root,
        log=log,
        messagebox_module=messagebox,
        default_output_dir=str(downloads_path),
    )

def trigger_converter(event=None):
    """Open the converter from the GUI or keyboard shortcut."""
    open_converter()
    if event is not None:
        return "break"

def open_data_recovery():
    """Open Data Recovery (prompts Windows UAC for Administrator only for this tool)."""
    hub_tool_actions.open_data_recovery(root=root, log=log, messagebox_module=messagebox)

def trigger_data_recovery(event=None):
    """Open Data Recovery from the GUI or keyboard shortcut."""
    open_data_recovery()
    if event is not None:
        return "break"

def open_pdf_migrator():
    """Open Migrate PDF from the downloader menu bar."""
    hub_tool_actions.open_pdf_migrator(
        root=root,
        log=log,
        messagebox_module=messagebox,
        default_output_dir=str(downloads_path),
    )

def trigger_pdf_migrator(event=None):
    """Open Migrate PDF from the GUI or keyboard shortcut."""
    open_pdf_migrator()
    if event is not None:
        return "break"

def open_screen_ocr():
    """Open Screen OCR overlay (YScreenshot-style) from the downloader menu bar."""
    hub_tool_actions.open_screen_ocr(root=root, log=log, messagebox_module=messagebox)

def open_lingolearn():
    """Open LingoLearn (Ctrl + Selected Text phonetics & meaning) from the Tools menu."""
    hub_tool_actions.open_lingolearn(root=root, log=log, messagebox_module=messagebox)

def trigger_lingolearn(event=None):
    """Global hotkey handler for LingoLearn (only active when enabled in settings)."""
    try:
        from desktop_tools.app.ui.lingolearn_app import trigger_lingolearn_hotkey
        trigger_lingolearn_hotkey(parent=root)
    except Exception as _exc:
        log_swallowed("media_download.trigger_lingolearn", _exc)
    if event is not None:
        return "break"

def trigger_screen_ocr(event=None):
    """Open Screen OCR from the GUI or keyboard shortcut."""
    open_screen_ocr()
    if event is not None:
        return "break"

def open_screenshot_studio():
    """Open YScreenshot from the downloader menu bar."""
    hub_tool_actions.open_screenshot_studio(root=root, log=log, messagebox_module=messagebox)

def trigger_screenshot_studio(event=None):
    """Open YScreenshot from the GUI or keyboard shortcut."""
    open_screenshot_studio()
    if event is not None:
        return "break"

def open_yscreenrecorder():
    """Open YScreenRecorder from the downloader menu bar."""
    hub_tool_actions.open_yscreenrecorder(root=root, log=log, messagebox_module=messagebox)

def trigger_yscreenrecorder(event=None):
    """Open YScreenRecorder from the GUI or keyboard shortcut."""
    open_yscreenrecorder()
    if event is not None:
        return "break"

def open_anika():
    """Open Anika character and settings from the downloader menu bar."""
    hub_tool_actions.open_anika(root=root, log=log, messagebox_module=messagebox)

def trigger_anika(event=None):
    """Open Anika from the GUI or keyboard shortcut."""
    open_anika()
    if event is not None:
        return "break"

def persist_max_files_value(event=None):
    """Normalize and save the playlist max-files value."""
    sanitized_value = current_max_files_value()
    if 'max_files_entry' in globals():
        max_files_entry.delete(0, tk.END)
        max_files_entry.insert(0, sanitized_value)
    save_app_settings()
    if event and getattr(event, 'keysym', None) == 'Return':
        return 'break'

def on_playlist_toggle():
    """Keep playlist UI state and saved settings in sync."""
    if 'max_files_entry' in globals():
        max_files_entry.configure(state='normal' if download_playlist.get() else 'disabled')
    save_app_settings()

def update_quality_settings(quality_type, value):
    """Update quality settings and log the change."""
    if quality_type in quality_settings:
        quality_settings[quality_type] = value
        log(f"Updated {quality_type} to: {value}")
        # Update status label to show current settings
        if 'status_label' in globals():
            status_label.config(text=f"Quality settings updated: {quality_type}={value}")
        save_app_settings()

def on_video_quality_change(*args):
    value = video_quality_var.get()
    quality_settings['video_quality'] = value
    log(f"Video quality changed to: {value}")
    update_quality_settings('video_quality', value)

def on_audio_quality_change(*args):
    value = audio_quality_var.get()
    quality_settings['audio_quality'] = value
    log(f"Audio quality changed to: {value}")
    update_quality_settings('audio_quality', value)

def on_format_change(*args):
    value = format_var.get()
    quality_settings['format'] = value
    log(f"Format changed to: {value}")
    update_quality_settings('format', value)

def is_site_download_running():
    """Return True when a yt-dlp download thread is active."""
    return current_download_thread is not None and current_download_thread.is_alive()

def get_direct_download_manager():
    """Return the shared IDM-style direct download manager."""
    return direct_download_manager

def get_active_direct_record():
    """Return the currently active direct-download record, if any."""
    manager = get_direct_download_manager()
    if manager is None:
        return None
    return manager.get_active_record()

def get_direct_download_record(record_id):
    """Return a direct-download record by ID."""
    manager = get_direct_download_manager()
    if manager is None:
        return None
    return manager.get_record(record_id)

def direct_download_state():
    """Return the current active direct-download state."""
    active_record = get_active_direct_record()
    if active_record is None:
        return "idle"
    return getattr(active_record, "state", "idle")

def is_direct_download_active():
    """Return True when a direct download is downloading or paused."""
    return direct_download_state() in {"probing", "downloading", "paused"}

def format_download_size(byte_count):
    """Return a compact human-readable size string."""
    try:
        value = float(byte_count or 0)
    except Exception:
        value = 0.0
    units = ["B", "KB", "MB", "GB", "TB"]
    unit_index = 0
    while value >= 1024 and unit_index < len(units) - 1:
        value /= 1024.0
        unit_index += 1
    if unit_index == 0:
        return f"{int(value)} {units[unit_index]}"
    return f"{value:.1f} {units[unit_index]}"

def format_download_percent(record):
    """Return the progress percent for a download record."""
    if record is None:
        return "0%"
    try:
        return f"{record.progress_percent:.1f}%"
    except Exception:
        return "0%"

def format_download_progress_text(record):
    """Return a compact progress summary for a download record."""
    if record is None:
        return "0 B"
    if getattr(record, "total_size", 0):
        return f"{format_download_size(record.downloaded_bytes)} / {format_download_size(record.total_size)}"
    return format_download_size(getattr(record, "downloaded_bytes", 0))

def format_download_timestamp(timestamp_value):
    """Format a unix timestamp for display in the download list."""
    try:
        if not timestamp_value:
            return "-"
        return datetime.fromtimestamp(float(timestamp_value)).strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "-"

def show_action_button(widget):
    """Show an action button using its stored layout options."""
    try:
        grid_kwargs = getattr(widget, "_grid_kwargs", None)
        pack_kwargs = getattr(widget, "_pack_kwargs", None)
        if grid_kwargs:
            if widget.winfo_manager() != 'grid':
                widget.grid(**grid_kwargs)
            else:
                widget.grid_configure(**grid_kwargs)
            return
        if pack_kwargs:
            if widget.winfo_manager() != 'pack':
                widget.pack(**pack_kwargs)
            else:
                widget.pack_configure(**pack_kwargs)
    except Exception as _exc:
        log_swallowed("media_download.show_action_button", _exc)

def hide_action_button(widget):
    """Hide an action button without losing its layout metadata."""
    try:
        if widget.winfo_manager() == 'grid':
            widget.grid_remove()
        elif widget.winfo_manager() == 'pack':
            widget.pack_forget()
    except Exception as _exc:
        log_swallowed("media_download.hide_action_button", _exc)

def refresh_action_rows():
    """Keep the primary row full width and the secondary row centered when visible."""
    try:
        if 'primary_actions_row' in globals():
            if primary_actions_row.winfo_manager() != 'grid':
                primary_actions_row.grid(row=0, column=0, sticky="ew")

        if 'secondary_actions_row' in globals():
            secondary_visible = any(
                name in globals() and globals()[name].winfo_manager() in {'pack', 'grid'}
                for name in ('pause_resume_btn', 'cancel_btn')
            )
            if secondary_visible:
                if secondary_actions_row.winfo_manager() != 'grid':
                    secondary_actions_row.grid(row=1, column=0, pady=(10, 0))
            else:
                secondary_actions_row.grid_remove()
    except Exception as _exc:
        log_swallowed("media_download.refresh_action_rows", _exc)

def show_progress_section(mode):
    """Show only the requested progress section."""
    section_names = {
        "site": ("site_progress_title", "progress_label", "progress"),
        "direct": ("direct_progress_title", "direct_progress_label", "direct_progress"),
    }

    try:
        for section_mode, widget_names in section_names.items():
            for widget_name in widget_names:
                if widget_name not in globals():
                    continue
                widget = globals()[widget_name]
                if section_mode == mode:
                    grid_kwargs = getattr(widget, "_grid_kwargs", None)
                    if grid_kwargs:
                        if widget.winfo_manager() != 'grid':
                            widget.grid(**grid_kwargs)
                        else:
                            widget.grid_configure(**grid_kwargs)
                else:
                    if widget.winfo_manager() == 'grid':
                        widget.grid_remove()
    except Exception as _exc:
        log_swallowed("media_download.show_progress_section", _exc)

_dep_jobs = set()
dep_progress_panel = None
_ffmpeg_settings_progress = None


def _run_on_ui(callback):
    if threading.current_thread() is threading.main_thread():
        callback()
        return
    if "ui_queue" in globals():
        ui_queue.put(callback)


def begin_dep_job(job_id, title, message, percent=None, indeterminate=False):
    """Show the hub dependency/update bar for one background job."""
    _dep_jobs.add(job_id)

    def apply():
        panel = globals().get("dep_progress_panel")
        if panel is None:
            return
        panel.show(title=title, message=message, percent=percent, indeterminate=indeterminate)
        if message and "status_label" in globals():
            status_label.config(text=message)
        settings_panel = globals().get("_ffmpeg_settings_progress")
        if job_id == "ffmpeg" and settings_panel is not None:
            settings_panel.show(title=title, message=message, percent=percent, indeterminate=indeterminate)
        update_panel = globals().get("_update_system_progress")
        if job_id == "app-update" and update_panel is not None:
            update_panel.show(title=title, message=message, percent=percent, indeterminate=indeterminate)

    _run_on_ui(apply)


def update_dep_job(job_id, message=None, percent=None, title=None, indeterminate=None):
    """Update an active dependency/update bar."""
    if job_id not in _dep_jobs:
        _dep_jobs.add(job_id)

    def apply():
        panel = globals().get("dep_progress_panel")
        if panel is None:
            return
        panel.update(message=message, percent=percent, title=title, indeterminate=indeterminate)
        if message and "status_label" in globals():
            status_label.config(text=message)
        settings_panel = globals().get("_ffmpeg_settings_progress")
        if job_id == "ffmpeg" and settings_panel is not None:
            settings_panel.update(message=message, percent=percent, title=title, indeterminate=indeterminate)
        update_panel = globals().get("_update_system_progress")
        if job_id == "app-update" and update_panel is not None:
            update_panel.update(message=message, percent=percent, title=title, indeterminate=indeterminate)

    _run_on_ui(apply)


def end_dep_job(job_id):
    """Hide the hub dependency bar when no download/update jobs remain."""
    _dep_jobs.discard(job_id)

    def apply():
        panel = globals().get("dep_progress_panel")
        settings_panel = globals().get("_ffmpeg_settings_progress")
        if job_id == "ffmpeg" and settings_panel is not None:
            settings_panel.hide()
        update_panel = globals().get("_update_system_progress")
        if job_id == "app-update" and update_panel is not None:
            update_panel.hide()
        if panel is None:
            return
        if not _dep_jobs:
            panel.hide()

    _run_on_ui(apply)


def ffmpeg_download_progress(message, percent=None):
    """FFmpeg download callback that drives the visible processing bar."""
    ffmpeg_log(message)
    parsed = parse_progress_percent(message, percent)
    extracting = "extract" in str(message).lower()
    update_dep_job(
        "ffmpeg",
        message=message,
        percent=parsed,
        title="FFmpeg download / update",
        indeterminate=parsed is None or extracting,
    )

def enable_buttons():
    """Enable the main download buttons and hide transient controls."""
    try:
        if 'video_btn' in globals():
            video_btn.config(state='normal')
            show_action_button(video_btn)
        if 'audio_btn' in globals():
            audio_btn.config(state='normal')
            show_action_button(audio_btn)
        if 'direct_btn' in globals():
            direct_btn.config(state='normal')
            show_action_button(direct_btn)
        if 'pause_resume_btn' in globals():
            pause_resume_btn.config(state='normal', text="⏸ Pause Direct")
            hide_action_button(pause_resume_btn)
        if 'cancel_btn' in globals():
            cancel_btn.config(state='normal', text="✖ Cancel Download")
            hide_action_button(cancel_btn)
        if not is_site_download_running() and not is_direct_download_active():
            show_progress_section(None)
        manager = get_direct_download_manager()
        if manager is not None:
            manager.start_next_download()
        refresh_action_rows()
    except Exception as _exc:
        log_swallowed("media_download.enable_buttons", _exc)

def disable_buttons():
    """Disable the standard download buttons while a site download is active."""
    try:
        if 'video_btn' in globals():
            video_btn.config(state='disabled')
            show_action_button(video_btn)
        if 'audio_btn' in globals():
            audio_btn.config(state='disabled')
            show_action_button(audio_btn)
        if 'direct_btn' in globals():
            direct_btn.config(state='normal')
            show_action_button(direct_btn)
        if 'pause_resume_btn' in globals():
            hide_action_button(pause_resume_btn)
        if 'cancel_btn' in globals():
            cancel_btn.config(state='normal', text="✖ Cancel Download")
            show_action_button(cancel_btn)
        refresh_action_rows()
    except Exception as _exc:
        log_swallowed("media_download.disable_buttons", _exc)

def update_direct_download_controls():
    """Keep direct-download controls in sync with the current task state."""
    state = direct_download_state()
    try:
        if state in {"probing", "downloading"}:
            if 'video_btn' in globals():
                video_btn.config(state='disabled')
            if 'audio_btn' in globals():
                audio_btn.config(state='disabled')
            if 'direct_btn' in globals():
                direct_btn.config(state='normal')
            if 'pause_resume_btn' in globals():
                pause_resume_btn.config(state='normal', text="⏸ Pause Direct")
                show_action_button(pause_resume_btn)
            if 'cancel_btn' in globals():
                cancel_btn.config(state='normal', text="✖ Cancel Download")
                show_action_button(cancel_btn)
        elif state == "paused":
            if 'video_btn' in globals():
                video_btn.config(state='disabled')
            if 'audio_btn' in globals():
                audio_btn.config(state='disabled')
            if 'direct_btn' in globals():
                direct_btn.config(state='normal')
            if 'pause_resume_btn' in globals():
                pause_resume_btn.config(state='normal', text="▶ Resume Direct")
                show_action_button(pause_resume_btn)
            if 'cancel_btn' in globals():
                cancel_btn.config(state='normal', text="✖ Cancel Download")
                show_action_button(cancel_btn)
        elif not is_site_download_running():
            enable_buttons()
            return
        refresh_action_rows()
    except Exception as _exc:
        log_swallowed("media_download.update_direct_download_controls", _exc)

def direct_download_log(message):
    """Log direct-download messages with a dedicated prefix."""
    log(f"[Direct] {message}")

def initialize_direct_download_manager():
    """Create the persistent direct-download manager once."""
    global direct_download_manager
    if direct_download_manager is None:
        direct_download_manager = DirectDownloadManager(
            output_dir=direct_output_dir,
            storage_path=DIRECT_DOWNLOAD_HISTORY_FILE,
            log_callback=direct_download_log,
            can_start_downloads=lambda: not is_site_download_running(),
            on_change=handle_direct_download_manager_change,
            on_active_progress=handle_direct_download_manager_change,
        )
    return direct_download_manager

def get_direct_download_message(record):
    """Return the status text for the current direct download record."""
    if record is None:
        return "Download list idle"
    if getattr(record, "last_message", ""):
        return record.last_message
    title = record.final_name or record.filename or "Direct download"
    return f"{title}: {record.state.title()}"

def sync_direct_download_progress(record=None):
    """Update the main direct-download progress widgets from the manager."""
    active_record = record or get_active_direct_record()
    if active_record is None:
        update_direct_progress(0, "Download list idle")
        return
    update_direct_progress(active_record.progress_percent, get_direct_download_message(active_record))

def handle_direct_download_manager_change(record=None):
    """Refresh direct-download UI after queue/history changes."""
    def _apply():
        try:
            sync_direct_download_progress(record)
            update_direct_download_controls()
            if 'download_list_window' in globals() and download_list_window is not None:
                refresh_download_list_window()
            if record is not None and getattr(record, 'state', '') == 'completed' and getattr(record, 'final_path', ''):
                try:
                    open_path_in_file_manager(Path(record.final_path).parent)
                except Exception as exc:
                    log(f"Error opening direct-download folder: {exc}")
            elif record is not None and getattr(record, 'state', '') == 'error':
                show_error_dialog(
                    "Direct Download Error",
                    "The direct file download could not be completed.",
                    details=str(getattr(record, 'error_message', '') or "Unknown direct download error"),
                    suggestion=(
                        "Use a normal file/media URL for direct downloads. For video pages and streaming sites, use "
                        "the Video or Audio download buttons instead."
                    ),
                )
        except Exception as exc:
            log(f"Error refreshing direct download manager UI: {exc}")

    if threading.current_thread() is threading.main_thread():
        _apply()
    else:
        ui_queue.put(_apply)

def validate_direct_download_url(url):
    """Validate a direct-download URL and return the normalized value."""
    cleaned_url = str(url or "").strip()
    if not cleaned_url:
        raise DirectDownloadError("Please enter a direct file URL.")
    if not cleaned_url.startswith(("http://", "https://")):
        raise DirectDownloadError("Please enter a valid URL starting with http:// or https://")
    blocked_domain = get_disabled_domain_match(cleaned_url)
    if blocked_domain:
        raise DirectDownloadError(f"Blocked domain match: {blocked_domain}\nURL: {cleaned_url}")
    return cleaned_url

def queue_direct_download_url(url, *, open_window=False):
    """Queue a direct-download URL into the IDM-style download list."""
    manager = initialize_direct_download_manager()
    try:
        cleaned_url = validate_direct_download_url(url)
    except DirectDownloadError as exc:
        show_error_dialog(
            "Direct Download Error",
            "The direct file download could not be added.",
            details=str(exc),
            suggestion="Use a normal file/media URL here. For video pages and streaming sites, use the Video or Audio buttons instead.",
        )
        return None

    if not verify_output_directories():
        messagebox.showerror("Error", "Failed to prepare output directories for direct downloads.")
        return None

    try:
        record = manager.queue_download(cleaned_url)
    except Exception as exc:
        show_error_dialog(
            "Direct Download Error",
            "The direct file download could not be added.",
            details=str(exc),
            suggestion="Try another direct media/file URL, or use the Video or Audio buttons for site downloads.",
        )
        return None

    update_direct_progress(0, "Added direct file to the download list.")
    if open_window:
        open_download_list_window(select_record_id=record.id)
    return record

def queue_direct_download_from_entry(*, open_window=False):
    """Queue the current main-URL entry into the download list."""
    return queue_direct_download_url(url_entry.get().strip(), open_window=open_window)

def toggle_direct_pause_resume():
    """Pause or resume the current direct download from the main window."""
    manager = initialize_direct_download_manager()
    active_record = get_active_direct_record()
    if active_record is None:
        return
    if active_record.state == "downloading":
        manager.pause_record(active_record.id)
    elif active_record.state == "paused":
        update_direct_progress(active_record.progress_percent, "Resuming direct download...")
        manager.resume_record(active_record.id)

def get_selected_download_record_id():
    """Return the selected download-list record ID."""
    if 'download_list_tree' not in globals() or download_list_tree is None:
        return None
    selection = download_list_tree.selection()
    if not selection:
        return None
    return str(selection[0])

def get_selected_download_record():
    """Return the selected download-list record object."""
    record_id = get_selected_download_record_id()
    if not record_id:
        return None
    return get_direct_download_record(record_id)

def friendly_download_name(record):
    """Return a user-friendly title for a download record."""
    if record is None:
        return ""
    return record.final_name or record.filename or Path(urlparse(record.url).path).name or record.url

def build_download_details_text(record):
    """Build the details text for the selected download-list item."""
    if record is None:
        return "Select a download item to view details and actions."
    details = [
        f"Name: {friendly_download_name(record)}",
        f"Status: {record.state.title()}",
        f"Progress: {format_download_percent(record)} ({format_download_progress_text(record)})",
        f"Added: {format_download_timestamp(record.added_at)}",
        f"Updated: {format_download_timestamp(record.updated_at)}",
        f"URL: {record.url}",
    ]
    if record.final_path:
        details.append(f"File: {record.final_path}")
    elif record.part_path:
        details.append(f"Partial file: {record.part_path}")
    if record.error_message:
        details.append(f"Error: {record.error_message}")
    elif record.last_message:
        details.append(f"Message: {record.last_message}")
    return "\n".join(details)

_IDM_CATEGORY_EXTS = {
    "Video": {".mp4", ".mkv", ".webm", ".mov", ".avi", ".flv", ".ts", ".wmv", ".m4v"},
    "Music": {".mp3", ".m4a", ".flac", ".wav", ".ogg", ".opus", ".aac", ".wma", ".aiff"},
    "Compressed": {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso"},
    "Programs": {".exe", ".msi", ".msix", ".appx", ".dmg", ".appimage", ".deb", ".rpm", ".apk"},
    "Documents": {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt", ".csv", ".md"},
    "Images": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".ico", ".tiff", ".avif"},
}

download_list_filter_key = "all"
download_list_search_var = None
download_list_summary_var = None
download_list_selected_bar = None
download_list_sidebar_buttons = {}
download_list_sort_col = "updated"
download_list_sort_desc = True


def classify_download_category(record):
    """Classify a direct download into an IDM-style file category."""
    if record is None:
        return "Other"
    name = friendly_download_name(record)
    ext = Path(name).suffix.lower()
    if not ext and record.url:
        ext = Path(urlparse(record.url).path).suffix.lower()
    for category, exts in _IDM_CATEGORY_EXTS.items():
        if ext in exts:
            return category
    ctype = (getattr(record, "content_type", "") or "").lower()
    if ctype.startswith("video/"):
        return "Video"
    if ctype.startswith("audio/"):
        return "Music"
    if ctype.startswith("image/"):
        return "Images"
    if "zip" in ctype or "compressed" in ctype or "archive" in ctype:
        return "Compressed"
    if "pdf" in ctype or "document" in ctype or ctype.startswith("text/"):
        return "Documents"
    return "Other"


def _record_matches_idm_filter(record, filter_key, search_query=""):
    if search_query:
        q = search_query.lower()
        haystack = f"{friendly_download_name(record)} {record.url} {record.state} {classify_download_category(record)}".lower()
        if q not in haystack:
            return False
    if filter_key == "all":
        return True
    if filter_key == "active":
        return record.state in {"probing", "downloading"}
    if filter_key == "queued":
        return record.state == "queued"
    if filter_key == "unfinished":
        return record.state in {"queued", "paused", "probing", "downloading"}
    if filter_key == "completed":
        return record.state == "completed"
    if filter_key == "failed":
        return record.state in {"error", "cancelled"}
    return classify_download_category(record) == filter_key


def update_download_list_action_states():
    """Enable or disable download-list buttons based on the current selection."""
    record = get_selected_download_record()
    selection_exists = record is not None
    active_busy = selection_exists and record.id == getattr(get_direct_download_manager(), "active_record_id", None) and record.state in {"probing", "downloading"}

    button_states = {
        'download_list_resume_btn': 'normal' if selection_exists and record.state in {"queued", "paused", "cancelled", "error"} else 'disabled',
        'download_list_pause_btn': 'normal' if active_busy else 'disabled',
        'download_list_cancel_btn': 'normal' if selection_exists and record.state in {"queued", "probing", "downloading", "paused"} else 'disabled',
        'download_list_replace_btn': 'normal' if selection_exists and record.state != "completed" else 'disabled',
        'download_list_open_file_btn': 'normal' if selection_exists and record.final_path and Path(record.final_path).exists() else 'disabled',
        'download_list_open_folder_btn': 'normal' if selection_exists else 'disabled',
        'download_list_delete_btn': 'normal' if selection_exists else 'disabled',
        'download_list_copy_url_btn': 'normal' if selection_exists else 'disabled',
        'download_list_props_btn': 'normal' if selection_exists else 'disabled',
    }
    for widget_name, state in button_states.items():
        if widget_name in globals() and globals()[widget_name] is not None:
            try:
                globals()[widget_name].config(state=state)
            except Exception as _exc:
                log_swallowed("media_download.update_download_list_action_states", _exc)


def on_download_list_selection_change(event=None):
    """Refresh details and progress bar when the selected download-list item changes."""
    record = get_selected_download_record()
    if 'download_list_details_var' in globals() and download_list_details_var is not None:
        if record is None:
            download_list_details_var.set("Select a download to view details, or click Add URL / Batch URLs to start.")
        else:
            msg = record.error_message or record.last_message or record.url
            download_list_details_var.set(
                f"{friendly_download_name(record)}  •  {record.state.title()}  •  {format_download_progress_text(record)}  —  {msg}"
            )
    if download_list_selected_bar is not None:
        try:
            pct = 100.0 if (record and record.state == "completed") else (record.progress_percent if record else 0.0)
            download_list_selected_bar["value"] = pct
        except Exception as _exc:
            log_swallowed("media_download.on_download_list_selection_change", _exc)
    update_download_list_action_states()


def select_download_record(record_id):
    """Select a download-list item by record ID if it exists."""
    if not record_id or 'download_list_tree' not in globals() or download_list_tree is None:
        return
    if not download_list_tree.exists(record_id):
        return
    download_list_tree.selection_set(record_id)
    download_list_tree.focus(record_id)
    download_list_tree.see(record_id)
    on_download_list_selection_change()


def _refresh_idm_sidebar_counts(all_records):
    labels = [
        ("all", "All Downloads"),
        ("Compressed", "Compressed"),
        ("Documents", "Documents"),
        ("Music", "Music"),
        ("Programs", "Programs"),
        ("Video", "Video"),
        ("Images", "Images"),
        ("unfinished", "Unfinished"),
        ("completed", "Finished"),
        ("queued", "Queues"),
    ]
    cat_tree = globals().get("download_list_cat_tree")
    if cat_tree is not None:
        try:
            if cat_tree.winfo_exists():
                for key, title in labels:
                    if cat_tree.exists(key):
                        count = sum(1 for r in all_records if _record_matches_idm_filter(r, key, ""))
                        display = f" {title} ({count})" if count > 0 else f" {title}"
                        cat_tree.item(key, text=display)
                if cat_tree.exists(download_list_filter_key) and cat_tree.selection() != (download_list_filter_key,):
                    cat_tree.selection_set(download_list_filter_key)
                return
        except Exception as _exc:
            log_swallowed("media_download._refresh_idm_sidebar_counts", _exc)

    for key, title in labels:
        btn = download_list_sidebar_buttons.get(key)
        if btn is None:
            continue
        count = sum(1 for r in all_records if _record_matches_idm_filter(r, key, ""))
        active = key == download_list_filter_key
        try:
            btn.configure(
                text=f"  {title} ({count})",
                bg="#E3F2FD" if active else THEME["light_gray"],
                fg=THEME["secondary"] if active else THEME["fg"],
                font=("Segoe UI", 9, "bold" if active else "normal"),
            )
        except Exception as _exc:
            log_swallowed("media_download._refresh_idm_sidebar_counts", _exc)


def _sort_download_records(records):
    col = download_list_sort_col
    reverse = download_list_sort_desc
    if col == "name":
        key_fn = lambda r: friendly_download_name(r).lower()
    elif col == "size":
        key_fn = lambda r: (r.total_size or r.downloaded_bytes or 0)
    elif col == "status":
        key_fn = lambda r: r.state.lower()
    elif col == "progress":
        key_fn = lambda r: 100.0 if r.state == "completed" else r.progress_percent
    elif col == "resume":
        key_fn = lambda r: 1 if r.supports_resume else 0
    elif col == "category":
        key_fn = lambda r: classify_download_category(r)
    else:
        key_fn = lambda r: r.updated_at
    return sorted(records, key=key_fn, reverse=reverse)


def sort_download_list_by(column_name):
    """Toggle sort column/direction on the IDM download table."""
    global download_list_sort_col, download_list_sort_desc
    if download_list_sort_col == column_name:
        download_list_sort_desc = not download_list_sort_desc
    else:
        download_list_sort_col = column_name
        download_list_sort_desc = column_name in {"updated", "size", "progress"}
    refresh_download_list_window()


def set_download_list_filter(filter_key):
    """Switch active IDM sidebar category/status filter."""
    global download_list_filter_key
    download_list_filter_key = filter_key
    refresh_download_list_window()


def refresh_download_list_window():
    """Refresh the IDM-style download list window contents."""
    if 'download_list_window' not in globals() or download_list_window is None or not download_list_window.winfo_exists():
        return
    manager = initialize_direct_download_manager()
    all_records = manager.get_records()
    _refresh_idm_sidebar_counts(all_records)

    search_query = download_list_search_var.get().strip() if download_list_search_var is not None else ""
    visible_records = [r for r in all_records if _record_matches_idm_filter(r, download_list_filter_key, search_query)]
    visible_records = _sort_download_records(visible_records)

    previous_selection = get_selected_download_record_id()
    download_list_tree.delete(*download_list_tree.get_children())

    for row_idx, record in enumerate(visible_records):
        tag = f"state_{record.state}"
        stripe_tag = "row_odd" if (row_idx % 2 == 1) else "row_even"
        download_list_tree.insert(
            "",
            "end",
            iid=record.id,
            values=(
                friendly_download_name(record),
                format_download_progress_text(record),
                record.state.title(),
                format_download_percent(record),
                "Yes" if record.supports_resume else "No",
                format_download_timestamp(record.updated_at),
                classify_download_category(record),
            ),
            tags=(stripe_tag, tag),
        )

    if download_list_summary_var is not None:
        total = len(all_records)
        active = sum(1 for r in all_records if r.state in {"probing", "downloading"})
        done = sum(1 for r in all_records if r.state == "completed")
        unfinished = sum(1 for r in all_records if r.state in {"queued", "paused", "probing", "downloading"})
        download_list_summary_var.set(f"Total: {total}   |   Active: {active}   |   Finished: {done}   |   Unfinished: {unfinished}")

    if previous_selection and download_list_tree.exists(previous_selection):
        select_download_record(previous_selection)
    elif download_list_tree.get_children():
        select_download_record(download_list_tree.get_children()[0])
    else:
        on_download_list_selection_change()


def open_batch_add_urls_dialog():
    """IDM-style Batch Download dialog to queue multiple direct URLs at once."""
    parent = download_list_window if download_list_window is not None and download_list_window.winfo_exists() else root
    dlg = tk.Toplevel(parent)
    dlg.title("Batch Add URLs")
    dlg.configure(bg=THEME["bg"])
    dlg.geometry("540x360")
    dlg.resizable(False, False)
    dlg.transient(parent)
    apply_window_icon(dlg, app_id="needyamin.media_downloader")

    outer = tk.Frame(dlg, bg=THEME["bg"], padx=18, pady=16)
    outer.pack(fill="both", expand=True)

    tk.Label(outer, text="Batch Download", font=("Segoe UI", 14, "bold"), bg=THEME["bg"], fg=THEME["primary"]).pack(anchor="w")
    tk.Label(
        outer,
        text="Paste one direct file URL per line. All valid links will be added to the queue.",
        font=("Segoe UI", 9),
        bg=THEME["bg"],
        fg=THEME["gray"],
    ).pack(anchor="w", pady=(2, 10))

    text_box = tk.Text(
        outer,
        height=10,
        font=("Consolas", 9),
        bg="#ffffff",
        fg=THEME["fg"],
        relief="flat",
        highlightthickness=1,
        highlightbackground=THEME["border"],
        padx=8,
        pady=8,
    )
    text_box.pack(fill="both", expand=True)

    def _queue_all():
        lines = [line.strip() for line in text_box.get("1.0", tk.END).splitlines() if line.strip()]
        added = 0
        skipped = 0
        for line in lines:
            try:
                validate_direct_download_url(line)
                queue_direct_download_url(line, open_window=False)
                added += 1
            except Exception:
                skipped += 1
        dlg.destroy()
        refresh_download_list_window()
        if added or skipped:
            log(f"Batch queue: added {added} URL(s)" + (f", skipped {skipped} invalid." if skipped else "."))

    btn_row = tk.Frame(outer, bg=THEME["bg"])
    btn_row.pack(fill="x", pady=(12, 0))
    tk.Button(
        btn_row,
        text="Cancel",
        command=dlg.destroy,
        font=("Segoe UI", 9),
        bg="#ffffff",
        fg=THEME["fg"],
        activebackground=THEME["border"],
        relief="flat",
        highlightthickness=1,
        highlightbackground=THEME["border"],
        padx=14,
        pady=6,
        cursor="hand2",
    ).pack(side="right", padx=(8, 0))
    tk.Button(
        btn_row,
        text="Add to Queue",
        command=_queue_all,
        font=("Segoe UI", 9, "bold"),
        bg=THEME["primary"],
        fg="#ffffff",
        activebackground=THEME["secondary"],
        activeforeground="#ffffff",
        relief="flat",
        padx=16,
        pady=6,
        cursor="hand2",
    ).pack(side="right")

    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    dlg.after_idle(lambda: center_window(dlg, parent))
    text_box.focus_set()


def start_all_download_queue():
    """IDM-style Start Queue: queue paused items and start the next download."""
    manager = initialize_direct_download_manager()
    resumed = 0
    for record in manager.get_records():
        if record.state == "paused":
            if manager.resume_record(record.id):
                resumed += 1
    manager.start_next_download()
    refresh_download_list_window()
    log(f"Download queue started ({resumed} paused item(s) resumed)." if resumed else "Download queue started.")


def stop_all_download_queue():
    """IDM-style Stop All: pause active and queued downloads."""
    manager = initialize_direct_download_manager()
    paused = 0
    for record in manager.get_records():
        if record.state in {"downloading", "probing", "queued"}:
            if manager.pause_record(record.id):
                paused += 1
    refresh_download_list_window()
    log(f"Stopped/paused {paused} download(s).")


def copy_selected_download_url():
    """Copy the selected download's URL to clipboard."""
    record = get_selected_download_record()
    if record is None or not record.url:
        return
    try:
        pyperclip.copy(record.url)
        log("Copied download URL to clipboard.")
    except Exception as _exc:
        log_swallowed("media_download.copy_selected_download_url", _exc)


def show_selected_download_properties():
    """Open an IDM-style Download Properties dialog for the selected item."""
    record = get_selected_download_record()
    if record is None:
        return
    parent = download_list_window if download_list_window is not None and download_list_window.winfo_exists() else root
    dlg = tk.Toplevel(parent)
    dlg.title("Download Properties")
    dlg.configure(bg=THEME["bg"])
    dlg.geometry("540x400")
    dlg.resizable(False, False)
    dlg.transient(parent)
    apply_window_icon(dlg, app_id="needyamin.media_downloader")

    outer = tk.Frame(dlg, bg=THEME["bg"], padx=20, pady=18)
    outer.pack(fill="both", expand=True)

    tk.Label(outer, text="Download Properties", font=("Segoe UI", 14, "bold"), bg=THEME["bg"], fg=THEME["primary"]).pack(anchor="w")
    tk.Label(outer, text=friendly_download_name(record), font=("Segoe UI", 9, "bold"), bg=THEME["bg"], fg=THEME["fg"], wraplength=490, justify="left").pack(anchor="w", pady=(2, 12))

    card = tk.Frame(outer, bg=THEME["light_gray"], highlightthickness=1, highlightbackground=THEME["border"], padx=14, pady=12)
    card.pack(fill="both", expand=True)
    card.grid_columnconfigure(1, weight=1)

    props = (
        ("Status", record.state.title()),
        ("Category", classify_download_category(record)),
        ("Progress", f"{format_download_percent(record)} ({format_download_progress_text(record)})"),
        ("Resume Support", "Yes (HTTP Range supported)" if record.supports_resume else "No / Unknown"),
        ("Added", format_download_timestamp(record.added_at)),
        ("Last Try", format_download_timestamp(record.updated_at)),
        ("Address (URL)", record.url),
        ("Save Path", record.final_path or record.part_path or str(direct_output_dir)),
        ("Message", record.error_message or record.last_message or "—"),
    )
    for idx, (lbl, val) in enumerate(props):
        tk.Label(card, text=lbl, font=("Segoe UI", 9, "bold"), bg=THEME["light_gray"], fg=THEME["fg"]).grid(
            row=idx, column=0, sticky="nw", padx=(0, 12), pady=3
        )
        tk.Label(card, text=val, font=("Segoe UI", 9), bg=THEME["light_gray"], fg=THEME["gray"], wraplength=340, justify="left", anchor="w").grid(
            row=idx, column=1, sticky="ew", pady=3
        )

    footer = tk.Frame(outer, bg=THEME["bg"])
    footer.pack(fill="x", pady=(12, 0))
    tk.Button(
        footer,
        text="Copy URL",
        command=copy_selected_download_url,
        font=("Segoe UI", 9),
        bg="#ffffff",
        fg=THEME["fg"],
        activebackground=THEME["border"],
        relief="flat",
        highlightthickness=1,
        highlightbackground=THEME["border"],
        padx=12,
        pady=6,
        cursor="hand2",
    ).pack(side="left")
    tk.Button(
        footer,
        text="Close",
        command=dlg.destroy,
        font=("Segoe UI", 9, "bold"),
        bg=THEME["primary"],
        fg="#ffffff",
        activebackground=THEME["secondary"],
        activeforeground="#ffffff",
        relief="flat",
        padx=16,
        pady=6,
        cursor="hand2",
    ).pack(side="right")

    dlg.bind("<Escape>", lambda _e: dlg.destroy())
    dlg.after_idle(lambda: center_window(dlg, parent))

def add_current_url_to_download_list():
    """Add the current main-URL field into the direct download list."""
    record = queue_direct_download_from_entry(open_window=True)
    if record is not None:
        url_entry.delete(0, tk.END)

_DIRECT_DOWNLOAD_EXTENSIONS = {
    # Video
    ".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".flv", ".wmv", ".ts", ".3gp",
    # Audio
    ".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".opus", ".wma",
    # Archives, Documents & Installers
    ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso",
    ".exe", ".msi", ".apk", ".dmg", ".deb", ".appimage",
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".epub",
}

_add_direct_dialog = None


def is_direct_downloadable_url(url: str) -> bool:
    """Return True if URL points directly to a downloadable media, audio, or file asset."""
    if not url or not isinstance(url, str):
        return False
    try:
        parsed = urllib.parse.urlparse(url.strip())
    except Exception:
        return False
    if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
        return False
    path_lower = urllib.parse.unquote(parsed.path or "").lower()
    if not path_lower or path_lower.endswith("/"):
        return False
    suffix = Path(path_lower).suffix
    return suffix in _DIRECT_DOWNLOAD_EXTENSIONS


def _preview_direct_url_meta(url: str) -> str:
    """Build a short human-readable filename + category preview for the Add Direct Download dialog."""
    cleaned = (url or "").strip()
    if not cleaned:
        return "Paste or type a direct media, audio, or file link."
    try:
        parsed = urllib.parse.urlparse(cleaned)
        fname = Path(urllib.parse.unquote(parsed.path or "")).name
        ext = Path(fname).suffix.lower()
        if fname and ext:
            if ext in {".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".flv", ".wmv", ".ts", ".3gp"}:
                cat = "Video"
            elif ext in {".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".opus", ".wma"}:
                cat = "Audio"
            elif ext in {".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz"}:
                cat = "Compressed"
            elif ext in {".exe", ".msi", ".apk", ".dmg", ".deb", ".appimage", ".iso"}:
                cat = "Program"
            elif ext in {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".epub"}:
                cat = "Document"
            else:
                cat = "File"
            return f"Detected {cat}:  {fname}"
    except Exception as _exc:
        log_swallowed("media_download._preview_direct_url_meta", _exc)
    return "Direct HTTP/HTTPS link ready to download."


def prompt_add_url_to_download_list(initial_url=None, auto_triggered=False):
    """Open a clean, spacious IDM-style Add Direct Download dialog asking whether to start."""
    global _add_direct_dialog

    if initial_url is None:
        initial_url = url_entry.get().strip() if 'url_entry' in globals() else ""
    initial_url = str(initial_url or "").strip()

    # Reuse dialog if already open so copied links update cleanly without stacking popups
    if _add_direct_dialog is not None and _add_direct_dialog.winfo_exists():
        if initial_url:
            _add_direct_dialog._url_var.set(initial_url)
            _add_direct_dialog._update_meta()
        present_tool_window(_add_direct_dialog)
        try:
            _add_direct_dialog._entry.focus_set()
            _add_direct_dialog._entry.selection_range(0, tk.END)
        except Exception as _exc:
            log_swallowed("media_download.prompt_add_url_to_download_list", _exc)
        return _add_direct_dialog

    dlg = tk.Toplevel(root)
    _add_direct_dialog = dlg
    dlg.title("Add Direct Download")
    dlg.configure(bg=THEME["bg"])
    dlg.geometry("660x370")
    dlg.minsize(580, 350)
    apply_window_icon(dlg, app_id="needyamin.media_downloader")

    def _close(_event=None):
        global _add_direct_dialog
        try:
            dlg.destroy()
        except Exception as _exc:
            log_swallowed("media_download.prompt_add_url_to_download_list._close", _exc)
        if _add_direct_dialog is dlg:
            _add_direct_dialog = None

    dlg.protocol("WM_DELETE_WINDOW", _close)
    dlg.bind("<Escape>", _close)

    outer = tk.Frame(dlg, bg=THEME["bg"])
    outer.pack(fill="both", expand=True, padx=22, pady=18)

    card = tk.Frame(
        outer,
        bg="#FFFFFF",
        highlightthickness=1,
        highlightbackground=THEME["border"],
    )
    card.pack(fill="both", expand=True)

    # Header strip
    hdr = tk.Frame(card, bg="#F8FAFC")
    hdr.pack(fill="x")
    hdr_in = tk.Frame(hdr, bg="#F8FAFC")
    hdr_in.pack(fill="x", padx=20, pady=14)

    tk.Label(
        hdr_in,
        text="Add Direct Download",
        font=("Segoe UI", 15, "bold"),
        bg="#F8FAFC",
        fg=THEME["fg"],
    ).pack(anchor="w")

    subtitle_text = (
        "Direct downloadable link detected from clipboard — start downloading now?"
        if auto_triggered
        else "Enter or paste a direct media, audio, or file URL to start downloading."
    )
    tk.Label(
        hdr_in,
        text=subtitle_text,
        font=("Segoe UI", 9),
        bg="#F8FAFC",
        fg=THEME["gray"],
    ).pack(anchor="w", pady=(2, 0))

    tk.Frame(card, bg=THEME["border"], height=1).pack(fill="x")

    body = tk.Frame(card, bg="#FFFFFF")
    body.pack(fill="both", expand=True, padx=20, pady=16)

    tk.Label(
        body,
        text="Download URL:",
        font=("Segoe UI", 10, "bold"),
        bg="#FFFFFF",
        fg=THEME["fg"],
    ).pack(anchor="w", pady=(0, 6))

    url_row = tk.Frame(body, bg="#FFFFFF")
    url_row.pack(fill="x")

    url_var = tk.StringVar(value=initial_url)
    dlg._url_var = url_var

    entry = tk.Entry(
        url_row,
        textvariable=url_var,
        font=("Segoe UI", 11),
        bg="#F8FAFC",
        fg=THEME["fg"],
        relief="flat",
        highlightthickness=1,
        highlightbackground="#CBD5E1",
        highlightcolor=THEME["primary"],
    )
    entry.pack(side="left", fill="x", expand=True, ipady=7, padx=(0, 8))
    dlg._entry = entry

    def _paste_from_clip():
        try:
            clip = pyperclip.paste().strip()
            if clip:
                url_var.set(clip)
                _update_meta()
        except Exception as _exc:
            log_swallowed("media_download.prompt_add_url_to_download_list._paste_from_clip", _exc)

    tk.Button(
        url_row,
        text="Paste",
        command=_paste_from_clip,
        font=("Segoe UI", 9, "bold"),
        bg="#F1F5F9",
        fg=THEME["fg"],
        activebackground=THEME["border"],
        relief="flat",
        bd=0,
        cursor="hand2",
        padx=14,
        pady=8,
    ).pack(side="right")

    meta_lbl = tk.Label(
        body,
        text="",
        font=("Segoe UI", 9, "bold"),
        bg="#FFFFFF",
        fg=THEME["primary"],
        anchor="w",
    )
    meta_lbl.pack(anchor="w", fill="x", pady=(10, 2))

    tk.Label(
        body,
        text=f"Save to:  {downloads_path}",
        font=("Segoe UI", 8),
        bg="#FFFFFF",
        fg=THEME["gray"],
        anchor="w",
    ).pack(anchor="w", fill="x")

    def _update_meta(_event=None):
        meta_lbl.configure(text=_preview_direct_url_meta(url_var.get()))

    dlg._update_meta = _update_meta
    entry.bind("<KeyRelease>", _update_meta)
    _update_meta()

    # Footer actions
    tk.Frame(card, bg=THEME["border"], height=1).pack(fill="x")
    footer = tk.Frame(card, bg="#F8FAFC")
    footer.pack(fill="x", padx=20, pady=12)

    def _start_download(_event=None):
        chosen = url_var.get().strip()
        if not chosen:
            return
        _close()
        queue_direct_download_url(chosen, open_window=True)

    entry.bind("<Return>", _start_download)

    tk.Button(
        footer,
        text="Cancel",
        command=_close,
        font=("Segoe UI", 9),
        bg="#E2E8F0",
        fg=THEME["fg"],
        activebackground=THEME["border"],
        relief="flat",
        bd=0,
        cursor="hand2",
        padx=18,
        pady=7,
    ).pack(side="right")

    tk.Button(
        footer,
        text="Start Download",
        command=_start_download,
        font=("Segoe UI", 10, "bold"),
        bg=THEME["primary"],
        fg="#FFFFFF",
        activebackground=THEME["secondary"],
        activeforeground="#FFFFFF",
        relief="flat",
        bd=0,
        cursor="hand2",
        padx=20,
        pady=7,
    ).pack(side="right", padx=(0, 8))

    dlg.update_idletasks()
    req_w = max(660, dlg.winfo_reqwidth() + 16)
    req_h = max(370, dlg.winfo_reqheight() + 16)
    dlg.geometry(f"{req_w}x{req_h}")
    dlg.minsize(min(580, req_w), req_h)
    present_tool_window(dlg)
    dlg.after(40, lambda: (dlg.winfo_exists() and entry.focus_set(), dlg.winfo_exists() and entry.selection_range(0, tk.END)))
    return dlg

def resume_selected_download_record():
    """Resume or start the selected direct-download record."""
    record = get_selected_download_record()
    if record is None:
        return
    initialize_direct_download_manager().resume_record(record.id)

def pause_selected_download_record():
    """Pause the selected active direct download."""
    record = get_selected_download_record()
    if record is None:
        return
    initialize_direct_download_manager().pause_record(record.id)

def cancel_selected_download_record():
    """Cancel the selected direct-download item while keeping it in history."""
    record = get_selected_download_record()
    if record is None:
        return
    initialize_direct_download_manager().cancel_record(record.id)

def replace_selected_download_link():
    """Replace the URL for a failed or paused direct download."""
    record = get_selected_download_record()
    if record is None:
        return
    replacement_url = simpledialog.askstring(
        "Replace Download Link",
        "Enter a new direct file URL for this item:",
        parent=download_list_window if 'download_list_window' in globals() and download_list_window is not None else root,
        initialvalue=record.url,
    )
    if not replacement_url:
        return
    try:
        cleaned_url = validate_direct_download_url(replacement_url)
    except DirectDownloadError as exc:
        show_error_dialog(
            "Replace Link Error",
            "The new direct link is not valid.",
            details=str(exc),
            suggestion="Enter a direct media/file URL beginning with http:// or https://.",
        )
        return
    initialize_direct_download_manager().replace_record_url(record.id, cleaned_url)

def open_selected_download_file():
    """Open the completed file for the selected direct-download item."""
    record = get_selected_download_record()
    if record is None or not record.final_path:
        return
    target_path = Path(record.final_path)
    if not target_path.exists():
        owner = download_list_window if download_list_window is not None and download_list_window.winfo_exists() else root
        messagebox.showinfo("File Missing", "The downloaded file could not be found on disk.", parent=owner)
        return
    open_path_in_file_manager(target_path)

def open_selected_download_folder():
    """Open the containing folder for the selected direct-download item."""
    record = get_selected_download_record()
    if record is None:
        return
    target_path = Path(record.final_path).parent if record.final_path else direct_output_dir
    open_path_in_file_manager(target_path)

def delete_selected_download_record():
    """Delete the selected direct-download history row, optionally removing files."""
    record = get_selected_download_record()
    if record is None:
        return
    if record.id == getattr(get_direct_download_manager(), "active_record_id", None) and record.state in {"probing", "downloading"}:
        owner = download_list_window if download_list_window is not None and download_list_window.winfo_exists() else root
        messagebox.showinfo("Download Busy", "Cancel or pause the active direct download before deleting it.", parent=owner)
        return
    choice = messagebox.askyesnocancel(
        "Delete Download Record",
        "Do you want to delete the selected download from the list?\n\nYes = Delete record and files\nNo = Delete record only\nCancel = Keep it",
        parent=download_list_window if 'download_list_window' in globals() and download_list_window is not None else root,
    )
    if choice is None:
        return
    initialize_direct_download_manager().delete_record(record.id, delete_files=bool(choice))

def clear_finished_download_records():
    """Clear completed, cancelled, and failed items from the download list."""
    manager = initialize_direct_download_manager()
    choice = messagebox.askyesnocancel(
        "Clear Finished Items",
        "Clear completed, cancelled, and failed downloads from the list?\n\nYes = Clear records and files\nNo = Clear records only\nCancel = Keep everything",
        parent=download_list_window if 'download_list_window' in globals() and download_list_window is not None else root,
    )
    if choice is None:
        return
    removed = manager.clear_finished(delete_files=bool(choice))
    if removed:
        log(f"Cleared {removed} direct download history item(s).")

_dm_settings_window = None


def open_download_manager_settings_window(parent=None):
    """Open dedicated Download Manager Options window (separate from Main GUI Settings)."""
    global _dm_settings_window

    if _dm_settings_window is not None and _dm_settings_window.winfo_exists():
        present_tool_window(_dm_settings_window)
        return _dm_settings_window

    owner = parent if (parent is not None and parent.winfo_exists()) else (
        download_list_window if (download_list_window is not None and download_list_window.winfo_exists()) else root
    )
    win = tk.Toplevel(owner)
    _dm_settings_window = win
    win.title("Download Manager — Options")
    win.configure(bg=THEME["bg"])
    win.resizable(False, False)
    apply_window_icon(win, app_id="needyamin.media_downloader")

    def _close(_event=None):
        global _dm_settings_window
        try:
            win.destroy()
        except Exception as _exc:
            log_swallowed("media_download.open_download_manager_settings_window._close", _exc)
        if _dm_settings_window is win:
            _dm_settings_window = None

    win.protocol("WM_DELETE_WINDOW", _close)
    win.bind("<Escape>", _close)

    outer = tk.Frame(win, bg=THEME["bg"])
    outer.pack(fill="both", expand=True, padx=20, pady=18)

    tk.Label(
        outer,
        text="Download Manager Options",
        font=("Segoe UI", 15, "bold"),
        bg=THEME["bg"],
        fg=THEME["primary"],
    ).pack(anchor="w")
    tk.Label(
        outer,
        text="Configure direct download link catching, save folder, and queue history.",
        font=("Segoe UI", 9),
        bg=THEME["bg"],
        fg=THEME["gray"],
    ).pack(anchor="w", pady=(2, 14))

    def _make_card(title):
        tk.Label(
            outer,
            text=title,
            font=("Segoe UI", 10, "bold"),
            bg=THEME["bg"],
            fg=THEME["fg"],
        ).pack(anchor="w", pady=(0, 4))
        card = tk.Frame(
            outer,
            bg="#FFFFFF",
            highlightthickness=1,
            highlightbackground=THEME["border"],
            padx=14,
            pady=12,
        )
        card.pack(fill="x", pady=(0, 12))
        return card

    def _dm_btn(parent_frame, text, command, *, primary=False):
        return tk.Button(
            parent_frame,
            text=text,
            command=command,
            font=("Segoe UI", 9, "bold" if primary else "normal"),
            bg=THEME["primary"] if primary else "#F8FAFC",
            fg="#FFFFFF" if primary else THEME["fg"],
            activebackground=THEME["secondary"] if primary else THEME["border"],
            activeforeground="#FFFFFF" if primary else THEME["fg"],
            relief="flat",
            bd=0,
            highlightthickness=0 if primary else 1,
            highlightbackground=THEME["border"],
            padx=14,
            pady=6,
            cursor="hand2",
        )

    # ── Clipboard Auto-Catch (IDM Style) ──────────────────────────────
    clip_card = _make_card("Clipboard Integration")
    tk.Checkbutton(
        clip_card,
        text="Auto-open Add Direct Download when a media/audio/file link is copied",
        variable=auto_catch_direct_links_var,
        command=toggle_auto_catch_direct_links,
        font=("Segoe UI", 9, "bold"),
        bg="#FFFFFF",
        fg=THEME["fg"],
        activebackground="#FFFFFF",
        activeforeground=THEME["fg"],
        selectcolor="#FFFFFF",
        highlightthickness=0,
        cursor="hand2",
    ).pack(anchor="w")
    tk.Label(
        clip_card,
        text="Automatically detects direct links (.mp4, .mp3, .mkv, .zip, .pdf, .exe, etc.) and asks before starting.",
        font=("Segoe UI", 8),
        bg="#FFFFFF",
        fg=THEME["gray"],
        wraplength=460,
        justify="left",
    ).pack(anchor="w", padx=(22, 0), pady=(3, 0))

    # ── Save Location & History ───────────────────────────────────────
    save_card = _make_card("Save Location & History")
    save_card.grid_columnconfigure(0, weight=1)

    tk.Label(
        save_card,
        text="Save Downloaded Files To:",
        font=("Segoe UI", 9, "bold"),
        bg="#FFFFFF",
        fg=THEME["fg"],
    ).grid(row=0, column=0, sticky="w")

    folder_row = tk.Frame(save_card, bg="#FFFFFF")
    folder_row.grid(row=1, column=0, sticky="ew", pady=(4, 10))
    folder_row.grid_columnconfigure(0, weight=1)

    tk.Label(
        folder_row,
        textvariable=download_path_var,
        font=("Segoe UI", 9),
        bg="#F8FAFC",
        fg=THEME["fg"],
        anchor="w",
        padx=8,
        pady=5,
        highlightthickness=1,
        highlightbackground=THEME["border"],
    ).grid(row=0, column=0, sticky="ew", padx=(0, 8))
    _dm_btn(folder_row, "Browse...", choose_download_folder).grid(row=0, column=1, sticky="e")

    hist_row = tk.Frame(save_card, bg="#FFFFFF")
    hist_row.grid(row=2, column=0, sticky="ew")
    _dm_btn(hist_row, "Open Downloads Folder", lambda: open_path_in_file_manager(downloads_path)).pack(side="left", padx=(0, 8))
    _dm_btn(hist_row, "Clear Completed History", clear_finished_download_records).pack(side="left")

    # ── Footer ────────────────────────────────────────────────────────
    footer = tk.Frame(outer, bg=THEME["bg"])
    footer.pack(fill="x", pady=(4, 0))
    _dm_btn(footer, "Done", _close, primary=True).pack(side="right")

    win.update_idletasks()
    w = max(530, win.winfo_reqwidth())
    h = max(350, win.winfo_reqheight())
    win.geometry(f"{w}x{h}")
    present_tool_window(win)
    return win


def close_download_list_window():
    """Close the download list window without losing persisted history."""
    global download_list_window, _dm_settings_window
    if _dm_settings_window is not None and _dm_settings_window.winfo_exists():
        try:
            _dm_settings_window.destroy()
        except Exception as _exc:
            log_swallowed("media_download.close_download_list_window", _exc)
    _dm_settings_window = None
    if download_list_window is not None and download_list_window.winfo_exists():
        download_list_window.destroy()
    download_list_window = None

def open_download_list_window(select_record_id=None):
    """Open the clean, simple, smart IDM-style Download Manager window."""
    global download_list_window, download_list_tree, download_list_cat_tree, download_list_details_var
    global download_list_resume_btn, download_list_pause_btn, download_list_cancel_btn
    global download_list_replace_btn, download_list_open_file_btn, download_list_open_folder_btn, download_list_delete_btn
    global download_list_copy_url_btn, download_list_props_btn
    global download_list_search_var, download_list_summary_var, download_list_selected_bar, download_list_sidebar_buttons

    initialize_direct_download_manager()
    if download_list_window is not None and download_list_window.winfo_exists():
        refresh_download_list_window()
        present_tool_window(download_list_window)
        if select_record_id:
            download_list_window.after(0, lambda item_id=select_record_id: select_download_record(item_id))
        return download_list_window

    download_list_window = tk.Toplevel(root)
    download_list_window.title("Download Manager")
    download_list_window.configure(bg="#F8FAFC")
    download_list_window.geometry("1120x660")
    download_list_window.minsize(920, 520)
    apply_window_icon(download_list_window, app_id="needyamin.media_downloader")
    download_list_window.protocol("WM_DELETE_WINDOW", close_download_list_window)
    download_list_window.grid_rowconfigure(1, weight=1)
    download_list_window.grid_columnconfigure(0, weight=1)

    try:
        from desktop_tools.shared.menu_icons import build_dm_icons
        dm_icons = build_dm_icons(master=download_list_window)
    except Exception:
        dm_icons = {}
    download_list_window._dm_icons = dm_icons

    # ── Classic IDM Menu Bar ──────────────────────────────────────────
    dm_menubar = tk.Menu(download_list_window)
    download_list_window.config(menu=dm_menubar)

    tasks_menu = tk.Menu(dm_menubar, tearoff=0)
    tasks_menu.add_command(label="Add New Download...", accelerator="Ctrl+N", command=prompt_add_url_to_download_list)
    tasks_menu.add_command(label="Batch Add URLs...", command=open_batch_add_urls_dialog)
    tasks_menu.add_separator()
    tasks_menu.add_command(label="Close", command=close_download_list_window)
    dm_menubar.add_cascade(label="Tasks", menu=tasks_menu)

    dl_menu = tk.Menu(dm_menubar, tearoff=0)
    dl_menu.add_command(label="Resume", command=resume_selected_download_record)
    dl_menu.add_command(label="Pause", command=pause_selected_download_record)
    dl_menu.add_command(label="Stop", command=cancel_selected_download_record)
    dl_menu.add_command(label="Stop All", command=stop_all_download_queue)
    dl_menu.add_separator()
    dl_menu.add_command(label="Start Queue", command=start_all_download_queue)
    dl_menu.add_command(label="Delete", accelerator="Del", command=delete_selected_download_record)
    dl_menu.add_command(label="Delete Completed", command=clear_finished_download_records)
    dl_menu.add_separator()
    dl_menu.add_command(label="Options...", command=lambda: open_download_manager_settings_window(parent=download_list_window))
    dm_menubar.add_cascade(label="Downloads", menu=dl_menu)

    sidebar_visible_var = tk.BooleanVar(value=True)
    view_menu = tk.Menu(dm_menubar, tearoff=0)
    dm_menubar.add_cascade(label="View", menu=view_menu)

    dm_help_menu = tk.Menu(dm_menubar, tearoff=0)
    dm_help_menu.add_command(label="About Us", command=show_about_window)
    dm_help_menu.add_command(label="About Me", command=show_about_me_window)
    dm_menubar.add_cascade(label="Help", menu=dm_help_menu)

    # ── Clean IDM Top Icon Toolbar ────────────────────────────────────
    toolbar_bg = "#F8FAFC"
    toolbar = tk.Frame(
        download_list_window,
        bg=toolbar_bg,
        highlightthickness=1,
        highlightbackground="#DCE3EC",
    )
    toolbar.grid(row=0, column=0, sticky="ew")
    toolbar.grid_columnconfigure(1, weight=1)

    left_bar = tk.Frame(toolbar, bg=toolbar_bg)
    left_bar.grid(row=0, column=0, sticky="w", padx=8, pady=5)

    def _idm_tool_btn(parent, icon_key, fallback_glyph, label, command):
        img = dm_icons.get(icon_key)
        kwargs = (
            {"image": img, "compound": "top", "text": label}
            if img is not None
            else {"text": f"{fallback_glyph}\n{label}"}
        )
        btn = tk.Button(
            parent,
            command=command,
            bg=toolbar_bg,
            fg="#1E293B",
            activebackground="#E2EEFA",
            activeforeground="#0F172A",
            disabledforeground="#94A3B8",
            font=("Segoe UI", 8),
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=8,
            pady=4,
            width=66 if img is not None else 9,
            **kwargs,
        )
        btn.bind("<Enter>", lambda _e, b=btn: b.cget("state") != "disabled" and b.configure(bg="#EAF2FB"))
        btn.bind("<Leave>", lambda _e, b=btn: b.configure(bg=toolbar_bg))
        return btn

    _idm_tool_btn(left_bar, "add_url", "＋", "Add URL", prompt_add_url_to_download_list).pack(side="left", padx=1)

    download_list_resume_btn = _idm_tool_btn(left_bar, "resume", "▶", "Resume", resume_selected_download_record)
    download_list_resume_btn.pack(side="left", padx=1)
    download_list_pause_btn = _idm_tool_btn(left_bar, "pause", "⏸", "Pause", pause_selected_download_record)
    download_list_pause_btn.pack(side="left", padx=1)
    download_list_cancel_btn = _idm_tool_btn(left_bar, "stop", "■", "Stop", cancel_selected_download_record)
    download_list_cancel_btn.pack(side="left", padx=1)
    _idm_tool_btn(left_bar, "stop_all", "⏹", "Stop All", stop_all_download_queue).pack(side="left", padx=1)

    tk.Frame(left_bar, bg="#CBD5E1", width=1, height=44).pack(side="left", padx=5, pady=4)

    download_list_delete_btn = _idm_tool_btn(left_bar, "delete", "✕", "Delete", delete_selected_download_record)
    download_list_delete_btn.pack(side="left", padx=1)
    _idm_tool_btn(left_bar, "delete_done", "🧹", "Delete Done", clear_finished_download_records).pack(side="left", padx=1)

    tk.Frame(left_bar, bg="#CBD5E1", width=1, height=44).pack(side="left", padx=5, pady=4)

    _idm_tool_btn(left_bar, "start_queue", "⏩", "Start Queue", start_all_download_queue).pack(side="left", padx=1)
    _idm_tool_btn(left_bar, "batch_urls", "⊞", "Batch URLs", open_batch_add_urls_dialog).pack(side="left", padx=1)
    _idm_tool_btn(left_bar, "options", "⚙", "Options", lambda: open_download_manager_settings_window(parent=download_list_window)).pack(side="left", padx=1)

    # Compact smart search box on right of toolbar
    search_wrap = tk.Frame(toolbar, bg=toolbar_bg)
    search_wrap.grid(row=0, column=1, sticky="e", padx=12, pady=6)
    tk.Label(search_wrap, text="Filter:", font=("Segoe UI", 8, "bold"), bg=toolbar_bg, fg="#64748B").pack(side="left", padx=(0, 6))
    download_list_search_var = tk.StringVar(value="")
    search_entry = tk.Entry(
        search_wrap,
        textvariable=download_list_search_var,
        font=("Segoe UI", 9),
        bg="#FFFFFF",
        fg="#0F172A",
        relief="flat",
        highlightthickness=1,
        highlightbackground="#CBD5E1",
        highlightcolor=THEME["primary"],
        width=20,
    )
    search_entry.pack(side="left", ipady=3)
    search_entry.bind("<KeyRelease>", lambda _e: refresh_download_list_window())

    # ── Main Split Body: IDM Categories Tree + Full-Bleed Table ───────
    body = tk.Frame(download_list_window, bg="#E2E8F0")
    body.grid(row=1, column=0, sticky="nsew")
    body.grid_rowconfigure(0, weight=1)
    body.grid_columnconfigure(1, weight=1)

    # Treeview styles for crisp IDM look
    dm_style = ttk.Style(download_list_window)
    dm_style.configure(
        "IDM.Treeview",
        background="#FFFFFF",
        fieldbackground="#FFFFFF",
        foreground="#0F172A",
        rowheight=25,
        font=("Segoe UI", 9),
        borderwidth=0,
    )
    dm_style.configure(
        "IDM.Treeview.Heading",
        background="#F1F5F9",
        foreground="#334155",
        font=("Segoe UI", 9, "bold"),
        relief="flat",
        padding=(6, 5),
    )
    dm_style.map("IDM.Treeview", background=[("selected", "#DBEAFE")], foreground=[("selected", "#0F172A")])

    dm_style.configure(
        "IDMCat.Treeview",
        background="#FFFFFF",
        fieldbackground="#FFFFFF",
        foreground="#1E293B",
        rowheight=24,
        font=("Segoe UI", 9),
        borderwidth=0,
    )
    dm_style.map("IDMCat.Treeview", background=[("selected", "#DBEAFE")], foreground=[("selected", "#1D4ED8")])

    # Left Categories Panel (classic collapsible IDM tree)
    sidebar = tk.Frame(body, bg="#FFFFFF", width=196, highlightthickness=1, highlightbackground="#CBD5E1")
    sidebar.grid(row=0, column=0, sticky="ns", padx=(4, 2), pady=4)
    sidebar.grid_propagate(False)
    sidebar.grid_rowconfigure(1, weight=1)
    sidebar.grid_columnconfigure(0, weight=1)

    def _toggle_sidebar():
        if sidebar_visible_var.get():
            sidebar.grid()
        else:
            sidebar.grid_remove()

    view_menu.add_checkbutton(label="Categories Panel", variable=sidebar_visible_var, command=_toggle_sidebar)
    view_menu.add_command(label="Refresh", accelerator="F5", command=refresh_download_list_window)

    cat_hdr = tk.Frame(sidebar, bg="#F1F5F9", height=26)
    cat_hdr.grid(row=0, column=0, sticky="ew")
    tk.Label(cat_hdr, text="Categories", font=("Segoe UI", 8, "bold"), bg="#F1F5F9", fg="#334155", padx=8).pack(side="left", pady=3)
    tk.Button(
        cat_hdr,
        text="✕",
        font=("Segoe UI", 8),
        bg="#F1F5F9",
        fg="#64748B",
        activebackground="#E2E8F0",
        relief="flat",
        bd=0,
        cursor="hand2",
        padx=6,
        command=lambda: (sidebar_visible_var.set(False), _toggle_sidebar()),
    ).pack(side="right", pady=1)

    download_list_sidebar_buttons = {}
    download_list_cat_tree = ttk.Treeview(sidebar, show="tree", selectmode="browse", style="IDMCat.Treeview")
    download_list_cat_tree.grid(row=1, column=0, sticky="nsew", padx=2, pady=2)

    def _add_cat_node(parent_id, node_id, label, icon_key, open_node=False):
        img = dm_icons.get(icon_key)
        kwargs = {"image": img} if img is not None else {}
        download_list_cat_tree.insert(parent_id, "end", iid=node_id, text=f" {label}", open=open_node, **kwargs)

    _add_cat_node("", "all", "All Downloads", "cat_all", open_node=True)
    _add_cat_node("all", "Compressed", "Compressed", "cat_compressed")
    _add_cat_node("all", "Documents", "Documents", "cat_documents")
    _add_cat_node("all", "Music", "Music", "cat_music")
    _add_cat_node("all", "Programs", "Programs", "cat_programs")
    _add_cat_node("all", "Video", "Video", "cat_video")
    _add_cat_node("all", "Images", "Images", "cat_images")
    _add_cat_node("", "unfinished", "Unfinished", "cat_unfinished")
    _add_cat_node("", "completed", "Finished", "cat_finished")
    _add_cat_node("", "queued", "Queues", "cat_queues")

    def _on_cat_select(_event=None):
        sel = download_list_cat_tree.selection()
        if sel and sel[0] != download_list_filter_key:
            set_download_list_filter(sel[0])

    download_list_cat_tree.bind("<<TreeviewSelect>>", _on_cat_select)

    # ── Right Panel: Full-Bleed Table + Slim Selected-Item Strip ──────
    right_panel = tk.Frame(body, bg="#E2E8F0")
    right_panel.grid(row=0, column=1, sticky="nsew", padx=(2, 4), pady=4)
    right_panel.grid_rowconfigure(0, weight=1)
    right_panel.grid_columnconfigure(0, weight=1)

    tree_frame = tk.Frame(right_panel, bg="#FFFFFF", highlightthickness=1, highlightbackground="#CBD5E1")
    tree_frame.grid(row=0, column=0, sticky="nsew")
    tree_frame.grid_rowconfigure(0, weight=1)
    tree_frame.grid_columnconfigure(0, weight=1)

    columns = ("name", "size", "status", "progress", "resume", "updated", "category")
    download_list_tree = ttk.Treeview(
        tree_frame,
        columns=columns,
        show="headings",
        selectmode="browse",
        style="IDM.Treeview",
    )
    col_specs = (
        ("name", "File Name", 310, "w"),
        ("size", "Size", 125, "center"),
        ("status", "Status", 105, "center"),
        ("progress", "Progress", 80, "center"),
        ("resume", "Resume", 65, "center"),
        ("updated", "Last Try Date", 140, "center"),
        ("category", "Category", 95, "center"),
    )
    for col_id, col_text, col_w, col_anchor in col_specs:
        download_list_tree.heading(col_id, text=col_text, command=lambda c=col_id: sort_download_list_by(c))
        download_list_tree.column(col_id, width=col_w, anchor=col_anchor)

    download_list_tree.tag_configure("row_even", background="#FFFFFF")
    download_list_tree.tag_configure("row_odd", background="#F8FAFC")
    download_list_tree.tag_configure("state_downloading", foreground=THEME["primary"])
    download_list_tree.tag_configure("state_probing", foreground=THEME["primary"])
    download_list_tree.tag_configure("state_completed", foreground="#15803D")
    download_list_tree.tag_configure("state_paused", foreground="#C2410C")
    download_list_tree.tag_configure("state_error", foreground=THEME["error"])
    download_list_tree.tag_configure("state_cancelled", foreground="#64748B")
    download_list_tree.tag_configure("state_queued", foreground="#0F172A")

    download_list_tree.grid(row=0, column=0, sticky="nsew")
    download_list_tree.bind("<<TreeviewSelect>>", on_download_list_selection_change)

    def _on_row_double_click(_event=None):
        rec = get_selected_download_record()
        if rec is None:
            return
        if rec.state == "completed" and rec.final_path and Path(rec.final_path).exists():
            open_selected_download_file()
        elif rec.state in {"queued", "paused", "error", "cancelled"}:
            resume_selected_download_record()

    download_list_tree.bind("<Double-1>", _on_row_double_click)

    # Classic IDM Right-click context menu
    ctx_menu = tk.Menu(download_list_tree, tearoff=0)
    ctx_menu.add_command(label="Resume Download", command=resume_selected_download_record)
    ctx_menu.add_command(label="Pause Download", command=pause_selected_download_record)
    ctx_menu.add_command(label="Stop / Cancel", command=cancel_selected_download_record)
    ctx_menu.add_separator()
    ctx_menu.add_command(label="Open File", command=open_selected_download_file)
    ctx_menu.add_command(label="Open Folder", command=open_selected_download_folder)
    ctx_menu.add_separator()
    ctx_menu.add_command(label="Copy Download URL", command=copy_selected_download_url)
    ctx_menu.add_command(label="Replace Download Link...", command=replace_selected_download_link)
    ctx_menu.add_command(label="Properties...", command=show_selected_download_properties)
    ctx_menu.add_separator()
    ctx_menu.add_command(label="Delete", command=delete_selected_download_record)

    def _show_row_context_menu(event):
        row_id = download_list_tree.identify_row(event.y)
        if row_id:
            select_download_record(row_id)
            try:
                ctx_menu.tk_popup(event.x_root, event.y_root)
            finally:
                ctx_menu.grab_release()

    download_list_tree.bind("<Button-3>", _show_row_context_menu)

    tree_scroll_y = ttk.Scrollbar(tree_frame, orient="vertical", command=download_list_tree.yview)
    tree_scroll_y.grid(row=0, column=1, sticky="ns")
    download_list_tree.configure(yscrollcommand=tree_scroll_y.set)

    # ── Slim Smart Detail & Quick-Action Strip ────────────────────────
    detail_card = tk.Frame(
        right_panel,
        bg="#F8FAFC",
        highlightthickness=1,
        highlightbackground="#CBD5E1",
        padx=10,
        pady=6,
    )
    detail_card.grid(row=1, column=0, sticky="ew", pady=(4, 0))
    detail_card.grid_columnconfigure(0, weight=1)

    download_list_details_var = tk.StringVar(value="Ready — click Add URL (Ctrl+N) to start a download.")
    tk.Label(
        detail_card,
        textvariable=download_list_details_var,
        font=("Segoe UI", 8),
        bg="#F8FAFC",
        fg="#334155",
        anchor="w",
        justify="left",
    ).grid(row=0, column=0, sticky="ew")

    download_list_selected_bar = ttk.Progressbar(
        detail_card,
        style="Modern.Horizontal.TProgressbar",
        orient="horizontal",
        mode="determinate",
        maximum=100,
    )
    download_list_selected_bar.grid(row=1, column=0, sticky="ew", pady=(4, 0))

    quick_btns = tk.Frame(detail_card, bg="#F8FAFC")
    quick_btns.grid(row=0, column=1, rowspan=2, sticky="e", padx=(10, 0))

    def _quick_btn(text, command):
        return tk.Button(
            quick_btns,
            text=text,
            command=command,
            font=("Segoe UI", 8),
            bg="#FFFFFF",
            fg="#1E293B",
            activebackground="#E2EEFA",
            disabledforeground="#94A3B8",
            relief="flat",
            highlightthickness=1,
            highlightbackground="#CBD5E1",
            padx=8,
            pady=3,
            cursor="hand2",
        )

    download_list_open_file_btn = _quick_btn("Open", open_selected_download_file)
    download_list_open_file_btn.pack(side="left", padx=(0, 3))
    download_list_open_folder_btn = _quick_btn("Folder", open_selected_download_folder)
    download_list_open_folder_btn.pack(side="left", padx=(0, 3))
    download_list_copy_url_btn = _quick_btn("Copy URL", copy_selected_download_url)
    download_list_copy_url_btn.pack(side="left", padx=(0, 3))
    download_list_replace_btn = _quick_btn("Replace", replace_selected_download_link)
    download_list_replace_btn.pack(side="left", padx=(0, 3))
    download_list_props_btn = _quick_btn("Info", show_selected_download_properties)
    download_list_props_btn.pack(side="left")

    # ── Bottom Slim Status Bar ────────────────────────────────────────
    status_footer = tk.Frame(download_list_window, bg="#F1F5F9", height=24, highlightthickness=1, highlightbackground="#CBD5E1")
    status_footer.grid(row=2, column=0, sticky="ew")
    download_list_summary_var = tk.StringVar(value="Total: 0   |   Active: 0   |   Finished: 0   |   Unfinished: 0")
    tk.Label(
        status_footer,
        textvariable=download_list_summary_var,
        font=("Segoe UI", 8),
        bg="#F1F5F9",
        fg="#334155",
        anchor="w",
    ).pack(side="left", padx=10, pady=2)
    tk.Label(
        status_footer,
        text="Ctrl+N Add URL  •  Ctrl+F Filter  •  Double-click Open/Resume  •  Right-click Options",
        font=("Segoe UI", 8),
        bg="#F1F5F9",
        fg="#64748B",
        anchor="e",
    ).pack(side="right", padx=10, pady=2)

    download_list_window.bind("<Delete>", lambda _e: delete_selected_download_record())
    download_list_window.bind("<Control-n>", lambda _e: prompt_add_url_to_download_list())
    download_list_window.bind("<Control-f>", lambda _e: search_entry.focus_set())
    download_list_window.bind("<F5>", lambda _e: refresh_download_list_window())

    refresh_download_list_window()
    if select_record_id:
        download_list_window.after(0, lambda item_id=select_record_id: select_download_record(item_id))
    present_tool_window(download_list_window)
    return download_list_window

def threaded_download(is_audio):
    """Start the existing yt-dlp downloader in a separate thread."""
    global current_download_thread

    if is_direct_download_active():
        messagebox.showinfo("Download Busy", "A direct download is already active. Pause or cancel it first.")
        return

    validated_url = validate_main_download_url()
    if not validated_url:
        return

    # Capture Tk state and any interactive confirmation on the main thread
    # so the download worker thread never touches Tk widgets directly.
    is_playlist = (
        'playlist' in validated_url.lower()
        or 'list=' in validated_url.lower()
        or '/sets/' in validated_url.lower()
    )
    playlist_checked = bool(download_playlist.get()) if 'download_playlist' in globals() else False
    if is_playlist and not playlist_checked:
        if not messagebox.askyesno(
            "Playlist Detected",
            "This appears to be a playlist URL. Would you like to download the entire playlist?\n\n"
            "If not, only the first video will be downloaded.",
        ):
            is_playlist = False

    download_options = {
        "video_quality": video_quality_var.get() if 'video_quality_var' in globals() else quality_settings['video_quality'],
        "audio_quality": audio_quality_var.get() if 'audio_quality_var' in globals() else quality_settings['audio_quality'],
        "format": format_var.get() if 'format_var' in globals() else quality_settings['format'],
        "is_playlist": is_playlist,
        "max_files": int(current_max_files_value()),
    }

    disable_buttons()

    def download_thread():
        global current_download_thread
        try:
            download_media(is_audio, validated_url, download_options=download_options)
        finally:
            current_download_thread = None
            ui_queue.put(enable_buttons)

    current_download_thread = threading.Thread(target=download_thread, daemon=True)
    current_download_thread.start()

def should_check_for_updates():
    """Determine if we should check for updates (once per day)."""
    try:
        debug_log("Checking if update check is needed.")
        
        # If force check is enabled, always check
        if FORCE_UPDATE_CHECK:
            debug_log("Force update check enabled, will check for updates.")
            return True
            
        if not UPDATE_CHECK_FILE.exists():
            debug_log("Update check file not found, will check for updates.")
            return True
        
        # Read last check time
        with open(Path(UPDATE_CHECK_FILE).resolve(), 'r') as f:
            last_check = float(f.read().strip())
        
        time_since_last_check = time.time() - last_check
        debug_log(f"Time since last check: {time_since_last_check/3600:.2f} hours")
        
        # Check if 24 hours have passed
        should_check = time_since_last_check >= 86400  # 24 hours in seconds
        debug_log(f"Should check for updates: {should_check}")
        return should_check
    except Exception as e:
        log(f"Error checking update timestamp: {e}")
        return True

def update_check_timestamp():
    """Update the timestamp of last update check."""
    try:
        UPDATE_CHECK_FILE.parent.mkdir(parents=True, exist_ok=True)
        check_file = Path(UPDATE_CHECK_FILE).resolve()
        if ".." in check_file.parts:
            raise ValueError("Update check file path contains traversal segments")
        check_file.write_text(str(time.time()), encoding="utf-8")
    except Exception as exc:
        log_swallowed("update.write_timestamp", exc)

def app_update_log(message):
    """Always show app update activity in the main log."""
    normalized_message = str(message).strip()
    if normalized_message:
        log(f"[App Update] {normalized_message}")

def show_info_threadsafe(title, message):
    """Show an info message from any thread."""
    if threading.current_thread() is threading.main_thread():
        messagebox.showinfo(title, message)
    elif 'ui_queue' in globals():
        ui_queue.put(lambda: messagebox.showinfo(title, message))

def show_error_threadsafe(title, message):
    """Show an error message from any thread."""
    if threading.current_thread() is threading.main_thread():
        messagebox.showerror(title, message)
    elif 'ui_queue' in globals():
        ui_queue.put(lambda: messagebox.showerror(title, message))

def get_app_update_dir():
    """Return the directory used for staged application updates."""
    APP_UPDATE_DIR.mkdir(parents=True, exist_ok=True)
    return APP_UPDATE_DIR

def build_background_update_script(installer_path):
    """Create a helper script that installs an update after the app exits."""
    update_dir = get_app_update_dir()
    script_path = update_dir / f"install_update_{int(time.time())}.cmd"
    current_pid = os.getpid()
    current_executable = Path(sys.executable).resolve()

    script_contents = "\r\n".join([
        "@echo off",
        "chcp 65001 >NUL",
        "setlocal",
        f'set "APP_PID={current_pid}"',
        f'set "INSTALLER={installer_path}"',
        f'set "TARGET_EXE={current_executable}"',
        "",
        ":wait_for_app_exit",
        'tasklist /FI "PID eq %APP_PID%" 2>NUL | find "%APP_PID%" >NUL',
        "if not errorlevel 1 (",
        "  timeout /t 1 /nobreak >NUL",
        "  goto wait_for_app_exit",
        ")",
        "",
        # NSIS silent install: the installer closes running app instances
        # itself and remembers the previous install directory.
        'start /wait "" "%INSTALLER%" /S',
        'if exist "%TARGET_EXE%" start "" "%TARGET_EXE%"',
        'del "%INSTALLER%" >NUL 2>&1',
        'del "%~f0" >NUL 2>&1',
    ]) + "\r\n"
    script_path.write_text(script_contents, encoding="utf-8")
    return script_path

def launch_background_update_installer(installer_path):
    """Launch a detached helper that silently installs the downloaded update."""
    script_path = build_background_update_script(installer_path)
    creationflags = (
        getattr(subprocess, "CREATE_NO_WINDOW", 0)
        | getattr(subprocess, "DETACHED_PROCESS", 0)
        | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    )
    subprocess.Popen(
        ["cmd", "/c", str(script_path)],
        creationflags=creationflags,
    )

def parse_version_parts(version):
    """Convert a version string like v1.2.3 into comparable integer parts."""
    version = str(version).strip()
    if version.lower().startswith('v'):
        version = version[1:]

    version = ''.join(char for char in version if char.isdigit() or char == '.')
    if not version:
        return [0]

    parts = []
    for part in version.split('.'):
        try:
            parts.append(int(part))
        except ValueError:
            parts.append(0)
    return parts


def get_version_comparison_info(latest_version, current_version):
    """Return a clear comparison summary for update checks."""
    latest_version = str(latest_version).strip()
    current_version = str(current_version).strip()

    if not latest_version:
        return {
            "is_newer": False,
            "status": "missing_latest",
            "message": "Latest version is missing.",
        }

    if not current_version:
        return {
            "is_newer": True,
            "status": "missing_current",
            "message": f"Current version is missing, so {latest_version} is treated as newer.",
        }

    latest_parts = parse_version_parts(latest_version)
    current_parts = parse_version_parts(current_version)
    max_len = max(len(latest_parts), len(current_parts))
    latest_parts.extend([0] * (max_len - len(latest_parts)))
    current_parts.extend([0] * (max_len - len(current_parts)))

    if latest_parts > current_parts:
        return {
            "is_newer": True,
            "status": "newer",
            "message": f"{latest_version} is newer than {current_version}.",
        }

    if latest_parts < current_parts:
        return {
            "is_newer": False,
            "status": "older",
            "message": f"{latest_version} is older than {current_version}.",
        }

    return {
        "is_newer": False,
        "status": "equal",
        "message": f"Versions are equal ({current_version}).",
    }


def compare_versions(v1, v2):
    """Compare two version strings and return True if v1 > v2."""
    try:
        return get_version_comparison_info(v1, v2)["is_newer"]
    except Exception as e:
        print(f"Error comparing versions: {e}")
        return False

def get_source_update_settings():
    """Read source-mode updater settings from app flags."""
    updates = APP_FLAGS.get("updates", {}) if isinstance(APP_FLAGS, dict) else {}
    if not isinstance(updates, dict):
        updates = {}
    return {
        "source_auto_pull": bool(updates.get("source_auto_pull", True)),
        "source_auto_restart_after_pull": bool(updates.get("source_auto_restart_after_pull", False)),
        "source_remote": str(updates.get("source_remote", "origin") or "origin").strip(),
        "source_branch": str(updates.get("source_branch", "auto") or "auto").strip(),
    }

def is_packaged_auto_update_enabled():
    """Whether the installed app should download GitHub release installers."""
    updates = APP_FLAGS.get("updates", {}) if isinstance(APP_FLAGS, dict) else {}
    if not isinstance(updates, dict):
        return True
    return bool(updates.get("packaged_auto_update", True))


def _fetch_latest_release_via_redirect(base_result):
    """Fallback release check using GitHub's web redirect (no REST API rate limit)."""
    latest_web_url = f"https://github.com/{REPO_OWNER}/{REPO_NAME}/releases/latest"
    headers = {"User-Agent": f"Media-Downloader/{CURRENT_VERSION}"}
    resp = requests.get(latest_web_url, headers=headers, timeout=15, allow_redirects=True)
    if resp.status_code != 200:
        return None
    final_url = str(resp.url or "")
    match = re.search(r"/releases/tag/([^/?#]+)", final_url)
    if not match:
        return None
    tag_name = unquote(match.group(1)).strip()
    latest_version = tag_name.lstrip("vV").strip()
    if not latest_version:
        return None
    comparison = get_version_comparison_info(latest_version, CURRENT_VERSION)
    release_stub = {"tag_name": tag_name, "html_url": final_url, "assets": []}
    updated = dict(base_result)
    updated.update({
        "ok": True,
        "error": None,
        "release": release_stub,
        "latest_version": latest_version,
        "is_newer": bool(comparison.get("is_newer")),
        "comparison": comparison.get("message") or "",
        "release_url": final_url,
    })
    return updated


def fetch_latest_release_info():
    """Fetch the latest GitHub release without blocking the UI thread."""
    result = {
        "ok": False,
        "error": None,
        "release": None,
        "latest_version": "",
        "current_version": CURRENT_VERSION,
        "is_newer": False,
        "comparison": "",
        "release_url": f"https://github.com/{REPO_OWNER}/{REPO_NAME}/releases/latest",
        "preferred_asset": None,
        "installer_asset": None,
        "installer": None,
    }
    try:
        response = requests.get(GITHUB_API_URL, headers=get_update_headers(), timeout=15)
        if response.status_code != 200:
            fallback = _fetch_latest_release_via_redirect(result)
            if fallback is not None:
                return fallback
            result["error"] = f"GitHub returned HTTP {response.status_code}."
            return result
        release = response.json()
        latest_version = str(release.get("tag_name") or "").lstrip("v").strip()
        if not latest_version:
            result["error"] = "The latest GitHub release has no version tag."
            return result
        comparison = get_version_comparison_info(latest_version, CURRENT_VERSION)
        preferred = get_preferred_update_asset(release)
        installer = get_preferred_update_asset(release, require_installer=True)
        result.update({
            "ok": True,
            "release": release,
            "latest_version": latest_version,
            "is_newer": bool(comparison.get("is_newer")),
            "comparison": comparison.get("message") or "",
            "release_url": release.get("html_url") or result["release_url"],
            "preferred_asset": preferred.get("name") if preferred else None,
            "installer_asset": installer.get("name") if installer else None,
            "installer": installer,
        })
        return result
    except requests.exceptions.RequestException as exc:
        try:
            fallback = _fetch_latest_release_via_redirect(result)
            if fallback is not None:
                return fallback
        except Exception as _exc:
            log_swallowed("media_download.fetch_latest_release_info", _exc)
        result["error"] = f"Network error: {exc}"
        return result
    except Exception as exc:
        result["error"] = str(exc)
        return result


def app_is_busy_for_update():
    """True when an in-progress download should delay restart."""
    try:
        return is_site_download_running() or is_direct_download_active()
    except Exception:
        return False


def source_working_tree_is_clean(repo_root):
    status = run_git_command(["status", "--porcelain"], repo_root)
    if status.returncode != 0:
        raise RuntimeError(status.stderr.strip() or status.stdout.strip() or "git status failed")
    return not (status.stdout or "").strip()

def run_git_command(args, cwd, timeout=60):
    """Run a git command and return CompletedProcess."""
    return subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )

def restart_source_app():
    """Restart the source app process with the current CLI args."""
    try:
        target_script = Path(sys.argv[0]).resolve() if sys.argv else Path(__file__).resolve()
        launch_args = [sys.executable, str(target_script), *sys.argv[1:]]
        subprocess.Popen(launch_args, cwd=str(get_project_root()))
        ui_queue.put(lambda: root.after(400, exit_application))
        return True
    except Exception as restart_error:
        app_update_log(f"Could not restart automatically: {restart_error}")
        return False

def check_and_apply_source_git_update(user_initiated=False):
    """Fast-forward the local source checkout when the tree is clean."""
    settings = get_source_update_settings()
    if not settings["source_auto_pull"] and not user_initiated:
        app_update_log("Source auto-pull is disabled in app_flags.json.")
        return False

    repo_root = get_project_root()
    if not (repo_root / ".git").exists():
        app_update_log("Source auto-update skipped: project is not a git checkout.")
        return False

    if not shutil.which("git"):
        app_update_log("Source auto-update skipped: git is not installed.")
        if user_initiated:
            show_error_threadsafe("Git Not Found", "Git is required for source auto-update but was not found on PATH.")
        return False

    try:
        if not source_working_tree_is_clean(repo_root):
            app_update_log("Source auto-update skipped: local repository has uncommitted changes.")
            if user_initiated:
                refresh_update_system_ui(
                    status="Local git changes are present, so source pull was skipped.",
                    apply_enabled=False,
                )
            return False

        branch = settings["source_branch"]
        if branch.lower() == "auto":
            branch_proc = run_git_command(["rev-parse", "--abbrev-ref", "HEAD"], repo_root)
            if branch_proc.returncode != 0:
                raise RuntimeError(branch_proc.stderr.strip() or "Could not detect current branch")
            branch = (branch_proc.stdout or "").strip() or "main"

        remote = settings["source_remote"] or "origin"
        app_update_log(f"Checking git updates from {remote}/{branch}...")
        begin_dep_job("app-update", "App update", f"Checking git updates from {remote}/{branch}...", indeterminate=True)
        fetch_proc = run_git_command(["fetch", "--prune", remote, branch], repo_root, timeout=120)
        if fetch_proc.returncode != 0:
            raise RuntimeError(fetch_proc.stderr.strip() or "git fetch failed")

        behind_proc = run_git_command(["rev-list", "--count", f"HEAD..{remote}/{branch}"], repo_root)
        if behind_proc.returncode != 0:
            raise RuntimeError(behind_proc.stderr.strip() or "Could not compare local and remote revisions")
        behind_count = int((behind_proc.stdout or "0").strip() or "0")
        if behind_count <= 0:
            app_update_log("Source repository already up to date.")
            return False

        app_update_log(f"Pulling {behind_count} new commit(s) from {remote}/{branch}...")
        update_dep_job(
            "app-update",
            message=f"Pulling {behind_count} update(s) from {remote}/{branch}...",
            title="App update",
            indeterminate=True,
        )
        pull_proc = run_git_command(["pull", "--ff-only", remote, branch], repo_root, timeout=180)
        if pull_proc.returncode != 0:
            raise RuntimeError(pull_proc.stderr.strip() or pull_proc.stdout.strip() or "git pull failed")

        app_update_log("Source update applied successfully.")
        set_status_threadsafe("Source update applied")
        refresh_update_system_ui(status="Source update applied. Restart the app to load it.", apply_enabled=False)
        if settings["source_auto_restart_after_pull"] or user_initiated:
            if not restart_source_app():
                show_info_threadsafe("Update Applied", "Source was updated. Please restart the app to use the new code.")
        return True
    except Exception as update_error:
        app_update_log(f"Source auto-update error: {update_error}")
        if user_initiated:
            refresh_update_system_ui(status=f"Source update failed: {update_error}", apply_enabled=False)
            show_error_threadsafe("Source Update Failed", f"Could not update from git:\n{update_error}")
        return False
    finally:
        end_dep_job("app-update")

def check_updates_on_startup(user_initiated=False):
    """Check GitHub for a newer release in the background and apply it safely."""
    global FORCE_UPDATE_CHECK

    update_started = False
    try:
        if not should_check_for_updates() and not user_initiated:
            return False

        if user_initiated:
            begin_dep_job("app-update", "App update", "Checking for updates...", indeterminate=True)
            refresh_update_system_ui(status="Checking GitHub for updates…", apply_enabled=False)
        app_update_log("Checking GitHub for a newer application release...")
        info = fetch_latest_release_info()
        _update_system_state["release_info"] = info
        update_check_timestamp()

        if not info.get("ok"):
            app_update_log(info.get("error") or "Update check failed.")
            refresh_update_system_ui(info, apply_enabled=False)
            if user_initiated and _update_system_widgets() is None:
                show_error_threadsafe(
                    "Update Check Failed",
                    f"{info.get('error') or 'Could not check for updates.'}\n\nPlease check your internet connection.",
                )
            return False

        refresh_update_system_ui(info, apply_enabled=bool(info.get("is_newer")))
        if not info.get("is_newer"):
            app_update_log(f"Already up to date ({CURRENT_VERSION}).")
            if user_initiated:
                set_status_threadsafe("You have the latest version")
            return False

        latest_version = info.get("latest_version")
        app_update_log(f"New version {latest_version} is available.")
        set_status_threadsafe(f"Update {latest_version} is available")

        should_apply = bool(_update_system_state.get("auto_apply")) or (not user_initiated)
        if is_packaged_runtime():
            if not is_packaged_auto_update_enabled() and not user_initiated:
                app_update_log("Packaged auto-update is disabled in app_flags.json.")
                return False
            if should_apply:
                update_started = download_and_install_update(info["release"], user_initiated=user_initiated)
        elif user_initiated and should_apply:
            update_started = check_and_apply_source_git_update(user_initiated=True)
        elif not user_initiated:
            settings = get_source_update_settings()
            if settings["source_auto_pull"]:
                update_started = check_and_apply_source_git_update(user_initiated=False)

        return update_started
    except Exception as exc:
        app_update_log(f"Error in update check process: {exc}")
        if user_initiated:
            show_error_threadsafe(
                "Update Check Failed",
                f"Failed to check for updates: {exc}\n\nPlease check your internet connection.",
            )
        return False
    finally:
        FORCE_UPDATE_CHECK = False
        _update_system_state["checking"] = False
        if not update_started:
            end_dep_job("app-update")


def check_for_updates():
    """Return the latest GitHub release when it is newer than this install."""
    info = fetch_latest_release_info()
    _update_system_state["release_info"] = info
    if info.get("ok") and info.get("is_newer"):
        return info.get("release")
    return None

def schedule_install_and_exit(installer_path):
    """Install after the app is idle so an in-progress download is not interrupted."""
    global _pending_update_installer
    _pending_update_installer = Path(installer_path)
    launch_background_update_installer(installer_path)
    update_dep_job(
        "app-update",
        message="Update downloaded. The app will restart when it is idle...",
        title="App update",
        indeterminate=True,
    )

    def try_exit():
        if app_is_busy_for_update():
            set_status_threadsafe("Update is ready. Waiting for current downloads to finish...")
            root.after(1500, try_exit)
            return
        set_status_threadsafe("Restarting to finish the update...")
        exit_application()

    _run_on_ui(lambda: root.after(400, try_exit))


def apply_available_update(user_initiated=True):
    """Apply the latest checked release from the Update System window."""
    if runtime_kind() == "msix":
        refresh_update_system_ui(
            status="Updates for this Microsoft Store build are delivered automatically by Microsoft Store.",
            apply_enabled=False,
        )
        if user_initiated:
            messagebox.showinfo(
                "Microsoft Store Updates",
                "This app was installed from Microsoft Store.\n\n"
                "Updates are delivered automatically by Microsoft Store — no manual installer is needed.",
            )
        return False

    if _update_system_state.get("applying"):
        return False
    info = _update_system_state.get("release_info") or {}
    if not info.get("is_newer"):
        start_app_update_check(user_initiated=True)
        return False

    def worker():
        _update_system_state["applying"] = True
        try:
            if runtime_kind() == "exe":
                download_and_install_update(info.get("release"), user_initiated=user_initiated)
            else:
                if not check_and_apply_source_git_update(user_initiated=True):
                    release_url = info.get("release_url") or f"https://github.com/{REPO_OWNER}/{REPO_NAME}/releases/latest"
                    refresh_update_system_ui(
                        info,
                        status="Could not pull source automatically. Opening the GitHub release page.",
                        apply_enabled=True,
                    )
                    webbrowser.open(release_url)
        finally:
            _update_system_state["applying"] = False

    threading.Thread(target=worker, daemon=True).start()
    return True


def download_and_install_update(release, user_initiated=False):
    """Download the packaged installer in the background and restart when idle."""
    if runtime_kind() != "exe":
        return False
    succeeded = False
    try:
        if isinstance(release, str):
            info = fetch_latest_release_info()
            if not info.get("ok") or not info.get("release"):
                raise RuntimeError(info.get("error") or "Could not fetch release data")
            release = info["release"]
            latest_version = info.get("latest_version") or release.get("tag_name", "").lstrip("v")
        else:
            latest_version = str((release or {}).get("tag_name", "")).lstrip("v")

        if not is_packaged_runtime():
            return False

        installer_asset = get_preferred_update_asset(release, require_installer=True)
        if not installer_asset:
            installer_asset = get_preferred_update_asset(release, require_installer=False)
        if not installer_asset:
            raise RuntimeError("No Windows installer was found in the latest GitHub release.")

        update_dir = get_app_update_dir()
        safe_version = re.sub(r"[^A-Za-z0-9._-]+", "_", latest_version or "latest")
        # The asset name comes from a GitHub API response — keep only the
        # basename and drop anything with separators or traversal segments.
        raw_asset_name = str(installer_asset.get("name") or "").strip()
        safe_asset_name = Path(raw_asset_name).name
        if (
            not safe_asset_name
            or safe_asset_name in {".", ".."}
            or safe_asset_name != raw_asset_name
            or ".." in Path(safe_asset_name).parts
        ):
            raise RuntimeError(f"Unsafe installer asset name in release: {raw_asset_name!r}")
        exe_path = (update_dir / f"{safe_version}-{safe_asset_name}").resolve()
        if update_dir.resolve() not in exe_path.parents:
            raise RuntimeError("Installer path escaped the update directory")
        part_path = Path(str(exe_path) + ".part")

        if exe_path.exists() and exe_path.stat().st_size > 0:
            app_update_log(f"Using already downloaded installer: {exe_path}")
            schedule_install_and_exit(exe_path)
            succeeded = True
            return True

        download_url = installer_asset["browser_download_url"]
        app_update_log(f"Downloading update installer for version {latest_version}...")
        begin_dep_job("app-update", "App update", f"Downloading update {latest_version}...", percent=0)
        refresh_update_system_ui(status=f"Downloading update {latest_version}…", apply_enabled=False)

        try:
            safe_download_url = validate_http_url(download_url, allowed_hosts=RELEASE_HOSTS)
        except URLBlockedError as blocked:
            raise RuntimeError(f"Update download blocked: {blocked}") from blocked
        response = open_validated_stream(safe_download_url, allowed_hosts=RELEASE_HOSTS, max_hops=8)
        if response is None:
            raise RuntimeError("Update download blocked: too many redirects")
        response.raise_for_status()

        total_size = int(response.headers.get("content-length", 0))
        downloaded = 0
        last_logged_bucket = -1
        last_ui_percent = -2
        last_ui_at = 0.0
        last_unknown_report = 0

        with part_path.open("wb") as handle:
            for chunk in response.iter_content(chunk_size=256 * 1024):
                if not chunk:
                    continue
                downloaded += len(chunk)
                handle.write(chunk)
                now = time.monotonic()
                if total_size > 0:
                    percent = (downloaded / total_size) * 100
                    ui_percent = int(percent)
                    if ui_percent >= last_ui_percent + 2 or now - last_ui_at >= 0.4:
                        last_ui_percent = ui_percent
                        last_ui_at = now
                        update_dep_job(
                            "app-update",
                            message=f"Downloading update {latest_version}... {ui_percent}%",
                            percent=ui_percent,
                            title="App update",
                        )
                    bucket = int(percent // 25)
                    if bucket > last_logged_bucket:
                        last_logged_bucket = bucket
                        app_update_log(f"Download progress: {percent:.0f}%")
                elif downloaded - last_unknown_report >= 4 * 1024 * 1024:
                    last_unknown_report = downloaded
                    update_dep_job(
                        "app-update",
                        message=f"Downloading update {latest_version}... {downloaded / (1024 * 1024):.1f} MB",
                        title="App update",
                        indeterminate=True,
                    )

        if downloaded <= 0:
            raise RuntimeError("The update download returned no data.")
        shutil.move(str(part_path), str(exe_path))
        app_update_log(f"Installer downloaded to: {exe_path}")
        schedule_install_and_exit(exe_path)
        succeeded = True
        return True
    except Exception as exc:
        error_msg = str(exc)
        app_update_log(f"Error installing update: {error_msg}")
        refresh_update_system_ui(status=f"Update failed: {error_msg}", apply_enabled=True)
        if user_initiated:
            show_error_threadsafe("Update Error", f"Failed to install update: {error_msg}")
        else:
            set_status_threadsafe("App update failed")
        return False
    finally:
        if not succeeded:
            end_dep_job("app-update")
            try:
                part_path = locals().get("part_path")
                if part_path and Path(part_path).exists():
                    Path(part_path).unlink()
            except Exception as _exc:
                log_swallowed("media_download.download_and_install_update", _exc)

def start_app_update_check(user_initiated=False):
    """Run the app update check in a single background worker."""
    global FORCE_UPDATE_CHECK, app_update_thread

    if user_initiated:
        FORCE_UPDATE_CHECK = True
        _update_system_state["checking"] = True

    with app_update_lock:
        if app_update_thread is not None and app_update_thread.is_alive():
            app_update_log("An app update check is already running in the background.")
            if user_initiated:
                set_status_threadsafe("An update check is already running...")
            return False

        app_update_thread = threading.Thread(
            target=check_updates_on_startup,
            kwargs={"user_initiated": user_initiated},
            daemon=True,
        )
        app_update_thread.start()
        return True

def check_ffmpeg_update():
    """Check for FFmpeg updates and install them automatically in the background."""
    start_ffmpeg_background_sync(force_update=False, user_initiated=False)


def set_status_threadsafe(message):
    """Update the main status label safely from any thread."""
    normalized_message = str(message).strip()
    if not normalized_message:
        return

    if threading.current_thread() is threading.main_thread():
        if 'status_label' in globals():
            status_label.config(text=normalized_message)
        return

    if 'ui_queue' in globals():
        ui_queue.put(lambda msg=normalized_message: status_label.config(text=msg) if 'status_label' in globals() else None)


def apply_ffmpeg_runtime_paths(resolved_ffmpeg_path, resolved_ffprobe_path):
    """Store FFmpeg paths globally and wire them into yt-dlp."""
    global ffmpeg_path, ffprobe_path

    if not resolved_ffmpeg_path or not resolved_ffprobe_path:
        return False

    ffmpeg_path = str(resolved_ffmpeg_path)
    ffprobe_path = str(resolved_ffprobe_path)
    yt_dlp.postprocessor.ffmpeg.FFmpegPostProcessor.EXES = {
        'ffmpeg': ffmpeg_path,
        'ffprobe': ffprobe_path,
    }
    return True


def run_ffmpeg_background_sync(force_update=False, user_initiated=False):
    """Auto-find, auto-install, auto-configure, and auto-update FFmpeg in the background."""
    try:
        if user_initiated:
            ffmpeg_log("Manual install/update started in background.")
            begin_dep_job("ffmpeg", "FFmpeg download / update", "Installing or updating FFmpeg...", indeterminate=True)
        else:
            ffmpeg_log("Automatic FFmpeg startup check started.")
            set_status_threadsafe("Checking FFmpeg in background...")

        resolved_ffmpeg_path, resolved_ffprobe_path, updated = update_managed_ffmpeg_if_needed(
            logger=ffmpeg_log,
            progress_callback=ffmpeg_download_progress,
            force=force_update,
            extra_paths=[APP_DIR / "ffmpeg" / "ffmpeg.exe"],
        )

        if not apply_ffmpeg_runtime_paths(resolved_ffmpeg_path, resolved_ffprobe_path):
            raise Exception("FFmpeg is still not available after background setup")

        ffmpeg_log(f"FFmpeg configured successfully: {resolved_ffmpeg_path}")
        verify_output_directories()

        if updated:
            ffmpeg_log("FFmpeg updated automatically in background.")
        elif user_initiated:
            ffmpeg_log("FFmpeg is ready.")
        else:
            ffmpeg_log("FFmpeg is ready for downloads.")

        set_status_threadsafe("Ready to download")
    except Exception as exc:
        ffmpeg_log(f"Error initializing FFmpeg: {exc}")
        print(f"Error initializing FFmpeg: {exc}")
        print(traceback.format_exc())
        set_status_threadsafe("Error: FFmpeg initialization failed")
    finally:
        end_dep_job("ffmpeg")


def start_ffmpeg_background_sync(force_update=False, user_initiated=False):
    """Start a single FFmpeg background worker if one is not already running."""
    global ffmpeg_sync_thread

    with ffmpeg_sync_lock:
        if ffmpeg_sync_thread is not None and ffmpeg_sync_thread.is_alive():
            if user_initiated:
                log("FFmpeg setup is already running in background.")
                set_status_threadsafe("FFmpeg is already being prepared in background...")
            return False

        ffmpeg_sync_thread = threading.Thread(
            target=run_ffmpeg_background_sync,
            kwargs={"force_update": force_update, "user_initiated": user_initiated},
            daemon=True,
        )
        ffmpeg_sync_thread.start()
        return True


def force_install_or_update_ffmpeg():
    """Force a background FFmpeg install/update from the Settings menu."""
    started = start_ffmpeg_background_sync(force_update=True, user_initiated=True)
    if started:
        messagebox.showinfo(
            "FFmpeg",
            "Bundled FFmpeg install/update started in the background.\n\n"
            "You can keep using the app while it finishes.",
        )


# ─── Library auto-update (yt-dlp) ─────────────────────────────────────

def run_pip_library_sync(force_update=False, user_initiated=False):
    """Background worker: update managed libraries, rolling back bad updates."""
    job_id = "pip-update"
    try:
        if user_initiated:
            begin_dep_job(job_id, "Library update", "Updating yt-dlp...", indeterminate=True)
        else:
            set_status_threadsafe("Checking library updates in background...")

        summary = pip_updater.run_library_sync(force=force_update, log=log)
        if not summary.get("ran"):
            set_status_threadsafe("Ready to download")
            return

        results = summary.get("results", [])
        updated = [item for item in results if item.get("action") == "updated"]
        repaired = [item for item in results if item.get("action") in ("rolled_back", "broken", "restored")]

        if updated or repaired:
            parts = []
            for entry in updated:
                parts.append(f"{entry['pip']} {entry.get('from') or '?'} -> {entry.get('to')}")
            for entry in repaired:
                parts.append(f"{entry['pip']} restored to {entry.get('to') or 'previous version'}")
            set_status_threadsafe("Libraries updated" if updated else "Library update rolled back")
            app_update_log("Library sync: " + ", ".join(parts))
            if user_initiated:
                show_info_threadsafe(
                    "Libraries",
                    "Managed libraries processed:\n\n"
                    + "\n".join(parts)
                    + "\n\nUpdates fully apply after restarting the app.",
                )
        else:
            set_status_threadsafe("Ready to download")
            if user_initiated:
                show_info_threadsafe(
                    "Libraries",
                    "yt-dlp is already on the latest version.",
                )
    except Exception as exc:
        log(f"[Lib Update] Unexpected error: {exc}")
        set_status_threadsafe("Error: library update failed")
        if user_initiated:
            show_error_threadsafe("Libraries", f"Library update failed:\n\n{exc}")
    finally:
        end_dep_job(job_id)


def start_pip_background_sync(force_update=False, user_initiated=False):
    """Start a single library-update worker if none is already running."""
    global pip_sync_thread

    if not pip_updater_available:
        if user_initiated:
            log("Library updater is unavailable in this runtime.")
        return False
    if not user_initiated:
        if not bool(app_settings.get('auto_update_packages', True)):
            return False
        if is_site_download_running():
            return False

    with pip_sync_lock:
        if pip_sync_thread is not None and pip_sync_thread.is_alive():
            if user_initiated:
                log("Library update is already running in background.")
                set_status_threadsafe("Library update already running...")
            return False

        pip_sync_thread = threading.Thread(
            target=run_pip_library_sync,
            kwargs={"force_update": force_update, "user_initiated": user_initiated},
            daemon=True,
        )
        pip_sync_thread.start()
        return True


def update_libraries_now():
    """Manual 'update now' entry point from the Settings menu."""
    save_app_settings()
    started = start_pip_background_sync(force_update=True, user_initiated=True)
    if started:
        messagebox.showinfo(
            "Libraries",
            "yt-dlp update started in the background.\n\n"
            "If an update breaks yt-dlp, the previous working version\n"
            "is restored automatically.",
        )


def toggle_auto_update_packages():
    """Persist the auto-update checkbox state immediately."""
    save_app_settings()
    if bool(app_settings.get('auto_update_packages', True)):
        log("Automatic library updates enabled.")
    else:
        log("Automatic library updates disabled.")


def toggle_auto_catch_direct_links():
    """Toggle IDM-style auto-popup when a direct media/audio/file URL is copied."""
    save_app_settings()
    if bool(app_settings.get('auto_catch_direct_links', True)):
        log("Auto-catch copied direct download links enabled.")
    else:
        log("Auto-catch copied direct download links disabled.")


_ffmpeg_settings_window = None


def _ffmpeg_status_text():
    custom_ffmpeg, _custom_ffprobe = get_custom_ffmpeg_paths()
    current = ffmpeg_path if ffmpeg_path and os.path.exists(ffmpeg_path) else None
    if not current:
        found_ffmpeg, _found_ffprobe = find_existing_ffmpeg()
        current = found_ffmpeg
    if not current:
        return "Not set", "Not found", False
    source = "Custom path" if custom_ffmpeg else "Automatic"
    version = get_ffmpeg_version_line(current)
    status = version.split("Copyright", 1)[0].strip() if version else "Ready"
    return str(current), f"{source}  ·  {status}", True


def open_ffmpeg_settings(parent=None):
    """Compact FFmpeg path and install dialog."""
    global _ffmpeg_settings_window, _ffmpeg_settings_progress

    owner = parent if (parent is not None and parent.winfo_exists()) else root

    if _ffmpeg_settings_window is not None and _ffmpeg_settings_window.winfo_exists():
        try:
            _ffmpeg_settings_window.transient(owner)
        except Exception as _exc:
            log_swallowed("media_download.open_ffmpeg_settings", _exc)
        _ffmpeg_settings_window.lift()
        _ffmpeg_settings_window.focus_force()
        return _ffmpeg_settings_window

    win = tk.Toplevel(owner)
    _ffmpeg_settings_window = win
    win.title("FFmpeg Settings")
    win.configure(bg=THEME["bg"])
    win.resizable(False, False)
    apply_window_icon(win, app_id="needyamin.media_downloader")
    win.transient(owner)

    def close_window(_event=None):
        global _ffmpeg_settings_window, _ffmpeg_settings_progress
        _ffmpeg_settings_progress = None
        try:
            win.destroy()
        except Exception as _exc:
            log_swallowed("media_download.open_ffmpeg_settings.close_window", _exc)
        if _ffmpeg_settings_window is win:
            _ffmpeg_settings_window = None

    win.protocol("WM_DELETE_WINDOW", close_window)
    win.bind("<Escape>", close_window)

    path_var = tk.StringVar()
    status_var = tk.StringVar()
    note_var = tk.StringVar()

    def refresh_status(note=""):
        path_text, status_text, ready = _ffmpeg_status_text()
        path_var.set(path_text)
        status_var.set(status_text)
        status_label.configure(fg=THEME["success"] if ready else THEME["error"])
        if note:
            note_var.set(note)
        elif ready:
            note_var.set("")
        else:
            note_var.set("Install FFmpeg, or choose an existing ffmpeg.exe")

    def _small_button(parent, text, command, *, primary=False):
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=("Segoe UI", 9, "bold" if primary else "normal"),
            bg=THEME["primary"] if primary else "#ffffff",
            fg="#ffffff" if primary else THEME["fg"],
            disabledforeground="#ffffff" if primary else "#9E9E9E",
            activebackground=THEME["secondary"] if primary else THEME["border"],
            activeforeground="#ffffff" if primary else THEME["fg"],
            relief="flat",
            bd=0,
            highlightthickness=0 if primary else 1,
            highlightbackground=THEME["border"],
            padx=12,
            pady=6,
            cursor="hand2",
        )

    def change_path():
        selected = filedialog.askopenfilename(
            parent=win,
            title="Choose ffmpeg.exe",
            filetypes=[("FFmpeg", "ffmpeg.exe"), ("All files", "*.*")],
        )
        if not selected:
            return
        try:
            resolved_ffmpeg, resolved_ffprobe = set_custom_ffmpeg_paths(selected)
        except Exception as exc:
            messagebox.showerror("FFmpeg", str(exc), parent=win)
            return
        apply_ffmpeg_runtime_paths(resolved_ffmpeg, resolved_ffprobe)
        ffmpeg_log(f"Using custom FFmpeg: {resolved_ffmpeg}")
        refresh_status("Custom path saved.")

    def restore_default_path():
        clear_custom_ffmpeg_paths()
        ffmpeg_log("Custom FFmpeg path cleared. Restoring automatic detection...")
        start_ffmpeg_background_sync(force_update=False, user_initiated=True)
        refresh_status("Default path restored.")

    def copy_winget_command():
        command = f"winget install {FFMPEG_WINGET_PACKAGE}"
        try:
            pyperclip.copy(command)
            refresh_status(f"Copied: {command}")
        except Exception:
            refresh_status(command)

    def run_winget_install():
        refresh_status("Installing with winget...")
        begin_dep_job("ffmpeg", "FFmpeg download / update", f"Installing FFmpeg with winget ({FFMPEG_WINGET_PACKAGE})...", indeterminate=True)

        def worker():
            try:
                ffmpeg_log(f"Installing FFmpeg with winget ({FFMPEG_WINGET_PACKAGE})...")
                resolved_ffmpeg, resolved_ffprobe = install_ffmpeg_with_winget(logger=ffmpeg_log)
                if not apply_ffmpeg_runtime_paths(resolved_ffmpeg, resolved_ffprobe):
                    raise RuntimeError("Installed, but FFmpeg is not on PATH yet. Restart the app or choose the path.")
                ffmpeg_log(f"FFmpeg configured from winget: {resolved_ffmpeg}")
                ui_queue.put(lambda: refresh_status("FFmpeg is ready."))
            except Exception as exc:
                err_msg = str(exc)
                first_line = err_msg.split("\n", 1)[0]
                ui_queue.put(lambda m=first_line: refresh_status(m))
                ui_queue.put(lambda m=err_msg: messagebox.showerror("FFmpeg", m, parent=win))
            finally:
                end_dep_job("ffmpeg")

        threading.Thread(target=worker, daemon=True).start()

    def open_download_page():
        webbrowser.open(FFMPEG_DOWNLOAD_PAGE)

    outer = tk.Frame(win, bg=THEME["bg"])
    outer.pack(fill="both", expand=True, padx=20, pady=18)

    tk.Label(
        outer,
        text="FFmpeg Settings",
        font=("Segoe UI", 16, "bold"),
        fg=THEME["primary"],
        bg=THEME["bg"],
    ).pack(anchor="w")
    status_label = tk.Label(
        outer,
        textvariable=status_var,
        font=("Segoe UI", 9, "bold"),
        fg=THEME["primary"],
        bg=THEME["bg"],
    )
    status_label.pack(anchor="w", pady=(2, 14))

    def _make_card(title):
        tk.Label(
            outer,
            text=title,
            font=("Segoe UI", 10, "bold"),
            fg=THEME["fg"],
            bg=THEME["bg"],
        ).pack(anchor="w", pady=(0, 4))
        card = tk.Frame(
            outer,
            bg=THEME["light_gray"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
            highlightcolor=THEME["border"],
            padx=14,
            pady=12,
        )
        card.pack(fill="x", pady=(0, 12))
        return card

    # ── Current Executable Card ───────────────────────────────────────
    exec_card = _make_card("Current Executable")
    path_box = tk.Label(
        exec_card,
        textvariable=path_var,
        font=("Consolas", 9),
        fg=THEME["fg"],
        bg="#ffffff",
        highlightthickness=1,
        highlightbackground=THEME["border"],
        justify="left",
        wraplength=430,
        anchor="w",
        padx=10,
        pady=8,
    )
    path_box.pack(fill="x", pady=(0, 10))

    path_row = tk.Frame(exec_card, bg=THEME["light_gray"])
    path_row.pack(fill="x")
    path_row.columnconfigure(0, weight=1)
    path_row.columnconfigure(1, weight=1)
    _small_button(path_row, "Choose ffmpeg.exe...", change_path, primary=True).grid(row=0, column=0, sticky="ew", padx=(0, 5))
    _small_button(path_row, "Restore Auto-detect", restore_default_path).grid(row=0, column=1, sticky="ew", padx=(5, 0))

    # ── Install & Update Card ─────────────────────────────────────────
    install_card = _make_card("Install & Update")
    tk.Label(
        install_card,
        text=f"Windows: winget install {FFMPEG_WINGET_PACKAGE}\nOr download from ffmpeg.org and add bin to PATH.",
        font=("Segoe UI", 9),
        fg=THEME["gray"],
        bg=THEME["light_gray"],
        justify="left",
    ).pack(anchor="w", pady=(0, 10))

    install_row = tk.Frame(install_card, bg=THEME["light_gray"])
    install_row.pack(fill="x")
    install_row.columnconfigure(0, weight=1)
    install_row.columnconfigure(1, weight=1)
    if IS_WINDOWS:
        _small_button(install_row, "Install with winget", run_winget_install).grid(
            row=0, column=0, sticky="ew", padx=(0, 5), pady=(0, 6)
        )
        _small_button(install_row, "Copy Command", copy_winget_command).grid(
            row=0, column=1, sticky="ew", padx=(5, 0), pady=(0, 6)
        )
        _small_button(install_row, "Open ffmpeg.org", open_download_page).grid(
            row=1, column=0, sticky="ew", padx=(0, 5)
        )
        _small_button(install_row, "Update Bundled", force_install_or_update_ffmpeg).grid(
            row=1, column=1, sticky="ew", padx=(5, 0)
        )
    else:
        _small_button(install_row, "Open ffmpeg.org", open_download_page).grid(
            row=0, column=0, sticky="ew", padx=(0, 5)
        )
        _small_button(install_row, "Update Bundled", force_install_or_update_ffmpeg).grid(
            row=0, column=1, sticky="ew", padx=(5, 0)
        )

    tk.Label(
        outer,
        textvariable=note_var,
        font=("Segoe UI", 8),
        fg=THEME["gray"],
        bg=THEME["bg"],
        wraplength=440,
        justify="left",
    ).pack(anchor="w", pady=(0, 4))

    _ffmpeg_settings_progress = DependencyProgressPanel(
        outer,
        background=THEME["bg"],
        foreground=THEME["fg"],
        muted=THEME["gray"],
        bar_style="Modern.Horizontal.TProgressbar",
        wraplength=440,
        use_ttk=False,
        layout="pack",
        layout_kwargs={"fill": "x", "pady": (4, 8)},
    )

    footer = tk.Frame(outer, bg=THEME["bg"])
    footer.pack(fill="x", pady=(6, 0))
    _small_button(footer, "Done", close_window, primary=True).pack(side="right")

    refresh_status()
    win.update_idletasks()
    width = max(500, win.winfo_reqwidth())
    height = max(win.winfo_reqheight(), 380)
    win.geometry(f"{width}x{height}")
    center_window(win, root)
    win.lift()
    win.focus_force()
    return win


def restore_default_settings(parent=None):
    """Reset download folder, quality, format, and FFmpeg path to defaults."""
    owner = parent if (parent is not None and parent.winfo_exists()) else root
    confirmed = messagebox.askyesno(
        "Restore default settings",
        "Reset download folder, quality, format, playlist options, and FFmpeg path to defaults?",
        parent=owner,
    )
    if not confirmed:
        return

    defaults = default_app_settings()
    video_quality_var.set(defaults["video_quality"])
    audio_quality_var.set(defaults["audio_quality"])
    format_var.set(defaults["format"])
    quality_settings["video_quality"] = defaults["video_quality"]
    quality_settings["audio_quality"] = defaults["audio_quality"]
    quality_settings["format"] = defaults["format"]
    if "download_playlist" in globals():
        download_playlist.set(defaults["download_playlist"])
    if "auto_update_packages_var" in globals():
        auto_update_packages_var.set(defaults["auto_update_packages"])
    if "auto_catch_direct_links_var" in globals():
        auto_catch_direct_links_var.set(defaults["auto_catch_direct_links"])
    if "max_files_entry" in globals():
        max_files_entry.configure(state="normal")
        max_files_entry.delete(0, tk.END)
        max_files_entry.insert(0, defaults["max_files"])
        max_files_entry.configure(state="normal" if defaults["download_playlist"] else "disabled")
    apply_download_root(defaults["download_root"], persist=False)
    clear_custom_ffmpeg_paths()
    try:
        from desktop_tools.app.ui.lingolearn_app import set_lingolearn_enabled

        set_lingolearn_enabled(True, parent=root)
    except Exception as _exc:
        log_swallowed("media_download.restore_default_settings.lingolearn", _exc)
    save_app_settings()
    start_ffmpeg_background_sync(force_update=False, user_initiated=True)
    log("Restored default settings.")
    messagebox.showinfo("Settings", "Default settings restored.", parent=owner)

_settings_window = None

_VIDEO_QUALITY_CHOICES = (
    ("Best Quality", "best"),
    ("1080p", "1080"),
    ("720p", "720"),
    ("480p", "480"),
    ("360p", "360"),
)
_AUDIO_QUALITY_CHOICES = (
    ("320 kbps", "320"),
    ("256 kbps", "256"),
    ("192 kbps", "192"),
    ("128 kbps", "128"),
    ("96 kbps", "96"),
)
_FORMAT_CHOICES = (
    ("MP4", "mp4"),
    ("WebM", "webm"),
    ("MKV", "mkv"),
)


def open_settings_window(parent=None):
    """Open a clean, organized Settings popup matching the main GUI."""
    global _settings_window

    owner = parent if (parent is not None and parent.winfo_exists()) else root

    if _settings_window is not None and _settings_window.winfo_exists():
        try:
            _settings_window.transient(owner)
        except Exception as _exc:
            log_swallowed("media_download.open_settings_window", _exc)
        refresh_ll = getattr(_settings_window, "_refresh_lingolearn_var", None)
        if callable(refresh_ll):
            try:
                refresh_ll()
            except Exception as _exc:
                log_swallowed("media_download.open_settings_window.refresh_ll", _exc)
        _settings_window.deiconify()
        center_window(_settings_window, owner)
        _settings_window.lift()
        _settings_window.focus_force()
        return _settings_window

    win = tk.Toplevel(owner)
    _settings_window = win
    win.title("Settings")
    win.configure(bg=THEME["bg"])
    win.resizable(False, False)
    win.transient(owner)
    apply_window_icon(win, app_id="needyamin.media_downloader")

    def close_window(_event=None):
        global _settings_window
        try:
            win.destroy()
        except Exception as _exc:
            log_swallowed("media_download.open_settings_window.close_window", _exc)
        if _settings_window is win:
            _settings_window = None

    win.protocol("WM_DELETE_WINDOW", close_window)
    win.bind("<Escape>", close_window)

    outer = tk.Frame(win, bg=THEME["bg"])
    outer.pack(fill="both", expand=True, padx=20, pady=18)

    tk.Label(
        outer,
        text="Settings",
        font=("Segoe UI", 16, "bold"),
        bg=THEME["bg"],
        fg=THEME["primary"],
    ).pack(anchor="w")
    tk.Label(
        outer,
        text="Configure download defaults, startup behavior, updates, and FFmpeg.",
        font=("Segoe UI", 9),
        bg=THEME["bg"],
        fg=THEME["gray"],
    ).pack(anchor="w", pady=(2, 14))

    def _make_card(title):
        tk.Label(
            outer,
            text=title,
            font=("Segoe UI", 10, "bold"),
            bg=THEME["bg"],
            fg=THEME["fg"],
        ).pack(anchor="w", pady=(0, 4))
        card = tk.Frame(
            outer,
            bg=THEME["light_gray"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
            highlightcolor=THEME["border"],
            padx=14,
            pady=12,
        )
        card.pack(fill="x", pady=(0, 12))
        return card

    def _btn(parent, text, command, *, primary=False):
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=("Segoe UI", 9, "bold" if primary else "normal"),
            bg=THEME["primary"] if primary else "#ffffff",
            fg="#ffffff" if primary else THEME["fg"],
            disabledforeground="#ffffff" if primary else "#9E9E9E",
            activebackground=THEME["secondary"] if primary else THEME["border"],
            activeforeground="#ffffff" if primary else THEME["fg"],
            relief="flat",
            bd=0,
            highlightthickness=0 if primary else 1,
            highlightbackground=THEME["border"],
            padx=14,
            pady=6,
            cursor="hand2",
        )

    # ── Downloads Card ────────────────────────────────────────────────
    dl_card = _make_card("Downloads")
    dl_card.grid_columnconfigure(1, weight=1)

    vq_label_by_val = {v: k for k, v in _VIDEO_QUALITY_CHOICES}
    vq_val_by_label = {k: v for k, v in _VIDEO_QUALITY_CHOICES}
    aq_label_by_val = {v: k for k, v in _AUDIO_QUALITY_CHOICES}
    aq_val_by_label = {k: v for k, v in _AUDIO_QUALITY_CHOICES}
    fmt_label_by_val = {v: k for k, v in _FORMAT_CHOICES}
    fmt_val_by_label = {k: v for k, v in _FORMAT_CHOICES}

    vq_display = tk.StringVar(value=vq_label_by_val.get(video_quality_var.get(), "Best Quality"))
    aq_display = tk.StringVar(value=aq_label_by_val.get(audio_quality_var.get(), "320 kbps"))
    fmt_display = tk.StringVar(value=fmt_label_by_val.get(format_var.get(), "MP4"))

    def _on_vq_selected(_event=None):
        video_quality_var.set(vq_val_by_label.get(vq_display.get(), "best"))
        on_video_quality_change()

    def _on_aq_selected(_event=None):
        audio_quality_var.set(aq_val_by_label.get(aq_display.get(), "320"))
        on_audio_quality_change()

    def _on_fmt_selected(_event=None):
        format_var.set(fmt_val_by_label.get(fmt_display.get(), "mp4"))
        on_format_change()

    rows = (
        ("Video Quality", vq_display, [k for k, _ in _VIDEO_QUALITY_CHOICES], _on_vq_selected),
        ("Audio Quality", aq_display, [k for k, _ in _AUDIO_QUALITY_CHOICES], _on_aq_selected),
        ("Video Format", fmt_display, [k for k, _ in _FORMAT_CHOICES], _on_fmt_selected),
    )
    for idx, (label_text, var, values, handler) in enumerate(rows):
        tk.Label(
            dl_card,
            text=label_text,
            font=("Segoe UI", 9, "bold"),
            bg=THEME["light_gray"],
            fg=THEME["fg"],
        ).grid(row=idx, column=0, sticky="w", pady=(0 if idx == 0 else 8, 0), padx=(0, 14))
        combo = ttk.Combobox(dl_card, textvariable=var, values=values, state="readonly", width=22)
        combo.grid(row=idx, column=1, sticky="ew", pady=(0 if idx == 0 else 8, 0))
        combo.bind("<<ComboboxSelected>>", handler)

    tk.Label(
        dl_card,
        text="Download Folder",
        font=("Segoe UI", 9, "bold"),
        bg=THEME["light_gray"],
        fg=THEME["fg"],
    ).grid(row=3, column=0, sticky="w", pady=(10, 0), padx=(0, 14))
    folder_row = tk.Frame(dl_card, bg=THEME["light_gray"])
    folder_row.grid(row=3, column=1, sticky="ew", pady=(10, 0))
    folder_row.grid_columnconfigure(0, weight=1)
    tk.Label(
        folder_row,
        textvariable=download_path_var,
        font=("Segoe UI", 8),
        bg=THEME["light_gray"],
        fg=THEME["gray"],
        anchor="w",
        wraplength=220,
        justify="left",
    ).grid(row=0, column=0, sticky="ew", padx=(0, 8))
    _btn(folder_row, "Browse...", choose_download_folder).grid(row=0, column=1, sticky="e")

    # ── System & Updates Card ─────────────────────────────────────────
    sys_card = _make_card("System & Updates")
    tk.Checkbutton(
        sys_card,
        text="Auto-start with Windows",
        variable=auto_start_var,
        command=toggle_auto_start,
        state="normal" if IS_WINDOWS else "disabled",
        font=("Segoe UI", 9),
        bg=THEME["light_gray"],
        fg=THEME["fg"],
        activebackground=THEME["light_gray"],
        activeforeground=THEME["fg"],
        selectcolor="#ffffff",
        highlightthickness=0,
    ).pack(anchor="w")

    tk.Checkbutton(
        sys_card,
        text="Auto-update yt-dlp in background",
        variable=auto_update_packages_var,
        command=toggle_auto_update_packages,
        font=("Segoe UI", 9),
        bg=THEME["light_gray"],
        fg=THEME["fg"],
        activebackground=THEME["light_gray"],
        activeforeground=THEME["fg"],
        selectcolor="#ffffff",
        highlightthickness=0,
    ).pack(anchor="w", pady=(4, 4))

    try:
        from desktop_tools.app.ui.lingolearn_app import (
            get_lingolearn_controller,
            load_lingolearn_settings,
            set_lingolearn_enabled,
        )
        _ll_initial = bool(load_lingolearn_settings().get("enabled", True))
    except Exception:
        get_lingolearn_controller = None
        load_lingolearn_settings = None
        set_lingolearn_enabled = None
        _ll_initial = True

    lingolearn_enabled_var = tk.BooleanVar(value=_ll_initial)

    def _sync_lingolearn_var(enabled_val=None):
        if not win.winfo_exists():
            return
        if enabled_val is None and load_lingolearn_settings is not None:
            try:
                enabled_val = bool(load_lingolearn_settings().get("enabled", True))
            except Exception as _exc:
                log_swallowed("media_download.open_settings_window._sync_lingolearn_var", _exc)
                return
        if enabled_val is not None and bool(lingolearn_enabled_var.get()) != bool(enabled_val):
            lingolearn_enabled_var.set(bool(enabled_val))

    win._refresh_lingolearn_var = _sync_lingolearn_var
    if get_lingolearn_controller is not None:
        try:
            get_lingolearn_controller(parent=root).register_status_callback(_sync_lingolearn_var)
        except Exception as _exc:
            log_swallowed("media_download.open_settings_window.register_ll_cb", _exc)

    def _toggle_lingolearn_from_settings():
        try:
            desired = bool(lingolearn_enabled_var.get())
            if set_lingolearn_enabled is not None:
                actual = set_lingolearn_enabled(desired, parent=root)
            else:
                from desktop_tools.app.ui.lingolearn_app import set_lingolearn_enabled as _set_ll
                actual = _set_ll(desired, parent=root)
            lingolearn_enabled_var.set(bool(actual))
            log(f"LingoLearn background listener {'enabled' if actual else 'disabled'}.")
        except Exception as exc:
            log(f"Could not update LingoLearn setting: {exc}")

    tk.Checkbutton(
        sys_card,
        text="Enable LingoLearn (Ctrl + Select Text phonetics)",
        variable=lingolearn_enabled_var,
        command=_toggle_lingolearn_from_settings,
        font=("Segoe UI", 9),
        bg=THEME["light_gray"],
        fg=THEME["fg"],
        activebackground=THEME["light_gray"],
        activeforeground=THEME["fg"],
        selectcolor="#ffffff",
        highlightthickness=0,
    ).pack(anchor="w", pady=(0, 8))

    _btn(sys_card, "Update Libraries Now", update_libraries_now).pack(anchor="w")

    # ── FFmpeg Card ───────────────────────────────────────────────────
    ff_card = _make_card("FFmpeg")
    ff_row = tk.Frame(ff_card, bg=THEME["light_gray"])
    ff_row.pack(fill="x")
    ff_status_var = tk.StringVar()
    ff_status_lbl = tk.Label(
        ff_row,
        textvariable=ff_status_var,
        font=("Segoe UI", 9, "bold"),
        bg=THEME["light_gray"],
    )
    ff_status_lbl.pack(side="left")

    def _refresh_ff_status():
        _path_text, status_text, ready = _ffmpeg_status_text()
        ff_status_var.set(status_text)
        ff_status_lbl.configure(fg=THEME["success"] if ready else THEME["error"])

    _refresh_ff_status()
    _btn(ff_row, "Configure FFmpeg...", lambda: open_ffmpeg_settings(parent=win)).pack(side="right")

    # ── Footer ────────────────────────────────────────────────────────
    footer = tk.Frame(outer, bg=THEME["bg"])
    footer.pack(fill="x", pady=(4, 0))

    def _restore_and_sync():
        restore_default_settings(parent=win)
        if win.winfo_exists():
            vq_display.set(vq_label_by_val.get(video_quality_var.get(), "Best Quality"))
            aq_display.set(aq_label_by_val.get(audio_quality_var.get(), "320 kbps"))
            fmt_display.set(fmt_label_by_val.get(format_var.get(), "MP4"))
            _refresh_ff_status()

    _btn(footer, "Restore Defaults", _restore_and_sync).pack(side="left")
    _btn(footer, "Done", close_window, primary=True).pack(side="right")

    win.update_idletasks()
    w = max(500, win.winfo_reqwidth())
    h = max(470, win.winfo_reqheight())
    win.geometry(f"{w}x{h}")
    center_window(win, root)
    win.lift()
    win.focus_force()
    return win


# Create menubar
menubar = tk.Menu(root)
root.config(menu=menubar)

try:
    from desktop_tools.shared.menu_icons import build_menu_icons as _build_menu_icons

    _MENU_ICONS = _build_menu_icons(root)
except Exception:
    _MENU_ICONS = {}


def _menu_icon_kwargs(key: str) -> dict:
    icon = _MENU_ICONS.get(key)
    return {"image": icon, "compound": "left"} if icon is not None else {}


# File Menu
file_menu = tk.Menu(menubar, tearoff=0)
menubar.add_cascade(label="File", menu=file_menu)
file_menu.add_command(label="Open Folder", command=open_download_folder, **_menu_icon_kwargs("open_folder"))
file_menu.add_command(label="Choose Folder", command=choose_download_folder, **_menu_icon_kwargs("choose_folder"))
file_menu.add_separator()
file_menu.add_command(label="Exit", command=lambda: exit_application(), **_menu_icon_kwargs("exit"))

# Settings Menu (clean, organized popup)
auto_update_packages_var = tk.BooleanVar(value=bool(app_settings.get('auto_update_packages', True)))
auto_catch_direct_links_var = tk.BooleanVar(value=bool(app_settings.get('auto_catch_direct_links', True)))
settings_menu = tk.Menu(menubar, tearoff=0)
menubar.add_cascade(label="Settings", menu=settings_menu)
settings_menu.add_command(label="Preferences...", accelerator="Ctrl+,", command=open_settings_window, **_menu_icon_kwargs("preferences"))
settings_menu.add_command(label="FFmpeg...", command=open_ffmpeg_settings, **_menu_icon_kwargs("ffmpeg"))
settings_menu.add_separator()
settings_menu.add_command(label="Restore Default Settings", command=restore_default_settings, **_menu_icon_kwargs("restore"))
root.bind("<Control-comma>", lambda _event: open_settings_window())

# Tools Menu + Customizable Tool Shortcuts
_TOOL_SHORTCUT_SPECS = (
    ("converter", "Video Converter", CONVERTER_HOTKEY_ID, CONVERTER_HOTKEY_LABEL),
    ("audio_converter", "Audio Converter", AUDIO_CONVERTER_HOTKEY_ID, "Ctrl+Shift+M"),
    ("image_converter", "Image Converter", IMAGE_CONVERTER_HOTKEY_ID, "Ctrl+Shift+I"),
    ("data_recovery", "Data Recovery", DATA_RECOVERY_HOTKEY_ID, DATA_RECOVERY_HOTKEY_LABEL),
    ("pdf_migrator", "Migrate PDF", PDF_MIGRATOR_HOTKEY_ID, PDF_MIGRATOR_HOTKEY_LABEL),
    ("screen_ocr", "Screen OCR", SCREEN_OCR_HOTKEY_ID, SCREEN_OCR_HOTKEY_LABEL),
    ("screenshot", "YScreenshot", SCREENSHOT_HOTKEY_ID, SCREENSHOT_HOTKEY_LABEL),
    ("screen_recorder", "YScreenRecorder", SCREENRECORDER_HOTKEY_ID, SCREENRECORDER_HOTKEY_LABEL),
    ("anika", "Anika", ANIKA_HOTKEY_ID, ANIKA_HOTKEY_LABEL),
    ("lingolearn", "LingoLearn", LINGOLEARN_HOTKEY_ID, LINGOLEARN_HOTKEY_LABEL),
)
_tool_shortcuts_window = None


def get_tool_shortcuts() -> dict[str, str]:
    """Return effective tool shortcut labels (persisted overrides over defaults)."""
    saved = app_settings.get("tool_hotkeys")
    saved_map = saved if isinstance(saved, dict) else {}
    resolved: dict[str, str] = {}
    for key, _name, _hid, default_combo in _TOOL_SHORTCUT_SPECS:
        if key in saved_map:
            raw = str(saved_map.get(key) or "").strip()
            if not raw:
                resolved[key] = ""
            else:
                _mods, _vk, label = parse_hotkey(raw, "")
                resolved[key] = label
        else:
            resolved[key] = default_combo
    return resolved


def _refresh_tools_menu_accelerators():
    """Update Tools menu accelerator labels to match active shortcuts."""
    shortcuts = get_tool_shortcuts()
    for _key, menu_label, _hid, _default in _TOOL_SHORTCUT_SPECS:
        try:
            idx = tools_menu.index(menu_label)
            tools_menu.entryconfigure(idx, accelerator=shortcuts.get(_key, ""))
        except Exception as _exc:
            log_swallowed("media_download._refresh_tools_menu_accelerators", _exc)


def _restart_global_hotkey_listener():
    """Re-register global Windows hotkeys after shortcut changes."""
    if not IS_WINDOWS:
        return
    stop_screenshot_hotkey_listener()

    def _relaunch(attempts=0):
        if screenshot_hotkey_thread is not None and screenshot_hotkey_thread.is_alive() and attempts < 20:
            root.after(50, lambda: _relaunch(attempts + 1))
            return
        start_screenshot_hotkey_listener()

    root.after(60, _relaunch)


def open_tool_shortcuts_window(parent=None):
    """Open a clean Tools → Shortcut Settings dialog with click-to-record."""
    global _tool_shortcuts_window
    owner = parent if (parent is not None and parent.winfo_exists()) else root

    if _tool_shortcuts_window is not None and _tool_shortcuts_window.winfo_exists():
        _tool_shortcuts_window.deiconify()
        center_window(_tool_shortcuts_window, owner)
        _tool_shortcuts_window.lift()
        _tool_shortcuts_window.focus_force()
        return _tool_shortcuts_window

    win = tk.Toplevel(owner)
    _tool_shortcuts_window = win
    win.title("Tool Shortcuts")
    win.configure(bg=THEME["bg"])
    win.resizable(False, False)
    win.transient(owner)
    apply_window_icon(win, app_id="needyamin.media_downloader")

    recording_state = {"key": None, "button": None}

    def close_window(_event=None):
        global _tool_shortcuts_window
        try:
            win.destroy()
        except Exception as _exc:
            log_swallowed("media_download.open_tool_shortcuts_window.close_window", _exc)
        if _tool_shortcuts_window is win:
            _tool_shortcuts_window = None

    win.protocol("WM_DELETE_WINDOW", close_window)

    outer = tk.Frame(win, bg=THEME["bg"], padx=20, pady=18)
    outer.pack(fill="both", expand=True)

    tk.Label(
        outer,
        text="Tool Shortcuts",
        font=("Segoe UI", 16, "bold"),
        bg=THEME["bg"],
        fg=THEME["primary"],
    ).pack(anchor="w")
    tk.Label(
        outer,
        text="Click Record next to any tool, then press your preferred shortcut (e.g. Ctrl+Shift+K).",
        font=("Segoe UI", 9),
        bg=THEME["bg"],
        fg=THEME["gray"],
    ).pack(anchor="w", pady=(2, 14))

    card = tk.Frame(
        outer,
        bg=THEME["light_gray"],
        highlightthickness=1,
        highlightbackground=THEME["border"],
        padx=14,
        pady=12,
    )
    card.pack(fill="x")
    card.grid_columnconfigure(1, weight=1)

    current_shortcuts = get_tool_shortcuts()
    shortcut_vars: dict[str, tk.StringVar] = {}
    record_buttons: dict[str, tk.Button] = {}
    note_var = tk.StringVar(value="Shortcuts work globally on Windows while Media Downloader is running.")

    def _stop_recording():
        prev_key = recording_state["key"]
        if prev_key and prev_key in record_buttons:
            try:
                record_buttons[prev_key].configure(text="Record", bg="#ffffff", fg=THEME["fg"])
            except Exception as _exc:
                log_swallowed("media_download.open_tool_shortcuts_window._stop_recording", _exc)
        recording_state["key"] = None
        recording_state["button"] = None

    def _start_recording(tool_key):
        if recording_state["key"] == tool_key:
            _stop_recording()
            note_var.set("Recording cancelled.")
            return
        _stop_recording()
        recording_state["key"] = tool_key
        btn = record_buttons[tool_key]
        recording_state["button"] = btn
        btn.configure(text="Press keys...", bg=THEME["primary"], fg="#ffffff")
        note_var.set("Press a key combination (Ctrl / Shift / Alt + letter, digit, or F1–F12). Press Esc to cancel.")
        win.focus_force()

    def _on_key_press(event):
        active_key = recording_state["key"]
        if not active_key:
            if event.keysym == "Escape":
                close_window()
            return
        keysym = str(event.keysym or "")
        if keysym == "Escape":
            _stop_recording()
            note_var.set("Recording cancelled.")
            return "break"
        if keysym in {"Control_L", "Control_R", "Shift_L", "Shift_R", "Alt_L", "Alt_R", "Super_L", "Super_R", "Win_L", "Win_R"}:
            return "break"

        mods = []
        if IS_WINDOWS:
            try:
                user32 = ctypes.windll.user32
                if user32.GetAsyncKeyState(0x11) & 0x8000:  # VK_CONTROL
                    mods.append("Ctrl")
                if user32.GetAsyncKeyState(0x10) & 0x8000:  # VK_SHIFT
                    mods.append("Shift")
                if user32.GetAsyncKeyState(0x12) & 0x8000:  # VK_MENU (Alt)
                    mods.append("Alt")
            except Exception:
                state = int(getattr(event, "state", 0) or 0)
                if state & 0x0004:
                    mods.append("Ctrl")
                if state & 0x0001:
                    mods.append("Shift")
                if state & 0x20000:
                    mods.append("Alt")
        else:
            state = int(getattr(event, "state", 0) or 0)
            if state & 0x0004:
                mods.append("Ctrl")
            if state & 0x0001:
                mods.append("Shift")
            if state & 0x0008 or state & 0x20000:
                mods.append("Alt")

        key_token = ""
        keycode = int(getattr(event, "keycode", 0) or 0)
        upper_sym = keysym.upper()
        if upper_sym.startswith("F") and upper_sym[1:].isdigit() and 1 <= int(upper_sym[1:]) <= 12:
            key_token = upper_sym
        elif IS_WINDOWS and 0x70 <= keycode <= 0x7B:
            key_token = f"F{keycode - 0x70 + 1}"
        elif IS_WINDOWS and (0x30 <= keycode <= 0x39 or 0x41 <= keycode <= 0x5A):
            key_token = chr(keycode)
        elif len(keysym) == 1 and keysym.isalnum():
            key_token = upper_sym
        else:
            note_var.set("Press any letter (A–Z), number (0–9), or function key (F1–F12) with optional Ctrl/Shift/Alt.")
            return "break"

        if not mods and not (key_token.startswith("F") and len(key_token) >= 2):
            note_var.set("Include Ctrl, Shift, or Alt with a letter/number (or press F1–F12 alone).")
            return "break"

        combo = "+".join([*mods, key_token]) if mods else key_token
        _m, _vk, normalized_label = parse_hotkey(combo, "")
        if not normalized_label:
            note_var.set("Unsupported key combination.")
            return "break"

        shortcut_vars[active_key].set(normalized_label)
        _stop_recording()
        note_var.set(f"Captured {normalized_label}. Click Save to apply.")
        return "break"

    win.bind("<KeyPress>", _on_key_press)

    def _small_btn(parent_widget, text, command, *, primary=False, width=None):
        kwargs = {
            "text": text,
            "command": command,
            "font": ("Segoe UI", 9, "bold" if primary else "normal"),
            "bg": THEME["primary"] if primary else "#ffffff",
            "fg": "#ffffff" if primary else THEME["fg"],
            "activebackground": THEME["secondary"] if primary else THEME["border"],
            "activeforeground": "#ffffff" if primary else THEME["fg"],
            "relief": "flat",
            "bd": 0,
            "highlightthickness": 0 if primary else 1,
            "highlightbackground": THEME["border"],
            "padx": 10,
            "pady": 5,
            "cursor": "hand2",
        }
        if width is not None:
            kwargs["width"] = width
        return tk.Button(parent_widget, **kwargs)

    for idx, (tool_key, tool_name, _hid, _default) in enumerate(_TOOL_SHORTCUT_SPECS):
        pady_top = 0 if idx == 0 else 8
        tk.Label(
            card,
            text=tool_name,
            font=("Segoe UI", 9, "bold"),
            bg=THEME["light_gray"],
            fg=THEME["fg"],
        ).grid(row=idx, column=0, sticky="w", padx=(0, 14), pady=(pady_top, 0))

        var = tk.StringVar(value=current_shortcuts.get(tool_key, ""))
        shortcut_vars[tool_key] = var
        entry = tk.Entry(
            card,
            textvariable=var,
            state="readonly",
            readonlybackground="#ffffff",
            fg=THEME["primary"],
            font=("Consolas", 9, "bold"),
            relief="flat",
            highlightthickness=1,
            highlightbackground=THEME["border"],
            justify="center",
            width=18,
        )
        entry.grid(row=idx, column=1, sticky="ew", padx=(0, 8), pady=(pady_top, 0), ipady=4)

        rec_btn = _small_btn(card, "Record", lambda k=tool_key: _start_recording(k), width=11)
        rec_btn.grid(row=idx, column=2, padx=(0, 6), pady=(pady_top, 0))
        record_buttons[tool_key] = rec_btn

        clr_btn = _small_btn(card, "Clear", lambda k=tool_key: (shortcut_vars[k].set(""), _stop_recording()), width=6)
        clr_btn.grid(row=idx, column=3, pady=(pady_top, 0))

    tk.Label(
        outer,
        textvariable=note_var,
        font=("Segoe UI", 8),
        bg=THEME["bg"],
        fg=THEME["gray"],
        wraplength=470,
        justify="left",
    ).pack(anchor="w", pady=(10, 0))

    def _reset_defaults():
        _stop_recording()
        for tool_key, _name, _hid, default_combo in _TOOL_SHORTCUT_SPECS:
            shortcut_vars[tool_key].set(default_combo)
        note_var.set("Defaults loaded. Click Save to apply.")

    def _save_shortcuts():
        _stop_recording()
        seen: dict[str, str] = {}
        new_map: dict[str, str] = {}
        for tool_key, tool_name, _hid, _default in _TOOL_SHORTCUT_SPECS:
            raw = shortcut_vars[tool_key].get().strip()
            if not raw:
                new_map[tool_key] = ""
                continue
            _mods, _vk, label = parse_hotkey(raw, "")
            if not label:
                messagebox.showerror("Invalid Shortcut", f"Shortcut for {tool_name} is invalid.", parent=win)
                return
            lower_label = label.lower()
            if lower_label in seen:
                messagebox.showwarning(
                    "Duplicate Shortcut",
                    f"{label} is assigned to both {seen[lower_label]} and {tool_name}.\n\nPlease pick a unique shortcut for each tool.",
                    parent=win,
                )
                return
            seen[lower_label] = tool_name
            new_map[tool_key] = label

        app_settings["tool_hotkeys"] = new_map
        save_app_settings()
        _refresh_tools_menu_accelerators()
        _restart_global_hotkey_listener()
        log("Saved tool shortcut settings.")
        close_window()

    footer = tk.Frame(outer, bg=THEME["bg"])
    footer.pack(fill="x", pady=(14, 0))
    _small_btn(footer, "Reset Defaults", _reset_defaults).pack(side="left")
    _small_btn(footer, "Save", _save_shortcuts, primary=True).pack(side="right", padx=(8, 0))
    _small_btn(footer, "Cancel", close_window).pack(side="right")

    win.update_idletasks()
    w = max(520, win.winfo_reqwidth())
    h = max(420, win.winfo_reqheight())
    win.geometry(f"{w}x{h}")
    center_window(win, owner)
    win.lift()
    win.focus_force()
    return win


# Tools Menu
_initial_tool_shortcuts = get_tool_shortcuts()
tools_menu = tk.Menu(menubar, tearoff=0)
menubar.add_cascade(label="Tools", menu=tools_menu)
tools_menu.add_command(label="Video Converter", accelerator=_initial_tool_shortcuts.get("converter", ""), command=open_converter, **_menu_icon_kwargs("video_converter"))
tools_menu.add_command(label="Audio Converter", accelerator=_initial_tool_shortcuts.get("audio_converter", ""), command=open_audio_converter, **_menu_icon_kwargs("audio_converter"))
tools_menu.add_command(label="Image Converter", accelerator=_initial_tool_shortcuts.get("image_converter", ""), command=open_image_converter, **_menu_icon_kwargs("image_converter"))
tools_menu.add_command(label="Data Recovery", accelerator=_initial_tool_shortcuts.get("data_recovery", ""), command=open_data_recovery, **_menu_icon_kwargs("data_recovery"))
tools_menu.add_command(label="Migrate PDF", accelerator=_initial_tool_shortcuts.get("pdf_migrator", ""), command=open_pdf_migrator, **_menu_icon_kwargs("migrate_pdf"))
tools_menu.add_command(label="Screen OCR", accelerator=_initial_tool_shortcuts.get("screen_ocr", ""), command=open_screen_ocr, **_menu_icon_kwargs("ocr"))
tools_menu.add_command(label="YScreenshot", accelerator=_initial_tool_shortcuts.get("screenshot", ""), command=open_screenshot_studio, **_menu_icon_kwargs("screenshot"))
tools_menu.add_command(label="YScreenRecorder", accelerator=_initial_tool_shortcuts.get("screen_recorder", ""), command=open_yscreenrecorder, **_menu_icon_kwargs("screen_recorder"))
tools_menu.add_separator()
tools_menu.add_command(label="Anika", accelerator=_initial_tool_shortcuts.get("anika", ""), command=open_anika, **_menu_icon_kwargs("anika"))
tools_menu.add_command(label="LingoLearn", accelerator=_initial_tool_shortcuts.get("lingolearn", ""), command=open_lingolearn, **_menu_icon_kwargs("lingolearn"))
tools_menu.add_separator()
tools_menu.add_command(label="Shortcut Settings...", command=open_tool_shortcuts_window, **_menu_icon_kwargs("shortcuts"))

# Help Menu
help_menu = tk.Menu(menubar, tearoff=0)
menubar.add_cascade(label="Help", menu=help_menu)
help_menu.add_command(label="About Us", command=show_about_window, **_menu_icon_kwargs("about"))
help_menu.add_command(label="About Me", command=show_about_me_window, **_menu_icon_kwargs("about_me"))
help_menu.add_command(label="Check for Updates", command=lambda: force_check_updates(), **_menu_icon_kwargs("updates"))
help_menu.add_separator()
help_menu.add_command(label="Report Issue", 
    command=lambda: webbrowser.open("https://github.com/needyamin/media-downloader/issues"), **_menu_icon_kwargs("report_issue"))

def force_check_updates():
    """Open the updater and apply a newer release when one is available."""
    set_status_threadsafe("Checking for app updates in background...")
    open_update_system(start_check=True, auto_apply=True)

# Custom Widget Classes
class ModernEntry(tk.Entry):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.configure(
            relief='flat',
            font=('Segoe UI', 10),
            bg=THEME['light_gray'],
            fg=THEME['fg'],
            insertbackground=THEME['primary']
        )
        self.context_menu = tk.Menu(self, tearoff=0)
        self.context_menu.add_command(label="Cut", command=lambda: self.event_generate('<<Cut>>'))
        self.context_menu.add_command(label="Copy", command=lambda: self.event_generate('<<Copy>>'))
        self.context_menu.add_command(label="Paste", command=lambda: self.event_generate('<<Paste>>'))
        self.context_menu.add_separator()
        self.context_menu.add_command(label="Select All", command=self.select_all)
        self.bind('<FocusIn>', self.on_focus_in)
        self.bind('<FocusOut>', self.on_focus_out)
        self.bind('<Button-3>', self.show_context_menu)
        
    def on_focus_in(self, e):
        self.configure(bg='white')
        
    def on_focus_out(self, e):
        self.configure(bg=THEME['light_gray'])

    def select_all(self):
        self.focus_set()
        self.selection_range(0, tk.END)
        self.icursor(tk.END)

    def show_context_menu(self, event):
        self.focus_set()
        try:
            self.icursor(f"@{event.x}")
        except Exception as _exc:
            log_swallowed("media_download.ModernEntry.show_context_menu", _exc)
        self.context_menu.tk_popup(event.x_root, event.y_root)
        self.context_menu.grab_release()
        return 'break'

class ModernCheckbutton(tk.Checkbutton):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.configure(
            bg=THEME['bg'],
            fg=THEME['fg'],
            activebackground=THEME['bg'],
            activeforeground=THEME['primary'],
            selectcolor=THEME['light_gray'],
            font=('Segoe UI', 10),
            anchor='w',
            justify='left'
        )

# Create a queue for thread-safe UI updates
ui_queue = queue.Queue()
last_visible_log_message = None

def log(message, show_console=True):
    """Log a message to the output box and status label if available, or queue it for later."""
    global last_visible_log_message
    try:
        normalized_message = str(message).strip()
        if not normalized_message:
            return
        if show_console and DEBUG_MODE:
            print(f"[Yamin Downloader] {normalized_message}")  # Always show in console
        if threading.current_thread() is not threading.main_thread():
            if 'ui_queue' in globals() and 'output_box' in globals() and 'status_label' in globals():
                ui_queue.put(lambda msg=normalized_message: log(msg, show_console=False))
            else:
                early_log_queue.put(normalized_message)
            return
        if 'output_box' in globals() and 'status_label' in globals():
            if normalized_message == last_visible_log_message:
                status_label.config(text=normalized_message)
                return
            output_box.config(state='normal')
            # Insert at the beginning (index 1.0) instead of the end
            output_box.insert('1.0', normalized_message + '\n')
            line_count = int(float(output_box.index('end-1c')))
            if line_count > MAX_LOG_LINES:
                output_box.delete(f"{MAX_LOG_LINES + 1}.0", tk.END)
            # Auto-scroll to the top
            output_box.see('1.0')
            output_box.config(state='disabled')
            status_label.config(text=normalized_message)
            last_visible_log_message = normalized_message
        else:
            early_log_queue.put(normalized_message)
    except Exception as exc:
        log_swallowed("ui.log", exc)
        if DEBUG_MODE:
            print(f"[Yamin Downloader] {normalized_message}")  # Fallback to console output

def process_early_logs():
    """Process any queued log messages once the GUI is ready."""
    global last_visible_log_message
    while not early_log_queue.empty():
        try:
            message = early_log_queue.get_nowait()
            if 'output_box' in globals() and 'status_label' in globals():
                if message == last_visible_log_message:
                    status_label.config(text=message)
                    continue
                output_box.config(state='normal')
                # Insert at the beginning (index 1.0) instead of the end
                output_box.insert('1.0', message + '\n')
                # Auto-scroll to the top
                output_box.see('1.0')
                output_box.config(state='disabled')
                status_label.config(text=message)
                last_visible_log_message = message
        except queue.Empty:
            break

def clear_activity_log():
    """Clear all entries from the activity log box."""
    global last_visible_log_message
    if 'output_box' not in globals():
        return
    try:
        output_box.config(state='normal')
        output_box.delete('1.0', tk.END)
        output_box.config(state='disabled')
        last_visible_log_message = None
        if 'status_label' in globals():
            status_label.config(text="Activity log cleared")
    except Exception as exc:
        if DEBUG_MODE:
            print(f"[Yamin Downloader] Failed to clear activity log: {exc}")

# Set window icon
try:
    ICON_PATH = apply_window_icon(root, app_id="needyamin.media_downloader")
except Exception as e:
    messagebox.showwarning("Icon Error", f"Could not load window icon: {e}")

# Make window resizable
root.resizable(True, True)

# Configure grid weights for responsive layout
root.grid_rowconfigure(0, weight=1)
root.grid_columnconfigure(0, weight=1)

# Create main container
main_container = tk.Frame(root, bg=THEME['bg'])
main_container.grid(row=0, column=0, sticky="nsew", padx=20, pady=20)
main_container.grid_rowconfigure(1, weight=1)
main_container.grid_columnconfigure(0, weight=1)

# Header Frame
header_frame = tk.Frame(main_container, bg=THEME['bg'])
header_frame.grid(row=0, column=0, sticky="ew", pady=(0, 20))

# Logo and Title
try:
    logo = Image.open(ICON_PATH)
    logo = logo.resize((48, 48), Image.Resampling.LANCZOS)
    logo_photo = ImageTk.PhotoImage(logo)
    logo_label = tk.Label(header_frame, image=logo_photo, bg=THEME['bg'])
    logo_label.image = logo_photo
    logo_label.pack(side='left', padx=(0, 10))
except Exception as exc:
    log_swallowed("ui.header_logo", exc)

title_label = tk.Label(
    header_frame,
    text="Media Downloader",
    font=('Segoe UI', 24, 'bold'),
    bg=THEME['bg'],
    fg=THEME['primary']
)
title_label.pack(side='left')

version_label = tk.Label(
    header_frame,
    text=f"v{CURRENT_VERSION}",
    font=('Segoe UI', 10),
    bg=THEME['bg'],
    fg=THEME['gray']
)
version_label.pack(side='left', padx=(10, 0), pady=(10, 0))

internet_status_var = tk.StringVar(value="Network: checking...")
internet_status_label = tk.Label(
    header_frame,
    textvariable=internet_status_var,
    font=('Segoe UI', 10, 'bold'),
    bg=THEME['bg'],
    fg=THEME['gray'],
)
internet_status_label.pack(side='right', padx=(10, 0), pady=(10, 0))

_internet_check_job = None
_internet_check_in_flight = False
_internet_backoff_steps_ms = (15000, 30000, 60000, 300000)
_internet_backoff_index = 0
_internet_last_state = None
_internet_last_focus_trigger = 0.0

def _apply_internet_status(connected):
    global _internet_backoff_index, _internet_last_state, _internet_check_in_flight
    _internet_check_in_flight = False
    if connected:
        internet_status_var.set("Network: online")
        internet_status_label.config(fg='#16A34A')
    else:
        internet_status_var.set("Network: offline")
        internet_status_label.config(fg=THEME['error'])
    if _internet_last_state is not None and _internet_last_state == connected:
        _internet_backoff_index = min(_internet_backoff_index + 1, len(_internet_backoff_steps_ms) - 1)
    else:
        _internet_backoff_index = 0
    _internet_last_state = connected
    _schedule_next_internet_check()

def _schedule_next_internet_check():
    global _internet_check_job
    if _internet_check_job is not None:
        try:
            root.after_cancel(_internet_check_job)
        except Exception as _exc:
            log_swallowed("media_download._schedule_next_internet_check", _exc)
        _internet_check_job = None
    delay_ms = _internet_backoff_steps_ms[_internet_backoff_index]
    _internet_check_job = root.after(delay_ms, schedule_internet_status_check)

def _is_window_active_for_probes():
    try:
        return bool(root.winfo_viewable()) and root.state() != "iconic"
    except Exception:
        return False

def trigger_internet_status_check(reset_backoff=True):
    """Run an on-demand internet check (e.g. on focus regain or before a download)."""
    global _internet_backoff_index
    if reset_backoff:
        _internet_backoff_index = 0
    schedule_internet_status_check(force=True)

def schedule_internet_status_check(force=False):
    """Check internet in background with visibility gating and exponential backoff."""
    global _internet_check_job, _internet_check_in_flight
    _internet_check_job = None
    if not force and not _is_window_active_for_probes():
        _schedule_next_internet_check()
        return
    if _internet_check_in_flight:
        return
    _internet_check_in_flight = True
    if _internet_last_state is None:
        internet_status_var.set("Network: checking...")
        internet_status_label.config(fg=THEME['gray'])

    def _worker():
        connected = check_internet_connection()
        ui_queue.put(lambda c=connected: _apply_internet_status(c))

    threading.Thread(target=_worker, daemon=True).start()

def _on_root_focus_in_network(_event=None):
    global _internet_last_focus_trigger
    now = time.monotonic()
    if now - _internet_last_focus_trigger < 15.0:
        return
    _internet_last_focus_trigger = now
    trigger_internet_status_check(reset_backoff=True)

root.bind("<FocusIn>", _on_root_focus_in_network, add="+")
schedule_internet_status_check(force=True)

# Main Content Frame
main_frame = tk.Frame(main_container, bg=THEME['bg'])
main_frame.grid(row=1, column=0, sticky="nsew")
main_frame.grid_rowconfigure(4, weight=1)
main_frame.grid_columnconfigure(0, weight=1)

# URL Input Section
url_frame = tk.Frame(main_frame, bg=THEME['bg'])
url_frame.grid(row=0, column=0, sticky="ew", pady=(0, 20))
url_frame.grid_columnconfigure(0, weight=1)  # Make the URL entry expand

url_label = tk.Label(
    url_frame,
    text="Enter Media URL:",
    font=('Segoe UI', 12, 'bold'),
    bg=THEME['bg'],
    fg=THEME['fg']
)
url_label.grid(row=0, column=0, sticky="w", pady=(0, 5))

url_entry = ModernEntry(url_frame)
url_entry.grid(row=1, column=0, sticky="ew", ipady=8)
url_entry.bind("<KeyRelease>", lambda _event: schedule_url_preview_refresh())
url_entry.bind("<FocusOut>", lambda _event: schedule_url_preview_refresh())

URL_PREVIEW_THUMB_SIZE = (220, 124)

url_preview_frame = tk.Frame(
    url_frame,
    bg=THEME['light_gray'],
    bd=0,
    relief='flat',
    highlightthickness=1,
    highlightbackground=THEME['border'],
    highlightcolor=THEME['border'],
)
url_preview_frame.grid(row=2, column=0, sticky="ew", pady=(10, 0))
url_preview_frame.grid_columnconfigure(1, weight=1)

url_preview_thumb_wrap = tk.Frame(
    url_preview_frame,
    bg=THEME['light_gray'],
    width=URL_PREVIEW_THUMB_SIZE[0],
    height=URL_PREVIEW_THUMB_SIZE[1],
)
url_preview_thumb_wrap.grid(row=0, column=0, padx=12, pady=12, sticky="nw")
url_preview_thumb_wrap.grid_propagate(False)

url_preview_thumb_label = tk.Label(
    url_preview_thumb_wrap,
    bg=THEME['light_gray'],
    anchor='center',
)
url_preview_thumb_label.pack(fill="both", expand=True)

url_preview_text_var = tk.StringVar(value="Paste or type a supported URL to preview thumbnail and metadata.")
url_preview_text_label = tk.Label(
    url_preview_frame,
    textvariable=url_preview_text_var,
    font=('Segoe UI', 9),
    bg=THEME['light_gray'],
    fg=THEME['fg'],
    anchor='nw',
    justify='left',
    wraplength=470,
)
url_preview_text_label.grid(row=0, column=1, padx=(0, 12), pady=12, sticky="nsew")

url_preview_job = None
url_preview_request_id = 0
url_preview_image = None
url_preview_visible = False
url_preview_spinner_job = None
url_preview_spinner_index = 0

url_preview_frame.grid_remove()

download_path_frame = tk.Frame(url_frame, bg=THEME['bg'])
download_path_frame.grid(row=3, column=0, sticky="ew", pady=(10, 0))
download_path_frame.grid_columnconfigure(1, weight=1)

tk.Label(
    download_path_frame,
    text="Save to:",
    font=('Segoe UI', 10, 'bold'),
    bg=THEME['bg'],
    fg=THEME['fg']
).grid(row=0, column=0, sticky="w", padx=(0, 8))

download_path_label = tk.Label(
    download_path_frame,
    textvariable=download_path_var,
    font=('Segoe UI', 9),
    bg=THEME['bg'],
    fg=THEME['gray'],
    anchor='w',
    justify='left',
    wraplength=420
)
download_path_label.grid(row=0, column=1, sticky="ew")

change_folder_btn = tk.Button(
    download_path_frame,
    text="Change Folder",
    bg=THEME['light_gray'],
    fg=THEME['fg'],
    activebackground=THEME['border'],
    activeforeground=THEME['fg'],
    relief='flat',
    cursor='hand2',
    padx=12,
    pady=4,
    command=choose_download_folder
)
change_folder_btn.grid(row=0, column=2, padx=(10, 0))

# Status Label
status_label = tk.Label(
    main_frame,
    text="Initializing...",
    font=('Segoe UI', 9),
    bg=THEME['border'],
    fg=THEME['fg']
)
status_label.grid(row=1, column=0, sticky="w", padx=10, pady=(0, 10))

def _format_duration_text(seconds):
    try:
        total = int(float(seconds))
    except Exception:
        return "Unknown"
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"

def _is_previewable_url(url):
    """Return True when URL looks like a valid web URL for preview."""
    try:
        parsed = urlparse(str(url).strip())
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:
        return False

def _stop_url_preview_spinner():
    global url_preview_spinner_job
    if url_preview_spinner_job is not None:
        try:
            root.after_cancel(url_preview_spinner_job)
        except Exception as _exc:
            log_swallowed("media_download._stop_url_preview_spinner", _exc)
        url_preview_spinner_job = None
    try:
        if url_preview_text_var.get().startswith("Loading preview..."):
            url_preview_text_var.set("Loading preview...")
    except Exception as _exc:
        log_swallowed("media_download._stop_url_preview_spinner", _exc)

def _start_url_preview_spinner():
    global url_preview_spinner_index
    _stop_url_preview_spinner()
    url_preview_spinner_index = 0

    def _tick():
        global url_preview_spinner_job, url_preview_spinner_index
        frames = ["◐", "◓", "◑", "◒"]
        marker = frames[url_preview_spinner_index % len(frames)]
        url_preview_spinner_index += 1
        url_preview_text_var.set(f"Loading preview... {marker}")
        url_preview_spinner_job = root.after(60, _tick)

    _tick()

def _apply_url_preview_result(request_id, url_snapshot, title, uploader, duration_text, source_label, thumb_pil_image):
    global url_preview_image, url_preview_visible
    current_url = ""
    try:
        current_url = url_entry.get().strip()
    except Exception:
        current_url = ""
    if request_id != url_preview_request_id and current_url != (url_snapshot or "").strip():
        return
    _stop_url_preview_spinner()

    if not url_preview_visible:
        url_preview_frame.grid()
        url_preview_visible = True

    parts = []
    if title:
        parts.append(f"Title: {title}")
    if uploader:
        parts.append(f"Uploader: {uploader}")
    if duration_text:
        parts.append(f"Duration: {duration_text}")
    if source_label:
        parts.append(f"Source: {source_label}")

    if parts:
        url_preview_text_var.set("\n".join(parts))
    else:
        url_preview_text_var.set("Preview not available for this URL yet.")

    if thumb_pil_image is not None:
        url_preview_image = ImageTk.PhotoImage(thumb_pil_image)
        url_preview_thumb_label.configure(image=url_preview_image, text="")
    else:
        url_preview_image = None
        url_preview_thumb_label.configure(image="", text="")

def _clear_url_preview(request_id, url_snapshot):
    global url_preview_visible
    current_url = ""
    try:
        current_url = url_entry.get().strip()
    except Exception:
        current_url = ""
    if request_id != url_preview_request_id and current_url != (url_snapshot or "").strip():
        return
    _stop_url_preview_spinner()
    if not url_preview_visible:
        url_preview_frame.grid()
        url_preview_visible = True
    url_preview_text_var.set("No metadata available for this URL.")
    url_preview_thumb_label.configure(image="", text="")

def _apply_url_preview_blocked(request_id):
    global url_preview_visible, url_preview_image
    if request_id != url_preview_request_id:
        return
    _stop_url_preview_spinner()
    if not url_preview_visible:
        url_preview_frame.grid()
        url_preview_visible = True
    url_preview_text_var.set("Enter a valid public URL to preview metadata.")
    url_preview_thumb_label.configure(image="", text="")
    url_preview_image = None


def format_byte_size(num_bytes: int) -> str:
    """Format a byte count into a concise human-readable string (e.g. '12.4 MB')."""
    size = float(max(0, int(num_bytes)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024.0 or unit == "TB":
            return f"{int(size)} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024.0
    return f"{size:.1f} TB"


def _fetch_url_preview_worker(url, request_id, cancel_event=None):
    # P2-2: Validate URL before opening any socket (blocks localhost, private LAN, cloud metadata)
    try:
        from desktop_tools.shared.url_guard import URLBlockedError, validate_http_url
        from desktop_tools.shared.direct_download import open_validated_stream
        validate_http_url(url)
    except URLBlockedError:
        ui_queue.put(lambda rid=request_id: _apply_url_preview_blocked(rid))
        return
    except Exception as _exc:
        log_swallowed("media_download._fetch_url_preview_worker", _exc)

    if cancel_event is not None and cancel_event.is_set():
        return

    info = None
    ydl_opts = {
        'quiet': True,
        'no_warnings': True,
        'skip_download': True,
        'extract_flat': True,
    }
    if is_youtube_url(url):
        js_runtimes = get_available_ytdlp_js_runtimes()
        if js_runtimes:
            ydl_opts['js_runtimes'] = js_runtimes
            ydl_opts['remote_components'] = ['ejs:github']
    try:
        with yt_dlp.YoutubeDL(ydl_opts) as preview_ydl:
            info = preview_ydl.extract_info(url, download=False)
    except Exception as preview_err:
        info = None
        if is_youtube_bot_or_login_error(preview_err):
            for browser_name in get_available_browser_cookie_sources():
                if cancel_event is not None and cancel_event.is_set():
                    return
                try:
                    cookie_opts = dict(ydl_opts, cookiesfrombrowser=(browser_name,))
                    with yt_dlp.YoutubeDL(cookie_opts) as preview_ydl:
                        info = preview_ydl.extract_info(url, download=False)
                    if info:
                        ydl_opts = cookie_opts
                        break
                except Exception as _cookie_err:
                    log_swallowed("media_download._fetch_url_preview_worker.cookies", _cookie_err)
                    info = None

    if cancel_event is not None and cancel_event.is_set():
        return

    # Fallback for direct file URLs when yt-dlp metadata is unavailable.
    if not info:
        try:
            direct_title = Path(urlparse(url).path).name or "Direct file"
            if "%" in direct_title:
                direct_title = unquote(direct_title)

            headers = {}
            head_response = None
            get_response = None
            try:
                head_response = open_validated_stream(url, method="HEAD", timeout=8)
                if head_response is not None:
                    headers = dict(head_response.headers or {})
                    if head_response.status_code >= 400:
                        get_response = open_validated_stream(url, method="GET", timeout=8)
                        if get_response is not None:
                            headers = dict(get_response.headers or {})
            except URLBlockedError:
                ui_queue.put(lambda rid=request_id: _apply_url_preview_blocked(rid))
                return
            except Exception:
                headers = {}
            finally:
                if head_response is not None:
                    try:
                        head_response.close()
                    except Exception as _exc:
                        log_swallowed("media_download._fetch_url_preview_worker", _exc)
                if get_response is not None:
                    try:
                        get_response.close()
                    except Exception as _exc:
                        log_swallowed("media_download._fetch_url_preview_worker", _exc)

            content_type = (headers.get("Content-Type") or "").split(";")[0].strip()
            content_length_raw = headers.get("Content-Length") or ""
            size_text = ""
            try:
                size_bytes = int(content_length_raw)
                if size_bytes > 0:
                    size_text = format_byte_size(size_bytes)
            except Exception:
                size_text = ""

            source_bits = ["Direct Download"]
            if content_type:
                source_bits.append(content_type)
            if size_text:
                source_bits.append(size_text)
            source_label = " | ".join(source_bits)

            ui_queue.put(
                lambda rid=request_id, u=url, t=direct_title, s=source_label:
                _apply_url_preview_result(rid, u, t, "", "", s, None)
            )
            return
        except Exception:
            ui_queue.put(lambda rid=request_id, u=url: _clear_url_preview(rid, u))
            return

    playlist_info = None
    if isinstance(info, dict) and info.get('_type') == 'playlist':
        playlist_info = info
        playlist_entries = list(info.get('entries') or [])
        first_entry = next((entry for entry in playlist_entries if isinstance(entry, dict)), None)
        if first_entry:
            info = first_entry
        else:
            info = playlist_info
    elif isinstance(info, dict) and info.get('_type') == 'url':
        # extract_flat defers playlist URLs (e.g. watch?v=…&list=…) to a
        # reference — resolve it so the preview shows the real playlist.
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as resolve_ydl:
                resolved = resolve_ydl.extract_info(info.get('url') or url, download=False)
            if isinstance(resolved, dict) and resolved.get('_type') == 'playlist':
                playlist_info = resolved
                playlist_entries = list(resolved.get('entries') or [])
                first_entry = next((entry for entry in playlist_entries if isinstance(entry, dict)), None)
                info = first_entry if first_entry else resolved
        except Exception as _exc:
            log_swallowed("media_download._fetch_url_preview_worker", _exc)

    def _pick_thumbnail(data):
        if not isinstance(data, dict):
            return None
        thumbnail = data.get('thumbnail')
        if thumbnail:
            return thumbnail
        for candidate in reversed(data.get('thumbnails') or []):
            if isinstance(candidate, dict) and candidate.get('url'):
                return candidate['url']
        return None

    title = str(info.get('title') or "Unknown title")
    uploader = str(info.get('uploader') or info.get('channel') or "")
    duration_text = _format_duration_text(info.get('duration'))
    source_label = str(info.get('extractor_key') or info.get('extractor') or "")
    thumbnail_url = _pick_thumbnail(info)

    if playlist_info is not None:
        playlist_title = str(playlist_info.get('title') or "").strip()
        if playlist_title:
            title = playlist_title
        playlist_uploader = str(
            playlist_info.get('uploader')
            or playlist_info.get('channel')
            or playlist_info.get('creator')
            or ""
        ).strip()
        if playlist_uploader:
            uploader = playlist_uploader
        video_count = sum(1 for entry in playlist_entries if isinstance(entry, dict))
        source_label = f"Playlist · {video_count} videos" if video_count else "Playlist"
        thumbnail_url = (
            _pick_thumbnail(playlist_info)
            or thumbnail_url
            or _pick_thumbnail(playlist_entries[0] if playlist_entries else None)
        )

    thumb_pil_image = None
    if thumbnail_url:
        thumb_response = None
        try:
            thumb_response = open_validated_stream(thumbnail_url, method="GET", timeout=8)
            if thumb_response is not None:
                thumb_response.raise_for_status()
                max_thumb_bytes = 5 * 1024 * 1024
                chunks = bytearray()
                for chunk in thumb_response.iter_content(65536):
                    if not chunk:
                        continue
                    chunks.extend(chunk)
                    if len(chunks) > max_thumb_bytes:
                        raise ValueError("Thumbnail exceeds 5 MB preview limit.")
                image = Image.open(io.BytesIO(bytes(chunks))).convert("RGB")
                image.thumbnail(URL_PREVIEW_THUMB_SIZE, Image.Resampling.LANCZOS)
                thumb_pil_image = image
        except URLBlockedError as _exc:
            log_swallowed("url_preview.thumbnail_blocked", _exc)
            thumb_pil_image = None
        except Exception as _exc:
            log_swallowed("url_preview.thumbnail", _exc)
            thumb_pil_image = None
        finally:
            if thumb_response is not None:
                try:
                    thumb_response.close()
                except Exception as _exc:
                    log_swallowed("url_preview.thumbnail_close", _exc)

    ui_queue.put(
        lambda rid=request_id, preview_url=url, t=title, u=uploader, d=duration_text, s=source_label, img=thumb_pil_image:
        _apply_url_preview_result(rid, preview_url, t, u, d, s, img)
    )

_url_preview_queue = queue.Queue(maxsize=1)
_url_preview_cancel_event = threading.Event()
_url_preview_worker_lock = threading.Lock()
_url_preview_worker_thread = None


def _url_preview_worker_loop():
    """Single-flight background worker that drains the latest URL preview request."""
    while True:
        item = _url_preview_queue.get()
        if item is None:
            return
        url, request_id, cancel_tok = item
        try:
            _fetch_url_preview_worker(url, request_id, cancel_event=cancel_tok)
        except Exception:
            ui_queue.put(lambda rid=request_id, u=url: _clear_url_preview(rid, u))


def _enqueue_url_preview(url, request_id):
    """Cancel any in-flight preview and enqueue only the newest request."""
    global _url_preview_cancel_event, _url_preview_worker_thread
    with _url_preview_worker_lock:
        _url_preview_cancel_event.set()
        new_cancel = threading.Event()
        _url_preview_cancel_event = new_cancel
        try:
            while True:
                _url_preview_queue.get_nowait()
        except queue.Empty:
            pass
        _url_preview_queue.put_nowait((url, request_id, new_cancel))
        if _url_preview_worker_thread is None or not _url_preview_worker_thread.is_alive():
            _url_preview_worker_thread = threading.Thread(
                target=_url_preview_worker_loop,
                name="url-preview-worker",
                daemon=True,
            )
            _url_preview_worker_thread.start()


def schedule_url_preview_refresh():
    global url_preview_job
    if 'url_entry' not in globals():
        return

    if url_preview_job is not None:
        try:
            root.after_cancel(url_preview_job)
        except Exception as _exc:
            log_swallowed("media_download.schedule_url_preview_refresh", _exc)
        url_preview_job = None

    def _run_preview():
        global url_preview_request_id, url_preview_job, url_preview_visible, url_preview_image
        url_preview_job = None
        url = url_entry.get().strip()
        if not url:
            _url_preview_cancel_event.set()
            if url_preview_visible:
                url_preview_frame.grid_remove()
                url_preview_visible = False
            _stop_url_preview_spinner()
            url_preview_text_var.set("Paste or type a supported URL to preview thumbnail and metadata.")
            url_preview_thumb_label.configure(image="", text="")
            url_preview_image = None
            return
        if not url_preview_visible:
            url_preview_frame.grid()
            url_preview_visible = True
        if not _is_previewable_url(url):
            _url_preview_cancel_event.set()
            _stop_url_preview_spinner()
            url_preview_text_var.set("Enter a valid URL to preview metadata.")
            url_preview_thumb_label.configure(image="", text="")
            url_preview_image = None
            return
        url_preview_text_var.set("Loading preview...")
        url_preview_thumb_label.configure(image="", text="")
        url_preview_image = None
        _start_url_preview_spinner()
        url_preview_request_id += 1
        request_id = url_preview_request_id
        _enqueue_url_preview(url, request_id)

    url_preview_job = root.after(700, _run_preview)

# Process any early logs
process_early_logs()

# Initialize FFmpeg automatically when the GUI opens
def _prompt_ffmpeg_first_launch_consent():
    """Ask once before downloading ~100 MB FFmpeg bundle on a clean install."""
    try:
        if not root.winfo_exists() or not root.winfo_viewable():
            return
    except Exception:
        return
    dialog = tk.Toplevel(root)
    dialog.title("FFmpeg Setup")
    dialog.configure(bg=THEME['bg'])
    dialog.resizable(False, False)
    dialog.transient(root)
    apply_window_icon(dialog)

    body = tk.Frame(dialog, bg=THEME['bg'], padx=20, pady=18)
    body.pack(fill="both", expand=True)

    tk.Label(
        body,
        text="FFmpeg is needed for merging HD video/audio and media conversion.",
        font=('Segoe UI', 10, 'bold'),
        bg=THEME['bg'],
        fg=THEME['fg'],
        wraplength=420,
        justify='left',
    ).pack(anchor="w")

    tk.Label(
        body,
        text=(
            "FFmpeg was not detected on this PC. Would you like Media Downloader to "
            "download and verify the official FFmpeg build (~100 MB) in the background, "
            "locate an existing ffmpeg.exe, or skip for now?"
        ),
        font=('Segoe UI', 9),
        bg=THEME['bg'],
        fg=THEME['gray'],
        wraplength=420,
        justify='left',
    ).pack(anchor="w", pady=(8, 16))

    btn_row = tk.Frame(body, bg=THEME['bg'])
    btn_row.pack(fill="x")

    def _choose_download():
        app_settings['ffmpeg_auto_download_consent'] = 'allow'
        save_app_settings()
        dialog.destroy()
        start_ffmpeg_background_sync(force_update=False, user_initiated=True)

    def _choose_later():
        app_settings['ffmpeg_auto_download_consent'] = 'later'
        save_app_settings()
        dialog.destroy()
        set_status_threadsafe("Ready to download (FFmpeg skipped for now)")
        ffmpeg_log("FFmpeg auto-download deferred by user.")

    def _choose_locate():
        dialog.destroy()
        selected = filedialog.askopenfilename(
            parent=root,
            title="Locate ffmpeg.exe",
            filetypes=[("FFmpeg executable", "ffmpeg.exe"), ("All files", "*.*")],
        )
        if not selected:
            return
        try:
            ff_path = Path(selected)
            fp_candidate = ff_path.with_name("ffprobe.exe")
            fp_path = fp_candidate if fp_candidate.exists() else ff_path
            set_custom_ffmpeg_paths(str(ff_path), str(fp_path))
            apply_ffmpeg_runtime_paths(str(ff_path), str(fp_path))
            app_settings['ffmpeg_auto_download_consent'] = 'allow'
            save_app_settings()
            ffmpeg_log(f"Custom FFmpeg configured: {ff_path}")
            set_status_threadsafe("Ready to download")
        except Exception as exc:
            messagebox.showerror("FFmpeg", f"Could not use selected FFmpeg:\n{exc}")

    tk.Button(
        btn_row,
        text="Download Now (~100 MB)",
        command=_choose_download,
        bg=THEME.get('primary', '#2196F3'),
        activebackground=THEME.get('primary_hover', '#1976D2'),
        fg='#FFFFFF',
        activeforeground='#FFFFFF',
        relief='flat',
        padx=12,
        pady=6,
        font=('Segoe UI', 9, 'bold'),
        cursor='hand2',
    ).pack(side="left", padx=(0, 8))

    tk.Button(
        btn_row,
        text="Locate Existing",
        command=_choose_locate,
        bg=THEME['light_gray'],
        activebackground=THEME['border'],
        fg=THEME['fg'],
        relief='flat',
        padx=12,
        pady=6,
        font=('Segoe UI', 9),
        cursor='hand2',
    ).pack(side="left", padx=(0, 8))

    tk.Button(
        btn_row,
        text="Later",
        command=_choose_later,
        bg=THEME['light_gray'],
        activebackground=THEME['border'],
        fg=THEME['fg'],
        relief='flat',
        padx=12,
        pady=6,
        font=('Segoe UI', 9),
        cursor='hand2',
    ).pack(side="right")

    dialog.protocol("WM_DELETE_WINDOW", _choose_later)
    dialog.geometry("470x210")
    center_window(dialog, root)


def initialize_ffmpeg():
    """Kick off automatic FFmpeg preparation when the GUI opens, asking before first-time ~100 MB download."""
    existing_ffmpeg, existing_ffprobe = find_existing_ffmpeg(
        extra_paths=[APP_DIR / "ffmpeg" / "ffmpeg.exe"]
    )
    if existing_ffmpeg and existing_ffprobe:
        apply_ffmpeg_runtime_paths(existing_ffmpeg, existing_ffprobe)
        start_ffmpeg_background_sync(force_update=False, user_initiated=False)
        return

    consent = app_settings.get('ffmpeg_auto_download_consent')
    if consent == 'allow':
        start_ffmpeg_background_sync(force_update=False, user_initiated=False)
    elif consent == 'later':
        ffmpeg_log("FFmpeg not installed; skipping automatic download per user preference.")
        set_status_threadsafe("Ready to download")
    else:
        root.after(1200, _prompt_ffmpeg_first_launch_consent)

def verify_output_directories():
    """Ensure the download folder exists (created only when missing).

    All downloads save straight into that one folder — the app never
    creates its own subfolders.
    """
    try:
        debug_log("Verifying output directory.")
        print("\n=== VERIFYING OUTPUT DIRECTORY ===")

        # Check for invalid characters in the path (Windows restrictions)
        invalid_chars = {'<', '>', ':', '"', '/', '\\', '|', '?', '*'}
        path_str = str(downloads_path)
        path_obj = Path(downloads_path)
        for part in path_obj.parts:
            if part in {path_obj.anchor, path_obj.drive}:
                continue
            if any(char in part for char in invalid_chars):
                print(f"WARNING: Path contains invalid characters: {path_str}")
                break
        if len(path_str) > 240:  # Leave some room for filenames
            print(f"WARNING: Path is very long ({len(path_str)} chars): {path_str}")

        # Create the folder only when it does not exist yet, and only for
        # paths free of traversal segments.
        if ".." in Path(downloads_path).parts:
            raise ValueError(f"Download folder must not contain traversal segments: {downloads_path}")
        if not downloads_path.exists():
            print(f"Creating download folder: {downloads_path}")
            downloads_path.mkdir(parents=True, exist_ok=True)

        # Test write permissions using a resolved, containment-checked path.
        try:
            resolved_dir = Path(downloads_path).resolve()
            test_file = (resolved_dir / "write_test.tmp").resolve()
            if ".." in test_file.parts or resolved_dir not in test_file.parents:
                raise ValueError(f"Write test path escaped the download folder: {test_file}")
            test_file.write_text("write test", encoding="utf-8")
            if test_file.exists():
                test_file.unlink()
            print("Download folder is writable")
        except Exception as e:
            print(f"WARNING: Write permission test failed: {e}")
            print(traceback.format_exc())
            # Continue anyway, might still work

        debug_log("Output directory verified and created if needed.")
        print("Output directory verification complete")
        return True
    except Exception as e:
        log(f"Error verifying output directories: {str(e)}")
        print(f"Error verifying output directories: {str(e)}")
        print(traceback.format_exc())
        return False

# Start FFmpeg initialization when the GUI opens
initialize_ffmpeg()

last_clipboard_fingerprint = None
recent_clipboard_urls = deque(maxlen=1)
tray_icon = None
tray_thread = None
screenshot_hotkey_thread = None
screenshot_hotkey_thread_id = None
converter_hotkey_registered = False
screenshot_hotkey_registered = False
screenrecorder_hotkey_registered = False
anika_hotkey_registered = False

def _run_screenshot_hotkey_listener():
    """Listen for the global desktop tool hotkeys while the app is in the background."""
    global screenshot_hotkey_thread_id, converter_hotkey_registered
    global screenshot_hotkey_registered, screenrecorder_hotkey_registered, anika_hotkey_registered

    if not IS_WINDOWS:
        return

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    screenshot_hotkey_thread_id = int(kernel32.GetCurrentThreadId())
    message = wintypes.MSG()

    shortcuts = get_tool_shortcuts()
    dispatch_map = {
        CONVERTER_HOTKEY_ID: trigger_converter,
        AUDIO_CONVERTER_HOTKEY_ID: open_audio_converter,
        IMAGE_CONVERTER_HOTKEY_ID: open_image_converter,
        DATA_RECOVERY_HOTKEY_ID: trigger_data_recovery,
        PDF_MIGRATOR_HOTKEY_ID: trigger_pdf_migrator,
        SCREEN_OCR_HOTKEY_ID: trigger_screen_ocr,
        SCREENSHOT_HOTKEY_ID: trigger_screenshot_studio,
        SCREENRECORDER_HOTKEY_ID: trigger_yscreenrecorder,
        ANIKA_HOTKEY_ID: trigger_anika,
        LINGOLEARN_HOTKEY_ID: trigger_lingolearn,
    }
    registered_ids: list[int] = []

    try:
        for tool_key, tool_name, hotkey_id, _default in _TOOL_SHORTCUT_SPECS:
            combo = shortcuts.get(tool_key, "")
            if not combo:
                continue
            mods, vk, label = parse_hotkey(combo, "")
            if not vk or not label:
                continue
            ok = bool(user32.RegisterHotKey(None, hotkey_id, mods, vk))
            if ok:
                registered_ids.append(hotkey_id)
                log(f"Global {tool_name} hotkey ready: {label}")
            else:
                log(f"Global {tool_name} hotkey unavailable: {label}")

        converter_hotkey_registered = CONVERTER_HOTKEY_ID in registered_ids
        screenshot_hotkey_registered = SCREENSHOT_HOTKEY_ID in registered_ids
        screenrecorder_hotkey_registered = SCREENRECORDER_HOTKEY_ID in registered_ids
        anika_hotkey_registered = ANIKA_HOTKEY_ID in registered_ids

        if not registered_ids:
            return

        while True:
            result = user32.GetMessageW(ctypes.byref(message), None, 0, 0)
            if result in (0, -1):
                break

            if message.message == WM_HOTKEY:
                try:
                    hotkey_id = int(message.wParam)
                    callback = dispatch_map.get(hotkey_id)
                    if callback is not None:
                        ui_queue.put(callback)
                except Exception as exc:
                    log(f"Error opening desktop tool from hotkey: {exc}")
    finally:
        for hotkey_id in registered_ids:
            try:
                user32.UnregisterHotKey(None, hotkey_id)
            except Exception as _exc:
                log_swallowed("media_download._run_screenshot_hotkey_listener", _exc)
        converter_hotkey_registered = False
        screenshot_hotkey_registered = False
        screenrecorder_hotkey_registered = False
        anika_hotkey_registered = False
        screenshot_hotkey_thread_id = None

def start_screenshot_hotkey_listener():
    """Start the Windows global hotkey listener once per app session."""
    global screenshot_hotkey_thread

    if not IS_WINDOWS:
        return False

    if screenshot_hotkey_thread is not None and screenshot_hotkey_thread.is_alive():
        return True

    screenshot_hotkey_thread = threading.Thread(
        target=_run_screenshot_hotkey_listener,
        daemon=True,
    )
    screenshot_hotkey_thread.start()
    return True

def stop_screenshot_hotkey_listener():
    """Stop the background screenshot hotkey listener cleanly."""
    if not IS_WINDOWS or screenshot_hotkey_thread_id is None:
        return

    try:
        ctypes.windll.user32.PostThreadMessageW(screenshot_hotkey_thread_id, WM_QUIT, 0, 0)
    except Exception as _exc:
        log_swallowed("media_download.stop_screenshot_hotkey_listener", _exc)

# Options Frame
options_frame = tk.Frame(main_frame, bg=THEME['bg'])
options_frame.grid(row=1, column=0, sticky="ew", pady=(0, 20))
options_frame.grid_columnconfigure(0, weight=1)

# Left Options
left_options = tk.Frame(options_frame, bg=THEME['bg'])
left_options.grid(row=0, column=0, sticky="w")
left_options.grid_columnconfigure(0, weight=1)

download_playlist = BooleanVar(value=app_settings.get('download_playlist', False))
playlist_check = ModernCheckbutton(
    left_options,
    text="Download Entire Playlist",
    variable=download_playlist,
    command=on_playlist_toggle
)
playlist_check.grid(row=0, column=0, sticky="w", padx=(0, 20))

tk.Label(
    left_options,
    text="Use Download List for direct file links with queue, resume, history, and broken-link replacement.",
    font=('Segoe UI', 9),
    bg=THEME['bg'],
    fg=THEME['gray']
).grid(row=1, column=0, columnspan=2, sticky="w", pady=(8, 0))

# Right Options
right_options = tk.Frame(options_frame, bg=THEME['bg'])
right_options.grid(row=0, column=1, sticky="e")

tk.Label(
    right_options,
    text="Max Files:",
    font=('Segoe UI', 10),
    bg=THEME['bg'],
    fg=THEME['fg']
).grid(row=0, column=0, padx=(0, 5))

max_files_entry = ModernEntry(right_options, width=5)
max_files_entry.insert(0, app_settings.get('max_files', '100'))
max_files_entry.configure(state='normal' if download_playlist.get() else 'disabled')
max_files_entry.grid(row=0, column=1)
max_files_entry.bind('<FocusOut>', persist_max_files_value)
max_files_entry.bind('<Return>', persist_max_files_value)

# Buttons Frame
buttons_frame = tk.Frame(main_frame, bg=THEME['bg'])
buttons_frame.grid(row=2, column=0, sticky="ew", pady=(0, 20))
buttons_frame.grid_columnconfigure(0, weight=1)

primary_actions_row = tk.Frame(buttons_frame, bg=THEME['bg'])
primary_actions_row.grid_columnconfigure(0, weight=1)
primary_actions_row.grid_columnconfigure(1, weight=1)
primary_actions_row.grid_columnconfigure(2, weight=1)

secondary_actions_row = tk.Frame(buttons_frame, bg=THEME['bg'])

video_btn = tk.Button(
    primary_actions_row,
    text="🎬 Download Video",
    bg='#2196F3',
    fg='white',
    activebackground='#424242',
    activeforeground='white',
    font=('Segoe UI', 10, 'bold'),
    relief='flat',
    cursor='hand2',
    padx=20,
    pady=8,
    command=lambda: threaded_download(False)
)
video_btn._grid_kwargs = {"row": 0, "column": 0, "padx": (0, 10), "sticky": "ew"}
video_btn.grid(**video_btn._grid_kwargs)

audio_btn = tk.Button(
    primary_actions_row,
    text="🎵 Download Audio",
    bg='#2196F3',
    fg='white',
    activebackground='#424242',
    activeforeground='white',
    font=('Segoe UI', 10, 'bold'),
    relief='flat',
    cursor='hand2',
    padx=20,
    pady=8,
    command=lambda: threaded_download(True)
)
audio_btn._grid_kwargs = {"row": 0, "column": 1, "padx": (0, 10), "sticky": "ew"}
audio_btn.grid(**audio_btn._grid_kwargs)

direct_btn = tk.Button(
    primary_actions_row,
    text="📋 Download List",
    bg='#4CAF50',
    fg='white',
    activebackground='#424242',
    activeforeground='white',
    font=('Segoe UI', 10, 'bold'),
    relief='flat',
    cursor='hand2',
    padx=20,
    pady=8,
    command=open_download_list_window
)
direct_btn._grid_kwargs = {"row": 0, "column": 2, "sticky": "ew"}
direct_btn.grid(**direct_btn._grid_kwargs)

pause_resume_btn = tk.Button(
    secondary_actions_row,
    text="⏸ Pause Direct",
    bg='#FF9800',
    fg='white',
    activebackground='#424242',
    activeforeground='white',
    font=('Segoe UI', 10, 'bold'),
    relief='flat',
    cursor='hand2',
    padx=20,
    pady=8,
    command=toggle_direct_pause_resume
)
pause_resume_btn._pack_kwargs = {"side": "left", "padx": (0, 10)}

# Add cancel button to buttons frame
cancel_btn = tk.Button(
    secondary_actions_row,
    text="✖ Cancel Download",
    bg='#F44336',
    fg='white',
    activebackground='#424242',
    activeforeground='white',
    font=('Segoe UI', 10, 'bold'),
    relief='flat',
    cursor='hand2',
    padx=20,
    pady=8,
    command=lambda: cancel_download()
)
cancel_btn._pack_kwargs = {"side": "left"}
refresh_action_rows()

# Progress Section
progress_frame = tk.Frame(main_frame, bg=THEME['bg'])
progress_frame.grid(row=3, column=0, sticky="ew", pady=(0, 20))
progress_frame.grid_columnconfigure(0, weight=1)

site_progress_title = tk.Label(
    progress_frame,
    text="Site / Streaming Download Progress",
    font=('Segoe UI', 10, 'bold'),
    bg=THEME['bg'],
    fg=THEME['fg']
)
site_progress_title._grid_kwargs = {"row": 0, "column": 0, "sticky": "w"}
site_progress_title.grid(**site_progress_title._grid_kwargs)

progress_label = tk.Label(
    progress_frame,
    text="Ready to download",
    font=('Segoe UI', 10),
    bg=THEME['bg'],
    fg=THEME['fg']
)
progress_label._grid_kwargs = {"row": 1, "column": 0, "sticky": "w", "pady": (4, 5)}
progress_label.grid(**progress_label._grid_kwargs)

progress = ttk.Progressbar(
    progress_frame,
    style="Modern.Horizontal.TProgressbar",
    orient="horizontal",
    length=500,
    mode="determinate"
)
progress._grid_kwargs = {"row": 2, "column": 0, "sticky": "ew"}
progress.grid(**progress._grid_kwargs)

direct_progress_title = tk.Label(
    progress_frame,
    text="Download List Activity",
    font=('Segoe UI', 10, 'bold'),
    bg=THEME['bg'],
    fg=THEME['fg']
)
direct_progress_title._grid_kwargs = {"row": 3, "column": 0, "sticky": "w", "pady": (14, 0)}
direct_progress_title.grid(**direct_progress_title._grid_kwargs)

direct_progress_label = tk.Label(
    progress_frame,
    text="Download list idle",
    font=('Segoe UI', 10),
    bg=THEME['bg'],
    fg=THEME['fg']
)
direct_progress_label._grid_kwargs = {"row": 4, "column": 0, "sticky": "w", "pady": (4, 5)}
direct_progress_label.grid(**direct_progress_label._grid_kwargs)

direct_progress = ttk.Progressbar(
    progress_frame,
    style="Modern.Horizontal.TProgressbar",
    orient="horizontal",
    length=500,
    mode="determinate"
)
direct_progress._grid_kwargs = {"row": 5, "column": 0, "sticky": "ew"}
direct_progress.grid(**direct_progress._grid_kwargs)

dep_progress_panel = DependencyProgressPanel(
    progress_frame,
    background=THEME["bg"],
    foreground=THEME["fg"],
    muted=THEME["gray"],
    bar_style="Modern.Horizontal.TProgressbar",
    wraplength=500,
    use_ttk=False,
    layout="grid",
    layout_kwargs={"row": 6, "column": 0, "sticky": "ew", "pady": (14, 0)},
)
if _dep_jobs:
    dep_progress_panel.show(title="Downloading or updating", message="Working…", indeterminate=True)

show_progress_section(None)

# Output Display
output_frame = tk.Frame(main_frame, bg=THEME['bg'])
output_frame.grid(row=4, column=0, sticky="nsew", pady=(0, 20))
output_frame.grid_rowconfigure(1, weight=1)
output_frame.grid_columnconfigure(0, weight=1)

output_header = tk.Frame(output_frame, bg=THEME['bg'])
output_header.grid(row=0, column=0, sticky="ew", pady=(0, 5))
output_header.grid_columnconfigure(0, weight=1)

output_label = tk.Label(
    output_header,
    text="Activity Log:",
    font=('Segoe UI', 12, 'bold'),
    bg=THEME['bg'],
    fg=THEME['fg']
)
output_label.grid(row=0, column=0, sticky="w")

clear_logs_btn = tk.Label(
    output_header,
    text="Clear Logs",
    font=('Segoe UI', 10),
    bg=THEME['bg'],
    fg=THEME['primary'],
    cursor='hand2',
)
clear_logs_btn.grid(row=0, column=1, sticky="e")
clear_logs_btn.bind('<Button-1>', lambda _event: clear_activity_log())
clear_logs_btn.bind('<Enter>', lambda _event: clear_logs_btn.config(fg=THEME['secondary']))
clear_logs_btn.bind('<Leave>', lambda _event: clear_logs_btn.config(fg=THEME['primary']))

output_box = tk.Text(
    output_frame,
    height=14,
    font=('Consolas', 10),
    bg=THEME['light_gray'],
    fg=THEME['fg'],
    relief='flat',
    padx=10,
    pady=10
)
output_box.grid(row=1, column=0, sticky="nsew")

# Status Bar
status_frame = tk.Frame(root, bg=THEME['border'], height=30)
status_frame.grid(row=1, column=0, sticky="ew")
status_frame.grid_columnconfigure(0, weight=1)
status_frame.grid_columnconfigure(1, weight=0)

status_label = tk.Label(
    status_frame,
    text="Ready",
    font=('Segoe UI', 9),
    bg=THEME['border'],
    fg=THEME['fg']
)
status_label.grid(row=0, column=0, sticky="w", padx=10)

ansnew_credit_label = tk.Label(
    status_frame,
    text="ANSNEW TECH.",
    font=('Segoe UI', 9, 'bold'),
    bg=THEME['border'],
    fg=THEME['gray'],
    cursor='hand2'
)
ansnew_credit_label.grid(row=0, column=1, sticky="e", padx=10)
ansnew_credit_label.bind('<Enter>', lambda _event: ansnew_credit_label.config(fg=THEME['secondary']))
ansnew_credit_label.bind('<Leave>', lambda _event: ansnew_credit_label.config(fg=THEME['gray']))
ansnew_credit_label.bind('<Button-1>', lambda _event: webbrowser.open("https://inside.ansnew.com"))

# System Tray Icon
def tray_show_window(icon=None, menu_item=None):
    """Restore the main window from the tray (thread-safe via ui_queue)."""
    try:
        ui_queue.put(show_window)
    except Exception as e:
        log(f"Error restoring window from tray: {e}")

def tray_exit_application(icon=None, menu_item=None):
    """Exit the application from the tray (thread-safe via ui_queue)."""
    try:
        ui_queue.put(exit_application)
    except Exception as e:
        log(f"Error exiting from tray: {e}")

def tray_run_ui_action(callback, *args, refresh_menu=False):
    """Run a tray action on the Tk thread (thread-safe via ui_queue)."""
    def _run():
        try:
            callback(*args)
        finally:
            if refresh_menu and tray_icon is not None:
                try:
                    tray_icon.update_menu()
                except Exception as _exc:
                    log_swallowed("media_download.tray_run_ui_action._run", _exc)

    ui_queue.put(_run)

def tray_toggle_auto_start(icon=None, menu_item=None):
    """Toggle auto-start from the tray menu."""
    def _apply():
        auto_start_var.set(not auto_start_var.get())
        toggle_auto_start()

    tray_run_ui_action(_apply, refresh_menu=True)

def tray_set_video_quality(value):
    """Create a tray callback for video quality selection."""
    def _handler(icon=None, menu_item=None):
        def _apply():
            video_quality_var.set(value)
            on_video_quality_change()

        tray_run_ui_action(_apply, refresh_menu=True)
    return _handler

def tray_set_audio_quality(value):
    """Create a tray callback for audio quality selection."""
    def _handler(icon=None, menu_item=None):
        def _apply():
            audio_quality_var.set(value)
            on_audio_quality_change()

        tray_run_ui_action(_apply, refresh_menu=True)
    return _handler

def tray_set_format(value):
    """Create a tray callback for format selection."""
    def _handler(icon=None, menu_item=None):
        def _apply():
            format_var.set(value)
            on_format_change()

        tray_run_ui_action(_apply, refresh_menu=True)
    return _handler

def build_tray_menu():
    """Mirror the main menu actions in the system tray menu."""
    return pystray.Menu(
        item('Show', tray_show_window, default=True),
        item('File', pystray.Menu(
            item('Open Folder', lambda icon=None, menu_item=None: tray_run_ui_action(open_download_folder)),
            item('Choose Folder', lambda icon=None, menu_item=None: tray_run_ui_action(choose_download_folder)),
        )),
        item('Settings', pystray.Menu(
            item('Preferences...', lambda icon=None, menu_item=None: tray_run_ui_action(open_settings_window)),
            item('FFmpeg...', lambda icon=None, menu_item=None: tray_run_ui_action(open_ffmpeg_settings)),
            item('Restore Default Settings', lambda icon=None, menu_item=None: tray_run_ui_action(restore_default_settings)),
        )),
        item('Tools', pystray.Menu(
            item('Video Converter', lambda icon=None, menu_item=None: tray_run_ui_action(open_converter)),
            item('Audio Converter', lambda icon=None, menu_item=None: tray_run_ui_action(open_audio_converter)),
            item('Image Converter', lambda icon=None, menu_item=None: tray_run_ui_action(open_image_converter)),
            item('Data Recovery', lambda icon=None, menu_item=None: tray_run_ui_action(open_data_recovery)),
            item('Migrate PDF', lambda icon=None, menu_item=None: tray_run_ui_action(open_pdf_migrator)),
            item('Screen OCR', lambda icon=None, menu_item=None: tray_run_ui_action(open_screen_ocr)),
            item('YScreenshot', lambda icon=None, menu_item=None: tray_run_ui_action(open_screenshot_studio)),
            item('YScreenRecorder', lambda icon=None, menu_item=None: tray_run_ui_action(open_yscreenrecorder)),
            item('Anika', lambda icon=None, menu_item=None: tray_run_ui_action(open_anika)),
            item('LingoLearn', lambda icon=None, menu_item=None: tray_run_ui_action(open_lingolearn)),
        )),
        item('Help', pystray.Menu(
            item('About Us', lambda icon=None, menu_item=None: tray_run_ui_action(show_about_window)),
            item('About Me', lambda icon=None, menu_item=None: tray_run_ui_action(show_about_me_window)),
            item('Check for Updates', lambda icon=None, menu_item=None: tray_run_ui_action(force_check_updates)),
            item('Report Issue', lambda icon=None, menu_item=None: tray_run_ui_action(lambda: webbrowser.open("https://github.com/needyamin/media-downloader/issues"))),
        )),
        item('Exit', tray_exit_application),
    )

def create_tray_icon():
    global tray_icon, tray_thread
    if tray_icon is not None and tray_thread is not None and tray_thread.is_alive():
        return
    try:
        if ICON_PATH is not None and Path(ICON_PATH).exists():
            icon_image = Image.open(ICON_PATH).convert("RGBA").resize((64, 64), Image.Resampling.LANCZOS)
        else:
            # Create a simple icon if the file doesn't exist
            icon_image = Image.new('RGBA', (64, 64), THEME['primary'])

        tray_icon = pystray.Icon(
            "media_downloader",
            icon_image,
            "Media Downloader",
            build_tray_menu()
        )

        def _run_tray():
            try:
                tray_icon.run(setup=lambda icon: setattr(icon, "visible", True))
            except Exception as exc:
                log_swallowed("tray.run", exc)

        # Run the tray icon in a separate thread
        tray_thread = threading.Thread(target=_run_tray, name="tray-icon", daemon=True)
        tray_thread.start()
    except Exception as e:
        log_swallowed("tray.create", e)
        log(f"Error creating tray icon: {e}")

def _ensure_lingolearn_background_state():
    """Keep LingoLearn's background listener aligned with user settings (GUI or tray)."""
    try:
        from desktop_tools.app.ui.lingolearn_app import ensure_lingolearn_background

        ensure_lingolearn_background(parent=root)
    except Exception as _exc:
        log_swallowed("media_download._ensure_lingolearn_background_state", _exc)


def close_hub_owned_windows(*, stop_background_services=False):
    """Close auxiliary windows owned by the main hub.

    When ``stop_background_services`` is False (hiding to system tray), only
    visible LingoLearn panels are closed so its background phonetics listener
    remains active unless disabled in Settings.
    """
    close_download_list_window()
    close_about_window()
    close_about_me_window()
    try:
        if stop_background_services:
            from desktop_tools.app.ui.lingolearn_app import shutdown_lingolearn
            shutdown_lingolearn()
        else:
            from desktop_tools.app.ui.lingolearn_app import close_lingolearn_windows
            close_lingolearn_windows()
            _ensure_lingolearn_background_state()
    except Exception as _exc:
        log_swallowed("media_download.close_hub_owned_windows", _exc)
    try:
        if debug_update_window is not None and debug_update_window.winfo_exists():
            close_debug_update_window()
    except Exception as _exc:
        log_swallowed("media_download.close_hub_owned_windows", _exc)
    try:
        if error_dialog_window is not None and error_dialog_window.winfo_exists():
            close_error_dialog()
    except Exception as _exc:
        log_swallowed("media_download.close_hub_owned_windows", _exc)


def shutdown_hub_tools(*, stop_background_services=False):
    """Close Anika, tool windows, and hub-owned dialogs."""
    try:
        from desktop_tools.app.hub.tool_lifecycle import close_all_hub_tools

        close_all_hub_tools()
    except Exception as exc:
        log(f"Error closing hub tools: {exc}")
    try:
        close_hub_owned_windows(stop_background_services=stop_background_services)
    except Exception as exc:
        log(f"Error closing hub windows: {exc}")


def exit_application():
    """Fully exit the app after closing child tools and background services."""
    shutdown_hub_tools(stop_background_services=True)
    try:
        root.quit()
    except Exception as exc:
        log(f"Error exiting application: {exc}")

_minimize_hide_job = None
_surface_guardian = None


def _cancel_pending_minimize_hide():
    global _minimize_hide_job
    if _minimize_hide_job is not None:
        try:
            if root.winfo_exists():
                root.after_cancel(_minimize_hide_job)
        except Exception as _exc:
            log_swallowed("media_download._cancel_pending_minimize_hide", _exc)
        _minimize_hide_job = None


def _force_root_repaint(_event=None):
    """Force Windows DWM + Tk to repaint the main window, all children, and menubar cleanly."""
    try:
        from desktop_tools.shared.capture_privacy import force_window_repaint

        force_window_repaint(root)
    except Exception:
        try:
            root.update_idletasks()
        except Exception as _exc:
            log_swallowed("media_download._force_root_repaint", _exc)


def show_window():
    """Show the main window cleanly and guarantee menubar + child widgets paint."""
    try:
        _cancel_pending_minimize_hide()
        pre_surface = inspect_window_surface(root)
        root.deiconify()
        if root.state() != "normal" or pre_surface.get("is_iconic"):
            try:
                root.state("normal")
            except Exception as _exc:
                log_swallowed("media_download.show_window.state_normal", _exc)
        post_surface = inspect_window_surface(root)
        if post_surface.get("offscreen"):
            center_window(root)
        refresh_win32_window_icon(root, ICON_PATH)
        root.lift()
        root.focus_force()
        root.update_idletasks()
        if _surface_guardian is not None:
            _surface_guardian.schedule_repaint((0, 80, 260))
        else:
            root.after_idle(_force_root_repaint)
            root.after(80, _force_root_repaint)
            root.after(260, _force_root_repaint)
        _ensure_lingolearn_background_state()
    except Exception as _exc:
        log_swallowed("media_download.show_window", _exc)


def hide_window():
    """Hide the window to system tray while keeping enabled background services (LingoLearn) active."""
    _cancel_pending_minimize_hide()
    if _surface_guardian is not None:
        _surface_guardian._cancel_repaint_jobs()
    shutdown_hub_tools(stop_background_services=False)
    root.withdraw()
    if tray_icon is None or tray_thread is None or not tray_thread.is_alive():
        create_tray_icon()
    _ensure_lingolearn_background_state()


def on_minimize(event):
    """Handle window minimize event after Windows' minimize animation completes."""
    global _minimize_hide_job
    if event.widget == root and root.state() == 'iconic':
        _cancel_pending_minimize_hide()

        def _finish_minimize():
            global _minimize_hide_job
            _minimize_hide_job = None
            try:
                if root.winfo_exists() and root.state() == 'iconic':
                    hide_window()
            except Exception as _exc:
                log_swallowed("media_download.on_minimize._finish_minimize", _exc)

        # Wait past Windows 11's ~200ms minimize animation so withdrawing does
        # not race DWM's active snapshot animation or Win+D restore.
        _minimize_hide_job = root.after(220, _finish_minimize)


def on_map(event):
    """Ensure the main window repaints cleanly whenever restored from taskbar/tray/DWM."""
    if event.widget == root:
        _cancel_pending_minimize_hide()
        if _surface_guardian is not None:
            _surface_guardian.schedule_repaint((0, 80, 260))
        else:
            root.after_idle(_force_root_repaint)
            root.after(80, _force_root_repaint)

def on_close():
    """Handle window close event."""
    hide_window()

# Bind minimize, map, and close events
root.protocol('WM_DELETE_WINDOW', on_close)
root.bind('<Unmap>', on_minimize)  # Handle minimize button click
root.bind('<Map>', on_map)         # Repaint cleanly on restore
root.bind_all('<Control-Shift-V>', trigger_converter)
root.bind_all('<Control-Shift-Y>', trigger_screenshot_studio)
root.bind_all('<Control-Shift-R>', trigger_yscreenrecorder)
root.bind_all('<Control-Shift-A>', trigger_anika)

# Tray icon and screenshot hotkey start inside if __name__ == "__main__" (see below).

# Update progress function to show percentage in status
def update_progress(percent, message=None):
    """Update the progress bar and label (thread-safe)."""
    if threading.current_thread() is not threading.main_thread():
        if "ui_queue" in globals():
            ui_queue.put(lambda p=percent, m=message: update_progress(p, m))
        return
    try:
        if message == "Ready to download" and not is_site_download_running():
            show_progress_section(None)
        else:
            show_progress_section("site")
        progress['value'] = percent
        if message:
            progress_label.config(text=message)
            status_label.config(text=message)
    except Exception as e:
        log(f"Error updating progress: {str(e)}")

def update_direct_progress(percent, message=None):
    """Update the direct-download progress bar and label."""
    try:
        if message == "Download list idle" and not is_direct_download_active():
            show_progress_section(None)
        else:
            show_progress_section("direct")
        direct_progress['value'] = percent
        if message:
            direct_progress_label.config(text=message)
            status_label.config(text=message)
    except Exception as e:
        log(f"Error updating direct progress: {str(e)}")

def process_queue():
    """Process the UI update queue safely so an exception never stalls the Tk loop."""
    try:
        processed = 0
        while processed < 60 and not ui_queue.empty():
            try:
                task = ui_queue.get_nowait()
            except queue.Empty:
                break
            try:
                task()
            except Exception as exc:
                debug_print("UI queue task error:", exc)
            processed += 1
    finally:
        try:
            if root.winfo_exists():
                root.after(min(UI_QUEUE_POLL_MS, 60), process_queue)
        except Exception as _exc:
            log_swallowed("media_download.process_queue", _exc)

def create_loading_icon():
    """Create a loading GIF animation."""
    global loading_gif
    try:
        # Create a simple loading animation
        frames = []
        for i in range(8):
            img = Image.new('RGBA', (16, 16), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            angle = i * 45
            draw.pieslice([0, 0, 16, 16], angle, angle + 180, fill=THEME['primary'])
            frames.append(img)
        
        # Save frames to memory
        output = io.BytesIO()
        frames[0].save(output, format='GIF', save_all=True, append_images=frames[1:], 
                      duration=100, loop=0, transparency=0)
        loading_gif = Image.open(output)
        return loading_gif
    except Exception as exc:
        log_swallowed("ui.create_loading_icon", exc)
        return None

def update_loading_animation():
    """Update the loading animation."""
    if loading_gif and loading_label:
        try:
            frame = next(loading_gif.iter_frames())
            photo = ImageTk.PhotoImage(frame)
            loading_label.configure(image=photo)
            loading_label.image = photo
            root.after(100, update_loading_animation)
        except Exception as exc:
            log_swallowed("ui.update_loading_animation", exc)

# Add global variable for download cancellation and yt-dlp instance
download_cancelled = False
cancel_event = threading.Event()
ydl_instance = None
current_download_thread = None
direct_download_manager = None
download_list_window = None
download_list_tree = None
download_list_details_var = None
download_list_resume_btn = None
download_list_pause_btn = None
download_list_cancel_btn = None
download_list_replace_btn = None
download_list_open_file_btn = None
download_list_open_folder_btn = None
download_list_delete_btn = None

initialize_direct_download_manager()
handle_direct_download_manager_change()

def cancel_download():
    """Cancel the current download."""
    global download_cancelled

    manager = initialize_direct_download_manager()
    active_record = get_active_direct_record()
    if active_record is not None and direct_download_state() in {"probing", "downloading", "paused"}:
        manager.cancel_record(active_record.id)
        update_direct_progress(direct_progress['value'], "Cancelling direct download...")
        return

    download_cancelled = True
    cancel_event.set()
    
    try:
        if 'cancel_btn' in globals():
            cancel_btn.config(state='disabled')

        ui_queue.put(lambda: update_progress(0, "Cancelling download..."))
        log("Cancellation requested by user")
        
        # Ensure window stays visible after cancellation
        show_window()
    except Exception as e:
        log(f"Error during cancellation: {str(e)}")

def _show_messagebox_error_threadsafe(title, message):
    """Show a Tk error messagebox safely from either main or worker threads."""
    if threading.current_thread() is threading.main_thread():
        messagebox.showerror(title, message)
    elif "ui_queue" in globals():
        ui_queue.put(lambda t=title, m=message: messagebox.showerror(t, m))


def download_media(is_audio, url=None, download_options=None):
    """Download media from the provided URL."""
    global ffmpeg_path, download_cancelled, ydl_instance
    download_cancelled = False  # Reset cancellation flag
    cancel_event.clear()
    ydl_instance = None  # Reset yt-dlp instance
    opts_snapshot = dict(download_options or {})
    
    try:
        update_progress(0, "Starting download...")  # Initialize progress bar
        
        # Verify output directories exist
        if not verify_output_directories():
            _show_messagebox_error_threadsafe(
                "Error",
                "Failed to create output directories. Check permissions and disk space.",
            )
            hide_loading()
            update_progress(0, "Ready to download")
            return

        # Preflight disk-space check (500 MB minimum headroom before starting yt-dlp)
        try:
            check_disk_space_for_download(downloads_path, expected_bytes=0)
        except DirectDownloadError as space_exc:
            log(f"Download aborted: {space_exc}")
            _show_messagebox_error_threadsafe("Insufficient Disk Space", str(space_exc))
            hide_loading()
            update_progress(0, "Ready to download")
            return
            
        # Verify FFmpeg is available
        if not ffmpeg_path or not os.path.exists(ffmpeg_path):
            log("FFmpeg not found. Attempting to download...")
            ffmpeg_path = download_ffmpeg()
            if not ffmpeg_path or not os.path.exists(ffmpeg_path):
                _show_messagebox_error_threadsafe(
                    "FFmpeg Required",
                    "FFmpeg is required but could not be installed automatically.\n\n"
                    + get_ffmpeg_install_help(),
                )
                hide_loading()
                update_progress(0, "Ready to download")
                return
        
        # Get current quality settings (prefer main-thread snapshot when running on worker thread)
        current_video_quality = opts_snapshot.get("video_quality") or (
            video_quality_var.get()
            if threading.current_thread() is threading.main_thread() and 'video_quality_var' in globals()
            else quality_settings['video_quality']
        )
        current_audio_quality = opts_snapshot.get("audio_quality") or (
            audio_quality_var.get()
            if threading.current_thread() is threading.main_thread() and 'audio_quality_var' in globals()
            else quality_settings['audio_quality']
        )
        current_format = opts_snapshot.get("format") or (
            format_var.get()
            if threading.current_thread() is threading.main_thread() and 'format_var' in globals()
            else quality_settings['format']
        )
        
        # Update quality settings dictionary
        quality_settings['video_quality'] = current_video_quality
        quality_settings['audio_quality'] = current_audio_quality
        quality_settings['format'] = current_format
        
        url = str(url or "").strip()
        if not url and threading.current_thread() is threading.main_thread():
            url = url_entry.get().strip()
        if not url:
            show_url_validation_dialog_threadsafe("")
            hide_loading()
            update_progress(0, "Ready to download")
            return

        # Check if URL is a playlist
        if "is_playlist" in opts_snapshot:
            is_playlist = bool(opts_snapshot["is_playlist"])
        else:
            is_playlist = (
                'playlist' in url.lower()
                or 'list=' in url.lower()
                or '/sets/' in url.lower()
            )
            if (
                is_playlist
                and threading.current_thread() is threading.main_thread()
                and not download_playlist.get()
            ):
                if not messagebox.askyesno(
                    "Playlist Detected",
                    "This appears to be a playlist URL. Would you like to download the entire playlist?\n\n"
                    "If not, only the first video will be downloaded.",
                ):
                    is_playlist = False
        if is_youtube_url(url) and not is_playlist:
            normalized_url = strip_youtube_playlist_context(url)
            if normalized_url != url:
                log("Removed YouTube playlist context and kept only the selected video.")
                url = normalized_url

        if "max_files" in opts_snapshot:
            max_files = int(sanitize_max_files(opts_snapshot["max_files"]))
        else:
            raw_max = max_files_entry.get() if threading.current_thread() is threading.main_thread() else app_settings.get('max_files', '100')
            max_files = int(sanitize_max_files(raw_max or '100'))

        # Set the appropriate output directory
        if is_playlist:
            output_path = playlist_output_dir
            output_template = str(playlist_output_dir / '%(playlist_index)s_%(title)s.%(ext)s')
        elif is_audio:
            output_path = audio_output_dir
            output_template = str(audio_output_dir / '%(title)s.%(ext)s')
        else:
            output_path = video_output_dir
            output_template = str(video_output_dir / '%(title)s.%(ext)s')

        log(f"Save folder: {output_path}")
        existing_output_files = snapshot_directory_files(output_path)

        # Validate URL
        if not url.startswith(('http://', 'https://')):
            log(f"URL validation failed: {url}")
            show_url_validation_dialog_threadsafe(url)
            hide_loading()
            update_progress(0, "Ready to download")
            return

        blocked_domain = get_disabled_domain_match(url)
        if blocked_domain:
            log(f"Blocked domain: {blocked_domain}")
            show_error_dialog(
                "Download Blocked",
                "This domain is disabled in the application settings.",
                details=f"Blocked domain match: {blocked_domain}\nURL: {url}",
                suggestion=(
                    "Remove the domain from app_flags.json -> disabled_domains if you want to allow downloads from it again."
                ),
            )
            hide_loading()
            update_progress(0, "Ready to download")
            return

        # Configure format and quality settings for highest quality
        if is_audio:
            format_code = 'bestaudio/best'
            log(f"Starting audio download ({current_audio_quality} kbps).")
            debug_log(f"Audio format code: {format_code}")
        else:
            # Updated format selection for highest quality
            if current_video_quality == 'best':
                format_code = 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo+bestaudio/best'
            else:
                format_code = f'bestvideo[height<={current_video_quality}][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<={current_video_quality}]+bestaudio/best[height<={current_video_quality}]'
            
            log(f"Starting video download ({current_video_quality}, {current_format}).")
            debug_log(f"Video format code: {format_code}")

        ydl_opts = {
            'format': format_code,
            'progress_hooks': [create_progress_hook()],
            'restrictfilenames': True,
            'windowsfilenames': True,
            'quiet': False,
            'no_warnings': False,
            'nocheckcertificate': True,  # Avoid certificate issues
            'nooverwrites': True,
            # Keep ignoreerrors=False for single videos and during info extraction
            # so yt-dlp raises the real DownloadError (allowing cookie/client
            # fallbacks and meaningful error messages instead of silently failing).
            'ignoreerrors': False,
            'continuedl': True,
            'ffmpeg_location': ffmpeg_path,
            'merge_output_format': current_format,
            'verbose': DEBUG_MODE,
            'outtmpl': output_template,
            'playlist_items': f'1-{max_files}' if is_playlist else None,
            'noplaylist': not is_playlist,
            'source_address': None,
            'socket_timeout': 30,
            'retries': 10,
            'extractor_retries': 10,
        }

        if is_youtube_url(url):
            js_runtimes = get_available_ytdlp_js_runtimes()
            if js_runtimes:
                ydl_opts['js_runtimes'] = js_runtimes
                ydl_opts['remote_components'] = ['ejs:github']
                debug_log(f"Using yt-dlp JS runtimes: {', '.join(js_runtimes.keys())}")
        
        # Configure postprocessor based on download type and quality settings
        if is_audio:
            ydl_opts['postprocessors'] = [{
                'key': 'FFmpegExtractAudio',
                'preferredcodec': 'mp3',
                'preferredquality': current_audio_quality,
            }]
        else:
            # For video downloads, add postprocessor to ensure best quality
            ydl_opts['postprocessors'] = [{
                'key': 'FFmpegVideoConvertor',
                'preferedformat': current_format,
            }]

        ydl_instance = yt_dlp.YoutubeDL(ydl_opts)
        try:
            debug_log("Extracting video information.")
            try:
                info = ydl_instance.extract_info(url, download=False)
                if not info:
                    raise Exception("Failed to extract video information")
            except Exception as extract_error:
                retry_ydl, retry_info, retry_error = try_extract_info_with_youtube_fallbacks(url, ydl_opts, extract_error)
                if retry_ydl is not None and retry_info is not None:
                    ydl_instance = retry_ydl
                    info = retry_info
                    # Keep the working cookie source in ydl_opts for any fallback download too
                    if getattr(retry_ydl, "params", None) and retry_ydl.params.get("cookiesfrombrowser"):
                        ydl_opts["cookiesfrombrowser"] = retry_ydl.params["cookiesfrombrowser"]
                else:
                    extract_error = retry_error or extract_error
                    debug_log(f"Error extracting info: {str(extract_error)}")
                    details = normalize_error_details(
                        extract_error,
                        remove_prefix="Failed to extract video information"
                    )
                    suggestion = (
                        "Try checking the URL, waiting a bit, or switching to another public video link. "
                        "If the site changed recently, yt-dlp may also need an update."
                    )
                    if is_youtube_bot_or_login_error(extract_error):
                        browser_sources = get_available_browser_cookie_sources()
                        browser_hint = ", ".join(browser_sources) if browser_sources else "a signed-in supported browser"
                        if is_youtube_url(url):
                            suggestion = (
                                "YouTube is asking for a sign-in or anti-bot confirmation. "
                                f"Make sure you are signed in to YouTube in {browser_hint} (Firefox works best on Windows), then try again."
                            )
                        else:
                            suggestion = (
                                "This site requires sign-in cookies or anti-bot verification. "
                                f"Make sure you are signed in on this site in {browser_hint} (Firefox works best on Windows), then try again."
                            )
                    show_error_dialog(
                        "Could Not Read Media Info",
                        "We couldn't extract media information from this link.",
                        details=details or "The site may be unsupported, temporarily blocked, or the link may be invalid.",
                        suggestion=suggestion,
                    )
                    hide_loading()
                    update_progress(0, "Ready to download")
                    return
            
            debug_log(f"Download options: {ydl_opts}")
            
            if is_playlist and 'entries' in info:
                log(f"Playlist: {info.get('title', 'Untitled')}")
                entries_count = len(list(info.get('entries', [])))
                log(f"Items found: {entries_count}. Downloading up to {max_files}.")
                # Allow skipping individual unavailable items inside multi-video playlists
                ydl_opts['ignoreerrors'] = True
                ydl_instance = yt_dlp.YoutubeDL(ydl_opts)
            else:
                log(f"Title: {info.get('title', 'Untitled')}")

            debug_log(f"Starting download URL: {url}")
            debug_log(f"Using quality settings: Video={current_video_quality}, Audio={current_audio_quality}kbps, Format={current_format}")
            
            if download_cancelled:
                return
            if cancel_event.is_set():
                raise yt_dlp.utils.DownloadError("Download cancelled by user")
                
            # Start the actual download
            debug_log("Starting download process.")
            try:
                print("\n=== DOWNLOAD PROCESS STARTING ===")
                print(f"URL: {url}")
                print(f"Output path: {output_path}")
                print(f"Format: {format_code}")
                print(f"Is audio only: {is_audio}")
                print(f"Is playlist: {is_playlist}")
                print(f"FFmpeg path: {ffmpeg_path}")
                print(f"Output template: {output_template}")
                
                # Check that output directory exists and is writable
                print("Checking output directory...")
                if not output_path.exists():
                    print(f"Creating output directory: {output_path}")
                    output_path.mkdir(parents=True, exist_ok=True)
                
                # Test write access to output directory
                try:
                    resolved_dir = Path(output_path).resolve()
                    test_file = (resolved_dir / "test_write.tmp").resolve()
                    if ".." in test_file.parts or resolved_dir not in test_file.parents:
                        raise ValueError("Write test path escaped the output folder")
                    test_file.write_text("test", encoding="utf-8")
                    test_file.unlink()
                    print("Output directory is writable")
                except Exception as e:
                    print(f"Warning: Output directory may not be writable: {e}")
                
                print("Starting yt-dlp download...")
                download_retcode = 0
                try:
                    # First attempt - use the configured options
                    download_retcode = ydl_instance.download([url])
                    print("yt-dlp download function completed")
                except Exception as primary_error:
                    if download_cancelled or cancel_event.is_set():
                        raise
                    # If the primary method failed, try a fallback with simpler options
                    print("\n=== PRIMARY DOWNLOAD FAILED, TRYING FALLBACK ===")
                    print(f"Primary error: {str(primary_error)}")
                    
                    # Create simpler fallback options (preserving ffmpeg, cookies, and JS runtimes)
                    fallback_opts = {
                        'format': 'bv*+ba/b' if not is_audio else 'ba/b',
                        'outtmpl': output_template,
                        'restrictfilenames': True,
                        'windowsfilenames': True,
                        'nocheckcertificate': True,
                        'ignoreerrors': bool(is_playlist),
                        'playlist_items': f'1-{max_files}' if is_playlist else None,
                        'noplaylist': not is_playlist,
                        'ffmpeg_location': ffmpeg_path,
                        'merge_output_format': current_format,
                        'no_warnings': False,
                        'quiet': False,
                        'verbose': DEBUG_MODE,
                        'progress_hooks': [create_progress_hook()],
                    }
                    if ydl_opts.get('cookiesfrombrowser'):
                        fallback_opts['cookiesfrombrowser'] = ydl_opts['cookiesfrombrowser']
                    if ydl_opts.get('js_runtimes'):
                        fallback_opts['js_runtimes'] = ydl_opts['js_runtimes']
                    if ydl_opts.get('remote_components'):
                        fallback_opts['remote_components'] = ydl_opts['remote_components']
                    if ydl_opts.get('extractor_args'):
                        fallback_opts['extractor_args'] = ydl_opts['extractor_args']
                    
                    if is_audio:
                        fallback_opts['postprocessors'] = [{
                            'key': 'FFmpegExtractAudio',
                            'preferredcodec': 'mp3',
                            'preferredquality': current_audio_quality,
                        }]
                        
                    print(f"Trying fallback with simplified options: {fallback_opts}")
                    fallback_ydl = yt_dlp.YoutubeDL(fallback_opts)
                    download_retcode = fallback_ydl.download([url])
                    print("Fallback download completed")
                
            except yt_dlp.utils.DownloadError as download_error:
                error_str = str(download_error)
                print("\n=== DOWNLOAD ERROR DETAILS ===")
                print(f"Error: {error_str}")
                print(f"Error type: {type(download_error).__name__}")
                
                # Detailed error diagnosis
                if "ffmpeg" in error_str.lower():
                    print("This appears to be an FFmpeg error")
                    debug_log(f"FFmpeg error: {error_str}")
                    show_error_dialog(
                        "FFmpeg Error",
                        "There was a problem while processing media with FFmpeg.",
                        details=normalize_error_details(error_str, remove_prefix="Error with FFmpeg"),
                        suggestion="Please check that FFmpeg is installed correctly, then try again."
                    )
                elif "HTTP Error 429" in error_str:
                    print("This appears to be a rate limit error")
                    debug_log(f"Rate limit error: {error_str}")
                    show_error_dialog(
                        "Rate Limit Error",
                        "The website is temporarily limiting requests from your network.",
                        details=error_str,
                        suggestion="Please wait a while and try again later."
                    )
                elif "postprocessor" in error_str.lower():
                    print("This appears to be a postprocessor error")
                    debug_log(f"Postprocessor error: {error_str}")
                    show_error_dialog(
                        "Processing Error",
                        "The download finished, but the media could not be converted or processed correctly.",
                        details=normalize_error_details(error_str, remove_prefix="Error processing the video"),
                        suggestion="Try downloading without conversion or switch to another output format."
                    )
                elif "copyright" in error_str.lower() or "not available" in error_str.lower():
                    print("This appears to be a content availability error")
                    debug_log(f"Content availability error: {error_str}")
                    show_error_dialog(
                        "Content Not Available",
                        "This media does not appear to be available for download right now.",
                        details=normalize_error_details(error_str, remove_prefix="This content may not be available"),
                        suggestion="The content may be private, geo-restricted, removed, or otherwise unavailable."
                    )
                elif "network" in error_str.lower() or "connection" in error_str.lower():
                    print("This appears to be a network error")
                    debug_log(f"Network error: {error_str}")
                    show_error_dialog(
                        "Network Error",
                        "A network problem interrupted the download.",
                        details=normalize_error_details(error_str, remove_prefix="Network connection issue"),
                        suggestion="Check your internet connection and try again."
                    )
                elif "cancelled by user" in error_str.lower():
                    log("Download cancelled by user")
                    ui_queue.put(lambda: update_progress(0, "Download cancelled"))
                else:
                    print("This is an unclassified error")
                    debug_log(f"Download error: {error_str}")
                    show_error_dialog(
                        "Download Error",
                        "The media could not be downloaded.",
                        details=error_str,
                        suggestion="Please review the error details and try again with another link or format."
                    )
                
                hide_loading()
                update_progress(0, "Ready to download")
                return
            except Exception as e:
                debug_log(f"Unexpected download error: {str(e)}")
                show_error_dialog(
                    "Unexpected Error",
                    "Something unexpected happened while starting the download.",
                    details=str(e),
                    suggestion="Please try again. If the problem keeps happening, copy the details and report the issue."
                )
                hide_loading()
                update_progress(0, "Ready to download")
                return
            finally:
                ydl_instance = None

            if download_cancelled:
                log("Download cancelled")
                return

            new_downloaded_files = [
                p for p in (snapshot_directory_files(output_path) - existing_output_files)
                if p.suffix.lower() not in {'.part', '.ytdl', '.temp'}
            ]
            if download_retcode and not new_downloaded_files:
                log("Download finished with errors and no new files were saved.")
                show_error_dialog(
                    "Download Incomplete",
                    "No media files could be downloaded from this link.",
                    details=f"yt-dlp returned status code {download_retcode} with no saved output files.",
                    suggestion="Check that the items are public and available, or try another link.",
                )
                hide_loading()
                update_progress(0, "Ready to download")
                return

            renamed_files = rename_blank_downloaded_files(output_path, existing_output_files)
            for original_path, new_path in renamed_files:
                log(f"Renamed blank filename: {original_path.name} -> {new_path.name}")

            # Success! Open the appropriate folder
            if is_playlist:
                log("Playlist download completed.")
                log(f"Saved to: {playlist_output_dir}")
                
                # Ensure the folder exists and open it
                if playlist_output_dir.exists():
                    try:
                        # Convert to string and normalize path
                        folder_path = str(playlist_output_dir.resolve())
                        debug_log(f"Opening folder: {folder_path}")
                        open_path_in_file_manager(folder_path)
                    except Exception as e:
                        log(f"Error opening folder: {str(e)}")
            else:
                log("Download completed.")
                log(f"Saved to: {output_path}")
                # Open the output folder
                try:
                    folder_path = str(output_path.resolve())
                    open_path_in_file_manager(folder_path)
                except Exception as e:
                    log(f"Error opening folder: {str(e)}")

        except yt_dlp.utils.DownloadError as e:
            # This block will only be reached for errors not caught in the inner try block
            if not download_cancelled:  # Only show error if not cancelled
                err_msg = str(e)
                log(f"Uncaught download error: {err_msg}")
                ui_queue.put(lambda m=err_msg: messagebox.showerror("Download Error", f"Download failed: {m}"))
        except Exception as e:
            if not download_cancelled:  # Only show error if not cancelled
                err_msg = str(e)
                log(f"Unexpected error: {err_msg}")
                ui_queue.put(lambda m=err_msg: messagebox.showerror("Error", f"An unexpected error occurred: {m}"))
        finally:
            ydl_instance = None

    except Exception as e:
        if not download_cancelled:  # Only show error if not cancelled
            err_msg = str(e)
            ui_queue.put(lambda m=err_msg: messagebox.showerror("Error", f"Error occurred:\n{m}"))
    finally:
        ui_queue.put(hide_loading)  # Hide loading animation on Tk thread
        if not download_cancelled:
            ui_queue.put(lambda: enable_buttons())
            ui_queue.put(lambda: update_progress(0, "Ready to download"))
        else:
            ui_queue.put(lambda: update_progress(0, "Download cancelled"))
        # Ensure window stays visible after download (on Tk main thread)
        ui_queue.put(show_window)

# Clipboard Monitoring Functions
def is_supported_url(url):
    try:
        return validators.url(url) and not get_disabled_domain_match(url)
    except Exception:
        return False

def remember_clipboard_url(url):
    """Remember only the single most recently copied URL in memory."""
    if not url:
        return

    recent_clipboard_urls.clear()
    recent_clipboard_urls.append(url)


def snapshot_directory_files(directory):
    """Capture the current files in a directory tree."""
    try:
        return {
            file_path.resolve()
            for file_path in Path(directory).rglob('*')
            if file_path.is_file()
        }
    except Exception:
        return set()


def is_blank_like_download_name(file_path):
    """Detect files whose saved title became effectively blank."""
    name = Path(file_path).name.strip()
    if not name:
        return True

    stem = Path(file_path).stem.strip()
    normalized = re.sub(r'[_\-\s\.\(\)\[\]]+', '', stem)
    return not normalized


def build_timestamp_fallback_path(file_path):
    """Create a unique timestamp-based fallback filename."""
    file_path = Path(file_path)
    suffix = file_path.suffix or ''
    timestamp_base = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    candidate = file_path.with_name(f"{timestamp_base}{suffix}")
    counter = 1

    while candidate.exists():
        candidate = file_path.with_name(f"{timestamp_base}_{counter}{suffix}")
        counter += 1

    return candidate


def rename_blank_downloaded_files(output_directory, previous_files):
    """Rename blank-like downloaded filenames to a timestamp."""
    renamed_files = []
    try:
        current_files = snapshot_directory_files(output_directory)
        new_files = sorted(current_files - previous_files, key=lambda path: path.stat().st_mtime)

        for file_path in new_files:
            if file_path.suffix.lower() in {'.part', '.ytdl', '.temp'}:
                continue
            if not is_blank_like_download_name(file_path):
                continue

            fallback_path = build_timestamp_fallback_path(file_path)
            file_path.rename(fallback_path)
            renamed_files.append((file_path, fallback_path))
    except Exception as rename_error:
        log(f"Filename fallback rename error: {rename_error}")

    return renamed_files

MAX_CLIPBOARD_URL_LENGTH = 2048


def _clipboard_fingerprint(text):
    """Return a tiny fixed-size fingerprint so raw clipboard text is never retained in RAM."""
    raw = text.encode("utf-8", errors="ignore")
    return (len(raw), hashlib.sha256(raw).digest())


_last_clipboard_seq_num = None


def check_clipboard():
    global last_clipboard_fingerprint, _last_clipboard_seq_num
    try:
        # On Windows, check the lock-free clipboard sequence number first so we NEVER
        # open/lock the clipboard or block the Tk main thread when nothing changed.
        clipboard_changed = True
        if IS_WINDOWS:
            try:
                seq = int(ctypes.windll.user32.GetClipboardSequenceNumber())
                if _last_clipboard_seq_num is not None and seq == _last_clipboard_seq_num:
                    clipboard_changed = False
                else:
                    _last_clipboard_seq_num = seq
            except Exception as _exc:
                log_swallowed("media_download.check_clipboard", _exc)

        clipboard_content = ""
        if clipboard_changed:
            raw_clip = pyperclip.paste()
            if isinstance(raw_clip, str):
                clipboard_content = raw_clip.strip()

        if clipboard_content:
            fingerprint = _clipboard_fingerprint(clipboard_content)
            if fingerprint != last_clipboard_fingerprint:
                last_clipboard_fingerprint = fingerprint

                # Ignore oversized text blobs or multi-line copies immediately
                if (
                    len(clipboard_content) <= MAX_CLIPBOARD_URL_LENGTH
                    and "\n" not in clipboard_content
                    and "\r" not in clipboard_content
                    and validators.url(clipboard_content)
                ):
                    blocked_domain = get_disabled_domain_match(clipboard_content)
                    if blocked_domain:
                        debug_log(f"Clipboard URL ignored for blocked domain: {blocked_domain}")
                    elif is_supported_url(clipboard_content):
                        remember_clipboard_url(clipboard_content)
                        if (
                            'auto_catch_direct_links_var' in globals()
                            and auto_catch_direct_links_var.get()
                            and is_direct_downloadable_url(clipboard_content)
                        ):
                            prompt_add_url_to_download_list(
                                initial_url=clipboard_content,
                                auto_triggered=True,
                            )
                            debug_log(f"Auto-opened Add Direct Download for copied link: {clipboard_content}")
                        else:
                            url_entry.delete(0, tk.END)
                            url_entry.insert(0, recent_clipboard_urls[-1])
                            url_entry.icursor(tk.END)
                            schedule_url_preview_refresh()
                            debug_log(f"Auto-filled latest clipboard URL: {clipboard_content}")
    except Exception as e:
        debug_print("Clipboard error:", e)

    poll_interval = CLIPBOARD_POLL_MS_ACTIVE
    try:
        if not root.winfo_viewable() or root.state() == 'iconic':
            poll_interval = CLIPBOARD_POLL_MS_BACKGROUND
    except Exception:
        poll_interval = CLIPBOARD_POLL_MS_BACKGROUND

    root.after(poll_interval, check_clipboard)

# Start clipboard monitoring
check_clipboard()

# Start queue processing
root.after(UI_QUEUE_POLL_MS, process_queue)
root.after_idle(lambda: center_window(root))

# Main loop
if __name__ == "__main__":
    # Single-instance ownership is decided before the Tk root is created
    # (see _acquire_single_instance_or_focus above the root = tk.Tk() call).
    try:
        # Check for updates on startup in the background
        start_app_update_check(user_initiated=False)

        # Keep yt-dlp current (both source and installed .exe builds)
        start_pip_background_sync(user_initiated=False)

        create_tray_icon()
        start_screenshot_hotkey_listener()
        _surface_guardian = WindowSurfaceGuardian(
            root,
            enqueue_ui=ui_queue.put,
            on_desync_heal=show_window,
            enable_system_watcher=IS_WINDOWS,
        )
        _surface_guardian.start()
        try:
            from desktop_tools.app.ui.lingolearn_app import start_lingolearn_background
            start_lingolearn_background(parent=root)
        except Exception as _ll_err:
            debug_print("LingoLearn background listener start failed:", _ll_err)
        
        # Refresh MSIX startup task status off the UI thread so startup never blocks Tk
        if _is_msix_packaged():
            def _refresh_msix_autostart():
                global auto_start_enabled
                enabled = is_auto_start_enabled()
                auto_start_enabled = enabled
                ui_queue.put(lambda val=enabled: auto_start_var.set(val))

            threading.Thread(target=_refresh_msix_autostart, daemon=True).start()

        # Start silently in the system tray when launched automatically at Windows logon
        # (including MSIX desktop:StartupTask activations that pass no CLI flags).
        launched_by_autostart = any(
            arg.lower() in {"--autostart", "--minimized", "-minimized"}
            for arg in sys.argv[1:]
        ) or (_is_msix_packaged() and is_msix_startup_task_launch())
        if launched_by_autostart:
            root.withdraw()
        else:
            # Show inside mainloop() so Tk's Expose/WM_PAINT event pump is already active
            root.after(0, lambda: (center_window(root), show_window()))
        
        root.mainloop()
    except KeyboardInterrupt:
        sys.exit(0)
    finally:
        if _surface_guardian is not None:
            try:
                _surface_guardian.stop()
            except Exception as _exc:
                log_swallowed("media_download.module.surface_guardian_stop", _exc)
            _surface_guardian = None
        shutdown_hub_tools(stop_background_services=True)
        stop_screenshot_hotkey_listener()
        if tray_icon is not None:
            try:
                tray_icon.stop()
            except Exception as _exc:
                log_swallowed("media_download.module", _exc)
        _release_single_instance_handles()
        try:
            if root.winfo_exists():
                root.destroy()
        except Exception as _exc:
            log_swallowed("media_download.module", _exc)
