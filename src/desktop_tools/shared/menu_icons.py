"""Crisp 4x-supersampled 16x16 Material vector icons for Tkinter menus."""

from __future__ import annotations

import math
from PIL import Image, ImageDraw, ImageTk


def _make_canvas(size: int = 64) -> tuple[Image.Image, ImageDraw.ImageDraw]:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    return img, ImageDraw.Draw(img)


def _draw_icon(name: str) -> Image.Image:
    s = 64
    img, d = _make_canvas(s)

    if name == "open_folder":
        d.rounded_rectangle((6, 14, 28, 26), radius=5, fill="#FFB300")
        d.rounded_rectangle((6, 20, 58, 52), radius=7, fill="#FFA000")
        d.polygon([(6, 52), (14, 30), (60, 30), (54, 52)], fill="#FFCA28")

    elif name == "choose_folder":
        d.rounded_rectangle((6, 14, 28, 26), radius=5, fill="#1E88E5")
        d.rounded_rectangle((6, 20, 54, 50), radius=7, fill="#42A5F5")
        d.ellipse((36, 32, 60, 56), fill="#1565C0", outline="#ffffff", width=3)
        d.line((48, 38, 48, 50), fill="#ffffff", width=4)
        d.line((42, 44, 54, 44), fill="#ffffff", width=4)

    elif name == "exit":
        d.rounded_rectangle((8, 10, 38, 54), radius=6, outline="#E53935", width=5)
        d.line((28, 32, 54, 32), fill="#E53935", width=6)
        d.polygon([(58, 32), (44, 20), (44, 44)], fill="#E53935")

    elif name == "preferences":
        # Three Material horizontal sliders
        for y, knob_x in ((18, 24), (32, 42), (46, 28)):
            d.line((10, y, 54, y), fill="#90CAF9", width=5)
            d.line((10, y, knob_x, y), fill="#1976D2", width=5)
            d.ellipse((knob_x - 6, y - 6, knob_x + 6, y + 6), fill="#1976D2", outline="#ffffff", width=2)

    elif name == "ffmpeg":
        d.rounded_rectangle((8, 12, 56, 52), radius=8, fill="#43A047")
        for x in (14, 44):
            for y in (18, 29, 40):
                d.rectangle((x, y, x + 6, y + 6), fill="#ffffff")
        d.polygon([(26, 22), (26, 42), (41, 32)], fill="#ffffff")

    elif name == "restore":
        d.arc((10, 10, 54, 54), start=40, end=330, fill="#FB8C00", width=6)
        d.polygon([(12, 26), (12, 10), (28, 18)], fill="#FB8C00")

    elif name == "video_converter":
        d.rounded_rectangle((6, 12, 58, 52), radius=9, fill="#2196F3")
        d.polygon([(25, 21), (25, 43), (45, 32)], fill="#ffffff")

    elif name == "audio_converter":
        d.rounded_rectangle((6, 8, 58, 56), radius=12, fill="#7E57C2")
        d.line((26, 42, 26, 20), fill="#ffffff", width=5)
        d.line((44, 38, 44, 16), fill="#ffffff", width=5)
        d.line((24, 20, 46, 16), fill="#ffffff", width=6)
        d.ellipse((16, 37, 29, 48), fill="#ffffff")
        d.ellipse((34, 33, 47, 44), fill="#ffffff")

    elif name == "image_converter":
        d.rounded_rectangle((6, 10, 58, 54), radius=9, fill="#009688")
        d.ellipse((15, 17, 25, 27), fill="#FFF59D")
        d.polygon([(11, 47), (26, 28), (39, 47)], fill="#E0F2F1")
        d.polygon([(28, 47), (41, 31), (53, 47)], fill="#ffffff")

    elif name == "data_recovery":
        d.rounded_rectangle((8, 12, 56, 52), radius=9, fill="#3F51B5")
        d.rounded_rectangle((14, 38, 50, 46), radius=3, fill="#C5CAE9")
        d.ellipse((41, 40, 46, 45), fill="#4CAF50")
        d.arc((20, 16, 44, 36), start=30, end=300, fill="#ffffff", width=4)
        d.polygon([(40, 16), (48, 22), (38, 25)], fill="#ffffff")

    elif name == "migrate_pdf":
        d.rounded_rectangle((10, 6, 54, 58), radius=8, fill="#E53935")
        d.polygon([(38, 6), (54, 22), (38, 22)], fill="#FFCDD2")
        d.rounded_rectangle((14, 32, 50, 50), radius=4, fill="#ffffff")
        # Stylized "P" / lines inside PDF badge
        d.line((20, 38, 44, 38), fill="#E53935", width=4)
        d.line((20, 45, 36, 45), fill="#E53935", width=4)

    elif name == "ocr":
        # Green viewfinder corners + white text lines ("A" / scan bars)
        d.rounded_rectangle((6, 6, 58, 58), radius=9, fill="#00897B")
        # White corner brackets
        for x0, y0, dx, dy in ((14, 14, 10, 10), (50, 14, -10, 10), (14, 50, 10, -10), (50, 50, -10, -10)):
            d.line((x0, y0, x0 + dx, y0), fill="#B2DFDB", width=4)
            d.line((x0, y0, x0, y0 + dy), fill="#B2DFDB", width=4)
        # Crisp text bars inside
        d.line((20, 25, 44, 25), fill="#ffffff", width=5)
        d.line((20, 34, 44, 34), fill="#ffffff", width=5)
        d.line((20, 43, 36, 43), fill="#ffffff", width=5)

    elif name == "screenshot":
        d.rounded_rectangle((6, 16, 58, 52), radius=9, fill="#00ACC1")
        d.rounded_rectangle((20, 10, 44, 20), radius=4, fill="#00ACC1")
        d.ellipse((20, 23, 44, 47), fill="#ffffff")
        d.ellipse((26, 29, 38, 41), fill="#00838F")

    elif name == "screen_recorder":
        d.rounded_rectangle((6, 12, 58, 52), radius=9, fill="#37474F")
        d.ellipse((20, 20, 44, 44), fill="#F44336", outline="#ffffff", width=3)

    elif name == "anika":
        # Cute 4-point sparkle / companion star
        cx, cy = 32, 32
        pts = []
        for i in range(10):
            angle = math.radians(i * 36 - 90)
            r = 25 if i % 2 == 0 else 11
            pts.append((cx + r * math.cos(angle), cy + r * math.sin(angle)))
        d.polygon(pts, fill="#EC407A")
        d.ellipse((26, 26, 38, 38), fill="#FCE4EC")

    elif name == "shortcuts":
        d.rounded_rectangle((6, 16, 58, 48), radius=7, fill="#546E7A")
        for row_y in (23, 31):
            for col_x in (12, 22, 32, 42):
                d.rounded_rectangle((col_x, row_y, col_x + 7, row_y + 5), radius=1, fill="#ECEFF1")
        d.rounded_rectangle((18, 39, 46, 44), radius=2, fill="#ECEFF1")

    elif name == "about":
        d.ellipse((8, 8, 56, 56), fill="#2196F3")
        d.ellipse((28, 17, 36, 25), fill="#ffffff")
        d.rounded_rectangle((28, 29, 36, 48), radius=3, fill="#ffffff")

    elif name == "updates":
        d.ellipse((8, 8, 56, 56), fill="#43A047")
        d.line((32, 18, 32, 40), fill="#ffffff", width=6)
        d.polygon([(32, 48), (20, 35), (44, 35)], fill="#ffffff")

    elif name == "report_issue":
        d.polygon([(32, 8), (58, 54), (6, 54)], fill="#FB8C00")
        d.rounded_rectangle((29, 23, 35, 39), radius=2, fill="#ffffff")
        d.ellipse((29, 43, 35, 49), fill="#ffffff")

    else:
        d.ellipse((12, 12, 52, 52), fill="#2196F3")

    return img.resize((16, 16), Image.Resampling.LANCZOS)


def build_menu_icons(master=None) -> dict[str, ImageTk.PhotoImage]:
    """Generate and return a dict of 16x16 ``ImageTk.PhotoImage`` icons for app menus."""
    names = (
        "open_folder",
        "choose_folder",
        "exit",
        "preferences",
        "ffmpeg",
        "restore",
        "video_converter",
        "audio_converter",
        "image_converter",
        "data_recovery",
        "migrate_pdf",
        "ocr",
        "screenshot",
        "screen_recorder",
        "anika",
        "shortcuts",
        "about",
        "updates",
        "report_issue",
    )
    icons: dict[str, ImageTk.PhotoImage] = {}
    for name in names:
        icons[name] = ImageTk.PhotoImage(_draw_icon(name), master=master)
    return icons
