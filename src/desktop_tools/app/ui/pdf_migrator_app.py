"""Migrate PDF — combine images and PDFs with auto-numbering and drag-to-reorder into a single PDF."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import io
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

from PIL import Image, ImageDraw, ImageFont, ImageOps, ImageTk

_SRC_DIR = Path(__file__).resolve().parents[3]
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from desktop_tools.shared.resources import apply_window_icon, center_window

try:
    from pypdf import PdfReader, PdfWriter
    PYPDF_AVAILABLE = True
except Exception:
    PdfReader = None
    PdfWriter = None
    PYPDF_AVAILABLE = False

IS_WINDOWS = sys.platform.startswith("win")

# Unified light Material palette matching the main Media Downloader GUI
BG_MAIN = "#ffffff"
BG_CARD = "#f5f5f5"
BORDER = "#e0e0e0"
PRIMARY = "#2196F3"
PRIMARY_HOVER = "#1976D2"
SUCCESS = "#4CAF50"
SUCCESS_HOVER = "#388E3C"
DANGER = "#F44336"
DANGER_HOVER = "#D32F2F"
TEXT_MAIN = "#333333"
TEXT_MUTED = "#757575"

IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif", ".tiff", ".tif", ".ico", ".jfif",
}
PDF_EXTENSIONS = {".pdf"}
SUPPORTED_EXTENSIONS = IMAGE_EXTENSIONS | PDF_EXTENSIONS

# Page sizes in points (72 pt = 1 inch), rendered at 150 DPI for crisp image fitting
PAGE_MODES = (
    ("original", "Original Image Size (Best Quality)"),
    ("a4_portrait", "A4 Portrait (210 × 297 mm)"),
    ("a4_landscape", "A4 Landscape (297 × 210 mm)"),
    ("letter_portrait", "US Letter (8.5 × 11 in)"),
)
PAGE_MODE_BY_LABEL = {label: key for key, label in PAGE_MODES}
PAGE_LABEL_BY_KEY = {key: label for key, label in PAGE_MODES}

_PAGE_PX_AT_150DPI: dict[str, tuple[int, int]] = {
    "a4_portrait": (1240, 1754),
    "a4_landscape": (1754, 1240),
    "letter_portrait": (1275, 1650),
}

pdf_migrator_window = None


def _format_size(size_bytes: int) -> str:
    val = float(max(0, int(size_bytes)))
    for unit in ("B", "KB", "MB", "GB"):
        if val < 1024.0 or unit == "GB":
            return f"{int(val)} B" if unit == "B" else f"{val:.1f} {unit}"
        val /= 1024.0
    return f"{int(size_bytes)} B"


@dataclass
class PdfSourceItem:
    item_id: str
    path: Path
    kind: str         # "PDF" | "Image"
    details: str      # e.g. "4 pages" or "1920 × 1080"
    size_bytes: int
    page_count: int
    thumb_pil: Image.Image | None = None


def _load_badge_font(size: int = 12):
    for name in ("segoeuib.ttf", "arialbd.ttf", "DejaVuSans-Bold.ttf", "segoeui.ttf"):
        try:
            return ImageFont.truetype(name, size=size)
        except Exception:
            continue
    return ImageFont.load_default()


def _frame_thumbnail(pil_img: Image.Image, box_size: int = 44) -> Image.Image:
    """Fit ``pil_img`` cleanly inside a crisp white bordered ``box_size x box_size`` card."""
    img = ImageOps.exif_transpose(pil_img)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        bg = Image.new("RGB", rgba.size, (255, 255, 255))
        bg.paste(rgba, mask=rgba.split()[3])
        rgb = bg
    else:
        rgb = img.convert("RGB")

    rgb.thumbnail((box_size - 4, box_size - 4), Image.Resampling.LANCZOS)
    card = Image.new("RGBA", (box_size, box_size), (255, 255, 255, 255))
    ox = (box_size - rgb.width) // 2
    oy = (box_size - rgb.height) // 2
    card.paste(rgb, (ox, oy))
    draw = ImageDraw.Draw(card)
    draw.rectangle((0, 0, box_size - 1, box_size - 1), outline=(210, 215, 222, 255), width=1)
    return card


def _make_pdf_placeholder_thumb(page_count: int, box_size: int = 44) -> Image.Image:
    """Render a clean miniature PDF page preview card when page 1 has no embedded raster image."""
    card = Image.new("RGBA", (box_size, box_size), (255, 255, 255, 255))
    draw = ImageDraw.Draw(card)
    draw.rectangle((0, 0, box_size - 1, box_size - 1), outline=(210, 215, 222, 255), width=1)
    # Red PDF top bar
    draw.rectangle((1, 1, box_size - 2, 14), fill=(229, 57, 53, 255))
    font_sm = _load_badge_font(9)
    draw.text((box_size // 2, 7), "PDF", fill=(255, 255, 255, 255), font=font_sm, anchor="mm")
    # Miniature document text lines
    for y, w in ((20, 30), (26, 26), (32, 20)):
        draw.line((7, y, 7 + w, y), fill=(195, 200, 208, 255), width=2)
    # Page count pill in bottom-right
    pg_text = f"{page_count}p"
    draw.text((box_size - 4, box_size - 4), pg_text, fill=(117, 117, 117, 255), font=font_sm, anchor="rb")
    return card


def build_source_thumbnail(path: Path, kind: str, page_count: int = 1, box_size: int = 44) -> Image.Image:
    """Build a crisp ``44x44`` thumbnail for an image or PDF (extracting page 1 image if present)."""
    if kind == "Image":
        try:
            with Image.open(path) as img:
                return _frame_thumbnail(img, box_size=box_size)
        except Exception as _exc:
            log_swallowed("pdf_migrator_app.build_source_thumbnail", _exc)

    if kind == "PDF" and PYPDF_AVAILABLE and PdfReader is not None:
        try:
            reader = PdfReader(str(path))
            if reader.pages:
                page0 = reader.pages[0]
                imgs = getattr(page0, "images", None)
                if imgs:
                    first = imgs[0]
                    raw_img = getattr(first, "image", None)
                    if raw_img is None and getattr(first, "data", None):
                        raw_img = Image.open(io.BytesIO(first.data))
                    if raw_img is not None:
                        thumb = _frame_thumbnail(raw_img, box_size=box_size)
                        # Small red PDF corner tag so PDFs stay visually distinct from images
                        d = ImageDraw.Draw(thumb)
                        d.rectangle((1, 1, 20, 11), fill=(229, 57, 53, 235))
                        d.text((10, 6), "PDF", fill=(255, 255, 255, 255), font=_load_badge_font(7), anchor="mm")
                        return thumb
        except Exception as _exc:
            log_swallowed("pdf_migrator_app.build_source_thumbnail", _exc)
    return _make_pdf_placeholder_thumb(page_count, box_size=box_size)


def _compose_serial_and_thumb(serial_num: int, thumb: Image.Image) -> Image.Image:
    """Compose ``#1`` serial label on the left followed immediately by the thumbnail preview."""
    w, h = 92, 48
    strip = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    draw = ImageDraw.Draw(strip)
    # Soft blue serial pill on the left
    draw.rounded_rectangle((2, 12, 38, 36), radius=6, fill=(227, 242, 253, 255), outline=(144, 202, 249, 255), width=1)
    draw.text((20, 24), f"#{serial_num}", fill=(25, 118, 210, 255), font=_load_badge_font(11), anchor="mm")
    # Thumbnail preview right after serial
    strip.alpha_composite(thumb, dest=(44, 2))
    return strip


def inspect_source_file(file_path: Path, item_id: str) -> PdfSourceItem | None:
    """Inspect a PDF or image file and return its metadata + preview thumbnail for the queue."""
    path = Path(file_path)
    if not path.is_file():
        return None
    ext = path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        return None

    size_bytes = path.stat().st_size
    if ext in PDF_EXTENSIONS:
        pages = 1
        if PYPDF_AVAILABLE and PdfReader is not None:
            try:
                reader = PdfReader(str(path))
                pages = max(1, len(reader.pages))
            except Exception:
                pages = 1
        thumb = build_source_thumbnail(path, "PDF", page_count=pages)
        return PdfSourceItem(
            item_id=item_id,
            path=path,
            kind="PDF",
            details=f"{pages} page" + ("s" if pages != 1 else ""),
            size_bytes=size_bytes,
            page_count=pages,
            thumb_pil=thumb,
        )

    details = "Image"
    try:
        with Image.open(path) as img:
            w, h = img.size
            details = f"{w} × {h}"
    except Exception as _exc:
        log_swallowed("pdf_migrator_app.inspect_source_file", _exc)
    thumb = build_source_thumbnail(path, "Image", page_count=1)
    return PdfSourceItem(
        item_id=item_id,
        path=path,
        kind="Image",
        details=details,
        size_bytes=size_bytes,
        page_count=1,
        thumb_pil=thumb,
    )


def _image_to_pdf_bytes(image_path: Path, page_mode: str = "original") -> bytes:
    """Convert an image into a single-page PDF byte buffer with EXIF orientation & white alpha flattening."""
    with Image.open(image_path) as raw_img:
        img = ImageOps.exif_transpose(raw_img)
        if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
            rgba = img.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.split()[3])
            rgb = bg
        else:
            rgb = img.convert("RGB")

        if page_mode in _PAGE_PX_AT_150DPI:
            pw, ph = _PAGE_PX_AT_150DPI[page_mode]
            margin = 48
            max_w = max(100, pw - margin * 2)
            max_h = max(100, ph - margin * 2)
            fitted = rgb.copy()
            fitted.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (pw, ph), (255, 255, 255))
            ox = (pw - fitted.width) // 2
            oy = (ph - fitted.height) // 2
            canvas.paste(fitted, (ox, oy))
            final_img = canvas
            resolution = 150.0
        else:
            final_img = rgb
            resolution = 100.0

        buf = io.BytesIO()
        final_img.save(buf, format="PDF", resolution=resolution)
        return buf.getvalue()


def migrate_to_single_pdf(
    items: list[PdfSourceItem],
    output_path: Path,
    *,
    page_mode: str = "original",
    on_progress: Callable[[float, str], None] | None = None,
) -> tuple[Path, int]:
    """Merge all PDFs and images in ``items`` (exact order) into ``output_path``.

    Returns ``(output_path, total_pages_written)``.
    """
    if not items:
        raise ValueError("Add at least one image or PDF before migrating.")
    if not PYPDF_AVAILABLE or PdfWriter is None or PdfReader is None:
        raise RuntimeError("pypdf is not installed. Run: pip install pypdf")

    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    writer = PdfWriter()
    total = len(items)
    total_pages = 0

    for idx, item in enumerate(items, start=1):
        if on_progress:
            on_progress(((idx - 1) / total) * 92.0, f"Processing #{idx}/{total}: {item.path.name}")

        if item.kind == "PDF":
            reader = PdfReader(str(item.path))
            for page in reader.pages:
                writer.add_page(page)
                total_pages += 1
        else:
            pdf_bytes = _image_to_pdf_bytes(item.path, page_mode=page_mode)
            reader = PdfReader(io.BytesIO(pdf_bytes))
            for page in reader.pages:
                writer.add_page(page)
                total_pages += 1

    if on_progress:
        on_progress(95.0, f"Writing {output_path.name}...")

    with output_path.open("wb") as handle:
        writer.write(handle)

    if on_progress:
        on_progress(100.0, f"Done — {total_pages} page(s) saved to {output_path.name}")
    return output_path, total_pages


class PdfMigratorWindow:
    """Material-themed Migrate PDF tool with auto-numbering and drag-to-reorder."""

    def __init__(self, master: tk.Misc, *, default_output_dir: str | None = None):
        self.master = master
        self.default_output_dir = default_output_dir or str(Path.home() / "Downloads")
        self._items: list[PdfSourceItem] = []
        self._row_photos: list[ImageTk.PhotoImage] = []
        self._id_counter = 0
        self._drag_iid: str | None = None
        self._ui_queue: queue.Queue = queue.Queue()
        self._busy = False
        self._poll_job = None
        self._last_output_path: Path | None = None

        self.master.title("Migrate PDF")
        self.master.configure(bg=BG_MAIN)
        self.master.minsize(780, 560)
        self.master.geometry("880x620")
        apply_window_icon(self.master, app_id="needyamin.media_downloader")

        self._configure_styles()
        self._build_ui()
        self._poll_queue()

    def _configure_styles(self):
        style = ttk.Style(self.master)
        try:
            style.theme_use("clam")
        except Exception as _exc:
            log_swallowed("pdf_migrator_app.PdfMigratorWindow._configure_styles", _exc)
        style.configure(
            "PDF.Treeview",
            background=BG_MAIN,
            fieldbackground=BG_MAIN,
            foreground=TEXT_MAIN,
            rowheight=54,
            bordercolor=BORDER,
            font=("Segoe UI", 9),
        )
        style.configure(
            "PDF.Treeview.Heading",
            background=BG_CARD,
            foreground=TEXT_MAIN,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "PDF.Treeview",
            background=[("selected", "#E3F2FD")],
            foreground=[("selected", TEXT_MAIN)],
        )
        style.configure(
            "PDF.Horizontal.TProgressbar",
            troughcolor=BG_CARD,
            background=PRIMARY,
            bordercolor=BORDER,
            lightcolor=PRIMARY,
            darkcolor=PRIMARY,
        )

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
        header.pack(fill="x", pady=(0, 12))

        tk.Label(
            header,
            text="Migrate PDF",
            font=("Segoe UI", 17, "bold"),
            bg=BG_MAIN,
            fg=PRIMARY,
        ).pack(anchor="w")
        tk.Label(
            header,
            text="Add any images or PDFs, drag rows up/down to change their serial number, then migrate into one PDF.",
            font=("Segoe UI", 9),
            bg=BG_MAIN,
            fg=TEXT_MUTED,
        ).pack(anchor="w")

        # ── Action Toolbar Card ───────────────────────────────────────────
        bar = tk.Frame(
            root,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=12,
            pady=10,
        )
        bar.pack(fill="x", pady=(0, 10))

        self.add_files_btn = self._make_btn(
            bar,
            "+ Add Images / PDFs",
            self.add_files,
            bg=PRIMARY,
            fg="#ffffff",
            hover=PRIMARY_HOVER,
            bold=True,
            padx=14,
            pady=5,
        )
        self.add_files_btn.pack(side="left", padx=(0, 8))

        self.add_folder_btn = self._make_btn(bar, "+ Add Folder", self.add_folder, padx=12, pady=5)
        self.add_folder_btn.pack(side="left", padx=(0, 14))

        self.up_btn = self._make_btn(bar, "↑ Move Up", lambda: self.move_selected(-1), padx=10, pady=5)
        self.up_btn.pack(side="left", padx=(0, 6))

        self.down_btn = self._make_btn(bar, "↓ Move Down", lambda: self.move_selected(1), padx=10, pady=5)
        self.down_btn.pack(side="left", padx=(0, 14))

        self.clear_btn = self._make_btn(bar, "Clear All", self.clear_all, padx=10, pady=5)
        self.clear_btn.pack(side="right")

        self.remove_btn = self._make_btn(
            bar,
            "Remove",
            self.remove_selected,
            bg="#ffffff",
            fg=DANGER,
            hover="#FFEBEE",
            padx=10,
            pady=5,
        )
        self.remove_btn.pack(side="right", padx=(0, 6))

        # ── Reorderable List Table ────────────────────────────────────────
        table_frame = tk.Frame(root, bg=BORDER, padx=1, pady=1)
        table_frame.pack(fill="both", expand=True, pady=(0, 10))

        cols = ("name", "kind", "details", "size", "folder")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="tree headings", style="PDF.Treeview", selectmode="browse")
        self.tree.heading("#0", text="#   Preview")
        self.tree.heading("name", text="File Name (Drag Row to Reorder)")
        self.tree.heading("kind", text="Type")
        self.tree.heading("details", text="Pages / Size")
        self.tree.heading("size", text="File Size")
        self.tree.heading("folder", text="Location")

        self.tree.column("#0", width=116, minwidth=108, anchor="w", stretch=False)
        self.tree.column("name", width=250, minwidth=150, anchor="w")
        self.tree.column("kind", width=68, minwidth=58, anchor="center", stretch=False)
        self.tree.column("details", width=105, minwidth=85, anchor="center", stretch=False)
        self.tree.column("size", width=82, minwidth=70, anchor="e", stretch=False)
        self.tree.column("folder", width=220, minwidth=110, anchor="w")

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        # Drag-and-drop row reordering + keyboard shortcuts
        self.tree.bind("<ButtonPress-1>", self._on_drag_start)
        self.tree.bind("<B1-Motion>", self._on_drag_motion)
        self.tree.bind("<ButtonRelease-1>", self._on_drag_end)
        self.tree.bind("<Delete>", lambda _e: self.remove_selected())
        self.master.bind("<Alt-Up>", lambda _e: self.move_selected(-1))
        self.master.bind("<Alt-Down>", lambda _e: self.move_selected(1))

        # ── Footer Options + Migrate Button ───────────────────────────────
        footer = tk.Frame(
            root,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=14,
            pady=12,
        )
        footer.pack(fill="x")

        opt_row = tk.Frame(footer, bg=BG_CARD)
        opt_row.pack(fill="x", pady=(0, 10))

        tk.Label(opt_row, text="Image Page Size:", font=("Segoe UI", 9, "bold"), bg=BG_CARD, fg=TEXT_MAIN).pack(side="left", padx=(0, 8))
        self.page_mode_var = tk.StringVar(value=PAGE_LABEL_BY_KEY["original"])
        self.page_combo = ttk.Combobox(
            opt_row,
            textvariable=self.page_mode_var,
            values=[label for _k, label in PAGE_MODES],
            state="readonly",
            width=32,
            font=("Segoe UI", 9),
        )
        self.page_combo.pack(side="left")

        self.summary_var = tk.StringVar(value="0 files • 0 pages total")
        tk.Label(
            opt_row,
            textvariable=self.summary_var,
            font=("Segoe UI", 9, "bold"),
            bg=BG_CARD,
            fg=PRIMARY,
        ).pack(side="right")

        prog_row = tk.Frame(footer, bg=BG_CARD)
        prog_row.pack(fill="x")

        left_col = tk.Frame(prog_row, bg=BG_CARD)
        left_col.pack(side="left", fill="x", expand=True, padx=(0, 14))

        self.status_var = tk.StringVar(value="Add images or PDFs, drag rows to set order, then click Migrate to Single PDF.")
        tk.Label(
            left_col,
            textvariable=self.status_var,
            font=("Segoe UI", 8),
            bg=BG_CARD,
            fg=TEXT_MUTED,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        self.progress = ttk.Progressbar(
            left_col,
            orient="horizontal",
            mode="determinate",
            maximum=100.0,
            style="PDF.Horizontal.TProgressbar",
        )
        self.progress.pack(fill="x")

        self.migrate_btn = self._make_btn(
            prog_row,
            "Migrate to Single PDF",
            self.start_migrate,
            bg=SUCCESS,
            fg="#ffffff",
            hover=SUCCESS_HOVER,
            bold=True,
            padx=18,
            pady=7,
        )
        self.migrate_btn.pack(side="right")

    def _next_id(self) -> str:
        self._id_counter += 1
        return f"pdf_item_{self._id_counter}"

    def _refresh_tree(self, select_iid: str | None = None):
        """Re-render rows with auto-incremented serial badges + thumbnail previews."""
        self.tree.delete(*self.tree.get_children())
        self._row_photos = []
        total_pages = 0
        for idx, item in enumerate(self._items, start=1):
            total_pages += item.page_count
            thumb = item.thumb_pil or _make_pdf_placeholder_thumb(item.page_count)
            badge_img = _compose_serial_and_thumb(idx, thumb)
            photo = ImageTk.PhotoImage(badge_img, master=self.master)
            self._row_photos.append(photo)
            self.tree.insert(
                "",
                "end",
                iid=item.item_id,
                text="",
                image=photo,
                values=(
                    item.path.name,
                    item.kind,
                    item.details,
                    _format_size(item.size_bytes),
                    str(item.path.parent),
                ),
            )
        if select_iid and self.tree.exists(select_iid):
            self.tree.selection_set(select_iid)
            self.tree.focus(select_iid)
            self.tree.see(select_iid)
        f_word = "file" if len(self._items) == 1 else "files"
        p_word = "page" if total_pages == 1 else "pages"
        self.summary_var.set(f"{len(self._items)} {f_word} • {total_pages} {p_word} total")

    def _add_paths(self, paths: list[Path]):
        added = 0
        last_id = None
        for path in paths:
            item = inspect_source_file(path, self._next_id())
            if item is not None:
                self._items.append(item)
                last_id = item.item_id
                added += 1
        if added:
            self._refresh_tree(select_iid=last_id)
            self.status_var.set(f"Added {added} file(s). Drag any row to reorder serial numbers.")

    def add_files(self):
        if self._busy:
            return
        file_paths = filedialog.askopenfilenames(
            parent=self.master,
            title="Select Images and/or PDFs to Migrate",
            filetypes=[
                ("Images & PDFs", "*.pdf *.png *.jpg *.jpeg *.webp *.bmp *.gif *.tiff *.tif *.ico *.jfif"),
                ("PDF Files", "*.pdf"),
                ("Images", "*.png *.jpg *.jpeg *.webp *.bmp *.gif *.tiff *.tif *.ico *.jfif"),
                ("All Files", "*.*"),
            ],
        )
        if file_paths:
            self._add_paths([Path(p) for p in file_paths])

    def add_folder(self):
        if self._busy:
            return
        folder = filedialog.askdirectory(parent=self.master, title="Select Folder Containing Images / PDFs")
        if not folder:
            return
        files = sorted(
            (p for p in Path(folder).iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTENSIONS),
            key=lambda p: p.name.lower(),
        )
        if not files:
            messagebox.showinfo("Migrate PDF", "No supported images or PDF files found in that folder.", parent=self.master)
            return
        self._add_paths(files)

    # ── Drag-to-Reorder Serial Handlers ───────────────────────────────────

    def _on_drag_start(self, event):
        if self._busy:
            return
        row = self.tree.identify_row(event.y)
        if row:
            self._drag_iid = row
            self.tree.configure(cursor="fleur")
        else:
            self._drag_iid = None

    def _on_drag_motion(self, event):
        if self._busy or not self._drag_iid:
            return
        target = self.tree.identify_row(event.y)
        if not target or target == self._drag_iid:
            return
        src_idx = next((i for i, it in enumerate(self._items) if it.item_id == self._drag_iid), None)
        dst_idx = next((i for i, it in enumerate(self._items) if it.item_id == target), None)
        if src_idx is None or dst_idx is None or src_idx == dst_idx:
            return
        moved = self._items.pop(src_idx)
        self._items.insert(dst_idx, moved)
        self._refresh_tree(select_iid=self._drag_iid)

    def _on_drag_end(self, _event):
        self._drag_iid = None
        self.tree.configure(cursor="")

    def move_selected(self, delta: int):
        if self._busy:
            return
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        idx = next((i for i, it in enumerate(self._items) if it.item_id == iid), None)
        if idx is None:
            return
        new_idx = max(0, min(len(self._items) - 1, idx + delta))
        if new_idx == idx:
            return
        moved = self._items.pop(idx)
        self._items.insert(new_idx, moved)
        self._refresh_tree(select_iid=iid)

    def remove_selected(self):
        if self._busy:
            return
        sel = self.tree.selection()
        if not sel:
            return
        iid = sel[0]
        idx = next((i for i, it in enumerate(self._items) if it.item_id == iid), None)
        if idx is None:
            return
        self._items.pop(idx)
        next_sel = self._items[min(idx, len(self._items) - 1)].item_id if self._items else None
        self._refresh_tree(select_iid=next_sel)

    def clear_all(self):
        if self._busy or not self._items:
            return
        self._items.clear()
        self._refresh_tree()
        self.status_var.set("List cleared.")

    def _set_busy(self, busy: bool):
        self._busy = busy
        state = "disabled" if busy else "normal"
        for btn in (self.add_files_btn, self.add_folder_btn, self.up_btn, self.down_btn, self.remove_btn, self.clear_btn, self.migrate_btn):
            btn.configure(state=state)
        self.page_combo.configure(state="disabled" if busy else "readonly")

    def start_migrate(self):
        if self._busy:
            return
        if not self._items:
            messagebox.showinfo("Migrate PDF", "Please add at least one image or PDF first.", parent=self.master)
            return
        if not PYPDF_AVAILABLE:
            messagebox.showerror(
                "Missing Library",
                "pypdf is required to migrate PDFs.\n\nInstall it with:\npip install pypdf",
                parent=self.master,
            )
            return

        timestamp = time.strftime("%Y%m%d-%H%M%S")
        out_file = filedialog.asksaveasfilename(
            parent=self.master,
            title="Save Single Migrated PDF",
            initialdir=self.default_output_dir,
            initialfile=f"migrated-{timestamp}.pdf",
            defaultextension=".pdf",
            filetypes=[("PDF Document", "*.pdf")],
        )
        if not out_file:
            return

        output_path = Path(out_file)
        self.default_output_dir = str(output_path.parent)
        page_mode = PAGE_MODE_BY_LABEL.get(self.page_mode_var.get(), "original")
        snapshot = list(self._items)

        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set("Migrating into a single PDF...")

        def _worker():
            try:
                saved_path, total_pages = migrate_to_single_pdf(
                    snapshot,
                    output_path,
                    page_mode=page_mode,
                    on_progress=lambda pct, msg: self._ui_queue.put(("progress", pct, msg)),
                )
                self._ui_queue.put(("done", str(saved_path), total_pages, None))
            except Exception as exc:
                self._ui_queue.put(("done", "", 0, str(exc)))

        threading.Thread(target=_worker, daemon=True).start()

    def _poll_queue(self):
        try:
            while True:
                msg = self._ui_queue.get_nowait()
                if msg[0] == "progress":
                    self.progress["value"] = msg[1]
                    self.status_var.set(msg[2])
                elif msg[0] == "done":
                    saved_str, total_pages, err = msg[1], msg[2], msg[3]
                    self._set_busy(False)
                    if err:
                        self.status_var.set(f"Error: {err}")
                        messagebox.showerror("Migrate PDF Error", f"Could not create PDF:\n\n{err}", parent=self.master)
                    else:
                        self.progress["value"] = 100
                        self._last_output_path = Path(saved_str)
                        self.status_var.set(f"Saved {total_pages} page(s) to {self._last_output_path.name}")
                        open_now = messagebox.askyesno(
                            "Migrate PDF Complete",
                            f"Successfully migrated {total_pages} page(s) into:\n{saved_str}\n\nOpen the PDF now?",
                            parent=self.master,
                        )
                        if open_now:
                            try:
                                if IS_WINDOWS:
                                    os.startfile(saved_str)
                                else:
                                    subprocess.Popen(["xdg-open", saved_str])
                            except Exception as _exc:
                                log_swallowed("pdf_migrator_app.PdfMigratorWindow._poll_queue", _exc)
        except queue.Empty:
            pass
        if self.master.winfo_exists():
            self._poll_job = self.master.after(60, self._poll_queue)

    def close(self):
        global pdf_migrator_window
        if self._poll_job is not None:
            try:
                self.master.after_cancel(self._poll_job)
            except Exception as _exc:
                log_swallowed("pdf_migrator_app.PdfMigratorWindow.close", _exc)
            self._poll_job = None
        try:
            self.master.destroy()
        except Exception as _exc:
            log_swallowed("pdf_migrator_app.PdfMigratorWindow.close", _exc)
        if pdf_migrator_window is self.master:
            pdf_migrator_window = None


def open_pdf_migrator(parent=None, default_output_dir: str | None = None):
    """Open the Migrate PDF tool window (singleton)."""
    global pdf_migrator_window

    if pdf_migrator_window is not None and pdf_migrator_window.winfo_exists():
        pdf_migrator_window.deiconify()
        center_window(pdf_migrator_window, parent)
        pdf_migrator_window.lift()
        pdf_migrator_window.focus_force()
        return pdf_migrator_window

    win = tk.Tk() if parent is None else tk.Toplevel(parent)
    pdf_migrator_window = win
    app = PdfMigratorWindow(win, default_output_dir=default_output_dir)
    win.protocol("WM_DELETE_WINDOW", app.close)
    if parent is not None:
        win.after_idle(lambda: center_window(win, parent))
    else:
        win.after_idle(lambda: center_window(win))
    win.lift()
    win.focus_force()
    return win


def force_close_pdf_migrator_if_open() -> None:
    """Close Migrate PDF window if open (hub shutdown)."""
    global pdf_migrator_window
    win = pdf_migrator_window
    if win is None:
        return
    try:
        if win.winfo_exists():
            win.destroy()
    except Exception as _exc:
        log_swallowed("pdf_migrator_app.force_close_pdf_migrator_if_open", _exc)
    pdf_migrator_window = None


if __name__ == "__main__":
    win = open_pdf_migrator()
    win.mainloop()
