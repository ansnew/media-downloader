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

    elif name == "lingolearn":
        # Teal rounded badge with white phonetics soundwave bars
        d.rounded_rectangle((6, 6, 58, 58), radius=10, fill="#00897B")
        for bx, y0, y1 in ((18, 26, 38), (27, 17, 47), (36, 22, 42), (45, 14, 50)):
            d.line((bx, y0, bx, y1), fill="#ffffff", width=5)
            d.ellipse((bx - 2, y0 - 2, bx + 2, y0 + 2), fill="#ffffff")
            d.ellipse((bx - 2, y1 - 2, bx + 2, y1 + 2), fill="#ffffff")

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

    elif name == "about_me":
        # Indigo profile badge (head + shoulders)
        d.ellipse((8, 8, 56, 56), fill="#5C6BC0")
        d.ellipse((23, 16, 41, 34), fill="#ffffff")
        d.pieslice((15, 34, 49, 64), start=180, end=360, fill="#ffffff")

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
        "lingolearn",
        "screenshot",
        "screen_recorder",
        "anika",
        "shortcuts",
        "about",
        "about_me",
        "updates",
        "report_issue",
    )
    icons: dict[str, ImageTk.PhotoImage] = {}
    for name in names:
        icons[name] = ImageTk.PhotoImage(_draw_icon(name), master=master)
    return icons


def _draw_about_us_icon(name: str, out_size: int) -> Image.Image:
    """Render a 4x-supersampled Material vector icon for the About Us dialog."""
    s = out_size * 4
    img, d = _make_canvas(s)

    if name == "brand":
        # Rounded indigo-blue brand tile with crisp geometric 'A' + tech spark
        d.rounded_rectangle((8, 8, s - 8, s - 8), radius=int(s * 0.22), fill="#1565C0")
        d.rounded_rectangle((8, 8, s - 8, int(s * 0.56)), radius=int(s * 0.22), fill="#1E88E5")
        d.rectangle((8, int(s * 0.36), s - 8, int(s * 0.58)), fill="#1E88E5")
        # Stylized 'A' chevron
        cx = s // 2
        d.polygon(
            [
                (cx, int(s * 0.22)),
                (int(s * 0.76), int(s * 0.78)),
                (int(s * 0.63), int(s * 0.78)),
                (cx, int(s * 0.40)),
                (int(s * 0.37), int(s * 0.78)),
                (int(s * 0.24), int(s * 0.78)),
            ],
            fill="#ffffff",
        )
        # Crossbar accent
        d.rounded_rectangle(
            (int(s * 0.38), int(s * 0.59), int(s * 0.62), int(s * 0.68)),
            radius=int(s * 0.04),
            fill="#90CAF9",
        )

    elif name == "mission":
        # Clean concentric target / mission icon
        d.ellipse((8, 8, s - 8, s - 8), fill="#DBEAFE")
        d.ellipse((int(s * 0.16), int(s * 0.16), int(s * 0.84), int(s * 0.84)), outline="#1E88E5", width=max(4, s // 14))
        d.ellipse((int(s * 0.31), int(s * 0.31), int(s * 0.69), int(s * 0.69)), outline="#1565C0", width=max(4, s // 16))
        d.ellipse((int(s * 0.43), int(s * 0.43), int(s * 0.57), int(s * 0.57)), fill="#1565C0")

    elif name == "prod_pdf":
        # Advanced PDF Reader: red rounded app tile + white document + folded corner
        d.rounded_rectangle((6, 6, s - 6, s - 6), radius=int(s * 0.22), fill="#E53935")
        d.rounded_rectangle((int(s * 0.26), int(s * 0.18), int(s * 0.74), int(s * 0.82)), radius=int(s * 0.07), fill="#ffffff")
        d.polygon(
            [
                (int(s * 0.58), int(s * 0.18)),
                (int(s * 0.74), int(s * 0.34)),
                (int(s * 0.58), int(s * 0.34)),
            ],
            fill="#FFCDD2",
        )
        lw = max(4, s // 18)
        d.line((int(s * 0.35), int(s * 0.48), int(s * 0.65), int(s * 0.48)), fill="#E53935", width=lw)
        d.line((int(s * 0.35), int(s * 0.60), int(s * 0.65), int(s * 0.60)), fill="#E53935", width=lw)
        d.line((int(s * 0.35), int(s * 0.72), int(s * 0.54), int(s * 0.72)), fill="#E53935", width=lw)

    elif name == "prod_video":
        # Project YX - Video Editor: blue rounded app tile + film frame + play triangle
        d.rounded_rectangle((6, 6, s - 6, s - 6), radius=int(s * 0.22), fill="#1E88E5")
        d.rounded_rectangle((int(s * 0.18), int(s * 0.24), int(s * 0.82), int(s * 0.76)), radius=int(s * 0.09), outline="#BBDEFB", width=max(4, s // 22))
        d.polygon(
            [
                (int(s * 0.41), int(s * 0.34)),
                (int(s * 0.41), int(s * 0.66)),
                (int(s * 0.68), int(s * 0.50)),
            ],
            fill="#ffffff",
        )

    elif name == "prod_lingo":
        # LingoLearn Phonetics: teal rounded app tile + crisp soundwaves
        d.rounded_rectangle((6, 6, s - 6, s - 6), radius=int(s * 0.22), fill="#00897B")
        lw = max(5, s // 14)
        bars = [
            (0.28, 0.40, 0.60),
            (0.40, 0.26, 0.74),
            (0.52, 0.34, 0.66),
            (0.64, 0.22, 0.78),
            (0.75, 0.38, 0.62),
        ]
        for bx, y0, y1 in bars:
            x = int(s * bx)
            d.line((x, int(s * y0), x, int(s * y1)), fill="#ffffff", width=lw)
            r = lw // 2
            d.ellipse((x - r, int(s * y0) - r, x + r, int(s * y0) + r), fill="#ffffff")
            d.ellipse((x - r, int(s * y1) - r, x + r, int(s * y1) + r), fill="#ffffff")

    elif name == "prod_spid3r":
        # Spid3r Programming Language: purple rounded app tile + crisp < / > code glyph
        d.rounded_rectangle((6, 6, s - 6, s - 6), radius=int(s * 0.22), fill="#7E57C2")
        lw = max(5, s // 15)
        # Left angle <
        d.line([(int(s * 0.38), int(s * 0.33)), (int(s * 0.22), int(s * 0.50)), (int(s * 0.38), int(s * 0.67))], fill="#ffffff", width=lw, joint="curve")
        # Right angle >
        d.line([(int(s * 0.62), int(s * 0.33)), (int(s * 0.78), int(s * 0.50)), (int(s * 0.62), int(s * 0.67))], fill="#ffffff", width=lw, joint="curve")
        # Center slash /
        d.line((int(s * 0.55), int(s * 0.28), int(s * 0.45), int(s * 0.72)), fill="#E1BEE7", width=lw)

    else:
        d.ellipse((8, 8, s - 8, s - 8), fill="#2196F3")

    return img.resize((out_size, out_size), Image.Resampling.LANCZOS)


def build_about_us_icons(master=None) -> dict[str, ImageTk.PhotoImage]:
    """Generate crisp vector icons for the About Us (ANSNEW TECH.) dialog."""
    specs = {
        "brand": 56,
        "mission": 32,
        "prod_pdf": 42,
        "prod_video": 42,
        "prod_lingo": 42,
        "prod_spid3r": 42,
    }
    return {
        name: ImageTk.PhotoImage(_draw_about_us_icon(name, size), master=master)
        for name, size in specs.items()
    }


def _draw_dm_icon(name: str, out_size: int) -> Image.Image:
    """Render crisp 4x-supersampled IDM-style toolbar (32px) and category (16px) icons."""
    s = out_size * 4
    img, d = _make_canvas(s)

    if name == "add_url":
        d.ellipse((8, 8, s - 8, s - 8), fill="#1E88E5", outline="#1565C0", width=max(3, s // 26))
        d.ellipse((16, 16, s - 16, s - 16), fill="#ffffff")
        lw = max(8, s // 9)
        cx, cy = s // 2, s // 2
        d.line((cx, int(s * 0.27), cx, int(s * 0.73)), fill="#1565C0", width=lw)
        d.line((int(s * 0.27), cy, int(s * 0.73), cy), fill="#1565C0", width=lw)

    elif name == "resume":
        d.ellipse((8, 8, s - 8, s - 8), fill="#E8F5E9", outline="#43A047", width=max(4, s // 22))
        d.polygon(
            [(int(s * 0.40), int(s * 0.28)), (int(s * 0.40), int(s * 0.72)), (int(s * 0.73), s // 2)],
            fill="#2E7D32",
        )

    elif name == "pause":
        d.ellipse((8, 8, s - 8, s - 8), fill="#FFF3E0", outline="#FB8C00", width=max(4, s // 22))
        d.rounded_rectangle((int(s * 0.34), int(s * 0.30), int(s * 0.46), int(s * 0.70)), radius=4, fill="#EF6C00")
        d.rounded_rectangle((int(s * 0.54), int(s * 0.30), int(s * 0.66), int(s * 0.70)), radius=4, fill="#EF6C00")

    elif name == "stop":
        d.ellipse((8, 8, s - 8, s - 8), fill="#FFEBEE", outline="#E53935", width=max(4, s // 22))
        d.rounded_rectangle((int(s * 0.33), int(s * 0.33), int(s * 0.67), int(s * 0.67)), radius=5, fill="#C62828")

    elif name == "stop_all":
        d.rounded_rectangle((int(s * 0.14), int(s * 0.18), int(s * 0.66), int(s * 0.66)), radius=8, fill="#CFD8DC", outline="#78909C", width=3)
        d.rounded_rectangle((int(s * 0.32), int(s * 0.34), int(s * 0.86), int(s * 0.84)), radius=8, fill="#ECEFF1", outline="#546E7A", width=4)
        d.rounded_rectangle((int(s * 0.47), int(s * 0.48), int(s * 0.71), int(s * 0.70)), radius=4, fill="#D32F2F")

    elif name == "delete":
        d.ellipse((8, 8, s - 8, s - 8), fill="#ECEFF1", outline="#90A4AE", width=max(4, s // 22))
        lw = max(8, s // 10)
        d.line((int(s * 0.32), int(s * 0.32), int(s * 0.68), int(s * 0.68)), fill="#E53935", width=lw)
        d.line((int(s * 0.68), int(s * 0.32), int(s * 0.32), int(s * 0.68)), fill="#E53935", width=lw)

    elif name == "delete_done":
        d.line((int(s * 0.24), int(s * 0.18), int(s * 0.24), int(s * 0.84)), fill="#455A64", width=max(5, s // 18))
        d.rounded_rectangle((int(s * 0.26), int(s * 0.20), int(s * 0.80), int(s * 0.58)), radius=6, fill="#FFFFFF", outline="#607D8B", width=4)
        d.ellipse((int(s * 0.44), int(s * 0.30), int(s * 0.72), int(s * 0.58)), fill="#E53935")
        lw = max(5, s // 20)
        d.line((int(s * 0.52), int(s * 0.38), int(s * 0.64), int(s * 0.50)), fill="#ffffff", width=lw)
        d.line((int(s * 0.64), int(s * 0.38), int(s * 0.52), int(s * 0.50)), fill="#ffffff", width=lw)

    elif name == "start_queue":
        for row_y in (0.24, 0.44, 0.64):
            y = int(s * row_y)
            d.rounded_rectangle((int(s * 0.16), y, int(s * 0.82), y + int(s * 0.12)), radius=4, fill="#BBDEFB", outline="#1E88E5", width=3)
        d.ellipse((int(s * 0.36), int(s * 0.32), int(s * 0.78), int(s * 0.74)), fill="#43A047", outline="#ffffff", width=4)
        d.polygon(
            [(int(s * 0.52), int(s * 0.43)), (int(s * 0.52), int(s * 0.63)), (int(s * 0.68), int(s * 0.53))],
            fill="#ffffff",
        )

    elif name == "batch_urls":
        d.rounded_rectangle((int(s * 0.16), int(s * 0.16), int(s * 0.68), int(s * 0.72)), radius=8, fill="#E3F2FD", outline="#1E88E5", width=4)
        d.rounded_rectangle((int(s * 0.32), int(s * 0.28), int(s * 0.84), int(s * 0.84)), radius=8, fill="#ffffff", outline="#1565C0", width=4)
        for ry in (0.44, 0.57, 0.70):
            d.line((int(s * 0.43), int(s * ry), int(s * 0.73), int(s * ry)), fill="#1976D2", width=max(4, s // 22))

    elif name == "options":
        # Classic crossed wrench & screwdriver (IDM Options feel)
        lw = max(8, s // 11)
        d.line((int(s * 0.24), int(s * 0.76), int(s * 0.74), int(s * 0.26)), fill="#546E7A", width=lw)
        d.ellipse((int(s * 0.62), int(s * 0.14), int(s * 0.86), int(s * 0.38)), fill="#78909C")
        d.line((int(s * 0.26), int(s * 0.26), int(s * 0.76), int(s * 0.76)), fill="#E53935", width=lw)
        d.line((int(s * 0.20), int(s * 0.20), int(s * 0.46), int(s * 0.46)), fill="#1E88E5", width=lw + 2)

    elif name == "cat_all":
        d.rounded_rectangle((6, 14, 28, 26), radius=4, fill="#FFB300")
        d.rounded_rectangle((6, 20, 58, 52), radius=6, fill="#FFCA28", outline="#F57F17", width=3)

    elif name == "cat_compressed":
        d.rounded_rectangle((10, 10, 54, 54), radius=6, fill="#FFE082", outline="#F57F17", width=3)
        d.rectangle((28, 12, 36, 52), fill="#5D4037")
        for y in (16, 24, 32, 40):
            d.rectangle((30, y, 34, y + 4), fill="#FFF8E1")

    elif name == "cat_documents":
        d.rounded_rectangle((12, 8, 52, 56), radius=5, fill="#FFFFFF", outline="#1976D2", width=3)
        for y in (22, 32, 42):
            d.line((20, y, 44, y), fill="#64B5F6", width=4)

    elif name == "cat_music":
        d.ellipse((8, 8, 56, 56), fill="#EDE7F6", outline="#7E57C2", width=3)
        d.line((26, 42, 26, 20), fill="#5E35B1", width=5)
        d.line((42, 38, 42, 16), fill="#5E35B1", width=5)
        d.line((24, 20, 44, 16), fill="#5E35B1", width=6)
        d.ellipse((18, 37, 29, 47), fill="#5E35B1")
        d.ellipse((34, 33, 45, 43), fill="#5E35B1")

    elif name == "cat_programs":
        d.rounded_rectangle((8, 10, 56, 54), radius=6, fill="#E3F2FD", outline="#1565C0", width=3)
        d.rectangle((10, 12, 54, 22), fill="#1976D2")
        d.ellipse((24, 28, 40, 44), fill="#42A5F5", outline="#1565C0", width=3)

    elif name == "cat_video":
        d.rounded_rectangle((8, 12, 56, 52), radius=6, fill="#263238")
        d.polygon([(26, 22), (26, 42), (44, 32)], fill="#4FC3F7")

    elif name == "cat_images":
        d.rounded_rectangle((8, 12, 56, 52), radius=6, fill="#00897B")
        d.ellipse((16, 18, 25, 27), fill="#FFF59D")
        d.polygon([(12, 46), (28, 28), (44, 46)], fill="#E0F2F1")

    elif name == "cat_unfinished":
        d.rounded_rectangle((6, 14, 28, 26), radius=4, fill="#FB8C00")
        d.rounded_rectangle((6, 20, 58, 52), radius=6, fill="#FFE0B2", outline="#EF6C00", width=3)
        d.polygon([(28, 28), (28, 44), (42, 36)], fill="#EF6C00")

    elif name == "cat_finished":
        d.rounded_rectangle((6, 14, 28, 26), radius=4, fill="#43A047")
        d.rounded_rectangle((6, 20, 58, 52), radius=6, fill="#C8E6C9", outline="#2E7D32", width=3)
        d.line([(22, 36), (30, 44), (44, 28)], fill="#2E7D32", width=6, joint="curve")

    elif name == "cat_queues":
        d.rounded_rectangle((8, 14, 56, 52), radius=6, fill="#E8EAF6", outline="#3949AB", width=3)
        for y in (24, 33, 42):
            d.line((18, y, 46, y), fill="#3949AB", width=4)

    else:
        d.ellipse((10, 10, s - 10, s - 10), fill="#1E88E5")

    return img.resize((out_size, out_size), Image.Resampling.LANCZOS)


def build_dm_icons(master=None) -> dict[str, ImageTk.PhotoImage]:
    """Generate IDM-style toolbar (32x32) and category tree (16x16) icons."""
    toolbar_names = (
        "add_url",
        "resume",
        "pause",
        "stop",
        "stop_all",
        "delete",
        "delete_done",
        "start_queue",
        "batch_urls",
        "options",
    )
    cat_names = (
        "cat_all",
        "cat_compressed",
        "cat_documents",
        "cat_music",
        "cat_programs",
        "cat_video",
        "cat_images",
        "cat_unfinished",
        "cat_finished",
        "cat_queues",
    )
    icons: dict[str, ImageTk.PhotoImage] = {}
    for name in toolbar_names:
        icons[name] = ImageTk.PhotoImage(_draw_dm_icon(name, 32), master=master)
    for name in cat_names:
        icons[name] = ImageTk.PhotoImage(_draw_dm_icon(name, 16), master=master)
    return icons
