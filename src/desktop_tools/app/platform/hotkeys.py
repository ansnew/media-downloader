"""Global hotkey constants shared by desktop hub features."""

from __future__ import annotations

from desktop_tools.app.config.runtime_flags import (
    HOTKEY_CONVERTER,
    HOTKEY_DATA_RECOVERY,
    HOTKEY_PDF_MIGRATOR,
    HOTKEY_SCREEN_OCR,
    HOTKEY_RECORD_FINISH,
    HOTKEY_RECORD_PAUSE,
    HOTKEY_SCREENRECORDER,
    HOTKEY_SCREENSHOT,
    HOTKEY_ANIKA,
    HOTKEY_LINGOLEARN,
)

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_ALT = 0x0001
MOD_NOREPEAT = 0x4000

CONVERTER_HOTKEY_ID = 0x5943
AUDIO_CONVERTER_HOTKEY_ID = 0x5944
IMAGE_CONVERTER_HOTKEY_ID = 0x5945
DATA_RECOVERY_HOTKEY_ID = 0x5946
PDF_MIGRATOR_HOTKEY_ID = 0x5947
SCREEN_OCR_HOTKEY_ID = 0x5948
SCREENSHOT_HOTKEY_ID = 0x594D
SCREENRECORDER_HOTKEY_ID = 0x5952
ANIKA_HOTKEY_ID = 0x5955
LINGOLEARN_HOTKEY_ID = 0x5956
YSCREENRECORDER_FINISH_HOTKEY_ID = 0x5953
YSCREENRECORDER_PAUSE_HOTKEY_ID = 0x5950

_FUNCTION_KEY_VKS = {f"F{n}": 0x70 + (n - 1) for n in range(1, 13)}
_VK_TO_FUNCTION_KEY = {vk: name for name, vk in _FUNCTION_KEY_VKS.items()}


def parse_hotkey(combo: str, fallback_label: str = "") -> tuple[int, int, str]:
    """Parse hotkey combo text into Win32 modifiers, VK code, and display label.

    Returns ``(0, 0, "")`` when ``combo`` is empty and ``fallback_label`` is empty.
    """
    if not isinstance(combo, str):
        combo = fallback_label
    normalized = combo.strip()
    if not normalized:
        normalized = (fallback_label or "").strip()
    if not normalized:
        return 0, 0, ""

    parts = [part.strip() for part in normalized.replace(" ", "").split("+") if part.strip()]
    if not parts:
        return 0, 0, ""

    modifiers = MOD_NOREPEAT
    key_part = parts[-1]
    modifier_parts = parts[:-1]

    for modifier in modifier_parts:
        upper = modifier.upper()
        if upper in {"CTRL", "CONTROL"}:
            modifiers |= MOD_CONTROL
        elif upper == "SHIFT":
            modifiers |= MOD_SHIFT
        elif upper == "ALT":
            modifiers |= MOD_ALT

    upper_key = key_part.upper()
    if upper_key in _FUNCTION_KEY_VKS:
        vk_code = _FUNCTION_KEY_VKS[upper_key]
        key_label = upper_key
    elif len(key_part) == 1 and key_part.isalnum():
        vk_code = ord(upper_key)
        key_label = upper_key
    elif fallback_label:
        fb_key = fallback_label.replace(" ", "").split("+")[-1].upper()
        if fb_key in _FUNCTION_KEY_VKS:
            vk_code = _FUNCTION_KEY_VKS[fb_key]
            key_label = fb_key
        else:
            vk_code = ord(fb_key[-1])
            key_label = chr(vk_code)
    else:
        return 0, 0, ""

    label_parts = []
    if modifiers & MOD_CONTROL:
        label_parts.append("Ctrl")
    if modifiers & MOD_SHIFT:
        label_parts.append("Shift")
    if modifiers & MOD_ALT:
        label_parts.append("Alt")
    label_parts.append(key_label)
    label = "+".join(label_parts)
    return modifiers, vk_code, label


_parse_hotkey = parse_hotkey


CONVERTER_HOTKEY_MODIFIERS, CONVERTER_HOTKEY_VK, CONVERTER_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_CONVERTER,
    "Ctrl+Shift+V",
)
DATA_RECOVERY_HOTKEY_MODIFIERS, DATA_RECOVERY_HOTKEY_VK, DATA_RECOVERY_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_DATA_RECOVERY,
    "Ctrl+Shift+D",
)
PDF_MIGRATOR_HOTKEY_MODIFIERS, PDF_MIGRATOR_HOTKEY_VK, PDF_MIGRATOR_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_PDF_MIGRATOR,
    "Ctrl+Shift+G",
)
SCREEN_OCR_HOTKEY_MODIFIERS, SCREEN_OCR_HOTKEY_VK, SCREEN_OCR_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_SCREEN_OCR,
    "Ctrl+Shift+O",
)
SCREENSHOT_HOTKEY_MODIFIERS, SCREENSHOT_HOTKEY_VK, SCREENSHOT_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_SCREENSHOT,
    "Ctrl+Shift+Y",
)
SCREENRECORDER_HOTKEY_MODIFIERS, SCREENRECORDER_HOTKEY_VK, SCREENRECORDER_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_SCREENRECORDER,
    "Ctrl+Shift+R",
)
ANIKA_HOTKEY_MODIFIERS, ANIKA_HOTKEY_VK, ANIKA_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_ANIKA,
    "Ctrl+Shift+A",
)
LINGOLEARN_HOTKEY_MODIFIERS, LINGOLEARN_HOTKEY_VK, LINGOLEARN_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_LINGOLEARN,
    "Ctrl+Shift+L",
)
YSCREENRECORDER_PAUSE_HOTKEY_MODIFIERS, YSCREENRECORDER_PAUSE_HOTKEY_VK, YSCREENRECORDER_PAUSE_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_RECORD_PAUSE,
    "Ctrl+Shift+P",
)
YSCREENRECORDER_FINISH_HOTKEY_MODIFIERS, YSCREENRECORDER_FINISH_HOTKEY_VK, YSCREENRECORDER_FINISH_HOTKEY_LABEL = _parse_hotkey(
    HOTKEY_RECORD_FINISH,
    "Ctrl+Shift+S",
)

