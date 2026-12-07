from desktop_tools.shared.crash_report import log_swallowed
import os
import subprocess
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox
from tkinter import ttk

from PIL import Image, ImageOps, features

try:
    from desktop_tools.app.app_windowing import cleanup_hidden_root, create_hidden_root, ensure_src_on_path
except Exception:
    from app_windowing import cleanup_hidden_root, create_hidden_root, ensure_src_on_path

ensure_src_on_path(__file__)

from desktop_tools.shared.resources import apply_window_icon, center_window
from desktop_tools.shared.dependency_progress import DependencyProgressPanel
from desktop_tools.shared.ffmpeg import (
    ensure_managed_ffmpeg,
    find_existing_ffmpeg,
    get_ffmpeg_install_help,
)
from desktop_tools.app.config.runtime_flags import get_tool_theme

IMAGE_CONVERTER_THEME_DEFAULTS = {
    "PRIMARY_BG": "#ffffff",
    "SURFACE_BG": "#e0e0e0",
    "CARD_BG": "#ffffff",
    "SECTION_BG": "#f5f5f5",
    "INPUT_BG": "#ffffff",
    "INPUT_BORDER": "#e0e0e0",
    "ACCENT": "#2196F3",
    "ACCENT_BG": "#2196F3",
    "ACCENT_HOVER": "#1976D2",
    "ACCENT_SOFT": "#E3F2FD",
    "ACCENT_DANGER": "#F44336",
    "ACCENT_DANGER_HOVER": "#D32F2F",
    "SUCCESS": "#4CAF50",
    "WARNING": "#FF9800",
    "WARN_BG": "#FFF8E1",
    "WARN_TEXT": "#B26A00",
    "TEXT_MAIN": "#333333",
    "TEXT_MUTED": "#757575",
    "TEXT_SOFT": "#9E9E9E",
}
IMAGE_THEME = get_tool_theme("image_converter", IMAGE_CONVERTER_THEME_DEFAULTS)
PRIMARY_BG = IMAGE_THEME["PRIMARY_BG"]
SURFACE_BG = IMAGE_THEME["SURFACE_BG"]
CARD_BG = IMAGE_THEME["CARD_BG"]
SECTION_BG = IMAGE_THEME["SECTION_BG"]
INPUT_BG = IMAGE_THEME["INPUT_BG"]
INPUT_BORDER = IMAGE_THEME["INPUT_BORDER"]
ACCENT = IMAGE_THEME["ACCENT"]
ACCENT_BG = IMAGE_THEME["ACCENT_BG"]
ACCENT_HOVER = IMAGE_THEME.get("ACCENT_HOVER", "#1976D2")
ACCENT_SOFT = IMAGE_THEME["ACCENT_SOFT"]
ACCENT_DANGER = IMAGE_THEME["ACCENT_DANGER"]
ACCENT_DANGER_HOVER = IMAGE_THEME.get("ACCENT_DANGER_HOVER", "#D32F2F")
SUCCESS = IMAGE_THEME["SUCCESS"]
WARNING = IMAGE_THEME["WARNING"]
WARN_BG = IMAGE_THEME.get("WARN_BG", "#FFF8E1")
WARN_TEXT = IMAGE_THEME.get("WARN_TEXT", "#B26A00")
TEXT_MAIN = IMAGE_THEME["TEXT_MAIN"]
TEXT_MUTED = IMAGE_THEME["TEXT_MUTED"]
TEXT_SOFT = IMAGE_THEME["TEXT_SOFT"]

# Output choices shown in the Format box; labels map to container extensions.
AVIF_SUPPORTED = features.check("avif")
IMAGE_OUTPUT_FORMATS = [
    ("PNG", ".png"),
    ("JPG", ".jpg"),
    ("WEBP", ".webp"),
    ("GIF", ".gif"),
    ("BMP", ".bmp"),
    ("TIFF", ".tiff"),
    ("ICO", ".ico"),
]
if AVIF_SUPPORTED:
    IMAGE_OUTPUT_FORMATS.append(("AVIF", ".avif"))
IMAGE_OUTPUT_FORMATS = tuple(IMAGE_OUTPUT_FORMATS)
OUTPUT_EXTENSIONS = tuple(ext for _label, ext in IMAGE_OUTPUT_FORMATS)
FORMAT_LABEL_TO_EXT = dict(IMAGE_OUTPUT_FORMATS)
QUALITY_OPTIONS = ("Same as source", "Best (95)", "High (85)", "Medium (75)")
GIF_FPS_OPTIONS = ("Same as source", "15 fps", "12 fps", "10 fps", "8 fps")
GIF_WIDTH_OPTIONS = ("Original", "640 px", "480 px", "320 px")

# Targets that cannot hold an alpha channel — flat-composite onto white.
FLATTEN_EXTS = {".jpg", ".bmp", ".ico"}
LOSSLESS_SOURCE_EXTS = {".png", ".gif", ".bmp", ".tiff", ".ico"}
LOSSLESS_EXTS = {".png", ".bmp", ".tiff", ".gif", ".ico"}

IMAGE_INPUT_FILETYPES = [
    ("Image files", "*.png;*.jpg;*.jpeg;*.webp;*.bmp;*.gif;*.tif;*.tiff;*.ico;*.avif"),
    ("Video files", "*.mp4;*.mkv;*.mov;*.avi;*.webm;*.ts;*.flv;*.wmv;*.m4v"),
    ("All files", "*.*"),
]
VIDEO_EXTS = {".mp4", ".mkv", ".mov", ".avi", ".webm", ".ts", ".flv", ".wmv", ".m4v", ".mts", ".m2ts"}
WINDOW_WIDTH = 520
WINDOW_HEIGHT = 660
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

image_converter_window = None


def normalize_output_ext(value: str) -> str:
    """Map a format label (or raw extension) to a supported output extension."""
    label = str(value or "PNG").strip()
    if label in FORMAT_LABEL_TO_EXT:
        return FORMAT_LABEL_TO_EXT[label]
    ext = label.lower()
    if not ext.startswith("."):
        ext = f".{ext}"
    if ext == ".jpeg":
        ext = ".jpg"
    return ext if ext in OUTPUT_EXTENSIONS else ".png"


def next_output_path(out_dir: str, input_path: str, ext: str) -> str:
    """Pick an output path that does not overwrite the source file."""
    base = Path(input_path).stem
    candidate = Path(out_dir) / f"{base}{ext}"
    try:
        if candidate.resolve() == Path(input_path).resolve():
            candidate = Path(out_dir) / f"{base}_converted{ext}"
    except OSError:
        candidate = Path(out_dir) / f"{base}_converted{ext}"
    index = 1
    while candidate.exists():
        candidate = Path(out_dir) / f"{base}_{index}{ext}"
        index += 1
    return str(candidate)


def resolve_image_params(quality: str, source_ext: str, target_ext: str) -> dict:
    """PIL save keyword arguments for an image->image conversion.

    "Same as source" keeps lossless targets untouched, saves WEBP lossless
    when the source was lossless, and uses a high default for lossy targets.
    Explicit picks override the quality number.
    """
    params: dict = {}
    if target_ext in {".jpg", ".webp"}:
        if quality == "Same as source":
            if target_ext == ".jpg":
                params["quality"] = 95
            else:
                params["quality"] = 90
                params["lossless"] = source_ext in LOSSLESS_SOURCE_EXTS
        else:
            try:
                number = int(quality.split("(")[-1].rstrip(")"))
            except (ValueError, IndexError):
                number = 85
            params["quality"] = number
            if target_ext == ".webp":
                params["lossless"] = False
    return params


def parse_fps_probe(value: str | None) -> float | None:
    """Parse an ffprobe `r_frame_rate` value such as `30000/1001`."""
    text = str(value or "").strip()
    if not text or text == "0/0":
        return None
    try:
        if "/" in text:
            numerator, denominator = text.split("/", 1)
            denominator_value = float(denominator)
            if denominator_value == 0:
                return None
            return float(numerator) / denominator_value
        return float(text)
    except (TypeError, ValueError):
        return None


def build_video_gif_command(ffmpeg_path, input_path, output_path, fps_choice, width_choice, quality, fps_probe=None):
    """High-quality video -> GIF command: palette generated from the stream.

    fps "Same as source" uses the probed stream rate (clamped to 24 so GIFs
    stay sane); width "Original" skips scaling; quality picks palette colors.
    """
    if fps_choice == "Same as source":
        fps = min(24.0, parse_fps_probe(fps_probe) or 12.0)
    else:
        try:
            fps = float(str(fps_choice).split()[0])
        except (ValueError, IndexError):
            fps = 12.0

    if width_choice == "Original":
        scale = ""
    else:
        try:
            width = int(str(width_choice).split()[0])
        except (ValueError, IndexError):
            width = 480
        scale = f"scale={width}:-2:flags=lanczos,"

    colors = 256
    if quality == "High (85)":
        colors = 128
    elif quality == "Medium (75)":
        colors = 64

    fps_part = f"fps={fps},"
    filter_complex = (
        f"[0:v]{fps_part}{scale}split[s0][s1];"
        f"[s0]palettegen=max_colors={colors}[p];"
        f"[s1][p]paletteuse"
    )
    cmd = [
        str(ffmpeg_path), "-y", "-hide_banner", "-progress", "pipe:1", "-nostats",
        "-i", str(input_path),
        "-filter_complex", filter_complex,
        "-loop", "0",
        str(output_path),
    ]
    return cmd


def _flatten_to_rgb(image: Image.Image) -> Image.Image:
    """Composite a transparent image onto white for alpha-less targets."""
    if image.mode == "P":
        image = image.convert("RGBA")
    if image.mode in ("RGBA", "LA"):
        background = Image.new("RGB", image.size, (255, 255, 255))
        background.paste(image, mask=image.split()[-1])
        return background
    if image.mode != "RGB":
        return image.convert("RGB")
    return image


def convert_image_with_pil(input_path, output_path, quality):
    """Convert one image with Pillow. Returns (ok, is_animated)."""
    ext = Path(output_path).suffix.lower()
    pil_format = {
        ".jpg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".bmp": "BMP",
        ".gif": "GIF", ".tiff": "TIFF", ".ico": "ICO", ".avif": "AVIF",
    }.get(ext)
    if not pil_format:
        return False, False

    with Image.open(input_path) as image:
        image.load()
        animated = getattr(image, "n_frames", 1) > 1 if hasattr(image, "n_frames") else False
        if not animated:
            try:
                image = ImageOps.exif_transpose(image)
            except Exception as _exc:
                log_swallowed("image_converter_app.convert_image_with_pil", _exc)
        params = resolve_image_params(quality, Path(input_path).suffix.lower(), ext)

        if animated and ext in {".gif", ".webp", ".png", ".tiff"}:
            # Never re-mode an animated image: convert() would collapse it to
            # one frame. Pillow converts each frame automatically on save.
            params["save_all"] = True
            params.setdefault("loop", 0)
            image.save(output_path, pil_format, **params)
            return True, True

        if ext in FLATTEN_EXTS:
            image = _flatten_to_rgb(image)
        elif ext == ".gif":
            image = image.convert("P", palette=Image.Palette.ADAPTIVE)

        if ext == ".ico":
            # Pillow filters the size list to entries at most the image size;
            # always include something valid, scaling up small images is fine.
            largest = min(image.size[0], image.size[1], 256)
            standard = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
            sizes = [entry for entry in standard if entry[0] <= largest and entry[1] <= largest]
            params.setdefault("sizes", sizes or [(image.size[0], image.size[1])])
        image.save(output_path, pil_format, **params)
        return True, False


class ImageConverterApp(tk.Toplevel):
    def __init__(self, parent=None, default_output_dir=None, auto_prepare_ffmpeg=True):
        parent, self._standalone_root = create_hidden_root(parent)

        super().__init__(parent)
        self.parent_window = parent if isinstance(parent, (tk.Tk, tk.Toplevel)) else None

        self.title("Image Converter")
        self.geometry(f"{WINDOW_WIDTH}x{WINDOW_HEIGHT}")
        self.minsize(WINDOW_WIDTH, WINDOW_HEIGHT)
        self.resizable(False, False)
        self.configure(bg=PRIMARY_BG)
        self.icon_path = apply_window_icon(self, app_id="needyamin.media_downloader")

        initial_output_dir = default_output_dir or os.path.expanduser("~")
        self.output_dir_var = tk.StringVar(value=initial_output_dir)
        self.status_var = tk.StringVar(value="Add images or videos, pick a format, then convert")
        self.dep_var = tk.StringVar(value="")
        self.format_var = tk.StringVar(value="PNG")
        self.quality_var = tk.StringVar(value="Same as source")
        self.gif_fps_var = tk.StringVar(value="Same as source")
        self.gif_width_var = tk.StringVar(value="Original")
        self.ffmpeg_path = None
        self.ffprobe_path = None
        self.files = {}
        self.is_converting = False
        self._warned_download = False
        self._shutdown_event = threading.Event()
        self._ffmpeg_prepare_thread = None
        self._ffmpeg_prepare_lock = threading.Lock()
        self._ffmpeg_ready_event = threading.Event()

        self._configure_style()
        self._build_ui()

        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after_idle(lambda: center_window(self, self._center_parent()))
        if auto_prepare_ffmpeg:
            self._start_background_ffmpeg_prepare()

    def _center_parent(self):
        if self.parent_window and self.parent_window.winfo_exists() and self.parent_window is not self._standalone_root:
            return self.parent_window
        return None

    def _set_status_threadsafe(self, message):
        message = str(message)
        if threading.current_thread() is threading.main_thread():
            self.status_var.set(message)
        else:
            self.after(0, lambda msg=message: self.status_var.set(msg))

    def _show_dep_banner(self, message):
        self.dep_var.set(message)
        if not self.dep_banner.winfo_manager():
            self.dep_banner.pack(fill="x", pady=(0, 8), before=self.body)

    def _hide_dep_banner(self):
        self.dep_var.set("")
        if self.dep_banner.winfo_manager():
            self.dep_banner.pack_forget()

    def _ensure_ffmpeg_ready(self):
        if self.ffmpeg_path and self.ffprobe_path and os.path.isfile(self.ffmpeg_path) and os.path.isfile(self.ffprobe_path):
            self._ffmpeg_ready_event.set()
            return True
        self._set_status_threadsafe("Waiting for FFmpeg dependency download...")
        self._start_background_ffmpeg_prepare()
        return False

    def _warn_dependency_download(self):
        if self._warned_download:
            return
        self._warned_download = True
        self._show_dep_banner("Warning: FFmpeg is missing. Downloading this dependency now (one-time).")
        messagebox.showwarning(
            "Dependency download",
            "FFmpeg is needed for video to GIF conversion.\n\n"
            "It will be downloaded automatically now. This is a one-time setup.\n\n"
            + get_ffmpeg_install_help(),
            parent=self,
        )

    def _background_prepare_ffmpeg(self):
        try:
            self._set_status_threadsafe("Checking FFmpeg...")
            ffmpeg_path, ffprobe_path = find_existing_ffmpeg()
            if ffmpeg_path and ffprobe_path:
                self.ffmpeg_path = ffmpeg_path
                self.ffprobe_path = ffprobe_path
                self._ffmpeg_ready_event.set()
                self.after(0, self._hide_dep_banner)
                self._set_status_threadsafe("FFmpeg is ready.")
                return

            self.after(0, self._warn_dependency_download)
            self.after(
                0,
                lambda: self.dep_progress.show(
                    title="Downloading FFmpeg",
                    message="FFmpeg missing — downloading dependency...",
                    indeterminate=True,
                ),
            )
            self._set_status_threadsafe("FFmpeg missing — downloading dependency...")
            ffmpeg_path, ffprobe_path = ensure_managed_ffmpeg(
                logger=self._set_status_threadsafe,
                progress_callback=self.dep_progress.threadsafe_callback(
                    widget=self,
                    title="Downloading FFmpeg",
                    extra=lambda message, _percent: self._set_status_threadsafe(message),
                ),
            )
            self.ffmpeg_path = ffmpeg_path
            self.ffprobe_path = ffprobe_path
            if ffmpeg_path and ffprobe_path:
                self._ffmpeg_ready_event.set()
                self.after(0, self._hide_dep_banner)
                self.after(0, self.dep_progress.hide)
                self._set_status_threadsafe("FFmpeg downloaded. Ready to convert.")
            else:
                self._ffmpeg_ready_event.clear()
                help_text = get_ffmpeg_install_help()
                self.after(0, self.dep_progress.hide)
                self.after(0, lambda: self._show_dep_banner("FFmpeg download failed. Video to GIF needs it; image conversions still work."))
                self._set_status_threadsafe(help_text)
        except Exception as exc:
            err_msg = str(exc)
            self._ffmpeg_ready_event.clear()
            self.after(0, self.dep_progress.hide)
            self.after(0, lambda m=err_msg: self._show_dep_banner(f"FFmpeg setup failed: {m}"))
            self._set_status_threadsafe(f"FFmpeg setup failed: {err_msg}")

    def _start_background_ffmpeg_prepare(self):
        with self._ffmpeg_prepare_lock:
            if self._ffmpeg_prepare_thread is not None and self._ffmpeg_prepare_thread.is_alive():
                return
            self._ffmpeg_prepare_thread = threading.Thread(
                target=self._background_prepare_ffmpeg,
                daemon=True,
            )
            self._ffmpeg_prepare_thread.start()

    def _status_tag(self, status):
        normalized = (status or "").lower()
        if normalized.startswith("ready"):
            return "status_ready"
        if normalized.startswith("queued") or normalized.startswith("retry"):
            return "status_queued"
        if normalized.startswith("converting"):
            return "status_converting"
        if normalized.startswith("done"):
            return "status_done"
        if normalized.startswith("failed"):
            return "status_failed"
        if normalized.startswith("cancelled"):
            return "status_cancelled"
        return "status_default"

    def _configure_style(self):
        style = ttk.Style(self)
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass

        style.configure("TFrame", background=PRIMARY_BG)
        style.configure("Surface.TFrame", background=SURFACE_BG)
        style.configure("Panel.TFrame", background=CARD_BG)
        style.configure("Section.TFrame", background=SECTION_BG)
        style.configure("Warn.TFrame", background=WARN_BG)
        style.configure("Header.TLabel", background=PRIMARY_BG, foreground=ACCENT, font=("Segoe UI", 16, "bold"))
        style.configure("SubHeader.TLabel", background=PRIMARY_BG, foreground=TEXT_MUTED, font=("Segoe UI", 9))
        style.configure("Warn.TLabel", background=WARN_BG, foreground=WARN_TEXT, font=("Segoe UI", 8), wraplength=480)
        style.configure("FieldLabel.TLabel", background=SECTION_BG, foreground=TEXT_MAIN, font=("Segoe UI", 9, "bold"))
        style.configure(
            "Modern.TEntry",
            fieldbackground=INPUT_BG,
            foreground=TEXT_MAIN,
            bordercolor=INPUT_BORDER,
            lightcolor=INPUT_BORDER,
            darkcolor=INPUT_BORDER,
            insertcolor=ACCENT,
            padding=6,
        )
        style.configure(
            "Modern.TCombobox",
            fieldbackground=INPUT_BG,
            background=SECTION_BG,
            foreground=TEXT_MAIN,
            bordercolor=INPUT_BORDER,
            arrowcolor=ACCENT,
            padding=4,
        )
        style.map(
            "Modern.TCombobox",
            fieldbackground=[("readonly", INPUT_BG)],
            selectbackground=[("readonly", INPUT_BG)],
            selectforeground=[("readonly", TEXT_MAIN)],
            foreground=[("readonly", TEXT_MAIN)],
        )
        style.configure("Accent.TButton", font=("Segoe UI", 9, "bold"), padding=(10, 6), borderwidth=0, background=ACCENT_BG, foreground="#ffffff")
        style.map("Accent.TButton", background=[("active", ACCENT_HOVER), ("disabled", "#BBDEFB")], foreground=[("disabled", "#ffffff")])
        style.configure("Secondary.TButton", font=("Segoe UI", 9), padding=(10, 6), borderwidth=0, background=SECTION_BG, foreground=TEXT_MAIN)
        style.map("Secondary.TButton", background=[("active", INPUT_BORDER), ("disabled", "#f5f5f5")], foreground=[("disabled", TEXT_SOFT)])
        style.configure("Danger.TButton", font=("Segoe UI", 9, "bold"), padding=(10, 6), borderwidth=0, background=ACCENT_DANGER, foreground="#ffffff")
        style.map("Danger.TButton", background=[("active", ACCENT_DANGER_HOVER), ("disabled", "#FFCDD2")], foreground=[("disabled", "#ffffff")])
        style.configure("Treeview", background=CARD_BG, foreground=TEXT_MAIN, fieldbackground=CARD_BG, borderwidth=0, rowheight=26, font=("Segoe UI", 9))
        style.configure("Treeview.Heading", background=SECTION_BG, foreground=TEXT_MAIN, font=("Segoe UI", 8, "bold"), relief="flat", padding=5)
        style.map("Treeview", background=[("selected", ACCENT_SOFT)], foreground=[("selected", ACCENT_HOVER)])
        style.configure("Vertical.TScrollbar", background=INPUT_BORDER, troughcolor=SECTION_BG, borderwidth=0, arrowsize=0)
        style.configure(
            "ImageConverter.Horizontal.TProgressbar",
            troughcolor=SECTION_BG,
            background=ACCENT_BG,
            bordercolor=INPUT_BORDER,
            lightcolor=ACCENT_BG,
            darkcolor=ACCENT_BG,
        )
        style.configure("DepTitle.TLabel", background=PRIMARY_BG, foreground=TEXT_MAIN, font=("Segoe UI", 9, "bold"))
        style.configure("DepStatus.TLabel", background=PRIMARY_BG, foreground=TEXT_MUTED, font=("Segoe UI", 8))

    def _build_ui(self):
        root = ttk.Frame(self, style="TFrame")
        root.pack(fill="both", expand=True, padx=14, pady=12)

        ttk.Label(root, text="Image Converter", style="Header.TLabel").pack(anchor="w")
        ttk.Label(root, textvariable=self.status_var, style="SubHeader.TLabel", wraplength=480, justify="left").pack(anchor="w", pady=(2, 8))

        self.dep_banner = ttk.Frame(root, style="Warn.TFrame", padding=(8, 6))
        ttk.Label(self.dep_banner, textvariable=self.dep_var, style="Warn.TLabel").pack(anchor="w")

        self.body = ttk.Frame(root, style="TFrame")
        self.body.pack(fill="both", expand=True)
        self.dep_progress = DependencyProgressPanel(
            root,
            title_style="DepTitle.TLabel",
            status_style="DepStatus.TLabel",
            bar_style="ImageConverter.Horizontal.TProgressbar",
            wraplength=480,
            layout="pack",
            layout_kwargs={"fill": "x", "pady": (0, 8)},
            before=self.body,
        )

        toolbar = ttk.Frame(self.body, style="TFrame")
        toolbar.pack(fill="x", pady=(0, 6))
        ttk.Button(toolbar, text="Add", style="Accent.TButton", command=self.add_files).pack(side="left")
        ttk.Button(toolbar, text="Remove", style="Secondary.TButton", command=self.remove_selected).pack(side="left", padx=(6, 0))
        ttk.Button(toolbar, text="Clear done", style="Secondary.TButton", command=self.clear_completed).pack(side="left", padx=(6, 0))

        tree_shell = ttk.Frame(self.body, style="Surface.TFrame", padding=1)
        tree_shell.pack(fill="both", expand=True)
        columns = ("name", "status", "progress")
        self.tree = ttk.Treeview(tree_shell, columns=columns, show="headings", selectmode="extended", height=7)
        self.tree.heading("name", text="File")
        self.tree.heading("status", text="Status")
        self.tree.heading("progress", text="")
        self.tree.column("name", width=300, anchor="w")
        self.tree.column("status", width=110, anchor="center")
        self.tree.column("progress", width=60, anchor="center")
        self.tree.tag_configure("status_ready", foreground=TEXT_MAIN)
        self.tree.tag_configure("status_queued", foreground=WARNING)
        self.tree.tag_configure("status_converting", foreground=ACCENT)
        self.tree.tag_configure("status_done", foreground=SUCCESS)
        self.tree.tag_configure("status_failed", foreground=ACCENT_DANGER)
        self.tree.tag_configure("status_cancelled", foreground=TEXT_SOFT)
        self.tree.tag_configure("status_default", foreground=TEXT_MAIN)
        sb = ttk.Scrollbar(tree_shell, orient="vertical", command=self.tree.yview, style="Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        options = ttk.Frame(self.body, style="Section.TFrame", padding=(10, 8))
        options.pack(fill="x", pady=(8, 0))
        options.columnconfigure(1, weight=1)
        options.columnconfigure(3, weight=1)

        ttk.Label(options, text="Format", style="FieldLabel.TLabel").grid(row=0, column=0, sticky="w")
        format_box = ttk.Combobox(
            options,
            textvariable=self.format_var,
            values=[label for label, _ext in IMAGE_OUTPUT_FORMATS],
            state="readonly",
            width=12,
            style="Modern.TCombobox",
        )
        format_box.grid(row=0, column=1, sticky="ew", padx=(8, 12))
        format_box.bind("<<ComboboxSelected>>", lambda _e: self._sync_gif_options())

        ttk.Label(options, text="Quality", style="FieldLabel.TLabel").grid(row=0, column=2, sticky="w")
        ttk.Combobox(
            options,
            textvariable=self.quality_var,
            values=QUALITY_OPTIONS,
            state="readonly",
            width=14,
            style="Modern.TCombobox",
        ).grid(row=0, column=3, sticky="ew", padx=(8, 0))

        self.gif_label = ttk.Label(options, text="GIF fps", style="FieldLabel.TLabel")
        self.gif_fps_box = ttk.Combobox(
            options,
            textvariable=self.gif_fps_var,
            values=GIF_FPS_OPTIONS,
            state="disabled",
            width=14,
            style="Modern.TCombobox",
        )
        self.gif_width_label = ttk.Label(options, text="GIF width", style="FieldLabel.TLabel")
        self.gif_width_box = ttk.Combobox(
            options,
            textvariable=self.gif_width_var,
            values=GIF_WIDTH_OPTIONS,
            state="disabled",
            width=10,
            style="Modern.TCombobox",
        )
        self.gif_label.grid(row=1, column=0, sticky="w", pady=(8, 0))
        self.gif_fps_box.grid(row=1, column=1, sticky="ew", padx=(8, 12), pady=(8, 0))
        self.gif_width_label.grid(row=1, column=2, sticky="w", pady=(8, 0))
        self.gif_width_box.grid(row=1, column=3, sticky="ew", padx=(8, 0), pady=(8, 0))

        ttk.Label(options, text="Save to", style="FieldLabel.TLabel").grid(row=2, column=0, sticky="w", pady=(8, 0))
        ttk.Entry(options, textvariable=self.output_dir_var, style="Modern.TEntry").grid(
            row=2, column=1, columnspan=2, sticky="ew", padx=(8, 8), pady=(8, 0)
        )
        ttk.Button(options, text="Browse", style="Secondary.TButton", command=self.browse_output_dir).grid(
            row=2, column=3, sticky="ew", pady=(8, 0)
        )

        actions = ttk.Frame(self.body, style="TFrame")
        actions.pack(fill="x", pady=(10, 0))
        self.btn_start = ttk.Button(actions, text="Convert", style="Accent.TButton", command=self.start_queue)
        self.btn_start.pack(side="left", fill="x", expand=True)
        self.btn_stop = ttk.Button(actions, text="Stop", style="Danger.TButton", command=self.stop_queue, state="disabled")
        self.btn_stop.pack(side="left", fill="x", expand=True, padx=(8, 0))
        self._sync_gif_options()

    def _sync_gif_options(self):
        gif_selected = normalize_output_ext(self.format_var.get()) == ".gif"
        state = "readonly" if gif_selected else "disabled"
        self.gif_fps_box.config(state=state)
        self.gif_width_box.config(state=state)
        for widget in (self.gif_label, self.gif_width_label):
            widget.config(foreground=TEXT_MAIN if gif_selected else TEXT_SOFT)

    def browse_output_dir(self):
        chosen = filedialog.askdirectory(parent=self)
        if chosen:
            self.output_dir_var.set(chosen)

    def add_files(self):
        paths = filedialog.askopenfilenames(parent=self, title="Select images or videos", filetypes=IMAGE_INPUT_FILETYPES)
        if not paths:
            return
        added = 0
        existing = {data["path"] for data in self.files.values()}
        for path in paths:
            if path in existing:
                continue
            item_id = self.tree.insert("", "end", values=(os.path.basename(path), "Ready", ""), tags=("status_ready",))
            self.files[item_id] = {"path": path, "status": "Ready"}
            added += 1
        self.status_var.set(f"Added {added} file{'s' if added != 1 else ''}.")

    def remove_selected(self):
        for item_id in self.tree.selection():
            if self.files.get(item_id, {}).get("status") == "Converting...":
                messagebox.showwarning("Busy", "Cannot remove a file that is converting.", parent=self)
                continue
            self.tree.delete(item_id)
            self.files.pop(item_id, None)

    def clear_completed(self):
        for item_id in [iid for iid, data in self.files.items() if data["status"] == "Done"]:
            self.tree.delete(item_id)
            del self.files[item_id]

    def start_queue(self):
        if self.is_converting:
            return

        to_process = [iid for iid, data in self.files.items() if data["status"] in ("Ready", "Failed")]
        if not to_process:
            messagebox.showinfo("Image Converter", "Add files first.", parent=self)
            return

        out_dir = self.output_dir_var.get()
        if not os.path.isdir(out_dir):
            if not messagebox.askyesno("Create folder", "Output folder does not exist. Create it?", parent=self):
                return
            os.makedirs(out_dir, exist_ok=True)

        ext = normalize_output_ext(self.format_var.get())
        needs_ffmpeg = any(
            Path(self.files[iid]["path"]).suffix.lower() in VIDEO_EXTS
            for iid in to_process
        )
        if needs_ffmpeg and not self._ensure_ffmpeg_ready():
            preparing = self._ffmpeg_prepare_thread is not None and self._ffmpeg_prepare_thread.is_alive()
            messagebox.showwarning(
                "Dependency download",
                "FFmpeg (needed for video to GIF) is still being downloaded. Wait until the warning clears, then convert."
                if preparing
                else "FFmpeg is required for video to GIF conversion and could not be downloaded.\n\n" + get_ffmpeg_install_help(),
                parent=self,
            )
            if not preparing:
                self._start_background_ffmpeg_prepare()
            return

        self.is_converting = True
        self._shutdown_event.clear()
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.status_var.set(f"Converting to {ext}...")
        threading.Thread(target=self._run_queue, args=(to_process,), daemon=True).start()

    def _run_queue(self, item_ids):
        ext = normalize_output_ext(self.format_var.get())
        quality = self.quality_var.get() if self.quality_var.get() in QUALITY_OPTIONS else "Same as source"
        out_dir = self.output_dir_var.get()
        for item_id in item_ids:
            if self._shutdown_event.is_set():
                self.after(0, self._update_item, item_id, "Cancelled", "")
                continue
            self.after(0, self._update_item, item_id, "Queued", "0%")
            self._convert_file(item_id, self.files[item_id]["path"], out_dir, ext, quality)
        self.after(0, self._on_queue_finished)

    def _on_queue_finished(self):
        self.is_converting = False
        self.btn_start.config(state="normal")
        self.btn_stop.config(state="disabled")
        if self._shutdown_event.is_set():
            self.status_var.set("Stopped.")
        else:
            self.status_var.set("Done.")

    def stop_queue(self):
        if not self.is_converting:
            return
        self.status_var.set("Stopping...")
        self._shutdown_event.set()

    def _update_item(self, item_id, status=None, progress=None):
        if item_id not in self.files:
            return
        values = list(self.tree.item(item_id, "values"))
        if status is not None:
            self.files[item_id]["status"] = status
            values[1] = status
        if progress is not None:
            values[2] = progress
        self.tree.item(item_id, values=values, tags=(self._status_tag(status or values[1]),))

    def _convert_file(self, item_id, input_path, out_dir, ext, quality):
        if self._shutdown_event.is_set():
            self.after(0, self._update_item, item_id, "Cancelled", "")
            return

        self.after(0, self._update_item, item_id, "Converting...", "")
        out_path = next_output_path(out_dir, input_path, ext)
        input_ext = Path(input_path).suffix.lower()
        is_video_input = input_ext in VIDEO_EXTS

        if is_video_input:
            if ext != ".gif":
                self.after(0, self._update_item, item_id, "Failed", "")
                self.after(0, lambda p=input_path: self._set_status_threadsafe(
                    f"{os.path.basename(p)}: videos convert to GIF only."))
                return
            if not self._ensure_ffmpeg_ready():
                self.after(0, self._update_item, item_id, "Failed", "")
                return
            self._convert_video_to_gif(item_id, input_path, out_path, quality)
            return

        self.after(0, self._update_item, item_id, None, "...")
        try:
            ok, _animated = convert_image_with_pil(input_path, out_path, quality)
        except Exception:
            ok = False
        if not ok and not self._shutdown_event.is_set() and self.ffmpeg_path:
            # Odd input Pillow cannot read — try FFmpeg before giving up.
            cmd = [
                str(self.ffmpeg_path), "-y", "-hide_banner", "-nostats",
                "-i", str(input_path), str(out_path),
            ]
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=120, creationflags=_NO_WINDOW,
                )
                ok = result.returncode == 0
            except Exception:
                ok = False

        if ok:
            self.after(0, self._update_item, item_id, "Done", "100%")
        elif self._shutdown_event.is_set():
            self.after(0, self._update_item, item_id, "Cancelled", "")
        else:
            self.after(0, self._update_item, item_id, "Failed", "")

    def _convert_video_to_gif(self, item_id, input_path, out_path, quality):
        duration_sec = self._get_duration(input_path)
        fps_probe = self._get_video_fps(input_path)
        cmd = build_video_gif_command(
            self.ffmpeg_path, input_path, out_path,
            self.gif_fps_var.get(), self.gif_width_var.get(), quality, fps_probe,
        )
        ok = self._run_ffmpeg(item_id, cmd, duration_sec)
        if ok:
            self.after(0, self._update_item, item_id, "Done", "100%")
        elif self._shutdown_event.is_set():
            self.after(0, self._update_item, item_id, "Cancelled", "")
        else:
            self.after(0, self._update_item, item_id, "Failed", "")

    def _run_ffmpeg(self, item_id, cmd, duration_sec):
        try:
            process = subprocess.Popen(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                universal_newlines=True,
                creationflags=_NO_WINDOW,
            )
            for raw_line in process.stdout or []:
                if self._shutdown_event.is_set():
                    process.terminate()
                    return False
                line = raw_line.strip()
                if line.startswith("out_time_ms="):
                    try:
                        seconds = int(line.split("=", 1)[1]) / 1_000_000.0
                        if duration_sec and duration_sec > 0:
                            pct = min(99.0, (seconds / duration_sec) * 100)
                            self.after(0, self._update_item, item_id, None, f"{pct:.0f}%")
                    except ValueError:
                        pass
            process.wait()
            return process.returncode == 0
        except Exception:
            return False

    def _get_duration(self, path):
        if not self.ffprobe_path or not os.path.isfile(self.ffprobe_path):
            return None
        try:
            result = subprocess.run(
                [self.ffprobe_path, "-v", "error", "-show_entries", "format=duration", "-of", "default=noprint_wrappers=1:nokey=1", path],
                capture_output=True,
                text=True,
                creationflags=_NO_WINDOW,
            )
            return float(result.stdout.strip())
        except Exception:
            return None

    def _get_video_fps(self, path):
        if not self.ffprobe_path or not os.path.isfile(self.ffprobe_path):
            return None
        try:
            result = subprocess.run(
                [self.ffprobe_path, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "default=noprint_wrappers=1:nokey=1", path],
                capture_output=True,
                text=True,
                creationflags=_NO_WINDOW,
            )
            return result.stdout.strip() or None
        except Exception:
            return None

    def on_close(self):
        global image_converter_window
        if self.is_converting and not messagebox.askyesno("Exit", "Conversion in progress. Stop and close?", parent=self):
            return
        if self.is_converting:
            self.stop_queue()
        self.destroy()
        if image_converter_window is self:
            image_converter_window = None
        if self._standalone_root is not None:
            cleanup_hidden_root(self._standalone_root)


def force_close_image_converter_if_open() -> None:
    """Close the image converter without confirmation (hub shutdown)."""
    global image_converter_window
    window = image_converter_window
    if window is None:
        return
    try:
        if not window.winfo_exists():
            image_converter_window = None
            return
        if getattr(window, "is_converting", False):
            try:
                window.stop_queue()
            except Exception as _exc:
                log_swallowed("image_converter_app.force_close_image_converter_if_open", _exc)
        standalone = getattr(window, "_standalone_root", None)
        window.destroy()
        if standalone is not None:
            cleanup_hidden_root(standalone)
    except Exception as _exc:
        log_swallowed("image_converter_app.force_close_image_converter_if_open", _exc)
    image_converter_window = None


def open_image_converter_window(parent=None, default_output_dir=None):
    """Open the image converter as a centered child window."""
    global image_converter_window

    if image_converter_window is not None and image_converter_window.winfo_exists():
        if default_output_dir:
            image_converter_window.output_dir_var.set(str(default_output_dir))
        image_converter_window.deiconify()
        center_window(image_converter_window, parent)
        image_converter_window.lift()
        image_converter_window.focus_force()
        return image_converter_window

    image_converter_window = ImageConverterApp(parent=parent, default_output_dir=default_output_dir)
    image_converter_window.after_idle(lambda: center_window(image_converter_window))
    return image_converter_window


if __name__ == "__main__":
    app = open_image_converter_window()
    app.mainloop()
