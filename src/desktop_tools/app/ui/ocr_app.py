"""Screen OCR tool — YScreenshot-style region capture + Tesseract / Windows Built-in OCR result GUI."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from PIL import Image, ImageTk

_SRC_DIR = Path(__file__).resolve().parents[3]
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from desktop_tools.app.app_windowing import cleanup_hidden_root, create_hidden_root
from desktop_tools.app.config.runtime_flags import SCREENSHOT_DIM_ALPHA
from desktop_tools.shared.capture_privacy import (
    force_window_repaint,
    set_app_windows_capture_exclusion,
    set_widget_capture_exclusion,
)
from desktop_tools.shared.capture_support import capture_desktop_snapshot
from desktop_tools.shared.resources import apply_window_icon, center_window

IS_WINDOWS = sys.platform.startswith("win")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WINDOWS else 0

# Unified light Material palette matching the main Media Downloader GUI
BG_MAIN = "#ffffff"
BG_CARD = "#f5f5f5"
BORDER = "#e0e0e0"
PRIMARY = "#2196F3"
PRIMARY_HOVER = "#1976D2"
SUCCESS = "#4CAF50"
SUCCESS_HOVER = "#388E3C"
TEXT_MAIN = "#333333"
TEXT_MUTED = "#757575"
SELECTION_OUTLINE = "#2196F3"

ocr_overlay_window = None
ocr_result_window = None


# ── OCR Engine Discovery & Execution ─────────────────────────────────────────

def find_tesseract_executable() -> str | None:
    """Return path to ``tesseract`` executable if installed, else None."""
    found = shutil.which("tesseract")
    if found:
        return found
    if IS_WINDOWS:
        candidates = (
            Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
            Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
            Path.home() / "AppData" / "Local" / "Programs" / "Tesseract-OCR" / "tesseract.exe",
        )
        for path in candidates:
            if path.is_file():
                return str(path)
    return None


def _prepare_ocr_image(image: Image.Image) -> Image.Image:
    """Convert to crisp RGB and upscale small screen captures for higher OCR accuracy."""
    rgb = image.convert("RGB")
    w, h = rgb.size
    if w > 0 and h > 0 and (w < 400 or h < 140):
        scale = 2
        rgb = rgb.resize((w * scale, h * scale), Image.Resampling.LANCZOS)
    return rgb


def _run_tesseract_ocr(image_path: Path, tesseract_exe: str, lang: str = "eng") -> str:
    cmd = [tesseract_exe, str(image_path), "stdout", "--psm", "6"]
    if lang:
        cmd.extend(["-l", lang])
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        creationflags=CREATE_NO_WINDOW,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip()
        raise RuntimeError(f"Tesseract OCR failed: {err or f'exit code {proc.returncode}'}")
    return (proc.stdout or "").strip()


_WINRT_OCR_PS = r"""
param([string]$ImagePath)
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($WinRtTask, $ResultType) {
    $asTask = $asTaskGeneric.MakeGenericMethod($ResultType)
    $netTask = $asTask.Invoke($null, @($WinRtTask))
    $netTask.Wait(-1) | Out-Null
    return $netTask.Result
}

$file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($ImagePath)) ([Windows.Storage.StorageFile])
$stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
$decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
$bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
if ($null -eq $engine) {
    $langs = [Windows.Media.Ocr.OcrEngine]::AvailableRecognizerLanguages
    if ($langs.Count -gt 0) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($langs[0])
    }
}
if ($null -eq $engine) {
    throw "No Windows OCR language pack is available."
}
$result = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
$lines = $result.Lines | ForEach-Object { $_.Text }
[Console]::Out.Write(($lines -join "`n"))
"""


def _run_windows_ocr(image_path: Path) -> str:
    if not IS_WINDOWS:
        raise RuntimeError("Windows Built-in OCR is only available on Windows.")
    with tempfile.NamedTemporaryFile("w", suffix=".ps1", delete=False, encoding="utf-8") as ps_file:
        ps_file.write(_WINRT_OCR_PS)
        ps_path = Path(ps_file.name)
    try:
        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ps_path),
                str(image_path),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            creationflags=CREATE_NO_WINDOW,
        )
        if proc.returncode != 0:
            err = (proc.stderr or proc.stdout or "").strip()
            raise RuntimeError(f"Windows OCR failed: {err or f'exit code {proc.returncode}'}")
        return (proc.stdout or "").strip()
    finally:
        try:
            ps_path.unlink(missing_ok=True)
        except OSError:
            pass


def run_ocr_on_image(image: Image.Image, *, engine: str = "auto", lang: str = "eng") -> tuple[str, str]:
    """Run OCR on a PIL Image using Tesseract OCR (preferred if installed) or Windows Built-in OCR.

    Returns ``(extracted_text, engine_label)``.
    """
    prepared = _prepare_ocr_image(image)
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = Path(tmp.name)
    try:
        prepared.save(tmp_path, format="PNG")
        tesseract_exe = find_tesseract_executable()

        if engine == "tesseract":
            if not tesseract_exe:
                raise RuntimeError(
                    "Tesseract OCR is not installed.\n\n"
                    "Switch Engine to 'Auto' or 'Windows Built-in OCR', or install Tesseract OCR."
                )
            return _run_tesseract_ocr(tmp_path, tesseract_exe, lang=lang), "Tesseract OCR"

        if engine == "windows":
            return _run_windows_ocr(tmp_path), "Windows Built-in OCR"

        # Auto: prefer Tesseract OCR when installed, otherwise seamlessly use Windows Built-in OCR
        if tesseract_exe:
            return _run_tesseract_ocr(tmp_path, tesseract_exe, lang=lang), "Tesseract OCR"
        if IS_WINDOWS:
            return _run_windows_ocr(tmp_path), "Windows Built-in OCR"
        raise RuntimeError("Tesseract OCR is not installed. Please install tesseract-ocr.")
    finally:
        try:
            tmp_path.unlink(missing_ok=True)
        except OSError:
            pass


# ── YScreenshot-Style Clean Screen Region Capture Overlay ────────────────────

class ScreenOcrOverlay(tk.Toplevel):
    """Fullscreen dimmed overlay (YScreenshot style) — drag to select text area and run OCR."""

    def __init__(self, parent=None, *, on_captured=None):
        parent, self._standalone_root = create_hidden_root(parent)

        super().__init__(parent)
        self._skip_auto_center = True
        self.withdraw()
        self.overrideredirect(True)
        apply_window_icon(self, app_id="needyamin.media_downloader")
        self.parent_window = parent if isinstance(parent, (tk.Tk, tk.Toplevel)) else None
        self._on_captured = on_captured

        self._capture_privacy_targets = []
        self._hidden_app_windows = []
        self._hide_app_windows_for_capture()

        self.base_image, self.virtual_x, self.virtual_y, self.screen_width, self.screen_height = self._capture_screen()
        self.dimmed_image = Image.blend(
            self.base_image,
            Image.new("RGBA", self.base_image.size, (0, 0, 0, 255)),
            SCREENSHOT_DIM_ALPHA,
        )

        self.background_photo = ImageTk.PhotoImage(self.dimmed_image)
        self.selection_photo = None
        self.selection_image_item = None
        self.selection_border_item = None
        self.selection_label_item = None
        self.selection_handles = []
        self.selection_anchor = None
        self.selection_box = None
        self._drag_job = None

        self.attributes("-topmost", True)
        self.geometry(f"{self.screen_width}x{self.screen_height}+{self.virtual_x}+{self.virtual_y}")
        self.configure(bg="black")

        self.canvas = tk.Canvas(
            self,
            width=self.screen_width,
            height=self.screen_height,
            highlightthickness=0,
            bd=0,
            cursor="crosshair",
            bg="black",
        )
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_image(0, 0, anchor="nw", image=self.background_photo)

        self.bind("<Escape>", lambda _e: self.on_close())
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)

        self.deiconify()
        self.lift()
        self.focus_force()

    def _hide_app_windows_for_capture(self):
        seen = set()
        roots = [w for w in (self._standalone_root, self.parent_window) if w is not None]
        for app_root in roots:
            try:
                self._capture_privacy_targets.extend(set_app_windows_capture_exclusion(app_root, True))
            except Exception as _exc:
                log_swallowed("ocr_app.ScreenOcrOverlay._hide_app_windows_for_capture", _exc)
            candidates = [app_root]
            try:
                candidates.extend(app_root.winfo_children())
            except Exception as _exc:
                log_swallowed("ocr_app.ScreenOcrOverlay._hide_app_windows_for_capture", _exc)
            for win in candidates:
                if win is self or id(win) in seen:
                    continue
                if not isinstance(win, (tk.Tk, tk.Toplevel)):
                    continue
                seen.add(id(win))
                try:
                    if not win.winfo_exists():
                        continue
                    prev_state = str(win.state())
                    if prev_state != "withdrawn":
                        self._hidden_app_windows.append((win, prev_state))
                        win.withdraw()
                except Exception as _exc:
                    log_swallowed("ocr_app.ScreenOcrOverlay._hide_app_windows_for_capture", _exc)
        if self._hidden_app_windows:
            try:
                roots[0].update()
            except Exception as _exc:
                log_swallowed("ocr_app.ScreenOcrOverlay._hide_app_windows_for_capture", _exc)
            time.sleep(0.42)
            try:
                roots[0].update()
            except Exception as _exc:
                log_swallowed("ocr_app.ScreenOcrOverlay._hide_app_windows_for_capture", _exc)

    def _restore_capture_privacy(self):
        for widget in getattr(self, "_capture_privacy_targets", []) or []:
            try:
                set_widget_capture_exclusion(widget, False)
            except Exception as _exc:
                log_swallowed("ocr_app.ScreenOcrOverlay._restore_capture_privacy", _exc)
        self._capture_privacy_targets = []
        for win, prev_state in getattr(self, "_hidden_app_windows", []) or []:
            try:
                if win.winfo_exists():
                    win.deiconify()
                    if prev_state == "zoomed":
                        try:
                            win.state("zoomed")
                        except Exception as _exc:
                            log_swallowed("ocr_app.ScreenOcrOverlay._restore_capture_privacy", _exc)
                    force_window_repaint(win)
                    win.after(80, lambda w=win: force_window_repaint(w))
            except Exception as _exc:
                log_swallowed("ocr_app.ScreenOcrOverlay._restore_capture_privacy", _exc)
        self._hidden_app_windows = []

    def _capture_screen(self):
        try:
            return capture_desktop_snapshot(self)
        except Exception as exc:
            self._restore_capture_privacy()
            self.destroy()
            raise RuntimeError(f"Could not capture the screen: {exc}") from exc

    def _normalize_box(self, start, end, min_size=4):
        x0 = max(0, min(start[0], end[0]))
        y0 = max(0, min(start[1], end[1]))
        x1 = min(self.screen_width, max(start[0], end[0]))
        y1 = min(self.screen_height, max(start[1], end[1]))
        if (x1 - x0) < min_size or (y1 - y0) < min_size:
            return None
        return (int(x0), int(y0), int(x1), int(y1))

    def _update_chrome(self):
        if self.selection_box is None:
            return
        x0, y0, x1, y1 = self.selection_box
        if self.selection_border_item is None:
            self.selection_border_item = self.canvas.create_rectangle(
                x0, y0, x1, y1, outline=SELECTION_OUTLINE, width=2, dash=(8, 4)
            )
        else:
            self.canvas.coords(self.selection_border_item, x0, y0, x1, y1)

        label_text = f"OCR  {x1 - x0} × {y1 - y0}"
        lx, ly = x0 + 8, max(16, y0 - 8)
        if self.selection_label_item is None:
            self.selection_label_item = self.canvas.create_text(
                lx, ly, anchor="sw", fill="#ffffff", font=("Segoe UI", 10, "bold"), text=label_text
            )
        else:
            self.canvas.coords(self.selection_label_item, lx, ly)
            self.canvas.itemconfigure(self.selection_label_item, text=label_text)

        corners = ((x0, y0), (x1, y0), (x0, y1), (x1, y1))
        if len(self.selection_handles) == 4:
            for handle, (cx, cy) in zip(self.selection_handles, corners):
                self.canvas.coords(handle, cx - 3, cy - 3, cx + 3, cy + 3)
        else:
            for cx, cy in corners:
                self.selection_handles.append(
                    self.canvas.create_rectangle(
                        cx - 3, cy - 3, cx + 3, cy + 3, fill="#ffffff", outline=SELECTION_OUTLINE, width=1
                    )
                )

        if self.selection_image_item is not None:
            self.canvas.tag_raise(self.selection_border_item, self.selection_image_item)
            self.canvas.tag_raise(self.selection_label_item, self.selection_border_item)
            for h in self.selection_handles:
                self.canvas.tag_raise(h, self.selection_border_item)

    def _flush_crop_preview(self):
        self._drag_job = None
        if self.selection_box is None:
            return
        x0, y0, x1, y1 = self.selection_box
        crop = self.base_image.crop((x0, y0, x1, y1))
        self.selection_photo = ImageTk.PhotoImage(crop)
        if self.selection_image_item is None:
            self.selection_image_item = self.canvas.create_image(x0, y0, anchor="nw", image=self.selection_photo)
        else:
            self.canvas.coords(self.selection_image_item, x0, y0)
            self.canvas.itemconfigure(self.selection_image_item, image=self.selection_photo)
        self._update_chrome()

    def _on_press(self, event):
        self.selection_anchor = (event.x, event.y)
        self.selection_box = None

    def _on_drag(self, event):
        if self.selection_anchor is None:
            return
        box = self._normalize_box(self.selection_anchor, (event.x, event.y), min_size=4)
        if box is None:
            return
        self.selection_box = box
        self._update_chrome()
        if self._drag_job is None:
            self._drag_job = self.after(24, self._flush_crop_preview)

    def _on_release(self, event):
        if self.selection_anchor is None:
            return
        box = self._normalize_box(self.selection_anchor, (event.x, event.y), min_size=10)
        self.selection_anchor = None
        if box is None:
            return
        cropped = self.base_image.crop(box).copy()
        cb = self._on_captured
        parent_win = self.parent_window
        self.on_close()
        if cb is not None:
            cb(cropped, parent_win)

    def on_close(self):
        global ocr_overlay_window
        if self._drag_job is not None:
            try:
                self.after_cancel(self._drag_job)
            except Exception as _exc:
                log_swallowed("ocr_app.ScreenOcrOverlay.on_close", _exc)
            self._drag_job = None
        try:
            self._restore_capture_privacy()
            self.destroy()
        finally:
            if ocr_overlay_window is self:
                ocr_overlay_window = None
            if self._standalone_root is not None:
                cleanup_hidden_root(self._standalone_root)


# ── Material-Themed OCR Result GUI ───────────────────────────────────────────

ENGINE_OPTIONS = (
    ("auto", "Auto (Tesseract / Windows OCR)"),
    ("tesseract", "Tesseract OCR"),
    ("windows", "Windows Built-in OCR"),
)
ENGINE_BY_LABEL = {label: key for key, label in ENGINE_OPTIONS}
LABEL_BY_ENGINE = {key: label for key, label in ENGINE_OPTIONS}


class OcrResultWindow:
    """Clean Material-themed GUI showing extracted OCR text, preview, copy & save controls."""

    def __init__(self, master: tk.Misc, *, hub_parent=None):
        self.master = master
        self.hub_parent = hub_parent
        self._current_image: Image.Image | None = None
        self._preview_photo: ImageTk.PhotoImage | None = None
        self._ui_queue: queue.Queue = queue.Queue()
        self._poll_job = None
        self._running = False

        self.master.title("Screen OCR")
        self.master.configure(bg=BG_MAIN)
        self.master.minsize(680, 500)
        self.master.geometry("760x560")
        apply_window_icon(self.master, app_id="needyamin.media_downloader")

        self._build_ui()
        self._poll_queue()

    def _make_btn(self, parent, text, command, *, bg="#ffffff", fg=TEXT_MAIN, hover=BORDER, bold=False, padx=12, pady=6):
        btn = tk.Button(
            parent,
            text=text,
            command=command,
            font=("Segoe UI", 9, "bold" if bold else "normal"),
            bg=bg,
            fg=fg,
            activebackground=hover,
            activeforeground=fg,
            relief="flat",
            bd=0,
            highlightthickness=1 if bg == "#ffffff" else 0,
            highlightbackground=BORDER,
            padx=padx,
            pady=pady,
            cursor="hand2",
        )
        btn.bind("<Enter>", lambda _e: btn.configure(bg=hover) if str(btn.cget("state")) != "disabled" else None)
        btn.bind("<Leave>", lambda _e: btn.configure(bg=bg) if str(btn.cget("state")) != "disabled" else None)
        return btn

    def _build_ui(self):
        root = tk.Frame(self.master, bg=BG_MAIN, padx=18, pady=14)
        root.pack(fill="both", expand=True)

        # ── Header ────────────────────────────────────────────────────────
        header = tk.Frame(root, bg=BG_MAIN)
        header.pack(fill="x", pady=(0, 10))

        title_col = tk.Frame(header, bg=BG_MAIN)
        title_col.pack(side="left", fill="x", expand=True)
        tk.Label(title_col, text="Screen OCR", font=("Segoe UI", 17, "bold"), bg=BG_MAIN, fg=PRIMARY).pack(anchor="w")
        self.engine_status_var = tk.StringVar(
            value="Engine ready: Tesseract OCR" if find_tesseract_executable() else "Engine ready: Windows Built-in OCR"
        )
        tk.Label(title_col, textvariable=self.engine_status_var, font=("Segoe UI", 8), bg=BG_MAIN, fg=TEXT_MUTED).pack(anchor="w")

        btn_col = tk.Frame(header, bg=BG_MAIN)
        btn_col.pack(side="right")
        self.capture_btn = self._make_btn(
            btn_col,
            "+ Capture Screen",
            self.capture_again,
            bg=PRIMARY,
            fg="#ffffff",
            hover=PRIMARY_HOVER,
            bold=True,
            padx=14,
            pady=5,
        )
        self.capture_btn.pack(side="left", padx=(0, 6))
        self._make_btn(btn_col, "Open Image...", self.open_image_file, padx=10, pady=5).pack(side="left")

        # ── Preview & Engine Strip ────────────────────────────────────────
        strip = tk.Frame(root, bg=BG_CARD, highlightthickness=1, highlightbackground=BORDER, padx=12, pady=10)
        strip.pack(fill="x", pady=(0, 10))

        self.preview_label = tk.Label(
            strip,
            text="No capture yet",
            font=("Segoe UI", 8),
            bg="#ffffff",
            fg=TEXT_MUTED,
            width=22,
            height=4,
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        self.preview_label.pack(side="left", padx=(0, 12))

        ctrl_col = tk.Frame(strip, bg=BG_CARD)
        ctrl_col.pack(side="left", fill="both", expand=True)

        row_top = tk.Frame(ctrl_col, bg=BG_CARD)
        row_top.pack(fill="x", pady=(0, 6))
        tk.Label(row_top, text="OCR Engine:", font=("Segoe UI", 9, "bold"), bg=BG_CARD, fg=TEXT_MAIN).pack(side="left", padx=(0, 6))
        self.engine_var = tk.StringVar(value=LABEL_BY_ENGINE["auto"])
        self.engine_combo = ttk.Combobox(
            row_top,
            textvariable=self.engine_var,
            values=[lbl for _k, lbl in ENGINE_OPTIONS],
            state="readonly",
            width=28,
            font=("Segoe UI", 9),
        )
        self.engine_combo.pack(side="left", padx=(0, 8))

        self.rerun_btn = self._make_btn(row_top, "Re-run OCR", self.rerun_ocr, padx=10, pady=4)
        self.rerun_btn.pack(side="left")

        row_bot = tk.Frame(ctrl_col, bg=BG_CARD)
        row_bot.pack(fill="x")
        self.info_var = tk.StringVar(value="Drag a region on screen to extract text.")
        tk.Label(row_bot, textvariable=self.info_var, font=("Segoe UI", 8), bg=BG_CARD, fg=TEXT_MUTED, anchor="w").pack(side="left", fill="x", expand=True)

        if not find_tesseract_executable():
            self._make_btn(
                row_bot,
                "Get Tesseract OCR",
                lambda: webbrowser.open("https://github.com/UB-Mannheim/tesseract/wiki"),
                padx=8,
                pady=2,
            ).pack(side="right")

        # ── Extracted Text Editor ─────────────────────────────────────────
        text_shell = tk.Frame(root, bg=BORDER, padx=1, pady=1)
        text_shell.pack(fill="both", expand=True, pady=(0, 10))

        self.text_box = tk.Text(
            text_shell,
            wrap="word",
            font=("Consolas", 11),
            bg="#ffffff",
            fg=TEXT_MAIN,
            insertbackground=PRIMARY,
            relief="flat",
            bd=0,
            padx=12,
            pady=10,
            undo=True,
        )
        vsb = ttk.Scrollbar(text_shell, orient="vertical", command=self.text_box.yview)
        self.text_box.configure(yscrollcommand=vsb.set)
        self.text_box.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # ── Footer Buttons ────────────────────────────────────────────────
        footer = tk.Frame(root, bg=BG_MAIN)
        footer.pack(fill="x")

        self.stats_var = tk.StringVar(value="0 chars • 0 words • 0 lines")
        tk.Label(footer, textvariable=self.stats_var, font=("Segoe UI", 8), bg=BG_MAIN, fg=TEXT_MUTED).pack(side="left")

        self.copy_btn = self._make_btn(
            footer,
            "Copy All Text",
            self.copy_all_text,
            bg=SUCCESS,
            fg="#ffffff",
            hover=SUCCESS_HOVER,
            bold=True,
            padx=16,
            pady=6,
        )
        self.copy_btn.pack(side="right")

        self._make_btn(footer, "Save as .txt", self.save_text, padx=12, pady=6).pack(side="right", padx=(0, 8))
        self._make_btn(footer, "Clear", self.clear_text, padx=10, pady=6).pack(side="right", padx=(0, 8))

        self.text_box.bind("<KeyRelease>", lambda _e: self._update_stats())

    def _update_stats(self):
        txt = self.text_box.get("1.0", "end-1c")
        chars = len(txt)
        words = len(txt.split()) if txt.strip() else 0
        lines = len(txt.splitlines()) if txt else 0
        self.stats_var.set(f"{chars:,} chars • {words:,} words • {lines:,} lines")

    def _update_preview(self, image: Image.Image):
        thumb = image.convert("RGB").copy()
        thumb.thumbnail((170, 68), Image.Resampling.LANCZOS)
        self._preview_photo = ImageTk.PhotoImage(thumb, master=self.master)
        self.preview_label.configure(image=self._preview_photo, text="", width=thumb.width + 6, height=thumb.height + 6)

    def process_image(self, image: Image.Image):
        self._current_image = image
        self._update_preview(image)
        self.rerun_ocr()

    def rerun_ocr(self):
        if self._running or self._current_image is None:
            return
        self._running = True
        self.rerun_btn.configure(state="disabled")
        self.capture_btn.configure(state="disabled")
        self.info_var.set("Recognizing text...")
        self.text_box.delete("1.0", "end")
        self.text_box.insert("1.0", "Extracting text, please wait...")

        engine_key = ENGINE_BY_LABEL.get(self.engine_var.get(), "auto")
        img_copy = self._current_image.copy()

        def _worker():
            try:
                text, used_engine = run_ocr_on_image(img_copy, engine=engine_key)
                self._ui_queue.put(("done", text, used_engine, None))
            except Exception as exc:
                self._ui_queue.put(("done", "", "", str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    def capture_again(self):
        if self._running:
            return
        open_screen_ocr(parent=self.hub_parent or self.master)

    def open_image_file(self):
        if self._running:
            return
        path = filedialog.askopenfilename(
            parent=self.master,
            title="Select Image for OCR",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.tiff *.tif *.gif"), ("All Files", "*.*")],
        )
        if not path:
            return
        try:
            with Image.open(path) as img:
                self.process_image(img.copy())
        except Exception as exc:
            messagebox.showerror("Open Image", f"Could not open image:\n{exc}", parent=self.master)

    def copy_all_text(self):
        txt = self.text_box.get("1.0", "end-1c")
        if not txt.strip():
            return
        self.master.clipboard_clear()
        self.master.clipboard_append(txt)
        self.master.update()
        self.copy_btn.configure(text="Copied!")
        self.master.after(1400, lambda: self.copy_btn.configure(text="Copy All Text") if self.master.winfo_exists() else None)

    def save_text(self):
        txt = self.text_box.get("1.0", "end-1c")
        if not txt.strip():
            messagebox.showinfo("Screen OCR", "No text to save yet.", parent=self.master)
            return
        ts = time.strftime("%Y%m%d-%H%M%S")
        out = filedialog.asksaveasfilename(
            parent=self.master,
            title="Save Extracted Text",
            initialfile=f"ocr-{ts}.txt",
            defaultextension=".txt",
            filetypes=[("Text File", "*.txt")],
        )
        if out:
            Path(out).write_text(txt, encoding="utf-8")
            self.info_var.set(f"Saved text to {Path(out).name}")

    def clear_text(self):
        self.text_box.delete("1.0", "end")
        self._update_stats()

    def _poll_queue(self):
        try:
            while True:
                msg = self._ui_queue.get_nowait()
                if msg[0] == "done":
                    text, used_engine, err = msg[1], msg[2], msg[3]
                    self._running = False
                    self.rerun_btn.configure(state="normal")
                    self.capture_btn.configure(state="normal")
                    self.text_box.delete("1.0", "end")
                    if err:
                        self.info_var.set(f"OCR error: {err}")
                        messagebox.showerror("OCR Error", err, parent=self.master)
                    else:
                        if text:
                            self.text_box.insert("1.0", text)
                            self.info_var.set(f"OCR complete via {used_engine}.")
                        else:
                            self.info_var.set(f"No readable text detected ({used_engine}).")
                        self.engine_status_var.set(f"Last used: {used_engine}")
                    self._update_stats()
        except queue.Empty:
            pass
        if self.master.winfo_exists():
            self._poll_job = self.master.after(60, self._poll_queue)

    def close(self):
        global ocr_result_window
        if self._poll_job is not None:
            try:
                self.master.after_cancel(self._poll_job)
            except Exception as _exc:
                log_swallowed("ocr_app.OcrResultWindow.close", _exc)
            self._poll_job = None
        try:
            self.master.destroy()
        except Exception as _exc:
            log_swallowed("ocr_app.OcrResultWindow.close", _exc)
        if ocr_result_window is self.master:
            ocr_result_window = None


def _show_ocr_result_for_image(cropped: Image.Image, parent=None):
    global ocr_result_window
    if ocr_result_window is not None and ocr_result_window.winfo_exists():
        app = getattr(ocr_result_window, "_ocr_app", None)
        ocr_result_window.deiconify()
        ocr_result_window.lift()
        ocr_result_window.focus_force()
        if app is not None:
            app.process_image(cropped)
        return ocr_result_window

    win = tk.Tk() if parent is None else tk.Toplevel(parent)
    ocr_result_window = win
    app = OcrResultWindow(win, hub_parent=parent)
    win._ocr_app = app
    win.protocol("WM_DELETE_WINDOW", app.close)
    if parent is not None:
        win.after_idle(lambda: center_window(win, parent))
    else:
        win.after_idle(lambda: center_window(win))
    win.lift()
    win.focus_force()
    app.process_image(cropped)
    return win


def open_screen_ocr(parent=None):
    """Open the YScreenshot-style Screen OCR overlay; after selection, opens the OCR result GUI."""
    global ocr_overlay_window

    if ocr_overlay_window is not None and ocr_overlay_window.winfo_exists():
        ocr_overlay_window.lift()
        ocr_overlay_window.focus_force()
        return ocr_overlay_window

    ocr_overlay_window = ScreenOcrOverlay(parent=parent, on_captured=_show_ocr_result_for_image)
    return ocr_overlay_window


def force_close_screen_ocr_if_open() -> None:
    """Close any open Screen OCR overlay or result window (hub shutdown)."""
    for name in ("ocr_overlay_window", "ocr_result_window"):
        win = globals().get(name)
        if win is not None:
            try:
                if win.winfo_exists():
                    if hasattr(win, "on_close"):
                        win.on_close()
                    else:
                        win.destroy()
            except Exception as _exc:
                log_swallowed("ocr_app.force_close_screen_ocr_if_open", _exc)
            globals()[name] = None


if __name__ == "__main__":
    overlay = open_screen_ocr()
    overlay.mainloop()
