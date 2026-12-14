"""LingoLearn Phonetics — zero-lag Windows Ctrl + Selected Text Lens popup, IPA, meaning, speech & Google Translate."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import ctypes
from ctypes import wintypes
import json
import math
from pathlib import Path
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import ttk
import urllib.parse
import webbrowser

import pyperclip
import requests

from desktop_tools.shared.resources import apply_window_icon, get_user_data_dir

IS_WINDOWS = sys.platform == "win32"

THEME = {
    "bg": "#F4F6F9",
    "surface": "#FFFFFF",
    "surface_alt": "#F8FAFC",
    "border": "#E2E8F0",
    "primary": "#00897B",
    "primary_dark": "#00695C",
    "primary_soft": "#E0F2F1",
    "accent": "#1E88E5",
    "accent_dark": "#1565C0",
    "accent_soft": "#EFF6FF",
    "fg": "#0F172A",
    "muted": "#64748B",
    "danger": "#E53935",
}

DICT_API_URL = "https://api.dictionaryapi.dev/api/v2/entries/en/{word}"
GTX_TRANSLATE_URL = "https://translate.googleapis.com/translate_a/single"

_SINGLE_WORD_RE = re.compile(r"^[A-Za-z][A-Za-z'\-]{0,44}$")

TARGET_LANGUAGES = (
    ("bn", "Bangla"),
    ("hi", "Hindi"),
    ("ur", "Urdu"),
    ("ar", "Arabic"),
    ("es", "Spanish"),
    ("fr", "French"),
    ("de", "German"),
    ("ja", "Japanese"),
    ("zh-CN", "Chinese"),
)
_LANG_CODE_TO_NAME = dict(TARGET_LANGUAGES)

DEFAULT_SETTINGS = {
    "enabled": True,
    "trigger_key": "Ctrl",
    "auto_speak": True,
    "voice": "",
    "rate": 0,
    "volume": 100,
    "target_lang": "bn",
}


def _settings_path() -> Path:
    return Path(get_user_data_dir()) / "lingolearn_settings.json"


def load_lingolearn_settings() -> dict:
    data = dict(DEFAULT_SETTINGS)
    try:
        path = _settings_path()
        if path.exists():
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                data.update(raw)
    except Exception as _exc:
        log_swallowed("lingolearn_app.load_lingolearn_settings", _exc)
    if data.get("trigger_key") not in ("Ctrl", "Alt", "Shift"):
        data["trigger_key"] = "Ctrl"
    if data.get("target_lang") not in _LANG_CODE_TO_NAME:
        data["target_lang"] = "bn"
    try:
        data["rate"] = max(-5, min(5, int(data.get("rate", 0))))
    except Exception:
        data["rate"] = 0
    try:
        data["volume"] = max(0, min(100, int(data.get("volume", 100))))
    except Exception:
        data["volume"] = 100
    data["enabled"] = bool(data.get("enabled", True))
    data["auto_speak"] = bool(data.get("auto_speak", True))
    data["voice"] = str(data.get("voice") or "")
    return data


def save_lingolearn_settings(settings: dict) -> None:
    try:
        path = _settings_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(settings, indent=2), encoding="utf-8")
    except Exception as _exc:
        log_swallowed("lingolearn_app.save_lingolearn_settings", _exc)


def list_system_voices() -> list[str]:
    """Return descriptions of installed Windows SAPI voices."""
    if not IS_WINDOWS:
        return []
    voices: list[str] = []
    com_inited = False
    try:
        import pythoncom
        import win32com.client

        pythoncom.CoInitialize()
        com_inited = True
        sp = win32com.client.Dispatch("SAPI.SpVoice")
        tokens = sp.GetVoices()
        for idx in range(tokens.Count):
            tok = tokens.Item(idx)
            desc = str(tok.GetDescription() or "").strip()
            if desc:
                voices.append(desc)
        del tokens
        del sp
    except Exception as _exc:
        log_swallowed("lingolearn_app.list_system_voices", _exc)
    finally:
        if com_inited:
            try:
                import pythoncom

                pythoncom.CoUninitialize()
            except Exception as _exc:
                log_swallowed("lingolearn_app.list_system_voices", _exc)
    return voices


# Shared HTTP session (keep-alive connection reuse) & tiny bounded lookup cache
_HTTP_SESSION = requests.Session()
_HTTP_SESSION.headers.update({"User-Agent": "LingoLearn-Desktop/1.0"})
_LOOKUP_CACHE_LOCK = threading.Lock()
_LOOKUP_CACHE: OrderedDict[tuple[str, str], dict] = OrderedDict()
_LOOKUP_CACHE_MAX = 64
_LOOKUP_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="LingoLearnNet")


def build_google_translate_url(text: str, target_lang: str = "bn") -> str:
    """Build a direct Google Translate URL for the given text."""
    encoded = urllib.parse.quote(text.strip(), safe="")
    return f"https://translate.google.com/?sl=auto&tl={target_lang}&text={encoded}&op=translate"


def _fetch_translation(cleaned: str, target_lang: str, timeout: float) -> tuple[str, str]:
    try:
        resp = _HTTP_SESSION.get(
            GTX_TRANSLATE_URL,
            params={"client": "gtx", "sl": "auto", "tl": target_lang, "dt": "t", "q": cleaned},
            timeout=timeout,
        )
        if resp.ok:
            data = resp.json()
            if isinstance(data, list) and data and isinstance(data[0], list):
                translated = "".join(
                    str(seg[0]) for seg in data[0] if isinstance(seg, list) and seg and seg[0]
                ).strip()
                return translated, ""
    except Exception as exc:
        return "", f"Translation lookup failed: {exc}"
    return "", ""


def _fetch_dictionary(word: str, timeout: float) -> tuple[str, str, list[str], str]:
    try:
        dict_resp = _HTTP_SESSION.get(
            DICT_API_URL.format(word=urllib.parse.quote(word.lower())),
            timeout=timeout,
        )
        if dict_resp.ok:
            entries = dict_resp.json()
            if isinstance(entries, list) and entries:
                entry = entries[0]
                ipa = str(entry.get("phonetic") or "").strip()
                if not ipa:
                    for ph in entry.get("phonetics") or []:
                        txt = str(ph.get("text") or "").strip()
                        if txt:
                            ipa = txt
                            break

                defs: list[str] = []
                pos_seen = ""
                example_seen = ""
                for meaning in entry.get("meanings") or []:
                    pos = str(meaning.get("partOfSpeech") or "").strip()
                    if not pos_seen and pos:
                        pos_seen = pos
                    for d_item in meaning.get("definitions") or []:
                        defn = str(d_item.get("definition") or "").strip()
                        if defn:
                            label = f"({pos}) {defn}" if pos and pos != pos_seen else defn
                            defs.append(label)
                        if not example_seen and d_item.get("example"):
                            example_seen = str(d_item["example"]).strip()
                        if len(defs) >= 3:
                            break
                    if len(defs) >= 3:
                        break
                return ipa, pos_seen, defs, example_seen
    except Exception as _exc:
        log_swallowed("lingolearn_app._fetch_dictionary", _exc)
    return "", "", [], ""


def lookup_word_or_phrase(text: str, timeout: float = 5.0, target_lang: str = "bn") -> dict:
    """Fetch IPA phonetics, English definitions, and translated meaning in parallel with LRU caching."""
    cleaned = " ".join(str(text or "").strip().split())
    result = {
        "query": cleaned,
        "ipa": "",
        "bangla": "",
        "target_lang": target_lang,
        "part_of_speech": "",
        "definitions": [],
        "example": "",
        "error": "",
    }
    if not cleaned:
        return result

    cache_key = (target_lang, cleaned.lower())
    with _LOOKUP_CACHE_LOCK:
        cached = _LOOKUP_CACHE.get(cache_key)
        if cached is not None:
            _LOOKUP_CACHE.move_to_end(cache_key)
            return dict(cached)

    is_single_word = bool(_SINGLE_WORD_RE.match(cleaned))
    fut_bn = _LOOKUP_POOL.submit(_fetch_translation, cleaned, target_lang, timeout)
    fut_dict = _LOOKUP_POOL.submit(_fetch_dictionary, cleaned, timeout) if is_single_word else None

    bangla, err = fut_bn.result()
    result["bangla"] = bangla
    result["error"] = err

    if fut_dict is not None:
        ipa, pos, defs, example = fut_dict.result()
        result["ipa"] = ipa
        result["part_of_speech"] = pos
        result["definitions"] = defs
        result["example"] = example

    if result["bangla"] or result["ipa"] or result["definitions"]:
        with _LOOKUP_CACHE_LOCK:
            _LOOKUP_CACHE[cache_key] = dict(result)
            _LOOKUP_CACHE.move_to_end(cache_key)
            while len(_LOOKUP_CACHE) > _LOOKUP_CACHE_MAX:
                _LOOKUP_CACHE.popitem(last=False)

    return result


class SpeechEngine:
    """Persistent single-thread STA Windows SAPI voice with configurable voice, speed, and volume."""

    def __init__(self, voice_name: str = "", rate: int = 0, volume: int = 100):
        self._queue: queue.Queue[str | None] = queue.Queue()
        self._started = False
        self._lock = threading.Lock()
        self._voice_name = str(voice_name or "")
        self._rate = max(-5, min(5, int(rate)))
        self._volume = max(0, min(100, int(volume)))
        self._config_dirty = True

    def configure(self, *, voice_name: str | None = None, rate: int | None = None, volume: int | None = None) -> None:
        with self._lock:
            if voice_name is not None:
                self._voice_name = str(voice_name)
            if rate is not None:
                self._rate = max(-5, min(5, int(rate)))
            if volume is not None:
                self._volume = max(0, min(100, int(volume)))
            self._config_dirty = True

    def _ensure_started(self) -> None:
        if self._started or not IS_WINDOWS:
            return
        with self._lock:
            if self._started:
                return
            self._started = True
            threading.Thread(
                target=self._worker_loop,
                daemon=True,
                name="LingoLearnSAPIVoice",
            ).start()

    def speak(self, text: str) -> None:
        cleaned = " ".join(str(text or "").strip().split())
        if not cleaned or not IS_WINDOWS:
            return
        self._ensure_started()
        # Drain any stale queued utterances so only the newest word speaks
        try:
            while True:
                self._queue.get_nowait()
        except queue.Empty:
            pass
        self._queue.put(cleaned)

    def stop(self) -> None:
        if not self._started:
            return
        try:
            while True:
                self._queue.get_nowait()
        except queue.Empty:
            pass
        self._queue.put("")

    def _apply_voice_settings(self, voice) -> None:
        with self._lock:
            if not self._config_dirty:
                return
            desired_voice = self._voice_name
            desired_rate = self._rate
            desired_volume = self._volume
            self._config_dirty = False
        try:
            voice.Rate = desired_rate
        except Exception as _exc:
            log_swallowed("lingolearn_app.SpeechEngine._apply_voice_settings", _exc)
        try:
            voice.Volume = desired_volume
        except Exception as _exc:
            log_swallowed("lingolearn_app.SpeechEngine._apply_voice_settings", _exc)
        if desired_voice:
            try:
                tokens = voice.GetVoices()
                for idx in range(tokens.Count):
                    tok = tokens.Item(idx)
                    if str(tok.GetDescription() or "").strip() == desired_voice:
                        voice.Voice = tok
                        break
                del tokens
            except Exception as _exc:
                log_swallowed("lingolearn_app.SpeechEngine._apply_voice_settings", _exc)

    def _worker_loop(self) -> None:
        voice = None
        com_inited = False
        try:
            import pythoncom
            import win32com.client

            pythoncom.CoInitialize()
            com_inited = True
            voice = win32com.client.Dispatch("SAPI.SpVoice")
        except Exception:
            voice = None

        try:
            while True:
                text = self._queue.get()
                if text is None:
                    break
                if voice is not None:
                    try:
                        self._apply_voice_settings(voice)
                        # 3 = SVSFlagsAsync (1) | SVSFPurgeBeforeSpeak (2) -> instant interrupt & speak
                        voice.Speak(text, 3)
                        continue
                    except Exception as _exc:
                        log_swallowed("lingolearn_app.SpeechEngine._worker_loop", _exc)

                if text:
                    self._powershell_fallback(text)
        finally:
            if voice is not None:
                del voice
            if com_inited:
                try:
                    import pythoncom

                    pythoncom.CoUninitialize()
                except Exception as _exc:
                    log_swallowed("lingolearn_app.SpeechEngine._worker_loop", _exc)

    @staticmethod
    def _powershell_fallback(text: str) -> None:
        try:
            escaped = text.replace("'", "''")
            cmd = (
                "Add-Type -AssemblyName System.Speech; "
                "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                f"$s.Speak('{escaped}')"
            )
            creation_flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.run(
                ["powershell", "-NoProfile", "-WindowStyle", "Hidden", "-Command", cmd],
                timeout=12,
                check=False,
                creationflags=creation_flags,
            )
        except Exception as _exc:
            log_swallowed("lingolearn_app.SpeechEngine._powershell_fallback", _exc)


# ─── Win32 Global Ctrl + Selection Hook & Multi-Monitor Helpers ───────────────
if IS_WINDOWS:
    _user32 = ctypes.WinDLL("user32", use_last_error=True)
    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    WH_KEYBOARD_LL = 13
    WH_MOUSE_LL = 14
    WM_KEYDOWN = 0x0100
    WM_KEYUP = 0x0101
    WM_SYSKEYDOWN = 0x0104
    WM_SYSKEYUP = 0x0105
    WM_LBUTTONDOWN = 0x0201
    WM_LBUTTONUP = 0x0202
    WM_QUIT = 0x0012

    VK_SHIFT = 0x10
    VK_CONTROL = 0x11
    VK_MENU = 0x12
    VK_LSHIFT = 0xA0
    VK_RSHIFT = 0xA1
    VK_LCONTROL = 0xA2
    VK_RCONTROL = 0xA3
    VK_LMENU = 0xA4
    VK_RMENU = 0xA5
    VK_C = 0x43
    VK_NAV_KEYS = {0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28}  # PgUp/Dn, End, Home, Arrows

    INPUT_KEYBOARD = 1
    KEYEVENTF_KEYUP = 0x0002
    MONITOR_DEFAULTTONEAREST = 2

    ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32
    LRESULT = ctypes.c_ssize_t

    class MSLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("pt", wintypes.POINT),
            ("mouseData", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KBDLLHOOKSTRUCT(ctypes.Structure):
        _fields_ = [
            ("vkCode", wintypes.DWORD),
            ("scanCode", wintypes.DWORD),
            ("flags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ULONG_PTR),
        ]

    class _INPUT_UNION(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("_pad", ctypes.c_byte * 32)]

    class INPUT(ctypes.Structure):
        _fields_ = [("type", wintypes.DWORD), ("u", _INPUT_UNION)]

    class MONITORINFO(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("rcMonitor", wintypes.RECT),
            ("rcWork", wintypes.RECT),
            ("dwFlags", wintypes.DWORD),
        ]

    HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)

    _user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    _user32.SetWindowsHookExW.restype = wintypes.HANDLE
    _user32.CallNextHookEx.argtypes = [wintypes.HANDLE, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    _user32.CallNextHookEx.restype = LRESULT
    _user32.UnhookWindowsHookEx.argtypes = [wintypes.HANDLE]
    _user32.UnhookWindowsHookEx.restype = wintypes.BOOL
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    _user32.GetMessageW.restype = wintypes.BOOL
    _user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    _user32.PostThreadMessageW.restype = wintypes.BOOL
    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT
    _user32.GetClipboardSequenceNumber.argtypes = []
    _user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetCursorPos.restype = wintypes.BOOL
    _user32.MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
    _user32.MonitorFromPoint.restype = wintypes.HMONITOR
    _user32.GetMonitorInfoW.argtypes = [wintypes.HMONITOR, ctypes.POINTER(MONITORINFO)]
    _user32.GetMonitorInfoW.restype = wintypes.BOOL
    _kernel32.GetCurrentThreadId.argtypes = []
    _kernel32.GetCurrentThreadId.restype = wintypes.DWORD


def _is_key_down(vk: int) -> bool:
    if not IS_WINDOWS:
        return False
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


def _is_ctrl_down() -> bool:
    return _is_key_down(VK_CONTROL) or _is_key_down(VK_LCONTROL) or _is_key_down(VK_RCONTROL)


def _get_cursor_pos() -> tuple[int, int]:
    if not IS_WINDOWS:
        return (200, 200)
    pt = wintypes.POINT()
    if _user32.GetCursorPos(ctypes.byref(pt)):
        return (int(pt.x), int(pt.y))
    return (200, 200)


def _get_monitor_work_area(x: int, y: int, fallback_w: int, fallback_h: int) -> tuple[int, int, int, int]:
    """Return (left, top, right, bottom) work area of the monitor containing (x, y)."""
    if not IS_WINDOWS:
        return (0, 0, fallback_w, fallback_h)
    try:
        pt = wintypes.POINT(int(x), int(y))
        hmon = _user32.MonitorFromPoint(pt, MONITOR_DEFAULTTONEAREST)
        if hmon:
            mi = MONITORINFO()
            mi.cbSize = ctypes.sizeof(MONITORINFO)
            if _user32.GetMonitorInfoW(hmon, ctypes.byref(mi)):
                rc = mi.rcWork
                return (int(rc.left), int(rc.top), int(rc.right), int(rc.bottom))
    except Exception as _exc:
        log_swallowed("lingolearn_app._get_monitor_work_area", _exc)
    return (0, 0, fallback_w, fallback_h)


def _send_ctrl_c() -> None:
    """Synthesize an atomic Ctrl+C via Win32 SendInput without leaving stuck modifiers."""
    if not IS_WINDOWS:
        return
    ctrl_held = _is_ctrl_down()
    events = []

    def _kb(vk: int, flags: int = 0) -> INPUT:
        inp = INPUT()
        inp.type = INPUT_KEYBOARD
        inp.u.ki = KEYBDINPUT(wVk=vk, wScan=0, dwFlags=flags, time=0, dwExtraInfo=0)
        return inp

    # Ensure Ctrl is down during C even if the user just started releasing Ctrl
    events.append(_kb(VK_LCONTROL, 0))
    events.append(_kb(VK_C, 0))
    events.append(_kb(VK_C, KEYEVENTF_KEYUP))
    if not ctrl_held:
        events.append(_kb(VK_LCONTROL, KEYEVENTF_KEYUP))

    arr = (INPUT * len(events))(*events)
    _user32.SendInput(len(events), arr, ctypes.sizeof(INPUT))


_CAPTURE_LOCK = threading.Lock()


def _capture_selected_text() -> str:
    """Capture selected text reliably using Win32 clipboard sequence numbers, then restore clipboard."""
    if not IS_WINDOWS:
        return ""

    with _CAPTURE_LOCK:
        previous_clip = None
        had_text_clip = False
        try:
            prev = pyperclip.paste()
            if isinstance(prev, str) and len(prev) <= 200_000:
                previous_clip = prev
                had_text_clip = True
        except Exception as _exc:
            log_swallowed("lingolearn_app._capture_selected_text", _exc)

        # Brief settle so target app finishes committing selection after mouse-up / key-up
        time.sleep(0.035)

        captured = ""
        for attempt in range(2):
            seq_before = _user32.GetClipboardSequenceNumber()
            _send_ctrl_c()

            # Poll Win32 sequence number (zero clipboard lock contention while waiting)
            wait_sec = 0.14 if attempt == 0 else 0.18
            deadline = time.monotonic() + wait_sec
            changed = False
            while time.monotonic() < deadline:
                if _user32.GetClipboardSequenceNumber() != seq_before:
                    changed = True
                    break
                time.sleep(0.012)

            if changed:
                try:
                    current = pyperclip.paste()
                    if isinstance(current, str):
                        captured = current.strip()
                except Exception:
                    captured = ""
                if captured:
                    break
            time.sleep(0.025)

        # Restore previous clipboard so the user's clipboard is untouched
        if captured:
            if had_text_clip and previous_clip is not None:
                try:
                    pyperclip.copy(previous_clip)
                except Exception as _exc:
                    log_swallowed("lingolearn_app._capture_selected_text", _exc)
            else:
                try:
                    pyperclip.copy("")
                except Exception as _exc:
                    log_swallowed("lingolearn_app._capture_selected_text", _exc)

        if len(captured) > 1000:
            captured = captured[:1000].strip()
        return captured


TRIGGER_KEY_CHOICES = ("Ctrl", "Alt", "Shift")


def _trigger_key_vks(trigger_key: str) -> tuple[int, int, int]:
    if not IS_WINDOWS:
        return (0, 0, 0)
    k = str(trigger_key or "Ctrl").strip().lower()
    if k == "alt":
        return (VK_MENU, VK_LMENU, VK_RMENU)
    if k == "shift":
        return (VK_SHIFT, VK_LSHIFT, VK_RSHIFT)
    return (VK_CONTROL, VK_LCONTROL, VK_RCONTROL)


def _is_trigger_key_down(trigger_key: str) -> bool:
    v0, v1, v2 = _trigger_key_vks(trigger_key)
    return _is_key_down(v0) or _is_key_down(v1) or _is_key_down(v2)


class SelectionTriggerListener:
    """Zero-lag Win32 hook that triggers ONLY on:
    1) TriggerKey + selected text (drag or double/triple-click while holding Ctrl/Alt/Shift), OR
    2) Selected text + TriggerKey pressed (select with mouse or Shift+Arrows, then tap TriggerKey alone within 2.8s).
    """

    SELECTION_TAP_WINDOW_SEC = 2.8
    MIN_DRAG_PX = 7.0
    DOUBLE_CLICK_SEC = 0.48

    def __init__(self, on_trigger, trigger_key: str = "Ctrl"):
        self._on_trigger = on_trigger
        self._trigger_key = trigger_key if trigger_key in TRIGGER_KEY_CHOICES else "Ctrl"
        self._lock = threading.Lock()
        self._started_event = threading.Event()
        self._running = False
        self._thread = None
        self._thread_id = None
        self._mouse_hook = None
        self._kbd_hook = None
        self._mouse_cb = None
        self._kbd_cb = None

        # Mouse selection tracking
        self._down_pos = None
        self._ctrl_on_down = False
        self._last_up_pos = None
        self._last_up_time = 0.0
        self._click_streak = 0

        # Post-selection modifier-tap tracking
        self._last_selection_time = 0.0
        self._last_selection_pos = (0, 0)
        self._selection_consumed = True
        self._ctrl_down_clean = False
        self._last_trigger_time = 0.0

    @property
    def trigger_key(self) -> str:
        return self._trigger_key

    def set_trigger_key(self, key: str) -> None:
        if key in TRIGGER_KEY_CHOICES:
            self._trigger_key = key
            self._selection_consumed = True
            self._ctrl_down_clean = False

    @property
    def is_running(self) -> bool:
        return bool(self._running and self._thread is not None and self._thread.is_alive())

    def start(self, wait_timeout: float = 0.5) -> bool:
        if not IS_WINDOWS:
            return False
        with self._lock:
            if self.is_running:
                return True
            self._running = True
            self._started_event.clear()
            self._thread = threading.Thread(
                target=self._hook_loop,
                daemon=True,
                name="LingoLearnSelectionHook",
            )
            self._thread.start()
        self._started_event.wait(timeout=max(0.0, float(wait_timeout)))
        return self.is_running

    def stop(self) -> None:
        with self._lock:
            self._running = False
            tid = self._thread_id
            thread = self._thread
        if IS_WINDOWS and tid:
            try:
                _user32.PostThreadMessageW(tid, WM_QUIT, 0, 0)
            except Exception as _exc:
                log_swallowed("lingolearn_app.SelectionTriggerListener.stop", _exc)
        if thread is not None and thread.is_alive() and thread is not threading.current_thread():
            thread.join(timeout=0.6)
        with self._lock:
            if self._thread is thread and (thread is None or not thread.is_alive()):
                self._thread = None
                self._thread_id = None

    def _fire_async(self, x: int, y: int) -> None:
        now = time.monotonic()
        if now - self._last_trigger_time < 0.25:
            return
        self._last_trigger_time = now
        threading.Thread(
            target=self._capture_and_notify,
            args=(x, y),
            daemon=True,
            name="LingoLearnCapture",
        ).start()

    def _capture_and_notify(self, x: int, y: int) -> None:
        text = _capture_selected_text()
        if text:
            try:
                self._on_trigger(text, x, y)
            except Exception as _exc:
                log_swallowed("lingolearn_app.SelectionTriggerListener._capture_and_notify", _exc)

    def _hook_loop(self) -> None:
        self._thread_id = _kernel32.GetCurrentThreadId()

        def _mouse_proc(nCode, wParam, lParam):
            # Ultra-fast exit on WM_MOUSEMOVE / scroll / right-click so mouse never lags
            if nCode < 0 or not self._running or (wParam != WM_LBUTTONDOWN and wParam != WM_LBUTTONUP):
                return _user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

            try:
                info = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                px, py = int(info.pt.x), int(info.pt.y)
                now = time.monotonic()

                if wParam == WM_LBUTTONDOWN:
                    self._down_pos = (px, py)
                    self._ctrl_on_down = _is_trigger_key_down(self._trigger_key)
                    if (
                        self._last_up_pos is not None
                        and (now - self._last_up_time) <= self.DOUBLE_CLICK_SEC
                        and math.hypot(px - self._last_up_pos[0], py - self._last_up_pos[1]) <= 9.0
                    ):
                        self._click_streak += 1
                    else:
                        self._click_streak = 1

                elif wParam == WM_LBUTTONUP and self._down_pos is not None:
                    dx = px - self._down_pos[0]
                    dy = py - self._down_pos[1]
                    dragged = math.hypot(dx, dy) >= self.MIN_DRAG_PX
                    multi_click = self._click_streak >= 2
                    self._last_up_pos = (px, py)
                    self._last_up_time = now
                    self._down_pos = None

                    if dragged or multi_click:
                        ctrl_now = _is_trigger_key_down(self._trigger_key)
                        if ctrl_now or self._ctrl_on_down:
                            # Mode 1: TriggerKey + selected text
                            self._selection_consumed = True
                            self._fire_async(px, py)
                        else:
                            # Arm Mode 2: selected text + TriggerKey tap
                            self._last_selection_time = now
                            self._last_selection_pos = (px, py)
                            self._selection_consumed = False
                    else:
                        self._selection_consumed = True
            except Exception as _exc:
                log_swallowed("lingolearn_app.SelectionTriggerListener._hook_loop._mouse_proc", _exc)
            return _user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

        def _kbd_proc(nCode, wParam, lParam):
            if nCode < 0 or not self._running:
                return _user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

            try:
                info = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                # Ignore injected keys (including our own SendInput Ctrl+C)
                if info.flags & 0x10:
                    return _user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

                vk = int(info.vkCode)
                is_ctrl = vk in _trigger_key_vks(self._trigger_key)

                if wParam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                    if is_ctrl:
                        if not self._selection_consumed:
                            self._ctrl_down_clean = True
                    else:
                        # Any other key cancels a Ctrl-only tap (protects Ctrl+C, Ctrl+V, Ctrl+A, etc.)
                        self._ctrl_down_clean = False
                        # Also arm Mode 2 when selecting text via Shift + Arrow/Home/End keys
                        if vk in VK_NAV_KEYS and (_is_key_down(VK_SHIFT) or _is_key_down(VK_LSHIFT) or _is_key_down(VK_RSHIFT)):
                            self._last_selection_time = time.monotonic()
                            self._last_selection_pos = _get_cursor_pos()
                            self._selection_consumed = False
                elif wParam in (WM_KEYUP, WM_SYSKEYUP):
                    if is_ctrl and self._ctrl_down_clean:
                        self._ctrl_down_clean = False
                        now = time.monotonic()
                        if (
                            not self._selection_consumed
                            and (now - self._last_selection_time) <= self.SELECTION_TAP_WINDOW_SEC
                        ):
                            self._selection_consumed = True
                            sx, sy = self._last_selection_pos
                            self._fire_async(sx, sy)
            except Exception as _exc:
                log_swallowed("lingolearn_app.SelectionTriggerListener._hook_loop._kbd_proc", _exc)
            return _user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

        self._mouse_cb = HOOKPROC(_mouse_proc)
        self._kbd_cb = HOOKPROC(_kbd_proc)
        self._mouse_hook = _user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_cb, None, 0)
        self._kbd_hook = _user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kbd_cb, None, 0)
        self._started_event.set()

        msg = wintypes.MSG()
        try:
            while self._running and _user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                pass
        finally:
            self._running = False
            if self._mouse_hook:
                _user32.UnhookWindowsHookEx(self._mouse_hook)
                self._mouse_hook = None
            if self._kbd_hook:
                _user32.UnhookWindowsHookEx(self._kbd_hook)
                self._kbd_hook = None
            self._thread_id = None
            self._started_event.set()


class LingoLearnController:
    """Manages the LingoLearn control window, global Ctrl+Select listener, and reusable Lens popup."""

    def __init__(self, parent=None):
        self.parent = parent
        self.settings = load_lingolearn_settings()
        self.speech = SpeechEngine(
            voice_name=self.settings["voice"],
            rate=self.settings["rate"],
            volume=self.settings["volume"],
        )
        self.auto_speak = self.settings["auto_speak"]
        self.target_lang = self.settings["target_lang"]
        self.listener = SelectionTriggerListener(
            self._on_selection_triggered,
            trigger_key=self.settings["trigger_key"],
        )
        self._event_queue: queue.Queue = queue.Queue()
        self._poll_job = None
        self._control_win = None
        self._popup_win = None
        self._popup_pinned = False
        self._popup_shown_at = 0.0
        self._lookup_seq = 0
        self._last_query = ""
        self._last_bangla = ""
        self._last_health_check_at = 0.0
        self._status_callbacks: list = []

        # Control window widget refs
        self._status_lbl = None
        self._instructions_lbl = None
        self._trigger_key_btns: dict[str, tk.Button] = {}
        self._toggle_btn = None
        self._auto_speak_var = None
        self._search_entry = None
        self._voice_var = None
        self._rate_var = None
        self._rate_val_lbl = None
        self._vol_var = None
        self._vol_val_lbl = None
        self._lang_var = None

    @property
    def is_enabled(self) -> bool:
        return bool(self.settings.get("enabled", True))

    def register_status_callback(self, callback) -> None:
        if callable(callback) and callback not in self._status_callbacks:
            self._status_callbacks.append(callback)

    def _notify_status_callbacks(self) -> None:
        enabled = self.is_enabled
        stale = []
        for cb in list(self._status_callbacks):
            try:
                cb(enabled)
            except Exception:
                stale.append(cb)
        for cb in stale:
            if cb in self._status_callbacks:
                self._status_callbacks.remove(cb)

    def _persist_settings(self) -> None:
        self.settings.update(
            {
                "enabled": self.is_enabled,
                "trigger_key": self.listener.trigger_key,
                "auto_speak": self.auto_speak,
                "target_lang": self.target_lang,
            }
        )
        save_lingolearn_settings(self.settings)

    def _schedule_poll(self) -> None:
        host = self.parent or self._control_win
        if host is None:
            return
        try:
            if not host.winfo_exists():
                return
            if self._poll_job is not None:
                return
            self._poll_job = host.after(25, self._drain_events)
        except Exception:
            self._poll_job = None

    def _drain_events(self) -> None:
        self._poll_job = None
        try:
            while True:
                kind, payload = self._event_queue.get_nowait()
                if kind == "trigger":
                    if not self.is_enabled:
                        continue
                    text, x, y = payload
                    self.show_lens_popup(text, x=x, y=y, auto_speak=self.auto_speak)
                elif kind == "result":
                    seq, data = payload
                    self._apply_lookup_result(seq, data)
                elif kind == "open_control":
                    self.open_window(parent=self.parent)
        except queue.Empty:
            pass
        except Exception as _exc:
            log_swallowed("lingolearn_app.LingoLearnController._drain_events", _exc)

        # Keep background listener self-healing whenever enabled in settings,
        # including while the main GUI is minimized/closed to the system tray.
        if self.is_enabled:
            now = time.monotonic()
            if IS_WINDOWS and not self.listener.is_running and (now - self._last_health_check_at) >= 2.0:
                self._last_health_check_at = now
                self.listener.start()
            self._schedule_poll()
        elif self._popup_win and self._popup_win.winfo_exists():
            self._schedule_poll()

    def _on_selection_triggered(self, text: str, x: int, y: int) -> None:
        if not self.is_enabled:
            return
        self._event_queue.put(("trigger", (text, x, y)))

    def enable_listener(self) -> None:
        self.settings["enabled"] = True
        if not self.listener.is_running:
            self.listener.start()
        self._schedule_poll()
        self._refresh_control_status()
        self._notify_status_callbacks()

    def disable_listener(self) -> None:
        self.settings["enabled"] = False
        if self.listener.is_running:
            self.listener.stop()
        self._close_popup()
        self._refresh_control_status()
        self._notify_status_callbacks()

    def set_enabled(self, enabled: bool, *, persist: bool = True) -> bool:
        want = bool(enabled)
        if want:
            self.enable_listener()
        else:
            self.disable_listener()
        if persist:
            self._persist_settings()
        return self.is_enabled

    def ensure_background_state(self, parent=None) -> bool:
        """Ensure background listener matches saved enabled setting (active in GUI or tray)."""
        if parent is not None and self.parent is None:
            self.parent = parent
        if self.is_enabled:
            if not self.listener.is_running:
                self.listener.start()
            self._schedule_poll()
            self._refresh_control_status()
            return True
        if self.listener.is_running:
            self.listener.stop()
        self._refresh_control_status()
        return False

    def close_ui_windows(self) -> None:
        """Close visible LingoLearn windows while keeping the background listener alive."""
        self._close_popup()
        if self._control_win and self._control_win.winfo_exists():
            try:
                self._control_win.destroy()
            except Exception as _exc:
                log_swallowed("lingolearn_app.LingoLearnController.close_ui_windows", _exc)
        self._control_win = None
        if self.is_enabled:
            self.ensure_background_state()

    def toggle_listener(self) -> None:
        self.set_enabled(not self.is_enabled, persist=True)

    def shutdown(self) -> None:
        if self._poll_job is not None:
            host = self.parent or self._control_win
            if host is not None:
                try:
                    if host.winfo_exists():
                        host.after_cancel(self._poll_job)
                except Exception as _exc:
                    log_swallowed("lingolearn_app.LingoLearnController.shutdown.poll", _exc)
            self._poll_job = None
        if self.listener.is_running:
            self.listener.stop()
        self.speech.stop()
        self._close_popup()
        if self._control_win and self._control_win.winfo_exists():
            try:
                self._control_win.destroy()
            except Exception as _exc:
                log_swallowed("lingolearn_app.LingoLearnController.shutdown", _exc)
        self._control_win = None

    def set_trigger_key(self, key: str) -> None:
        self.listener.set_trigger_key(key)
        self._persist_settings()
        self._refresh_control_status()

    def set_tts_voice(self, voice_name: str) -> None:
        cleaned = "" if voice_name == "System Default" else str(voice_name or "")
        self.settings["voice"] = cleaned
        self.speech.configure(voice_name=cleaned)
        self._persist_settings()

    def set_tts_rate(self, rate: int) -> None:
        val = max(-5, min(5, int(round(float(rate)))))
        self.settings["rate"] = val
        self.speech.configure(rate=val)
        if self._rate_val_lbl is not None and self._rate_val_lbl.winfo_exists():
            label = "Normal" if val == 0 else (f"+{val}" if val > 0 else str(val))
            self._rate_val_lbl.configure(text=label)
        self._persist_settings()

    def set_tts_volume(self, volume: int) -> None:
        val = max(0, min(100, int(round(float(volume)))))
        self.settings["volume"] = val
        self.speech.configure(volume=val)
        if self._vol_val_lbl is not None and self._vol_val_lbl.winfo_exists():
            self._vol_val_lbl.configure(text=f"{val}%")
        self._persist_settings()

    def set_target_lang(self, lang_code: str) -> None:
        if lang_code in _LANG_CODE_TO_NAME:
            self.target_lang = lang_code
            self._persist_settings()

    def trigger_from_hotkey(self, parent=None) -> None:
        """Triggered by global hotkey: lookup selected text if enabled, otherwise do nothing in background."""
        if parent is not None and self.parent is None:
            self.parent = parent
        if not self.is_enabled:
            return
        self.ensure_background_state(parent=parent)
        cx, cy = _get_cursor_pos()

        def _capture_or_open():
            if not self.is_enabled:
                return
            text = _capture_selected_text()
            if text:
                self._event_queue.put(("trigger", (text, cx, cy)))
            else:
                self._event_queue.put(("open_control", None))

        threading.Thread(
            target=_capture_or_open,
            daemon=True,
            name="LingoLearnHotkeyCapture",
        ).start()
        self._schedule_poll()

    def _refresh_control_status(self) -> None:
        if not (self._control_win and self._control_win.winfo_exists()):
            return
        active = self.is_enabled and (self.listener.is_running or not IS_WINDOWS)
        tk_name = self.listener.trigger_key
        if self._status_lbl is not None:
            if active:
                self._status_lbl.configure(
                    text=f"ACTIVE  •  {tk_name} + Select Text  or  Select Text + {tk_name}",
                    bg=THEME["primary_soft"],
                    fg=THEME["primary_dark"],
                )
            else:
                self._status_lbl.configure(
                    text=f"PAUSED  •  Click Enable to listen for {tk_name} + Selection",
                    bg="#FEF2F2",
                    fg=THEME["danger"],
                )
        if self._instructions_lbl is not None:
            self._instructions_lbl.configure(
                text=(
                    "Triggers ONLY when:\n"
                    f"  1. Hold {tk_name} while selecting text (drag or double-click)\n"
                    f"  2. Select text first (mouse or Shift+Arrows), then tap {tk_name}"
                )
            )
        for key_name, btn in self._trigger_key_btns.items():
            if btn and btn.winfo_exists():
                selected = key_name == tk_name
                btn.configure(
                    bg=THEME["primary"] if selected else "#E2E8F0",
                    fg="#FFFFFF" if selected else THEME["fg"],
                )
        if self._toggle_btn is not None:
            if active:
                self._toggle_btn.configure(
                    text="Pause Listener",
                    bg="#E2E8F0",
                    fg=THEME["fg"],
                )
            else:
                self._toggle_btn.configure(
                    text="Enable Listener",
                    bg=THEME["primary"],
                    fg="#FFFFFF",
                )

    def _close_popup(self) -> None:
        if self._popup_win and self._popup_win.winfo_exists():
            try:
                self._popup_win.withdraw()
            except Exception as _exc:
                log_swallowed("lingolearn_app.LingoLearnController._close_popup", _exc)

    def _ensure_popup_window(self):
        """Create the Lens popup once and reuse it for flicker-free instant updates."""
        if self._popup_win and self._popup_win.winfo_exists():
            return self._popup_win

        host = self.parent or self._control_win
        if host is None:
            return None

        pop = tk.Toplevel(host)
        self._popup_win = pop
        pop.title("LingoLearn")
        pop.configure(bg=THEME["primary"])
        pop.overrideredirect(True)
        pop.attributes("-topmost", True)
        apply_window_icon(pop, app_id="needyamin.lingolearn")

        pop.bind("<Escape>", lambda _e: self._close_popup())

        def _on_focus_out(_event=None):
            if self._popup_pinned:
                return
            if time.monotonic() - self._popup_shown_at < 0.35:
                return
            self._close_popup()

        pop.bind("<FocusOut>", _on_focus_out)

        card = tk.Frame(pop, bg=THEME["surface"])
        card.pack(fill="both", expand=True, padx=2, pady=2)

        # Draggable header
        hdr = tk.Frame(card, bg=THEME["primary"], cursor="fleur")
        hdr.pack(fill="x")

        drag_state = {"ox": 0, "oy": 0}

        def _drag_start(e):
            drag_state["ox"] = e.x_root - pop.winfo_x()
            drag_state["oy"] = e.y_root - pop.winfo_y()

        def _drag_move(e):
            pop.geometry(f"+{e.x_root - drag_state['ox']}+{e.y_root - drag_state['oy']}")

        title_lbl = tk.Label(
            hdr,
            text="LingoLearn Phonetics",
            font=("Segoe UI", 10, "bold"),
            bg=THEME["primary"],
            fg="#FFFFFF",
            padx=12,
            pady=7,
            cursor="fleur",
        )
        title_lbl.pack(side="left")

        for w in (hdr, title_lbl):
            w.bind("<Button-1>", _drag_start)
            w.bind("<B1-Motion>", _drag_move)

        tk.Button(
            hdr,
            text="✕",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["primary"],
            fg="#FFFFFF",
            activebackground=THEME["primary_dark"],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=10,
            pady=4,
            command=self._close_popup,
        ).pack(side="right")

        pin_btn = tk.Button(
            hdr,
            text="📌",
            font=("Segoe UI", 9),
            bg=THEME["primary"],
            fg="#E0F2F1",
            activebackground=THEME["primary_dark"],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=7,
            pady=4,
        )

        def _toggle_pin():
            self._popup_pinned = not self._popup_pinned
            pin_btn.configure(
                bg=THEME["primary_dark"] if self._popup_pinned else THEME["primary"],
                fg="#FFFFFF" if self._popup_pinned else "#E0F2F1",
            )

        pin_btn.configure(command=_toggle_pin)
        pin_btn.pack(side="right")
        pop._pin_btn = pin_btn

        body = tk.Frame(card, bg=THEME["surface"])
        body.pack(fill="both", expand=True, padx=16, pady=14)

        # Selected Word / Text + Speak button
        top_row = tk.Frame(body, bg=THEME["surface"])
        top_row.pack(fill="x")

        query_lbl = tk.Label(
            top_row,
            text="",
            font=("Segoe UI", 14, "bold"),
            bg=THEME["surface"],
            fg=THEME["fg"],
            anchor="w",
            justify="left",
            wraplength=310,
        )
        query_lbl.pack(side="left", fill="x", expand=True)
        pop._query_lbl = query_lbl

        speak_btn = tk.Button(
            top_row,
            text="🔊 Speak",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["primary_soft"],
            fg=THEME["primary_dark"],
            activebackground="#B2DFDB",
            activeforeground=THEME["primary_dark"],
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=10,
            pady=5,
            command=lambda: self.speech.speak(self._last_query),
        )
        speak_btn.pack(side="right", padx=(8, 0), anchor="n")

        # IPA Phonetics label
        ipa_lbl = tk.Label(
            body,
            text="",
            font=("Segoe UI", 10, "italic"),
            bg=THEME["surface"],
            fg=THEME["primary"],
            anchor="w",
        )
        ipa_lbl.pack(anchor="w", fill="x", pady=(4, 10))
        pop._ipa_lbl = ipa_lbl

        # Bangla Meaning Box
        bn_box = tk.Frame(body, bg=THEME["accent_soft"], highlightthickness=1, highlightbackground="#BFDBFE")
        bn_box.pack(fill="x", pady=(0, 10))
        tk.Frame(bn_box, bg=THEME["accent"], width=4).pack(side="left", fill="y")
        bn_inner = tk.Frame(bn_box, bg=THEME["accent_soft"])
        bn_inner.pack(side="left", fill="both", expand=True, padx=10, pady=8)

        bn_title_lbl = tk.Label(
            bn_inner,
            text=f"MEANING ({_LANG_CODE_TO_NAME.get(self.target_lang, 'BANGLA').upper()})",
            font=("Segoe UI", 8, "bold"),
            bg=THEME["accent_soft"],
            fg=THEME["accent"],
            anchor="w",
        )
        bn_title_lbl.pack(anchor="w")
        pop._bn_title_lbl = bn_title_lbl

        bn_lbl = tk.Label(
            bn_inner,
            text="",
            font=("Segoe UI", 11, "bold"),
            bg=THEME["accent_soft"],
            fg=THEME["fg"],
            anchor="w",
            justify="left",
            wraplength=365,
        )
        bn_lbl.pack(anchor="w", fill="x", pady=(2, 0))
        pop._bn_lbl = bn_lbl

        # English Definitions
        en_lbl = tk.Label(
            body,
            text="",
            font=("Segoe UI", 9),
            bg=THEME["surface"],
            fg=THEME["muted"],
            anchor="w",
            justify="left",
            wraplength=390,
        )
        en_lbl.pack(anchor="w", fill="x", pady=(0, 6))
        pop._en_lbl = en_lbl

        # Footer buttons: Google Translate + Copy + Close
        tk.Frame(card, bg=THEME["border"], height=1).pack(fill="x")
        footer = tk.Frame(card, bg=THEME["surface_alt"])
        footer.pack(fill="x", padx=14, pady=10)

        tk.Button(
            footer,
            text="Google Translate  ↗",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["accent"],
            fg="#FFFFFF",
            activebackground=THEME["accent_dark"],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=12,
            pady=6,
            command=lambda: webbrowser.open(build_google_translate_url(self._last_query, self.target_lang)),
        ).pack(side="left")

        copy_btn = tk.Button(
            footer,
            text="Copy",
            font=("Segoe UI", 9),
            bg="#E2E8F0",
            fg=THEME["fg"],
            activebackground=THEME["border"],
            activeforeground=THEME["fg"],
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=11,
            pady=6,
        )

        def _copy_meaning():
            text_to_copy = self._last_bangla or self._last_query
            if text_to_copy:
                try:
                    pyperclip.copy(text_to_copy)
                    copy_btn.configure(text="Copied ✓")
                    pop.after(1100, lambda: copy_btn.winfo_exists() and copy_btn.configure(text="Copy"))
                except Exception as _exc:
                    log_swallowed("lingolearn_app.LingoLearnController._ensure_popup_window._copy_meaning", _exc)

        copy_btn.configure(command=_copy_meaning)
        copy_btn.pack(side="left", padx=(8, 0))
        pop._copy_btn = copy_btn

        tk.Button(
            footer,
            text="Close",
            font=("Segoe UI", 9),
            bg="#E2E8F0",
            fg=THEME["fg"],
            activebackground=THEME["border"],
            activeforeground=THEME["fg"],
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=12,
            pady=6,
            command=self._close_popup,
        ).pack(side="right")

        return pop

    def _position_popup(self, pop, x: int | None, y: int | None) -> None:
        pop.update_idletasks()
        pw = max(435, pop.winfo_reqwidth())
        ph = max(230, pop.winfo_reqheight())
        sw = pop.winfo_screenwidth()
        sh = pop.winfo_screenheight()

        if x is not None and y is not None:
            left, top, right, bottom = _get_monitor_work_area(x, y, sw, sh)
            px = x + 16
            if px + pw > right - 12:
                px = x - pw - 16
            px = min(max(left + 12, px), max(left + 12, right - pw - 12))

            py = y + 20
            if py + ph > bottom - 12:
                py = y - ph - 16
            py = min(max(top + 12, py), max(top + 12, bottom - ph - 12))
        else:
            cx, cy = _get_cursor_pos()
            left, top, right, bottom = _get_monitor_work_area(cx, cy, sw, sh)
            px = left + max(12, ((right - left) - pw) // 2)
            py = top + max(12, ((bottom - top) - ph) // 2)

        pop.geometry(f"{pw}x{ph}+{px}+{py}")

    def show_lens_popup(self, text: str, x: int | None = None, y: int | None = None, auto_speak: bool = True) -> None:
        """Show or smoothly update the floating LingoLearn Lens popup."""
        cleaned = " ".join(str(text or "").strip().split())
        if not cleaned:
            return

        self._last_query = cleaned
        self._last_bangla = ""
        self._lookup_seq += 1
        seq = self._lookup_seq
        self._popup_shown_at = time.monotonic()

        if auto_speak:
            self.speech.speak(cleaned)

        pop = self._ensure_popup_window()
        if pop is None:
            return

        display_query = cleaned if len(cleaned) <= 90 else (cleaned[:87] + "...")
        pop._query_lbl.configure(
            text=display_query,
            font=("Segoe UI", 14 if len(cleaned) <= 32 else 11, "bold"),
        )
        pop._ipa_lbl.configure(text="Looking up phonetics...")
        pop._bn_title_lbl.configure(
            text=f"MEANING ({_LANG_CODE_TO_NAME.get(self.target_lang, 'BANGLA').upper()})"
        )
        pop._bn_lbl.configure(text="Translating...")
        pop._en_lbl.configure(text="")
        pop._copy_btn.configure(text="Copy")

        pop.deiconify()
        pop.attributes("-topmost", True)
        self._position_popup(pop, x, y)
        pop.lift()
        try:
            pop.update_idletasks()
            pop.focus_force()
        except Exception as _exc:
            log_swallowed("lingolearn_app.LingoLearnController.show_lens_popup", _exc)

        # Check cache synchronously for instant 0ms display when already seen
        lang = self.target_lang
        with _LOOKUP_CACHE_LOCK:
            cached = _LOOKUP_CACHE.get((lang, cleaned.lower()))
        if cached is not None:
            self._apply_lookup_result(seq, dict(cached), anchor=(x, y))
        else:
            threading.Thread(
                target=self._lookup_worker,
                args=(seq, cleaned, lang, (x, y)),
                daemon=True,
                name="LingoLearnLookup",
            ).start()
        self._schedule_poll()

    def _lookup_worker(self, seq: int, text: str, target_lang: str, anchor: tuple[int | None, int | None]) -> None:
        data = lookup_word_or_phrase(text, target_lang=target_lang)
        data["_anchor"] = anchor
        self._event_queue.put(("result", (seq, data)))

    def _apply_lookup_result(self, seq: int, data: dict, anchor=None) -> None:
        pop = self._popup_win
        if seq != self._lookup_seq or not (pop and pop.winfo_exists()):
            return

        ipa = data.get("ipa") or ""
        pos = data.get("part_of_speech") or ""
        if ipa and pos:
            pop._ipa_lbl.configure(text=f"{ipa}   •   {pos}")
        elif ipa:
            pop._ipa_lbl.configure(text=ipa)
        elif pos:
            pop._ipa_lbl.configure(text=pos)
        else:
            pop._ipa_lbl.configure(text="Click Speak to hear pronunciation")

        bn = data.get("bangla") or ""
        self._last_bangla = bn
        if bn:
            pop._bn_lbl.configure(text=bn)
        elif data.get("error"):
            pop._bn_lbl.configure(text="Offline — click Google Translate or Speak")
        else:
            pop._bn_lbl.configure(text="No translation found")

        defs = data.get("definitions") or []
        if defs:
            lines = [f"• {d}" for d in defs[:2]]
            if data.get("example"):
                lines.append(f'Example: "{data["example"]}"')
            pop._en_lbl.configure(text="\n".join(lines), fg=THEME["fg"])
        else:
            pop._en_lbl.configure(text="")

        anc = anchor if anchor is not None else data.get("_anchor")
        if isinstance(anc, tuple) and len(anc) == 2:
            self._position_popup(pop, anc[0], anc[1])
        else:
            self._position_popup(pop, pop.winfo_x(), pop.winfo_y())

    def open_window(self, parent=None):
        """Open the LingoLearn control & quick-lookup window while respecting the saved enabled setting."""
        if parent is not None:
            self.parent = parent

        self.ensure_background_state(parent=self.parent)

        if self._control_win and self._control_win.winfo_exists():
            self._control_win.deiconify()
            self._control_win.lift()
            self._control_win.focus_force()
            self._refresh_control_status()
            return self._control_win

        win = tk.Toplevel(self.parent) if self.parent is not None else tk.Tk()
        self._control_win = win
        win.title("LingoLearn — Phonetics & Speech Settings")
        win.geometry("580x565")
        win.minsize(520, 520)
        win.configure(bg=THEME["bg"])
        apply_window_icon(win, app_id="needyamin.lingolearn")

        def _on_close():
            # Keep the selection listener active if enabled, just close the settings panel
            if self._control_win and self._control_win.winfo_exists():
                self._control_win.destroy()
            self._control_win = None

        win.protocol("WM_DELETE_WINDOW", _on_close)

        outer = tk.Frame(win, bg=THEME["bg"])
        outer.pack(fill="both", expand=True, padx=18, pady=14)

        card = tk.Frame(
            outer,
            bg=THEME["surface"],
            highlightthickness=1,
            highlightbackground=THEME["border"],
        )
        card.pack(fill="both", expand=True)

        # Header
        hdr = tk.Frame(card, bg=THEME["surface_alt"])
        hdr.pack(fill="x")
        hdr_in = tk.Frame(hdr, bg=THEME["surface_alt"])
        hdr_in.pack(fill="x", padx=20, pady=12)

        tk.Label(
            hdr_in,
            text="LingoLearn Phonetics",
            font=("Segoe UI", 15, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
        ).pack(anchor="w")

        tk.Label(
            hdr_in,
            text="Instant meaning, IPA phonetics, speech & Google Translate from selected text.",
            font=("Segoe UI", 9),
            bg=THEME["surface_alt"],
            fg=THEME["muted"],
            wraplength=500,
            justify="left",
        ).pack(anchor="w", pady=(2, 0))

        tk.Frame(card, bg=THEME["border"], height=1).pack(fill="x")

        body = tk.Frame(card, bg=THEME["surface"])
        body.pack(fill="both", expand=True, padx=20, pady=14)

        # Live listener status pill + Pause/Enable button
        status_row = tk.Frame(body, bg=THEME["surface"])
        status_row.pack(fill="x", pady=(0, 10))

        self._status_lbl = tk.Label(
            status_row,
            text="",
            font=("Segoe UI", 9, "bold"),
            padx=12,
            pady=7,
            anchor="w",
        )
        self._status_lbl.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._toggle_btn = tk.Button(
            status_row,
            text="Pause Listener",
            font=("Segoe UI", 9, "bold"),
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=12,
            pady=7,
            command=lambda: (self.toggle_listener(), self._persist_settings()),
        )
        self._toggle_btn.pack(side="right")

        # Quick manual lookup bar
        search_row = tk.Frame(body, bg=THEME["surface"])
        search_row.pack(fill="x", pady=(0, 12))

        self._search_entry = ttk.Entry(search_row, font=("Segoe UI", 10))
        self._search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))

        def _do_lookup(_event=None):
            q = self._search_entry.get().strip()
            if q:
                self.show_lens_popup(q, auto_speak=self.auto_speak)

        self._search_entry.bind("<Return>", _do_lookup)

        tk.Button(
            search_row,
            text="Lookup & Speak",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["primary"],
            fg="#FFFFFF",
            activebackground=THEME["primary_dark"],
            activeforeground="#FFFFFF",
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=14,
            pady=6,
            command=_do_lookup,
        ).pack(side="right")

        # ── Section 1: Trigger & Translation Settings ──
        sec1 = tk.Frame(body, bg=THEME["surface_alt"], highlightthickness=1, highlightbackground=THEME["border"])
        sec1.pack(fill="x", pady=(0, 12))
        sec1_in = tk.Frame(sec1, bg=THEME["surface_alt"])
        sec1_in.pack(fill="x", padx=14, pady=10)

        tk.Label(
            sec1_in,
            text="TRIGGER & TRANSLATION",
            font=("Segoe UI", 8, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["primary"],
        ).pack(anchor="w", pady=(0, 6))

        self._instructions_lbl = tk.Label(
            sec1_in,
            text="",
            font=("Segoe UI", 9),
            bg=THEME["surface_alt"],
            fg=THEME["muted"],
            justify="left",
            anchor="w",
        )
        self._instructions_lbl.pack(anchor="w", pady=(0, 8))

        key_row = tk.Frame(sec1_in, bg=THEME["surface_alt"])
        key_row.pack(fill="x", pady=(0, 8))

        tk.Label(
            key_row,
            text="Trigger Key:",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
            width=14,
            anchor="w",
        ).pack(side="left")

        self._trigger_key_btns = {}
        for key_name in TRIGGER_KEY_CHOICES:
            btn = tk.Button(
                key_row,
                text=key_name,
                font=("Segoe UI", 9, "bold"),
                relief="flat",
                bd=0,
                cursor="hand2",
                padx=12,
                pady=3,
                command=lambda k=key_name: self.set_trigger_key(k),
            )
            btn.pack(side="left", padx=(0, 6))
            self._trigger_key_btns[key_name] = btn

        lang_row = tk.Frame(sec1_in, bg=THEME["surface_alt"])
        lang_row.pack(fill="x")

        tk.Label(
            lang_row,
            text="Translate To:",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
            width=14,
            anchor="w",
        ).pack(side="left")

        lang_display = [f"{name} ({code})" for code, name in TARGET_LANGUAGES]
        cur_lang_str = f"{_LANG_CODE_TO_NAME.get(self.target_lang, 'Bangla')} ({self.target_lang})"
        self._lang_var = tk.StringVar(value=cur_lang_str)
        lang_combo = ttk.Combobox(
            lang_row,
            textvariable=self._lang_var,
            values=lang_display,
            state="readonly",
            width=22,
            font=("Segoe UI", 9),
        )
        lang_combo.pack(side="left")

        def _on_lang_selected(_event=None):
            val = self._lang_var.get()
            if "(" in val and val.endswith(")"):
                code = val.rsplit("(", 1)[-1][:-1]
                self.set_target_lang(code)

        lang_combo.bind("<<ComboboxSelected>>", _on_lang_selected)

        # ── Section 2: Voice & Speech (TTS) Settings ──
        sec2 = tk.Frame(body, bg=THEME["surface_alt"], highlightthickness=1, highlightbackground=THEME["border"])
        sec2.pack(fill="x")
        sec2_in = tk.Frame(sec2, bg=THEME["surface_alt"])
        sec2_in.pack(fill="x", padx=14, pady=10)

        tk.Label(
            sec2_in,
            text="VOICE & SPEECH (TTS)",
            font=("Segoe UI", 8, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["primary"],
        ).pack(anchor="w", pady=(0, 8))

        # Voice dropdown + Test Voice button
        voice_row = tk.Frame(sec2_in, bg=THEME["surface_alt"])
        voice_row.pack(fill="x", pady=(0, 8))

        tk.Label(
            voice_row,
            text="TTS Voice:",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
            width=14,
            anchor="w",
        ).pack(side="left")

        installed_voices = list_system_voices()
        voice_options = ["System Default"] + installed_voices
        cur_voice = self.settings["voice"] if self.settings["voice"] in installed_voices else "System Default"
        self._voice_var = tk.StringVar(value=cur_voice)

        voice_combo = ttk.Combobox(
            voice_row,
            textvariable=self._voice_var,
            values=voice_options,
            state="readonly",
            font=("Segoe UI", 9),
        )
        voice_combo.pack(side="left", fill="x", expand=True, padx=(0, 8))
        voice_combo.bind("<<ComboboxSelected>>", lambda _e: self.set_tts_voice(self._voice_var.get()))

        tk.Button(
            voice_row,
            text="🔊 Test",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["primary_soft"],
            fg=THEME["primary_dark"],
            activebackground="#B2DFDB",
            activeforeground=THEME["primary_dark"],
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=10,
            pady=3,
            command=lambda: self.speech.speak("Hello! LingoLearn phonetics voice is ready."),
        ).pack(side="right")

        # Speech Speed (Rate -5 to +5)
        rate_row = tk.Frame(sec2_in, bg=THEME["surface_alt"])
        rate_row.pack(fill="x", pady=(0, 6))

        tk.Label(
            rate_row,
            text="Speech Speed:",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
            width=14,
            anchor="w",
        ).pack(side="left")

        self._rate_var = tk.IntVar(value=self.settings["rate"])
        rate_scale = ttk.Scale(
            rate_row,
            from_=-5,
            to=5,
            variable=self._rate_var,
            orient="horizontal",
            command=lambda v: self.set_tts_rate(int(round(float(v)))),
        )
        rate_scale.pack(side="left", fill="x", expand=True, padx=(0, 8))

        init_rate = self.settings["rate"]
        self._rate_val_lbl = tk.Label(
            rate_row,
            text="Normal" if init_rate == 0 else (f"+{init_rate}" if init_rate > 0 else str(init_rate)),
            font=("Segoe UI", 9, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
            width=7,
            anchor="e",
        )
        self._rate_val_lbl.pack(side="right")

        # Volume (0% to 100%)
        vol_row = tk.Frame(sec2_in, bg=THEME["surface_alt"])
        vol_row.pack(fill="x", pady=(0, 8))

        tk.Label(
            vol_row,
            text="Volume:",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
            width=14,
            anchor="w",
        ).pack(side="left")

        self._vol_var = tk.IntVar(value=self.settings["volume"])
        vol_scale = ttk.Scale(
            vol_row,
            from_=0,
            to=100,
            variable=self._vol_var,
            orient="horizontal",
            command=lambda v: self.set_tts_volume(int(round(float(v)))),
        )
        vol_scale.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self._vol_val_lbl = tk.Label(
            vol_row,
            text=f"{self.settings['volume']}%",
            font=("Segoe UI", 9, "bold"),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
            width=7,
            anchor="e",
        )
        self._vol_val_lbl.pack(side="right")

        # Auto-speak toggle
        self._auto_speak_var = tk.BooleanVar(value=self.auto_speak)

        def _on_auto_speak_change():
            self.auto_speak = bool(self._auto_speak_var.get())
            self._persist_settings()

        tk.Checkbutton(
            sec2_in,
            text="Auto-speak pronunciation when popup opens",
            variable=self._auto_speak_var,
            command=_on_auto_speak_change,
            font=("Segoe UI", 9),
            bg=THEME["surface_alt"],
            fg=THEME["fg"],
            activebackground=THEME["surface_alt"],
            cursor="hand2",
        ).pack(anchor="w")

        self._refresh_control_status()
        self._schedule_poll()
        return win


_CONTROLLER: LingoLearnController | None = None


def get_lingolearn_controller(parent=None) -> LingoLearnController:
    global _CONTROLLER
    if _CONTROLLER is None:
        _CONTROLLER = LingoLearnController(parent=parent)
    elif parent is not None and _CONTROLLER.parent is None:
        _CONTROLLER.parent = parent
    return _CONTROLLER


def start_lingolearn_background(parent=None) -> LingoLearnController:
    """Start the selection listener silently in the background when enabled in saved settings."""
    ctrl = get_lingolearn_controller(parent=parent)
    ctrl.ensure_background_state(parent=parent)
    return ctrl


def ensure_lingolearn_background(parent=None) -> bool:
    """Ensure LingoLearn's background listener stays active whenever enabled (GUI or tray)."""
    ctrl = get_lingolearn_controller(parent=parent)
    return ctrl.ensure_background_state(parent=parent)


def set_lingolearn_enabled(enabled: bool, parent=None) -> bool:
    """Enable or disable LingoLearn's background listener and persist the setting."""
    ctrl = get_lingolearn_controller(parent=parent)
    return ctrl.set_enabled(bool(enabled), persist=True)


def close_lingolearn_windows() -> None:
    """Close LingoLearn UI windows when hiding to tray without stopping the background listener."""
    if _CONTROLLER is not None:
        _CONTROLLER.close_ui_windows()


def trigger_lingolearn_hotkey(parent=None) -> None:
    """Global shortcut handler: lookup selected text if LingoLearn is enabled in settings."""
    get_lingolearn_controller(parent=parent).trigger_from_hotkey(parent=parent)


def open_lingolearn(parent=None):
    """Open the LingoLearn tool window while respecting the user's enabled/disabled setting."""
    return get_lingolearn_controller(parent=parent).open_window(parent=parent)


def shutdown_lingolearn() -> None:
    """Stop any running LingoLearn global hooks cleanly on full app exit."""
    global _CONTROLLER
    if _CONTROLLER is not None:
        _CONTROLLER.shutdown()
        _CONTROLLER = None


if __name__ == "__main__":
    root = tk.Tk()
    root.withdraw()
    win = open_lingolearn(parent=root)
    win.protocol("WM_DELETE_WINDOW", lambda: (shutdown_lingolearn(), root.destroy()))
    root.mainloop()
