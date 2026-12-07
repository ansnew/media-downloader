"""Unit and smoke checks for the Screen OCR tool."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import sys
import tkinter as tk
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_ocr_recognition() -> None:
    from desktop_tools.app.ui.ocr_app import run_ocr_on_image

    img = Image.new("RGB", (600, 140), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("segoeui.ttf", size=44)
    except Exception:
        font = ImageFont.load_default()
    draw.text((30, 40), "Hello Screen OCR 2026", fill=(0, 0, 0), font=font)

    text, engine = run_ocr_on_image(img, engine="auto")
    assert "Hello" in text and "OCR" in text, f"Unexpected OCR output: {text!r}"
    print(f"OK ocr: recognized {text!r} via {engine}")


def check_ocr_result_ui() -> None:
    from desktop_tools.app.ui.ocr_app import OcrResultWindow

    root = tk.Tk()
    root.withdraw()
    try:
        app = OcrResultWindow(root)
        root.update_idletasks()
        app.close()
    except Exception:
        try:
            root.destroy()
        except Exception as _exc:
            log_swallowed("ocr_checks.check_ocr_result_ui", _exc)
        raise
    print("OK ocr: result UI builds cleanly")


def main() -> None:
    _ensure_src_on_path()
    check_ocr_recognition()
    check_ocr_result_ui()
    print("OCR checks passed.")


if __name__ == "__main__":
    main()
