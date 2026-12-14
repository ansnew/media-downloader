"""YScreenshot screenshot overlay with a compact floating toolbar."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import ctypes
import io
import math
import sys
import time
import tkinter as tk
from pathlib import Path
from tkinter import colorchooser, filedialog, messagebox, ttk

from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageGrab, ImageStat, ImageTk

try:
    import win32clipboard
except Exception:
    win32clipboard = None

try:
    from desktop_tools.app.app_windowing import cleanup_hidden_root, create_hidden_root, ensure_src_on_path
except Exception:
    from app_windowing import cleanup_hidden_root, create_hidden_root, ensure_src_on_path

ensure_src_on_path(__file__)

from desktop_tools.shared.capture_support import capture_desktop_snapshot, copy_image_to_linux_clipboard
from desktop_tools.shared.capture_privacy import (
    force_window_repaint,
    set_app_windows_capture_exclusion,
    set_widget_capture_exclusion,
)
from desktop_tools.shared.resources import apply_window_icon
from desktop_tools.app.config.runtime_flags import SCREENSHOT_DIM_ALPHA, get_tool_theme

TOOL_SPECS = {
    "move": {"icon": "✥", "label": "Move"},
    "eraser": {"icon": "⌫", "label": "Eraser"},
    "pen": {"icon": "✎", "label": "Pen"},
    "highlighter": {"icon": "🖍", "label": "Mark"},
    "line": {"icon": "／", "label": "Line"},
    "arrow": {"icon": "➜", "label": "Arrow"},
    "border": {"icon": "▭", "label": "Box"},
    "circle": {"icon": "◯", "label": "Circle"},
    "triangle": {"icon": "△", "label": "Tri"},
    "text": {"icon": "T", "label": "Text"},
}

ACTION_SPECS = {
    "color": {"icon": "◈", "label": "Color"},
    "size_down": {"icon": "－", "label": "Size -"},
    "size_up": {"icon": "＋", "label": "Size +"},
    "copy": {"icon": "⧉", "label": "Copy"},
    "undo": {"icon": "↶", "label": "Undo"},
    "redo": {"icon": "↷", "label": "Redo"},
    "scroll": {"icon": "⇕", "label": "Scroll"},
    "save": {"icon": "⤓", "label": "Save"},
    "reset": {"icon": "⟲", "label": "Reset"},
    "close": {"icon": "✕", "label": "Close"},
}

QUICK_COLORS = ["#FF4D6D", "#F97316", "#FACC15", "#22C55E", "#38BDF8", "#8B5CF6", "#FFFFFF"]
STROKE_WIDTHS = [2, 3, 5, 7, 10, 14, 18]
TEXT_SIZES = [12, 16, 20, 26, 32, 42, 54]

SCREENSHOT_THEME_DEFAULTS = {
    "HUD_BG": "#ffffff",
    "HUD_BORDER": "#e0e0e0",
    "HUD_ACTIVE": "#2196F3",
    "HUD_ACTIVE_HOVER": "#1976D2",
    "HUD_PANEL": "#ffffff",
    "HUD_SURFACE": "#f5f5f5",
    "HUD_TEXT": "#333333",
    "HUD_MUTED": "#757575",
    "SELECTION_OUTLINE": "#2196F3",
}
SCREENSHOT_THEME = get_tool_theme("screenshot", SCREENSHOT_THEME_DEFAULTS)
SCREEN_DIM_ALPHA = SCREENSHOT_DIM_ALPHA
HUD_BG = SCREENSHOT_THEME["HUD_BG"]
HUD_BORDER = SCREENSHOT_THEME["HUD_BORDER"]
HUD_ACTIVE = SCREENSHOT_THEME["HUD_ACTIVE"]
HUD_ACTIVE_HOVER = SCREENSHOT_THEME.get("HUD_ACTIVE_HOVER", "#1976D2")
HUD_PANEL = SCREENSHOT_THEME["HUD_PANEL"]
HUD_SURFACE = SCREENSHOT_THEME.get("HUD_SURFACE", "#f5f5f5")
HUD_TEXT = SCREENSHOT_THEME["HUD_TEXT"]
HUD_MUTED = SCREENSHOT_THEME["HUD_MUTED"]
SELECTION_OUTLINE = SCREENSHOT_THEME["SELECTION_OUTLINE"]

screenshot_window = None


class ScreenshotOverlay(tk.Toplevel):
    """A compact YScreenshot overlay for selecting and annotating screenshots."""

    def __init__(self, parent=None):
        parent, self._standalone_root = create_hidden_root(parent)

        super().__init__(parent)
        self._skip_auto_center = True
        self.withdraw()
        self.overrideredirect(True)
        apply_window_icon(self, app_id="needyamin.media_downloader")
        self.parent_window = parent if isinstance(parent, (tk.Tk, tk.Toplevel)) else None

        # Hide every app-owned window (including title bars and DWM frames)
        # before taking the frozen desktop snapshot so the main GUI never
        # appears in the screenshot. Restored cleanly when the overlay closes.
        self._capture_privacy_targets = []
        self._hidden_app_windows = []
        self._hide_app_windows_for_capture()

        self.base_image, self.virtual_x, self.virtual_y, self.screen_width, self.screen_height = self._capture_screen()
        self.dimmed_image = Image.blend(
            self.base_image,
            Image.new("RGBA", self.base_image.size, (0, 0, 0, 255)),
            SCREEN_DIM_ALPHA,
        )

        self.background_photo = ImageTk.PhotoImage(self.dimmed_image)
        self.selection_photo = None
        self._preview_item = None

        self.active_tool = "pen"
        self.current_color = QUICK_COLORS[0]
        self.stroke_index = 2
        self.text_size_index = 2
        self.selection_box = None
        self.selection_anchor = None
        self.mode = "select"
        self.actions = []
        self.redo_stack = []
        self.selected_action_index = None
        self._move_last_point = None
        self._selected_outline_item = None
        self.drag_origin = None
        self.drag_points = []
        self.text_editor = None
        self.text_editor_window = None
        self.text_editor_origin = None
        self._text_focus_job = None

        self.toolbar_buttons = {}
        self.color_swatches = []
        self.size_down_button = None
        self.size_up_button = None
        self.size_value_label = None
        self.dock_frame = None
        self.dock_window = None
        self.tool_window = None
        self.style_window = None
        self.action_window = None
        self.help_items = []
        self.selection_image_item = None
        self.selection_border_item = None
        self.selection_label_item = None
        self.selection_handles = []
        self._cached_base_box = None
        self._cached_base_crop = None
        self._font_cache = {}
        self._redraw_job = None
        self._selection_drag_job = None
        self._resize_edge = None
        self._resize_origin_box = None
        self._move_box_origin = None
        self._move_box_anchor = None
        self.background_image_item = None

        self.withdraw()
        self.overrideredirect(True)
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
        self.background_image_item = self.canvas.create_image(0, 0, anchor="nw", image=self.background_photo)

        self._build_toolbar()
        self._bind_events()

        self.deiconify()
        self.lift()
        self.focus_force()

    def _hide_app_windows_for_capture(self):
        """Withdraw all visible app windows so no GUI or title bar appears in the snapshot."""
        seen = set()
        roots = [w for w in (self._standalone_root, self.parent_window) if w is not None]
        for app_root in roots:
            try:
                self._capture_privacy_targets.extend(set_app_windows_capture_exclusion(app_root, True))
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._hide_app_windows_for_capture", _exc)
            candidates = [app_root]
            try:
                candidates.extend(app_root.winfo_children())
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._hide_app_windows_for_capture", _exc)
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
                    log_swallowed("screenshot_app.ScreenshotOverlay._hide_app_windows_for_capture", _exc)
        if self._hidden_app_windows:
            try:
                (roots[0]).update()
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._hide_app_windows_for_capture", _exc)
            # Wait past Windows' ~350 ms menu-selection fade animation so the
            # clicked "Tools -> YScreenshot" menu strip is completely gone.
            time.sleep(0.42)
            try:
                (roots[0]).update()
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._hide_app_windows_for_capture", _exc)

    def _capture_screen(self):
        try:
            return capture_desktop_snapshot(self)
        except Exception as exc:
            self._restore_capture_privacy()
            self.destroy()
            raise RuntimeError(f"Could not capture the screen: {exc}") from exc

    def _bind_events(self):
        self.bind("<Escape>", lambda event: self.on_close())
        self.bind("<Control-s>", lambda event: self.save_selection())
        self.bind("<Control-z>", lambda event: self.undo())
        self.bind("<Control-y>", lambda event: self.redo())
        self.bind("<Delete>", lambda event: self._delete_selected_action())
        self.bind("<BackSpace>", lambda event: self._delete_selected_action())
        self.bind("<MouseWheel>", self._on_mouse_wheel)
        self.bind("<Button-4>", self._on_mouse_wheel)
        self.bind("<Button-5>", self._on_mouse_wheel)
        self.canvas.bind("<MouseWheel>", self._on_mouse_wheel)
        self.canvas.bind("<Button-4>", self._on_mouse_wheel)
        self.canvas.bind("<Button-5>", self._on_mouse_wheel)
        self.canvas.bind("<ButtonPress-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_drag)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Motion>", self._on_hover_motion)

    def _create_help_overlay(self):
        self.help_items.append(
            self.canvas.create_rectangle(20, 20, 420, 66, fill=HUD_BG, outline=HUD_BORDER, width=1)
        )
        self.help_items.append(
            self.canvas.create_text(
                40,
                42,
                anchor="w",
                fill=HUD_TEXT,
                font=("Segoe UI", 11, "bold"),
                text="YScreenshot: drag to select an area",
            )
        )
        self.help_items.append(
            self.canvas.create_text(
                40,
                57,
                anchor="w",
                fill=HUD_MUTED,
                font=("Segoe UI", 8),
                text="Use the side tools and bottom actions after selecting.",
            )
        )

    def _build_toolbar(self):
        """Build ONE unified, smartly-placed 2-row Material dock (Tools on Row 1, Style + Actions on Row 2)."""
        self.dock_frame = tk.Frame(
            self.canvas,
            bg=HUD_PANEL,
            highlightbackground=HUD_BORDER,
            highlightthickness=1,
            bd=0,
            padx=12,
            pady=10,
        )

        # ── Row 1: All Drawing & Edit Tools ───────────────────────────────
        self.tool_frame = tk.Frame(self.dock_frame, bg=HUD_PANEL)
        self.tool_frame.pack(fill="x", pady=(0, 8))

        for tool_name, meta in TOOL_SPECS.items():
            button = self._make_toolbar_button(
                self.tool_frame,
                meta["icon"],
                meta["label"],
                lambda name=tool_name: self.select_tool(name),
                width=7,
            )
            button.pack(side="left", padx=3)
            self.toolbar_buttons[tool_name] = button

        # Subtle horizontal divider between Tools and Style/Actions
        tk.Frame(self.dock_frame, bg=HUD_BORDER, height=1).pack(fill="x", pady=(0, 8))

        # ── Row 2: Style Controls + Color Swatches + Primary Actions ──────
        row2 = tk.Frame(self.dock_frame, bg=HUD_PANEL)
        row2.pack(fill="x")

        self.style_frame = tk.Frame(row2, bg=HUD_PANEL)
        self.style_frame.pack(side="left")

        size_frame = tk.Frame(self.style_frame, bg=HUD_PANEL)
        size_frame.pack(side="left", padx=(0, 8))

        self.size_down_button = self._make_compact_control_button(
            size_frame,
            ACTION_SPECS["size_down"]["icon"],
            self.decrease_stroke_width,
        )
        self.size_down_button.pack(side="left", padx=(0, 3))

        self.size_value_label = tk.Label(
            size_frame,
            text="5 px",
            bg=HUD_SURFACE,
            fg=HUD_TEXT,
            font=("Segoe UI", 10, "bold"),
            padx=10,
            pady=6,
            width=8,
        )
        self.size_value_label.pack(side="left", padx=(0, 3))

        self.size_up_button = self._make_compact_control_button(
            size_frame,
            ACTION_SPECS["size_up"]["icon"],
            self.increase_stroke_width,
        )
        self.size_up_button.pack(side="left")

        self._make_toolbar_button(
            self.style_frame,
            ACTION_SPECS["color"]["icon"],
            ACTION_SPECS["color"]["label"],
            self.choose_color,
            width=6,
        ).pack(side="left", padx=(0, 6))

        color_row = tk.Frame(self.style_frame, bg=HUD_PANEL)
        color_row.pack(side="left", padx=(0, 8))

        for index, color in enumerate(QUICK_COLORS):
            swatch = tk.Button(
                color_row,
                bg=color,
                activebackground=color,
                width=3,
                height=2,
                relief="flat",
                bd=0,
                cursor="hand2",
                highlightthickness=2,
                command=lambda value=color: self.set_color(value),
            )
            swatch.grid(row=0, column=index, padx=3, pady=0)
            self.color_swatches.append((color, swatch))

        # Subtle vertical divider between Style and Actions
        tk.Frame(row2, bg=HUD_BORDER, width=1).pack(side="left", fill="y", padx=(4, 8), pady=2)

        self.action_frame = tk.Frame(row2, bg=HUD_PANEL)
        self.action_frame.pack(side="right")

        self._make_toolbar_button(
            self.action_frame,
            ACTION_SPECS["undo"]["icon"],
            ACTION_SPECS["undo"]["label"],
            self.undo,
            width=6,
        ).pack(side="left", padx=2)
        self._make_toolbar_button(
            self.action_frame,
            ACTION_SPECS["redo"]["icon"],
            ACTION_SPECS["redo"]["label"],
            self.redo,
            width=6,
        ).pack(side="left", padx=2)
        self._make_toolbar_button(
            self.action_frame,
            ACTION_SPECS["scroll"]["icon"],
            ACTION_SPECS["scroll"]["label"],
            self.start_scroll_capture,
            width=6,
        ).pack(side="left", padx=2)
        self._make_toolbar_button(
            self.action_frame,
            ACTION_SPECS["copy"]["icon"],
            ACTION_SPECS["copy"]["label"],
            self.copy_selection_to_clipboard,
            width=6,
            bg=HUD_ACTIVE,
            fg="#ffffff",
            active_bg=HUD_ACTIVE_HOVER,
            active_fg="#ffffff",
        ).pack(side="left", padx=(6, 3))
        self._make_toolbar_button(
            self.action_frame,
            ACTION_SPECS["save"]["icon"],
            ACTION_SPECS["save"]["label"],
            self.save_selection,
            width=6,
            bg="#4CAF50",
            fg="#ffffff",
            active_bg="#388E3C",
            active_fg="#ffffff",
        ).pack(side="left", padx=3)
        self._make_toolbar_button(
            self.action_frame,
            ACTION_SPECS["reset"]["icon"],
            ACTION_SPECS["reset"]["label"],
            self.reset_selection,
            width=6,
        ).pack(side="left", padx=2)
        self._make_toolbar_button(
            self.action_frame,
            ACTION_SPECS["close"]["icon"],
            ACTION_SPECS["close"]["label"],
            self.on_close,
            width=6,
            bg="#FFEBEE",
            fg="#D32F2F",
            active_bg="#FFCDD2",
            active_fg="#B71C1C",
        ).pack(side="left", padx=(3, 0))

        self.dock_window = self.canvas.create_window(0, 0, anchor="nw", window=self.dock_frame, state="hidden")
        self._refresh_toolbar_state()

    def _make_toolbar_button(
        self,
        parent,
        icon,
        label,
        command,
        *,
        width=7,
        bg=None,
        fg=None,
        active_bg=None,
        active_fg=None,
    ):
        return tk.Button(
            parent,
            text=f"{icon}\n{label}",
            command=command,
            bg=bg or HUD_PANEL,
            fg=fg or HUD_TEXT,
            activebackground=active_bg or HUD_SURFACE,
            activeforeground=active_fg or HUD_TEXT,
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=6,
            pady=5,
            width=width,
            height=2,
            justify="center",
            font=("Segoe UI Symbol", 10, "bold"),
            highlightthickness=0,
            takefocus=0,
        )

    def _make_compact_control_button(self, parent, text, command):
        return tk.Button(
            parent,
            text=text,
            command=command,
            bg=HUD_SURFACE,
            fg=HUD_TEXT,
            activebackground=HUD_ACTIVE,
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            cursor="hand2",
            padx=8,
            pady=5,
            width=3,
            height=1,
            justify="center",
            font=("Segoe UI Symbol", 12, "bold"),
            highlightthickness=0,
            takefocus=0,
        )

    def _refresh_toolbar_state(self):
        for tool_name, button in self.toolbar_buttons.items():
            active = tool_name == self.active_tool
            button.configure(
                bg=HUD_ACTIVE if active else HUD_PANEL,
                fg="#ffffff" if active else HUD_TEXT,
                activebackground=HUD_ACTIVE_HOVER if active else HUD_SURFACE,
                activeforeground="#ffffff" if active else HUD_TEXT,
            )

        for color, swatch in self.color_swatches:
            swatch.configure(highlightbackground=HUD_ACTIVE if color == self.current_color else HUD_BORDER)

        if self.size_value_label is not None:
            if self.active_tool == "text":
                self.size_value_label.configure(text=f"Text {self._current_text_size()} px")
            else:
                self.size_value_label.configure(text=f"Size {STROKE_WIDTHS[self.stroke_index]} px")

    def _canvas_point(self, event):
        x = max(0, min(int(event.x), self.screen_width - 1))
        y = max(0, min(int(event.y), self.screen_height - 1))
        return (x, y)

    def _normalize_box(self, start, end, minimum_size=8):
        x0 = min(start[0], end[0])
        y0 = min(start[1], end[1])
        x1 = max(start[0], end[0])
        y1 = max(start[1], end[1])
        if x1 - x0 < minimum_size or y1 - y0 < minimum_size:
            return None
        return (x0, y0, x1, y1)

    def _point_in_selection(self, point):
        if self.selection_box is None:
            return False
        x0, y0, x1, y1 = self.selection_box
        return x0 <= point[0] <= x1 and y0 <= point[1] <= y1

    def _clamp_to_selection(self, point):
        if self.selection_box is None:
            return point
        x0, y0, x1, y1 = self.selection_box
        return (max(x0, min(point[0], x1)), max(y0, min(point[1], y1)))

    def _hide_toolbar(self):
        if self.dock_window is not None:
            self.canvas.itemconfigure(self.dock_window, state="hidden")

    def _show_toolbar(self):
        self._refresh_toolbar_state()
        if self.dock_window is not None:
            self.canvas.itemconfigure(self.dock_window, state="normal")
            self.canvas.tag_raise(self.dock_window)
        self._position_toolbar()

    def _position_toolbar(self):
        """Smartly dock the unified toolbar centered below, above, or inside the selection."""
        if self.selection_box is None or self.dock_window is None or self.dock_frame is None:
            self._hide_toolbar()
            return

        self.update_idletasks()
        dock_w = self.dock_frame.winfo_reqwidth()
        dock_h = self.dock_frame.winfo_reqheight()
        x0, y0, x1, y1 = self.selection_box
        margin = 10

        # Horizontally center on the selection, cleanly clamped inside the screen
        center_x = (x0 + x1) // 2
        dock_x = max(margin, min(center_x - (dock_w // 2), self.screen_width - dock_w - margin))

        # Vertical smart placement:
        # 1) Below selection (default)
        # 2) Above selection (with clearance above the W x H dimension badge)
        # 3) Inside bottom-center of selection (for fullscreen or tall selections)
        if y1 + margin + dock_h <= self.screen_height - margin:
            dock_y = y1 + margin
        elif y0 - dock_h - 28 >= margin:
            dock_y = y0 - dock_h - 28
        else:
            dock_y = max(margin, min(y1 - dock_h - margin, self.screen_height - dock_h - margin))

        self.canvas.coords(self.dock_window, dock_x, dock_y)
        self.canvas.tag_raise(self.dock_window)

    def select_tool(self, tool_name):
        if tool_name not in TOOL_SPECS:
            return
        if self.active_tool == "text" and tool_name != "text":
            self._commit_text_editor()
        self.active_tool = tool_name
        try:
            if tool_name == "move":
                self.canvas.configure(cursor="fleur")
            elif tool_name == "eraser":
                self.canvas.configure(cursor="dotbox")
            else:
                self.canvas.configure(cursor="crosshair")
        except Exception as _exc:
            log_swallowed("screenshot_app.ScreenshotOverlay.select_tool", _exc)
        self._sync_text_editor_style()
        self._refresh_toolbar_state()
        self._draw_selected_action_outline()

    def set_color(self, color):
        self.current_color = color.upper()
        self._sync_text_editor_style()
        self._refresh_toolbar_state()

    def choose_color(self):
        dialog_parent = self.parent_window if self.parent_window and self.parent_window.winfo_exists() else self
        self.attributes("-topmost", False)
        try:
            chosen = colorchooser.askcolor(color=self.current_color, parent=dialog_parent)
        finally:
            self.attributes("-topmost", True)
            self.lift()
        if chosen and chosen[1]:
            self.set_color(chosen[1])

    def _get_selected_action(self):
        idx = self.selected_action_index
        if idx is not None and 0 <= idx < len(self.actions):
            return self.actions[idx]
        return None

    def _on_mouse_wheel(self, event):
        if self.text_editor is not None:
            return None
        delta = getattr(event, "delta", 0)
        if delta > 0 or getattr(event, "num", None) == 4:
            self.increase_stroke_width()
        elif delta < 0 or getattr(event, "num", None) == 5:
            self.decrease_stroke_width()
        return "break"

    def _apply_size_to_selected_action(self, step: int):
        action = self._get_selected_action()
        if action is None:
            return
        if action.get("tool") == "text":
            cur = int(action.get("font_size") or self._current_text_size())
            idx = min(range(len(TEXT_SIZES)), key=lambda i: abs(TEXT_SIZES[i] - cur))
            new_idx = max(0, min(len(TEXT_SIZES) - 1, idx + step))
            action["font_size"] = TEXT_SIZES[new_idx]
            self.text_size_index = new_idx
        else:
            cur = int(action.get("width") or STROKE_WIDTHS[self.stroke_index])
            idx = min(range(len(STROKE_WIDTHS)), key=lambda i: abs(STROKE_WIDTHS[i] - cur))
            new_idx = max(0, min(len(STROKE_WIDTHS) - 1, idx + step))
            action["width"] = STROKE_WIDTHS[new_idx]
            self.stroke_index = new_idx
        self._redraw_selection_image()

    def decrease_stroke_width(self):
        selected = self._get_selected_action()
        if selected is not None:
            self._apply_size_to_selected_action(-1)
        elif self.active_tool == "text":
            if self.text_size_index > 0:
                self.text_size_index -= 1
        else:
            if self.stroke_index > 0:
                self.stroke_index -= 1
        self._sync_text_editor_style()
        self._refresh_toolbar_state()

    def increase_stroke_width(self):
        selected = self._get_selected_action()
        if selected is not None:
            self._apply_size_to_selected_action(1)
        elif self.active_tool == "text":
            if self.text_size_index < len(TEXT_SIZES) - 1:
                self.text_size_index += 1
        else:
            if self.stroke_index < len(STROKE_WIDTHS) - 1:
                self.stroke_index += 1
        self._sync_text_editor_style()
        self._refresh_toolbar_state()

    def _current_text_size(self):
        return TEXT_SIZES[self.text_size_index]

    def _load_text_font(self, size):
        size = max(8, int(size))
        cached = self._font_cache.get(size)
        if cached is not None:
            return cached
        for candidate in ("segoeuib.ttf", "arialbd.ttf", "segoeui.ttf", "arial.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf"):
            try:
                font = ImageFont.truetype(candidate, size=size)
                self._font_cache[size] = font
                return font
            except Exception:
                continue
        font = ImageFont.load_default()
        self._font_cache[size] = font
        return font

    def _sync_text_editor_style(self):
        if self.text_editor is None:
            return
        font_spec = ("Segoe UI", self._current_text_size(), "bold")
        self.text_editor.configure(fg=self.current_color, insertbackground=self.current_color, font=font_spec)

    def _destroy_text_editor(self):
        if self._text_focus_job is not None:
            try:
                self.after_cancel(self._text_focus_job)
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._destroy_text_editor", _exc)
            self._text_focus_job = None
        if self.text_editor_window is not None:
            try:
                self.canvas.delete(self.text_editor_window)
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._destroy_text_editor", _exc)
        if self.text_editor is not None:
            try:
                self.text_editor.destroy()
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._destroy_text_editor", _exc)
        self.text_editor = None
        self.text_editor_window = None
        self.text_editor_origin = None

    def _cancel_text_editor(self):
        self._destroy_text_editor()

    def _commit_text_editor(self):
        if self.text_editor is None or self.text_editor_origin is None:
            return False

        raw_text = self.text_editor.get("1.0", "end-1c")
        text_value = raw_text.rstrip()
        position = self.text_editor_origin
        color = self.current_color
        font_size = self._current_text_size()
        self._destroy_text_editor()

        if not text_value.strip():
            return False

        self.actions.append(
            {
                "tool": "text",
                "position": position,
                "text": text_value,
                "color": color,
                "font_size": font_size,
            }
        )
        self.selected_action_index = len(self.actions) - 1
        self.redo_stack = []
        self._redraw_selection_image()
        return True

    def _start_text_editor(self, point):
        if self.selection_box is None:
            return

        self._destroy_text_editor()
        point = self._clamp_to_selection(point)
        self.text_editor_origin = point
        font_spec = ("Segoe UI", self._current_text_size(), "bold")
        editor_bg = "#333333" if str(self.current_color).upper() == "#FFFFFF" else HUD_PANEL
        self.text_editor = tk.Text(
            self.canvas,
            width=20,
            height=3,
            wrap="word",
            undo=True,
            bd=0,
            relief="flat",
            highlightthickness=1,
            highlightbackground=HUD_ACTIVE,
            bg=editor_bg,
            fg=self.current_color,
            insertbackground=self.current_color,
            font=font_spec,
            padx=6,
            pady=6,
        )
        self.text_editor_window = self.canvas.create_window(
            point[0],
            point[1],
            anchor="nw",
            window=self.text_editor,
        )
        self.text_editor.bind("<Escape>", lambda event: (self._cancel_text_editor(), "break")[1])
        self.text_editor.bind("<Control-Return>", lambda event: (self._commit_text_editor(), "break")[1])
        self.text_editor.bind("<FocusOut>", lambda event: self.after(0, self._commit_text_editor))
        self.text_editor.bind("<MouseWheel>", self._on_text_editor_wheel)
        self._text_focus_job = self.after(10, self.text_editor.focus_force)

    def _on_text_editor_wheel(self, event):
        if event.delta > 0:
            self.increase_stroke_width()
        elif event.delta < 0:
            self.decrease_stroke_width()
        return "break"

    def _clear_preview(self):
        if self._preview_item is not None:
            self.canvas.delete(self._preview_item)
            self._preview_item = None

    def _cancel_scheduled_redraws(self):
        for attr in ("_redraw_job", "_selection_drag_job"):
            job = getattr(self, attr, None)
            if job is not None:
                try:
                    self.after_cancel(job)
                except Exception as _exc:
                    log_swallowed("screenshot_app.ScreenshotOverlay._cancel_scheduled_redraws", _exc)
                setattr(self, attr, None)

    def _clear_selection_items(self):
        self._cancel_scheduled_redraws()
        self._destroy_text_editor()
        for item_name in ("selection_image_item", "selection_border_item", "selection_label_item", "_selected_outline_item"):
            item = getattr(self, item_name, None)
            if item is not None:
                self.canvas.delete(item)
                setattr(self, item_name, None)
        while self.selection_handles:
            self.canvas.delete(self.selection_handles.pop())
        self.selection_photo = None
        self._cached_base_box = None
        self._cached_base_crop = None

    def _redraw_selection_image(self):
        """Fast in-place update of the selection image without rebuilding borders or toolbars."""
        if self._redraw_job is not None:
            try:
                self.after_cancel(self._redraw_job)
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._redraw_selection_image", _exc)
            self._redraw_job = None

        if self.selection_box is None:
            self._clear_selection_items()
            self._hide_toolbar()
            return

        if self.selection_image_item is None:
            self._refresh_selection_display()
            return

        x0, y0, _x1, _y1 = self.selection_box
        crop = self._render_selection_crop()
        self.selection_photo = ImageTk.PhotoImage(crop)
        self.canvas.coords(self.selection_image_item, x0, y0)
        self.canvas.itemconfigure(self.selection_image_item, image=self.selection_photo)
        self._draw_selected_action_outline()

    def _schedule_selection_redraw(self, delay_ms=16):
        """Coalesce rapid annotation redraws (e.g. during Move drag) to ~60 FPS."""
        if self._redraw_job is not None:
            return
        self._redraw_job = self.after(delay_ms, self._redraw_selection_image)

    def _selection_handle_points(self, box):
        x0, y0, x1, y1 = box
        mx = (x0 + x1) / 2
        my = (y0 + y1) / 2
        return (
            (x0, y0), (mx, y0), (x1, y0),
            (x1, my), (x1, y1), (mx, y1),
            (x0, y1), (x0, my),
        )

    def _hit_test_selection_resize(self, point):
        """Return resize handle/edge key ('nw','n','ne','e','se','s','sw','w') or None."""
        if self.selection_box is None:
            return None
        px, py = point
        x0, y0, x1, y1 = self.selection_box
        tol = 9

        # Check corners first (higher priority than edges)
        for key, (cx, cy) in (
            ("nw", (x0, y0)),
            ("ne", (x1, y0)),
            ("se", (x1, y1)),
            ("sw", (x0, y1)),
        ):
            if abs(px - cx) <= tol and abs(py - cy) <= tol:
                return key

        # Check edges
        if (x0 + tol) < px < (x1 - tol):
            if abs(py - y0) <= tol:
                return "n"
            if abs(py - y1) <= tol:
                return "s"
        if (y0 + tol) < py < (y1 - tol):
            if abs(px - x0) <= tol:
                return "w"
            if abs(px - x1) <= tol:
                return "e"
        return None

    def _on_hover_motion(self, event):
        if self.mode not in ("ready", "select") or self.selection_box is None:
            return
        point = self._canvas_point(event)
        edge = self._hit_test_selection_resize(point)
        if edge is not None:
            cursor_map = {
                "nw": "size_nw_se",
                "se": "size_nw_se",
                "ne": "size_ne_sw",
                "sw": "size_ne_sw",
                "n": "size_ns",
                "s": "size_ns",
                "e": "size_we",
                "w": "size_we",
            }
            cursor = cursor_map.get(edge, "crosshair")
        elif self.active_tool == "move" and self._point_in_selection(point):
            cursor = "fleur"
        elif self.active_tool == "eraser" and self._point_in_selection(point):
            cursor = "dotbox"
        else:
            cursor = "crosshair"
        try:
            if self.canvas.cget("cursor") != cursor:
                self.canvas.configure(cursor=cursor)
        except Exception as _exc:
            log_swallowed("screenshot_app.ScreenshotOverlay._on_hover_motion", _exc)

    def _update_selection_chrome(self):
        """Update selection border, dimension label, and 8 resize handles in-place (0 ms)."""
        if self.selection_box is None:
            return
        x0, y0, x1, y1 = self.selection_box
        if self.selection_border_item is None:
            self.selection_border_item = self.canvas.create_rectangle(
                x0,
                y0,
                x1,
                y1,
                outline=SELECTION_OUTLINE,
                width=2,
                dash=(8, 4),
            )
        else:
            self.canvas.coords(self.selection_border_item, x0, y0, x1, y1)

        label_text = f"{x1 - x0} x {y1 - y0}"
        label_x = x0 + 10
        label_y = max(14, y0 - 10)
        if self.selection_label_item is None:
            self.selection_label_item = self.canvas.create_text(
                label_x,
                label_y,
                anchor="sw",
                fill=HUD_TEXT,
                font=("Segoe UI", 10, "bold"),
                text=label_text,
            )
        else:
            self.canvas.coords(self.selection_label_item, label_x, label_y)
            self.canvas.itemconfigure(self.selection_label_item, text=label_text)

        handles = self._selection_handle_points(self.selection_box)
        if len(self.selection_handles) == 8:
            for handle, (cx, cy) in zip(self.selection_handles, handles):
                self.canvas.coords(handle, cx - 4, cy - 4, cx + 4, cy + 4)
        else:
            while self.selection_handles:
                self.canvas.delete(self.selection_handles.pop())
            self._draw_selection_handles()

        # Keep chrome stacked above the selection image
        if self.selection_image_item is not None:
            self.canvas.tag_raise(self.selection_border_item, self.selection_image_item)
            self.canvas.tag_raise(self.selection_label_item, self.selection_border_item)
            for handle in self.selection_handles:
                self.canvas.tag_raise(handle, self.selection_border_item)

    def _flush_selection_drag_crop(self):
        self._selection_drag_job = None
        if self.selection_box is None:
            return
        x0, y0, x1, y1 = self.selection_box
        crop = self._render_selection_crop() if self.actions else self.base_image.crop((x0, y0, x1, y1))
        self.selection_photo = ImageTk.PhotoImage(crop)
        if self.selection_image_item is None:
            self.selection_image_item = self.canvas.create_image(x0, y0, anchor="nw", image=self.selection_photo)
        else:
            self.canvas.coords(self.selection_image_item, x0, y0)
            self.canvas.itemconfigure(self.selection_image_item, image=self.selection_photo)
        self._update_selection_chrome()

    def _refresh_selection_display(self):
        self._clear_selection_items()
        self._clear_preview()

        if self.selection_box is None:
            self._hide_toolbar()
            return

        x0, y0, x1, y1 = self.selection_box
        crop = self._render_selection_crop()
        self.selection_photo = ImageTk.PhotoImage(crop)

        self.selection_image_item = self.canvas.create_image(x0, y0, anchor="nw", image=self.selection_photo)
        self._update_selection_chrome()
        self._draw_selected_action_outline()
        self._show_toolbar()

    def _draw_selection_handles(self):
        if self.selection_box is None:
            return
        for cx, cy in self._selection_handle_points(self.selection_box):
            handle = self.canvas.create_rectangle(
                cx - 4,
                cy - 4,
                cx + 4,
                cy + 4,
                fill="white",
                outline=SELECTION_OUTLINE,
                width=1,
            )
            self.selection_handles.append(handle)

    @staticmethod
    def _hex_to_rgba(hex_color, alpha=255):
        base = str(hex_color or "#FF4D6D").lstrip("#")
        if len(base) != 6:
            return (255, 77, 109, alpha)
        try:
            return (int(base[0:2], 16), int(base[2:4], 16), int(base[4:6], 16), alpha)
        except Exception:
            return (255, 77, 109, alpha)

    @staticmethod
    def _smooth_stroke_points(points, subdivisions=4):
        """Quadratic Bezier midpoint smoothing for silky-smooth freehand strokes."""
        if len(points) < 3:
            return list(points)
        smoothed = [points[0]]
        for i in range(1, len(points) - 1):
            p0 = points[i - 1]
            p1 = points[i]
            p2 = points[i + 1]
            m0 = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
            m1 = ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5)
            if i == 1:
                smoothed.append(m0)
            for step in range(1, subdivisions + 1):
                t = step / subdivisions
                u = 1.0 - t
                x = u * u * m0[0] + 2.0 * u * t * p1[0] + t * t * m1[0]
                y = u * u * m0[1] + 2.0 * u * t * p1[1] + t * t * m1[1]
                smoothed.append((x, y))
        smoothed.append(points[-1])
        return smoothed

    @staticmethod
    def _draw_round_cap(draw, point, radius, fill):
        x, y = point
        draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=fill)

    def _render_action_stamp(self, action):
        """Render an action to a tight, 3x supersampled anti-aliased RGBA stamp (cached)."""
        tool = action.get("tool")
        color = action.get("color", "#FF4D6D")
        width = max(1, int(action.get("width", 5)))

        if tool == "text":
            pos = action.get("position")
            text_val = str(action.get("text") or "")
            if not pos or not text_val:
                return None
            font_size = max(8, int(action.get("font_size") or self._current_text_size()))
            cache_key = ("text", text_val, color, font_size)
            bx0 = int(math.floor(pos[0])) - 4
            by0 = int(math.floor(pos[1])) - 4
            if action.get("_stamp_key") == cache_key and action.get("_stamp_img") is not None:
                return (bx0, by0, action["_stamp_img"])

            font = self._load_text_font(font_size)
            probe = ImageDraw.Draw(Image.new("RGBA", (1, 1), (0, 0, 0, 0)))
            tb = probe.multiline_textbbox((0, 0), text_val, font=font, spacing=4)
            tw = max(4, int(math.ceil(tb[2] - tb[0])) + 12)
            th = max(4, int(math.ceil(tb[3] - tb[1])) + 12)
            stamp = Image.new("RGBA", (tw, th), (0, 0, 0, 0))
            sdraw = ImageDraw.Draw(stamp)
            rgba = self._hex_to_rgba(color, 255)
            # Subtle soft contrast halo for readability on any background
            sdraw.multiline_text((5 - tb[0], 5 - tb[1]), text_val, fill=(0, 0, 0, 90), font=font, spacing=4)
            sdraw.multiline_text((4 - tb[0], 4 - tb[1]), text_val, fill=rgba, font=font, spacing=4)
            action["_stamp_key"] = cache_key
            action["_stamp_img"] = stamp
            return (bx0, by0, stamp)

        if tool in {"pen", "highlighter"}:
            pts = action.get("points") or []
            if not pts:
                return None
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            eff_w = max(width + 6, width) if tool == "highlighter" else width
            pad = max(12, eff_w + 8)
            bx0 = int(math.floor(min(xs))) - pad
            by0 = int(math.floor(min(ys))) - pad
            bx1 = int(math.ceil(max(xs))) + pad
            by1 = int(math.ceil(max(ys))) + pad
            rel_pts = tuple((round(p[0] - bx0, 1), round(p[1] - by0, 1)) for p in pts)
            cache_key = (tool, rel_pts, color, eff_w)
            if action.get("_stamp_key") == cache_key and action.get("_stamp_img") is not None:
                return (bx0, by0, action["_stamp_img"])

            w = max(2, bx1 - bx0)
            h = max(2, by1 - by0)
            ss = 3 if max(w, h) <= 1300 else 2
            hi = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
            hdraw = ImageDraw.Draw(hi)
            alpha = 96 if tool == "highlighter" else 255
            rgba = self._hex_to_rgba(color, alpha)
            sw = max(2, int(round(eff_w * ss)))
            rad = sw * 0.5

            if len(rel_pts) == 1:
                self._draw_round_cap(hdraw, (rel_pts[0][0] * ss, rel_pts[0][1] * ss), rad, rgba)
            else:
                smooth_pts = self._smooth_stroke_points(rel_pts, subdivisions=4)
                scaled = [(p[0] * ss, p[1] * ss) for p in smooth_pts]
                hdraw.line(scaled, fill=rgba, width=sw, joint="curve")
                self._draw_round_cap(hdraw, scaled[0], rad, rgba)
                self._draw_round_cap(hdraw, scaled[-1], rad, rgba)

            stamp = hi.resize((w, h), Image.Resampling.LANCZOS)
            action["_stamp_key"] = cache_key
            action["_stamp_img"] = stamp
            return (bx0, by0, stamp)

        start = action.get("start")
        end = action.get("end")
        if not start or not end:
            return None

        pad = max(20, width * 4 + 12) if tool == "arrow" else max(14, width * 2 + 10)
        bx0 = int(math.floor(min(start[0], end[0]))) - pad
        by0 = int(math.floor(min(start[1], end[1]))) - pad
        bx1 = int(math.ceil(max(start[0], end[0]))) + pad
        by1 = int(math.ceil(max(start[1], end[1]))) + pad
        rs = (round(start[0] - bx0, 1), round(start[1] - by0, 1))
        re = (round(end[0] - bx0, 1), round(end[1] - by0, 1))
        cache_key = (tool, rs, re, color, width)
        if action.get("_stamp_key") == cache_key and action.get("_stamp_img") is not None:
            return (bx0, by0, action["_stamp_img"])

        w = max(2, bx1 - bx0)
        h = max(2, by1 - by0)
        ss = 3 if max(w, h) <= 1300 else 2
        hi = Image.new("RGBA", (w * ss, h * ss), (0, 0, 0, 0))
        hdraw = ImageDraw.Draw(hi)
        rgba = self._hex_to_rgba(color, 255)
        sw = max(2, int(round(width * ss)))
        s0 = (rs[0] * ss, rs[1] * ss)
        s1 = (re[0] * ss, re[1] * ss)

        if tool == "line":
            hdraw.line((s0[0], s0[1], s1[0], s1[1]), fill=rgba, width=sw)
            self._draw_round_cap(hdraw, s0, sw * 0.5, rgba)
            self._draw_round_cap(hdraw, s1, sw * 0.5, rgba)
        elif tool == "arrow":
            self._draw_arrow(hdraw, s0, s1, rgba, sw)
        else:
            box = self._normalize_box(s0, s1, minimum_size=2)
            if box is not None:
                if tool == "circle":
                    hdraw.ellipse(box, outline=rgba, width=sw)
                elif tool == "border":
                    hdraw.rounded_rectangle(box, outline=rgba, width=sw, radius=max(10, width * 2) * ss)
                elif tool == "triangle":
                    pts = self._triangle_points(s0, s1)
                    hdraw.line(pts + [pts[0]], fill=rgba, width=sw, joint="curve")
                    for pt in pts:
                        self._draw_round_cap(hdraw, pt, sw * 0.5, rgba)

        stamp = hi.resize((w, h), Image.Resampling.LANCZOS)
        action["_stamp_key"] = cache_key
        action["_stamp_img"] = stamp
        return (bx0, by0, stamp)

    def _render_selection_crop(self):
        if self.selection_box is None:
            return self.dimmed_image

        x0, y0, x1, y1 = self.selection_box
        if self._cached_base_box != self.selection_box or self._cached_base_crop is None:
            self._cached_base_box = self.selection_box
            self._cached_base_crop = self.base_image.crop((x0, y0, x1, y1)).convert("RGBA")

        crop = self._cached_base_crop.copy()
        cw, ch = crop.size
        for action in self.actions:
            rendered = self._render_action_stamp(action)
            if rendered is None:
                continue
            bx0, by0, stamp = rendered
            dx = bx0 - x0
            dy = by0 - y0
            sw, sh = stamp.size
            # Clip stamp cleanly against selection bounds
            src_x0 = max(0, -dx)
            src_y0 = max(0, -dy)
            src_x1 = min(sw, cw - dx)
            src_y1 = min(sh, ch - dy)
            if src_x1 <= src_x0 or src_y1 <= src_y0:
                continue
            dest_x = max(0, dx)
            dest_y = max(0, dy)
            crop.alpha_composite(stamp, dest=(dest_x, dest_y), source=(src_x0, src_y0, src_x1, src_y1))
        return crop

    def _draw_arrow(self, draw, start, end, color, width):
        x1, y1 = start
        x2, y2 = end
        dx = x2 - x1
        dy = y2 - y1
        length = math.hypot(dx, dy)
        if length < 2:
            return

        angle = math.atan2(dy, dx)
        head_length = min(length * 0.65, max(14 * (width / max(1, width)), width * 3.4))
        head_width = max(width * 1.9, head_length * 0.58)
        # Stop shaft inside the arrowhead so thick shafts never poke past the sharp tip
        shaft_end_x = x2 - (head_length * 0.72) * math.cos(angle)
        shaft_end_y = y2 - (head_length * 0.72) * math.sin(angle)
        draw.line((x1, y1, shaft_end_x, shaft_end_y), fill=color, width=width)
        self._draw_round_cap(draw, (x1, y1), width * 0.5, color)

        left = (
            x2 - head_length * math.cos(angle) + head_width * math.sin(angle),
            y2 - head_length * math.sin(angle) - head_width * math.cos(angle),
        )
        right = (
            x2 - head_length * math.cos(angle) - head_width * math.sin(angle),
            y2 - head_length * math.sin(angle) + head_width * math.cos(angle),
        )
        draw.polygon([(x2, y2), left, right], fill=color)

    def _triangle_points(self, start, end):
        box = self._normalize_box(start, end, minimum_size=2)
        if box is None:
            return [start, end, end]
        x0, y0, x1, y1 = box
        return [((x0 + x1) / 2, y0), (x0, y1), (x1, y1)]

    def _start_selection(self, point):
        self.mode = "select"
        self.selection_anchor = point
        self.selection_box = None
        self.actions = []
        self.redo_stack = []
        self._clear_selection_items()
        self._hide_toolbar()

    def _update_selection(self, point):
        if self.selection_anchor is None:
            return
        self.selection_box = self._normalize_box(self.selection_anchor, point, minimum_size=2)
        if self.selection_box is None:
            return
        # Update border, handles, and dimension label instantaneously (0 ms)
        # and throttle the bright-crop preview update to ~40 FPS without touching toolbars.
        self._update_selection_chrome()
        if self._selection_drag_job is None:
            self._selection_drag_job = self.after(24, self._flush_selection_drag_crop)

    def _finish_selection(self, point):
        if self.selection_anchor is None:
            return
        self._cancel_scheduled_redraws()
        self.selection_box = self._normalize_box(self.selection_anchor, point)
        self.selection_anchor = None
        self.mode = "ready"
        self._refresh_selection_display()

    def _start_annotation(self, point):
        if self.selection_box is None:
            return
        if self.active_tool == "text":
            self.mode = "ready"
            self._start_text_editor(point)
            return
        self.mode = "annotate"
        self.drag_origin = self._clamp_to_selection(point)
        self.drag_points = [self.drag_origin]
        self._clear_preview()
        color = self.current_color
        width = STROKE_WIDTHS[self.stroke_index]

        if self.active_tool in {"pen", "highlighter"}:
            preview_width = max(width + 6, width) if self.active_tool == "highlighter" else width
            self._preview_item = self.canvas.create_line(
                self.drag_origin[0],
                self.drag_origin[1],
                self.drag_origin[0],
                self.drag_origin[1],
                fill=color,
                width=preview_width,
                capstyle=tk.ROUND,
                joinstyle=tk.ROUND,
                smooth=True,
                splinesteps=6,
            )
            if self.active_tool == "highlighter":
                self.canvas.itemconfigure(self._preview_item, stipple="gray25")
        elif self.active_tool == "line":
            self._preview_item = self.canvas.create_line(
                self.drag_origin[0],
                self.drag_origin[1],
                self.drag_origin[0],
                self.drag_origin[1],
                fill=color,
                width=width,
            )
        elif self.active_tool == "arrow":
            self._preview_item = self.canvas.create_line(
                self.drag_origin[0],
                self.drag_origin[1],
                self.drag_origin[0],
                self.drag_origin[1],
                fill=color,
                width=width,
                arrow=tk.LAST,
                arrowshape=(14, 18, 6),
            )
        elif self.active_tool == "circle":
            self._preview_item = self.canvas.create_oval(
                self.drag_origin[0],
                self.drag_origin[1],
                self.drag_origin[0],
                self.drag_origin[1],
                outline=color,
                width=width,
            )
        elif self.active_tool == "border":
            self._preview_item = self.canvas.create_rectangle(
                self.drag_origin[0],
                self.drag_origin[1],
                self.drag_origin[0],
                self.drag_origin[1],
                outline=color,
                width=width,
            )
        elif self.active_tool == "triangle":
            self._preview_item = self.canvas.create_polygon(
                self.drag_origin[0],
                self.drag_origin[1],
                self.drag_origin[0],
                self.drag_origin[1],
                self.drag_origin[0],
                self.drag_origin[1],
                outline=color,
                fill="",
                width=width,
            )

    def _update_annotation(self, point):
        if self.drag_origin is None or self._preview_item is None:
            return

        point = self._clamp_to_selection(point)
        if self.active_tool in {"pen", "highlighter"}:
            # Skip sub-pixel micro-jitter so freehand strokes stay smooth and fast
            if self.drag_points:
                lx, ly = self.drag_points[-1]
                dx = point[0] - lx
                dy = point[1] - ly
                if (dx * dx + dy * dy) < 6.25:
                    return
            self.drag_points.append(point)
            coords = []
            for px, py in self.drag_points:
                coords.extend((px, py))
            self.canvas.coords(self._preview_item, *coords)
            return

        if self.active_tool in {"line", "arrow", "circle", "border"}:
            self.canvas.coords(self._preview_item, self.drag_origin[0], self.drag_origin[1], point[0], point[1])
        elif self.active_tool == "triangle":
            points = self._triangle_points(self.drag_origin, point)
            coords = []
            for px, py in points:
                coords.extend((px, py))
            self.canvas.coords(self._preview_item, *coords)

    def _action_bounds(self, action):
        tool = action.get("tool")
        if tool in {"pen", "highlighter"}:
            pts = action.get("points") or []
            if not pts:
                return None
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            pad = max(8, int(action.get("width", 5)) + 4)
            return (min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad)
        if tool in {"line", "arrow", "border", "circle", "triangle"}:
            start = action.get("start")
            end = action.get("end")
            if not start or not end:
                return None
            pad = max(8, int(action.get("width", 5)) + 4)
            return (
                min(start[0], end[0]) - pad,
                min(start[1], end[1]) - pad,
                max(start[0], end[0]) + pad,
                max(start[1], end[1]) + pad,
            )
        if tool == "text":
            pos = action.get("position")
            text_val = str(action.get("text") or "")
            if not pos or not text_val:
                return None
            font_size = int(action.get("font_size") or 20)
            lines = text_val.splitlines() or [text_val]
            max_chars = max(len(line) for line in lines)
            est_w = max(40, int(max_chars * font_size * 0.62) + 12)
            est_h = max(font_size + 8, int(len(lines) * font_size * 1.35) + 8)
            return (pos[0] - 4, pos[1] - 4, pos[0] + est_w, pos[1] + est_h)
        return None

    def _hit_test_action(self, point):
        px, py = point
        for idx in range(len(self.actions) - 1, -1, -1):
            bounds = self._action_bounds(self.actions[idx])
            if bounds is None:
                continue
            x0, y0, x1, y1 = bounds
            if x0 <= px <= x1 and y0 <= py <= y1:
                return idx
        return None

    def _translate_action(self, action, dx, dy):
        tool = action.get("tool")
        if tool in {"pen", "highlighter"}:
            action["points"] = [(p[0] + dx, p[1] + dy) for p in (action.get("points") or [])]
        elif tool in {"line", "arrow", "border", "circle", "triangle"}:
            sx, sy = action["start"]
            ex, ey = action["end"]
            action["start"] = (sx + dx, sy + dy)
            action["end"] = (ex + dx, ey + dy)
        elif tool == "text":
            tx, ty = action["position"]
            action["position"] = (tx + dx, ty + dy)

    def _delete_selected_action(self):
        if self.text_editor is not None:
            return
        idx = self.selected_action_index
        if idx is None or not (0 <= idx < len(self.actions)):
            return
        removed = self.actions.pop(idx)
        self.redo_stack.append(removed)
        self.selected_action_index = len(self.actions) - 1 if self.actions else None
        self._redraw_selection_image()

    def _draw_selected_action_outline(self):
        if self._selected_outline_item is not None:
            try:
                self.canvas.delete(self._selected_outline_item)
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._draw_selected_action_outline", _exc)
            self._selected_outline_item = None
        if self.active_tool != "move":
            return
        action = self._get_selected_action()
        if action is None:
            return
        bounds = self._action_bounds(action)
        if bounds is None:
            return
        x0, y0, x1, y1 = bounds
        self._selected_outline_item = self.canvas.create_rectangle(
            x0, y0, x1, y1,
            outline=HUD_ACTIVE,
            width=2,
            dash=(5, 3),
        )

    def _finish_annotation(self, point):
        if self.drag_origin is None:
            return

        point = self._clamp_to_selection(point)
        width = STROKE_WIDTHS[self.stroke_index]
        action = None

        if self.active_tool in {"pen", "highlighter"}:
            if self.drag_points:
                action = {
                    "tool": self.active_tool,
                    "points": list(self.drag_points),
                    "color": self.current_color,
                    "width": width,
                }
        elif self._normalize_box(self.drag_origin, point):
            action = {
                "tool": self.active_tool,
                "start": self.drag_origin,
                "end": point,
                "color": self.current_color,
                "width": width,
            }

        self.mode = "ready"
        self.drag_origin = None
        self.drag_points = []
        self._clear_preview()

        if action is None:
            return

        self.actions.append(action)
        self.selected_action_index = len(self.actions) - 1
        self.redo_stack = []
        self._redraw_selection_image()

    def _highlighter_rgba(self, hex_color):
        base = hex_color.lstrip("#")
        if len(base) != 6:
            return (255, 235, 59, 90)
        return (
            int(base[0:2], 16),
            int(base[2:4], 16),
            int(base[4:6], 16),
            96,
        )

    def _erase_at_point(self, point):
        hit = self._hit_test_action(point)
        if hit is None:
            return False
        removed = self.actions.pop(hit)
        self.redo_stack.append(removed)
        if self.selected_action_index == hit:
            self.selected_action_index = None
        elif self.selected_action_index is not None and self.selected_action_index > hit:
            self.selected_action_index -= 1
        self._redraw_selection_image()
        return True

    def _on_press(self, event):
        point = self._canvas_point(event)
        if self.text_editor is not None:
            self._commit_text_editor()

        # Dragging any of the 8 resize handles or selection edges resizes the area (any tool)
        if self.selection_box is not None:
            edge = self._hit_test_selection_resize(point)
            if edge is not None:
                self.mode = "resize_selection"
                self._resize_edge = edge
                self._resize_origin_box = self.selection_box
                self._hide_toolbar()
                return

        if self.selection_box is None or not self._point_in_selection(point):
            self._start_selection(point)
            return
        if self.active_tool == "eraser":
            self.mode = "erase"
            self._erase_at_point(point)
            return
        if self.active_tool == "move":
            hit = self._hit_test_action(point)
            self.selected_action_index = hit
            if hit is not None:
                self.mode = "move_action"
                self._move_last_point = point
                self._draw_selected_action_outline()
            else:
                # Drag empty space inside selection with Move tool -> move the entire selected area
                self.mode = "move_selection"
                self._move_box_origin = self.selection_box
                self._move_box_anchor = point
                self._move_last_point = None
                self._draw_selected_action_outline()
                self._hide_toolbar()
            return
        self._start_annotation(point)

    def _on_drag(self, event):
        point = self._canvas_point(event)
        if self.mode == "select":
            self._update_selection(point)
        elif self.mode == "resize_selection" and self._resize_origin_box is not None and self._resize_edge:
            x0, y0, x1, y1 = self._resize_origin_box
            px = max(0, min(self.screen_width, int(point[0])))
            py = max(0, min(self.screen_height, int(point[1])))
            min_sz = 16
            edge = self._resize_edge
            if "w" in edge:
                x0 = min(px, x1 - min_sz)
            if "e" in edge:
                x1 = max(px, x0 + min_sz)
            if "n" in edge:
                y0 = min(py, y1 - min_sz)
            if "s" in edge:
                y1 = max(py, y0 + min_sz)
            self.selection_box = (x0, y0, x1, y1)
            self._update_selection_chrome()
            if self._selection_drag_job is None:
                self._selection_drag_job = self.after(20, self._flush_selection_drag_crop)
        elif self.mode == "move_selection" and self._move_box_origin is not None and self._move_box_anchor is not None:
            ox0, oy0, ox1, oy1 = self._move_box_origin
            w = ox1 - ox0
            h = oy1 - oy0
            dx = int(point[0] - self._move_box_anchor[0])
            dy = int(point[1] - self._move_box_anchor[1])
            nx0 = max(0, min(self.screen_width - w, ox0 + dx))
            ny0 = max(0, min(self.screen_height - h, oy0 + dy))
            self.selection_box = (nx0, ny0, nx0 + w, ny0 + h)
            self._update_selection_chrome()
            if self._selection_drag_job is None:
                self._selection_drag_job = self.after(20, self._flush_selection_drag_crop)
        elif self.mode == "annotate":
            self._update_annotation(point)
        elif self.mode == "erase":
            self._erase_at_point(point)
        elif self.mode == "move_action" and self._move_last_point is not None:
            action = self._get_selected_action()
            if action is not None:
                clamped = self._clamp_to_selection(point)
                dx = clamped[0] - self._move_last_point[0]
                dy = clamped[1] - self._move_last_point[1]
                if dx or dy:
                    self._translate_action(action, dx, dy)
                    self._move_last_point = clamped
                    self._draw_selected_action_outline()
                    self._schedule_selection_redraw(delay_ms=16)

    def _on_release(self, event):
        point = self._canvas_point(event)
        if self.mode == "select":
            self._finish_selection(point)
        elif self.mode in ("resize_selection", "move_selection"):
            self._cancel_scheduled_redraws()
            self.mode = "ready"
            self._resize_edge = None
            self._resize_origin_box = None
            self._move_box_origin = None
            self._move_box_anchor = None
            self._refresh_selection_display()
        elif self.mode == "annotate":
            self._finish_annotation(point)
        elif self.mode == "erase":
            self.mode = "ready"
        elif self.mode == "move_action":
            self.mode = "ready"
            self._move_last_point = None
            self._redraw_selection_image()

    def reset_selection(self):
        self.mode = "select"
        self.selection_box = None
        self.selection_anchor = None
        self.drag_origin = None
        self.drag_points = []
        self.actions = []
        self.redo_stack = []
        self._clear_selection_items()
        self._hide_toolbar()

    def undo(self):
        self._commit_text_editor()
        if not self.actions:
            return
        self.redo_stack.append(self.actions.pop())
        self._redraw_selection_image()

    def redo(self):
        self._commit_text_editor()
        if not self.redo_stack:
            return
        self.actions.append(self.redo_stack.pop())
        self._redraw_selection_image()

    def start_scroll_capture(self):
        """Capture a long scrolling screenshot of the selected region."""
        self._commit_text_editor()
        if self.selection_box is None:
            dialog_parent = self.parent_window if self.parent_window and self.parent_window.winfo_exists() else self
            messagebox.showinfo("YScreenshot", "Select a scrollable area first.", parent=dialog_parent)
            return

        x0, y0, x1, y1 = self.selection_box
        abs_x0 = int(self.virtual_x + x0)
        abs_y0 = int(self.virtual_y + y0)
        abs_x1 = int(self.virtual_x + x1)
        abs_y1 = int(self.virtual_y + y1)
        bbox = (abs_x0, abs_y0, abs_x1, abs_y1)
        center_x = (abs_x0 + abs_x1) // 2
        center_y = (abs_y0 + abs_y1) // 2

        # Hide the overlay so we capture the live scrollable page underneath
        self._hide_toolbar()
        self.withdraw()
        self.update_idletasks()

        # Floating mini stop pill (excluded from capture + NOACTIVATE so it never steals focus)
        hud = tk.Toplevel(self)
        hud.overrideredirect(True)
        hud.attributes("-topmost", True)
        hud.configure(bg=HUD_ACTIVE)
        hud.geometry(f"+{max(12, abs_x1 - 260)}+{max(12, abs_y0 - 44)}")
        try:
            set_widget_capture_exclusion(hud, True)
            if sys.platform.startswith("win"):
                hud.update_idletasks()
                hwnd_hud = ctypes.windll.user32.GetParent(hud.winfo_id()) or hud.winfo_id()
                GWL_EXSTYLE = -20
                WS_EX_NOACTIVATE = 0x08000000
                ex = ctypes.windll.user32.GetWindowLongW(hwnd_hud, GWL_EXSTYLE)
                ctypes.windll.user32.SetWindowLongW(hwnd_hud, GWL_EXSTYLE, ex | WS_EX_NOACTIVATE)
        except Exception as _exc:
            log_swallowed("screenshot_app.ScreenshotOverlay.start_scroll_capture", _exc)

        stop_flag = {"stopped": False}
        hud_var = tk.StringVar(value="Scrolling capture… 0 frames")
        inner = tk.Frame(hud, bg=HUD_ACTIVE, padx=10, pady=6)
        inner.pack()
        tk.Label(inner, textvariable=hud_var, bg=HUD_ACTIVE, fg="#ffffff", font=("Segoe UI", 9, "bold")).pack(side="left", padx=(0, 10))
        tk.Button(
            inner,
            text="Stop",
            command=lambda: stop_flag.__setitem__("stopped", True),
            bg="#F44336",
            fg="#ffffff",
            activebackground="#D32F2F",
            activeforeground="#ffffff",
            relief="flat",
            bd=0,
            padx=10,
            pady=2,
            font=("Segoe UI", 8, "bold"),
            cursor="hand2",
        ).pack(side="left")
        hud.bind("<Escape>", lambda _e: stop_flag.__setitem__("stopped", True))
        hud.update()

        frames: list[Image.Image] = []
        max_frames = 25
        same_streak = {"count": 0}
        use_postmessage_fallback = {"enabled": False}
        use_pagedown_fallback = {"enabled": False}

        def _grab_region() -> Image.Image:
            if sys.platform.startswith("win"):
                return ImageGrab.grab(bbox=bbox, all_screens=True).convert("RGB")
            return ImageGrab.grab(bbox=bbox).convert("RGB")

        def _focus_target_under_selection():
            if not sys.platform.startswith("win"):
                return
            try:
                from ctypes import wintypes

                user32 = ctypes.windll.user32
                pt = wintypes.POINT(center_x, center_y)
                target_hwnd = user32.WindowFromPoint(pt)
                if target_hwnd:
                    root_hwnd = user32.GetAncestor(target_hwnd, 2) or target_hwnd  # GA_ROOT = 2
                    user32.SetForegroundWindow(root_hwnd)
                user32.SetCursorPos(center_x, center_y)
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay.start_scroll_capture._focus_target_under_selection", _exc)

        def _send_win32_scroll(notches: int = 4, send_pagedown: bool = False):
            if not sys.platform.startswith("win"):
                return
            try:
                from ctypes import wintypes

                ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

                class MOUSEINPUT(ctypes.Structure):
                    _fields_ = [
                        ("dx", wintypes.LONG),
                        ("dy", wintypes.LONG),
                        ("mouseData", wintypes.DWORD),
                        ("dwFlags", wintypes.DWORD),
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

                class HARDWAREINPUT(ctypes.Structure):
                    _fields_ = [
                        ("uMsg", wintypes.DWORD),
                        ("wParamL", wintypes.WORD),
                        ("wParamH", wintypes.WORD),
                    ]

                class INPUT_UNION(ctypes.Union):
                    _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

                class INPUT(ctypes.Structure):
                    _fields_ = [("type", wintypes.DWORD), ("union", INPUT_UNION)]

                user32 = ctypes.windll.user32
                user32.SetCursorPos(center_x, center_y)

                if send_pagedown:
                    VK_NEXT = 0x22
                    KEYEVENTF_KEYUP = 0x0002
                    down = INPUT(type=1, union=INPUT_UNION(ki=KEYBDINPUT(wVk=VK_NEXT, wScan=0, dwFlags=0, time=0, dwExtraInfo=0)))
                    up = INPUT(type=1, union=INPUT_UNION(ki=KEYBDINPUT(wVk=VK_NEXT, wScan=0, dwFlags=KEYEVENTF_KEYUP, time=0, dwExtraInfo=0)))
                    arr = (INPUT * 2)(down, up)
                    user32.SendInput(2, arr, ctypes.sizeof(INPUT))
                    return

                MOUSEEVENTF_WHEEL = 0x0800
                wheel_delta = ctypes.c_uint32(-120).value  # 1 notch down as unsigned DWORD
                for _ in range(notches):
                    inp = INPUT(
                        type=0,
                        union=INPUT_UNION(
                            mi=MOUSEINPUT(
                                dx=0,
                                dy=0,
                                mouseData=wheel_delta,
                                dwFlags=MOUSEEVENTF_WHEEL,
                                time=0,
                                dwExtraInfo=0,
                            )
                        ),
                    )
                    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
                    time.sleep(0.025)
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay.start_scroll_capture._send_win32_scroll", _exc)

        def _finish():
            try:
                hud.destroy()
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay.start_scroll_capture._finish", _exc)
            stitched = stitch_scrolling_frames(frames) if frames else self._render_selection_crop().convert("RGB")
            parent_win = self.parent_window
            self.on_close()
            _open_scrolling_preview(stitched, len(frames), parent=parent_win)

        def _step():
            if stop_flag["stopped"] or len(frames) >= max_frames:
                _finish()
                return
            try:
                frame = _grab_region()
            except Exception:
                _finish()
                return

            if frames:
                diff = ImageChops.difference(frames[-1], frame)
                mean_err = sum(ImageStat.Stat(diff).mean) / 3.0
                if mean_err < 1.2:
                    same_streak["count"] += 1
                    # Escalate fallback chain: SendInput -> PostMessageW(WM_MOUSEWHEEL) -> PageDown
                    if same_streak["count"] == 1 and not use_postmessage_fallback["enabled"]:
                        use_postmessage_fallback["enabled"] = True
                        _win32_send_wheel(center_x, center_y, -480, use_postmessage=True)
                        self.after(340, _step)
                        return
                    if same_streak["count"] == 2 and not use_pagedown_fallback["enabled"]:
                        use_pagedown_fallback["enabled"] = True
                        _focus_target_under_selection()
                        _send_win32_scroll(send_pagedown=True)
                        self.after(380, _step)
                        return
                    if same_streak["count"] >= 3:
                        _finish()
                        return
                else:
                    same_streak["count"] = 0
                    frames.append(frame)
            else:
                frames.append(frame)

            hud_var.set(f"Scrolling capture… {len(frames)} frame(s)")
            hud.update_idletasks()
            if use_pagedown_fallback["enabled"]:
                _send_win32_scroll(send_pagedown=True)
            elif use_postmessage_fallback["enabled"]:
                _win32_send_wheel(center_x, center_y, -480, use_postmessage=True)
            else:
                _send_win32_scroll(notches=4, send_pagedown=False)
            self.after(360, _step)

        # Bring the underlying scrollable window to foreground and begin scrolling
        _focus_target_under_selection()
        self.after(220, _step)

    def _get_export_image(self):
        return self._render_selection_crop()

    def save_selection(self):
        self._commit_text_editor()
        if self.selection_box is None:
            dialog_parent = self.parent_window if self.parent_window and self.parent_window.winfo_exists() else self
            messagebox.showinfo("YScreenshot", "Select an area first.", parent=dialog_parent)
            return

        dialog_parent = self.parent_window if self.parent_window and self.parent_window.winfo_exists() else self
        timestamp = time.strftime("%Y%m%d-%H%M%S")

        self.attributes("-topmost", False)
        try:
            file_path = filedialog.asksaveasfilename(
                parent=dialog_parent,
                title="Save annotated screenshot",
                defaultextension=".png",
                initialfile=f"screenshot-{timestamp}.png",
                filetypes=[
                    ("PNG", "*.png"),
                    ("JPEG", "*.jpg;*.jpeg"),
                    ("Bitmap", "*.bmp"),
                    ("WebP", "*.webp"),
                ],
            )
        finally:
            self.attributes("-topmost", True)
            self.lift()

        if not file_path:
            return

        try:
            output = self._get_export_image()
            suffix = Path(file_path).suffix.lower()
            if suffix in {".jpg", ".jpeg"}:
                output = output.convert("RGB")
            output.save(file_path)
            self.on_close()
        except Exception as exc:
            messagebox.showerror("Save Error", f"Could not save the screenshot:\n{exc}", parent=dialog_parent)

    def copy_selection_to_clipboard(self):
        self._commit_text_editor()
        if self.selection_box is None:
            dialog_parent = self.parent_window if self.parent_window and self.parent_window.winfo_exists() else self
            messagebox.showinfo("YScreenshot", "Select an area first.", parent=dialog_parent)
            return

        dialog_parent = self.parent_window if self.parent_window and self.parent_window.winfo_exists() else self

        try:
            image = self._get_export_image()
            if sys.platform.startswith("win") and win32clipboard is not None:
                output = io.BytesIO()
                image.convert("RGB").save(output, "BMP")
                data = output.getvalue()[14:]
                output.close()

                win32clipboard.OpenClipboard()
                try:
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
                finally:
                    win32clipboard.CloseClipboard()
                self.on_close()
                return

            if sys.platform.startswith("linux"):
                copy_image_to_linux_clipboard(image)
                self.on_close()
                return

            messagebox.showinfo("YScreenshot", "Clipboard image copy is currently available on Windows and Linux only.", parent=dialog_parent)
        except Exception as exc:
            messagebox.showerror("YScreenshot", f"Could not copy the screenshot:\n{exc}", parent=dialog_parent)

    def _restore_capture_privacy(self):
        """Restore hidden app windows and normal capture visibility."""
        for widget in getattr(self, "_capture_privacy_targets", []) or []:
            try:
                set_widget_capture_exclusion(widget, False)
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._restore_capture_privacy", _exc)
        self._capture_privacy_targets = []
        for win, prev_state in getattr(self, "_hidden_app_windows", []) or []:
            try:
                if win.winfo_exists():
                    win.deiconify()
                    if prev_state == "zoomed":
                        try:
                            win.state("zoomed")
                        except Exception as _exc:
                            log_swallowed("screenshot_app.ScreenshotOverlay._restore_capture_privacy", _exc)
                    force_window_repaint(win)
                    win.after(80, lambda w=win: force_window_repaint(w))
            except Exception as _exc:
                log_swallowed("screenshot_app.ScreenshotOverlay._restore_capture_privacy", _exc)
        self._hidden_app_windows = []

    def on_close(self):
        global screenshot_window

        try:
            self._cancel_scheduled_redraws()
            self._restore_capture_privacy()
            self.destroy()
        finally:
            if screenshot_window is self:
                screenshot_window = None
            if self._standalone_root is not None:
                cleanup_hidden_root(self._standalone_root)


def _win32_send_wheel(abs_x: int, abs_y: int, delta: int, *, use_postmessage: bool = False) -> bool:
    """Forward a mouse-wheel scroll (delta > 0 up, delta < 0 down) to the real window at (abs_x, abs_y)."""
    if not sys.platform.startswith("win") or delta == 0:
        return False
    try:
        from ctypes import wintypes

        user32 = ctypes.windll.user32
        pt = wintypes.POINT(int(abs_x), int(abs_y))
        target_hwnd = user32.WindowFromPoint(pt)

        if use_postmessage:
            if not target_hwnd:
                return False
            WM_MOUSEWHEEL = 0x020A
            clamped = max(-1200, min(1200, int(delta)))
            wparam = ((ctypes.c_int16(clamped).value & 0xFFFF) << 16)
            lparam = ((int(abs_y) & 0xFFFF) << 16) | (int(abs_x) & 0xFFFF)
            user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
            user32.PostMessageW.restype = wintypes.BOOL
            return bool(user32.PostMessageW(target_hwnd, WM_MOUSEWHEEL, wparam, lparam))

        if target_hwnd:
            root_hwnd = user32.GetAncestor(target_hwnd, 2) or target_hwnd
            user32.SetForegroundWindow(root_hwnd)
        user32.SetCursorPos(int(abs_x), int(abs_y))

        ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32

        class MOUSEINPUT(ctypes.Structure):
            _fields_ = [
                ("dx", wintypes.LONG),
                ("dy", wintypes.LONG),
                ("mouseData", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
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

        class HARDWAREINPUT(ctypes.Structure):
            _fields_ = [
                ("uMsg", wintypes.DWORD),
                ("wParamL", wintypes.WORD),
                ("wParamH", wintypes.WORD),
            ]

        class INPUT_UNION(ctypes.Union):
            _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]

        class INPUT(ctypes.Structure):
            _fields_ = [("type", wintypes.DWORD), ("union", INPUT_UNION)]

        MOUSEEVENTF_WHEEL = 0x0800
        step_sign = 1 if delta > 0 else -1
        notches = max(1, min(8, abs(int(delta)) // 120 or 1))
        wheel_word = ctypes.c_uint32(step_sign * 120).value
        total_sent = 0
        for _ in range(notches):
            inp = INPUT(
                type=0,
                union=INPUT_UNION(
                    mi=MOUSEINPUT(0, 0, wheel_word, MOUSEEVENTF_WHEEL, 0, 0)
                ),
            )
            total_sent += int(user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)))
            if notches > 1:
                time.sleep(0.015)
        return total_sent > 0
    except Exception:
        return False


def stitch_scrolling_frames(frames: list[Image.Image], max_height: int = 16000) -> Image.Image:
    """Stitch sequential vertical scroll frames by matching overlapping content bands."""
    if not frames:
        raise ValueError("No frames to stitch.")
    if len(frames) == 1:
        return frames[0].convert("RGB")

    rgb_frames = [f.convert("RGB") for f in frames]
    w, h = rgb_frames[0].size
    if h < 40 or w < 20:
        return rgb_frames[0]

    # Crop inner horizontal slice (excluding scrollbars) & downscale width for fast matching
    mx = max(4, int(w * 0.08))
    match_w = max(40, min(160, w - 2 * mx))

    def _to_strip(img: Image.Image) -> Image.Image:
        cropped = img.crop((mx, 0, w - mx, h)).convert("L")
        return cropped.resize((match_w, h), Image.Resampling.BILINEAR)

    strips = [_to_strip(f) for f in rgb_frames]

    # Reference band near bottom of prev frame (leaving small footer margin)
    footer_margin = max(6, int(h * 0.06))
    header_margin = max(6, int(h * 0.14))
    band_h = max(16, min(48, int(h * 0.18)))
    ref_y0 = max(header_margin, h - footer_margin - band_h)
    ref_y1 = ref_y0 + band_h

    segments: list[tuple[Image.Image, int, int]] = [(rgb_frames[0], 0, ref_y1)]
    total_h = ref_y1

    for idx in range(1, len(rgb_frames)):
        if total_h >= max_height:
            break
        prev_s = strips[idx - 1]
        curr_s = strips[idx]
        ref_band = prev_s.crop((0, ref_y0, match_w, ref_y1))

        # Coarse search (step 4 px) for where ref_band moved UP in curr_s
        max_search_y = ref_y0 - 4
        if max_search_y <= header_margin:
            continue

        best_y = None
        best_err = 999.0
        for y in range(header_margin, max_search_y, 4):
            cand = curr_s.crop((0, y, match_w, y + band_h))
            err = ImageStat.Stat(ImageChops.difference(ref_band, cand)).mean[0]
            if err < best_err:
                best_err = err
                best_y = y

        # Fine search (+/- 4 px) around best coarse match
        if best_y is not None:
            lo = max(0, best_y - 4)
            hi = min(max_search_y, best_y + 4)
            for y in range(lo, hi + 1):
                cand = curr_s.crop((0, y, match_w, y + band_h))
                err = ImageStat.Stat(ImageChops.difference(ref_band, cand)).mean[0]
                if err < best_err:
                    best_err = err
                    best_y = y

        if best_y is not None and best_err < 16.0:
            # Append newly scrolled content right below the matched band
            new_start = best_y + band_h
            new_end = ref_y1 if idx < len(rgb_frames) - 1 else h
            if new_end > new_start:
                add_h = min(new_end - new_start, max_height - total_h)
                segments.append((rgb_frames[idx], new_start, new_start + add_h))
                total_h += add_h
        else:
            # No clean overlap match — append bottom 40% conservatively on last/fallback frame
            fallback_start = int(h * 0.60)
            add_h = min(h - fallback_start, max_height - total_h)
            if add_h > 0:
                segments.append((rgb_frames[idx], fallback_start, fallback_start + add_h))
                total_h += add_h

    # Ensure final frame's bottom footer is included if not already appended
    if len(segments) == 1:
        return rgb_frames[0]

    result = Image.new("RGB", (w, total_h), (255, 255, 255))
    cursor_y = 0
    for img, sy0, sy1 in segments:
        piece = img.crop((0, sy0, w, sy1))
        result.paste(piece, (0, cursor_y))
        cursor_y += (sy1 - sy0)
    return result


def _open_scrolling_preview(stitched_image: Image.Image, frame_count: int, parent=None):
    """Open a clean Material-themed scrollable preview window to copy or save the long screenshot."""
    win = tk.Tk() if parent is None else tk.Toplevel(parent)
    win.title(f"Long Screenshot — {stitched_image.width} × {stitched_image.height}")
    win.configure(bg=HUD_BG)
    win.geometry("820x680")
    win.minsize(560, 440)
    apply_window_icon(win, app_id="needyamin.media_downloader")

    header = tk.Frame(win, bg=HUD_SURFACE, highlightthickness=1, highlightbackground=HUD_BORDER, padx=14, pady=10)
    header.pack(fill="x")

    tk.Label(
        header,
        text=f"Long Screenshot ({stitched_image.width} × {stitched_image.height} px • {frame_count} frames)",
        font=("Segoe UI", 10, "bold"),
        bg=HUD_SURFACE,
        fg=HUD_TEXT,
    ).pack(side="left")

    def _copy_stitched():
        try:
            if sys.platform.startswith("win") and win32clipboard is not None:
                out = io.BytesIO()
                stitched_image.convert("RGB").save(out, "BMP")
                data = out.getvalue()[14:]
                out.close()
                win32clipboard.OpenClipboard()
                try:
                    win32clipboard.EmptyClipboard()
                    win32clipboard.SetClipboardData(win32clipboard.CF_DIB, data)
                finally:
                    win32clipboard.CloseClipboard()
                copy_btn.configure(text="Copied!")
                win.after(1400, lambda: copy_btn.configure(text="Copy Image") if win.winfo_exists() else None)
            elif sys.platform.startswith("linux"):
                copy_image_to_linux_clipboard(stitched_image)
        except Exception as exc:
            messagebox.showerror("Copy Error", f"Could not copy image:\n{exc}", parent=win)

    def _save_stitched():
        ts = time.strftime("%Y%m%d-%H%M%S")
        path = filedialog.asksaveasfilename(
            parent=win,
            title="Save Long Screenshot",
            defaultextension=".png",
            initialfile=f"long-screenshot-{ts}.png",
            filetypes=[("PNG", "*.png"), ("JPEG", "*.jpg;*.jpeg"), ("WebP", "*.webp")],
        )
        if not path:
            return
        try:
            out_img = stitched_image.convert("RGB") if Path(path).suffix.lower() in {".jpg", ".jpeg"} else stitched_image
            out_img.save(path)
        except Exception as exc:
            messagebox.showerror("Save Error", f"Could not save screenshot:\n{exc}", parent=win)

    tk.Button(
        header,
        text="Save PNG...",
        command=_save_stitched,
        bg=HUD_ACTIVE,
        fg="#ffffff",
        activebackground=HUD_ACTIVE_HOVER,
        activeforeground="#ffffff",
        relief="flat",
        bd=0,
        padx=14,
        pady=5,
        font=("Segoe UI", 9, "bold"),
        cursor="hand2",
    ).pack(side="right")

    copy_btn = tk.Button(
        header,
        text="Copy Image",
        command=_copy_stitched,
        bg="#ffffff",
        fg=HUD_TEXT,
        activebackground=HUD_BORDER,
        relief="flat",
        bd=0,
        highlightthickness=1,
        highlightbackground=HUD_BORDER,
        padx=12,
        pady=5,
        font=("Segoe UI", 9),
        cursor="hand2",
    )
    copy_btn.pack(side="right", padx=(0, 8))

    body = tk.Frame(win, bg="#ECEFF1")
    body.pack(fill="both", expand=True)

    canvas = tk.Canvas(body, bg="#ECEFF1", highlightthickness=0)
    vsb = ttk.Scrollbar(body, orient="vertical", command=canvas.yview)
    hsb = ttk.Scrollbar(body, orient="horizontal", command=canvas.xview)
    canvas.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
    vsb.pack(side="right", fill="y")
    hsb.pack(side="bottom", fill="x")
    canvas.pack(side="left", fill="both", expand=True)

    photo = ImageTk.PhotoImage(stitched_image, master=win)
    win._stitched_photo = photo
    canvas.create_image(12, 12, anchor="nw", image=photo)
    canvas.configure(scrollregion=(0, 0, stitched_image.width + 24, stitched_image.height + 24))
    canvas.bind("<MouseWheel>", lambda e: canvas.yview_scroll(int(-1 * (e.delta / 120)), "units"))

    win.lift()
    win.focus_force()
    return win


def open_screenshot_studio(parent=None):
    """Open the YScreenshot overlay as a singleton."""
    global screenshot_window

    if screenshot_window is not None and screenshot_window.winfo_exists():
        screenshot_window.lift()
        screenshot_window.focus_force()
        return screenshot_window

    screenshot_window = ScreenshotOverlay(parent=parent)
    return screenshot_window


def force_close_screenshot_if_open() -> None:
    """Close YScreenshot without prompting (hub shutdown)."""
    global screenshot_window
    window = screenshot_window
    if window is None:
        return
    try:
        if not window.winfo_exists():
            screenshot_window = None
            return
        restore = getattr(window, "_restore_capture_privacy", None)
        if callable(restore):
            restore()
        standalone = getattr(window, "_standalone_root", None)
        window.destroy()
        if standalone is not None:
            cleanup_hidden_root(standalone)
    except Exception as _exc:
        log_swallowed("screenshot_app.force_close_screenshot_if_open", _exc)
    screenshot_window = None


if __name__ == "__main__":
    app = open_screenshot_studio()
    app.mainloop()
