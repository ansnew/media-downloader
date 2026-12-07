"""Data Recovery desktop tool with per-tool Windows Administrator (UAC) launch."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import ctypes
import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

_SRC_DIR = Path(__file__).resolve().parents[3]
if str(_SRC_DIR) not in sys.path:
    sys.path.insert(0, str(_SRC_DIR))

from desktop_tools.app.app_windowing import ensure_src_on_path

ensure_src_on_path(__file__)

from desktop_tools.shared.data_recovery import (
    DriveInfo,
    IS_WINDOWS,
    RecoverableItem,
    format_size,
    is_admin,
    list_drives,
    recover_item,
    scan_ntfs_deleted,
    scan_raw_carving,
    scan_recycle_bin,
)
from desktop_tools.shared.resources import apply_window_icon, center_window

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
WARNING = "#FF9800"
TEXT_MAIN = "#333333"
TEXT_MUTED = "#757575"

SCAN_MODES = (
    ("quick", "Quick Scan (Recycle Bin)"),
    ("ntfs", "Deep Scan (NTFS Deleted Files — Admin)"),
    ("raw", "Raw Carving (USB / FAT32 / exFAT — Admin)"),
)
SCAN_MODE_BY_LABEL = {label: key for key, label in SCAN_MODES}
SCAN_LABEL_BY_KEY = {key: label for key, label in SCAN_MODES}

CATEGORIES = ("All", "Images", "Videos", "Audio", "Documents", "Archives", "Other")

data_recovery_window = None


def _build_elevated_launch_command() -> tuple[str, str, str, int]:
    """Return ``(executable, parameters, working_dir, show_cmd)`` for launching Data Recovery elevated."""
    if getattr(sys, "frozen", False):
        exe = str(Path(sys.executable).resolve())
        cwd = str(Path(exe).parent)
        return exe, "--tool=data-recovery", cwd, 1  # SW_SHOWNORMAL

    py_exe = Path(sys.executable).resolve()
    pythonw = py_exe.with_name("pythonw.exe")
    if pythonw.exists():
        exe = str(pythonw)
        show_cmd = 1  # SW_SHOWNORMAL
    else:
        exe = str(py_exe)
        show_cmd = 0  # SW_HIDE (hides console window while Tkinter GUI stays visible)

    # Always launch this script directly by absolute path so UAC never depends
    # on inherited PYTHONPATH or working directory.
    script_path = Path(__file__).resolve()
    params = f'"{script_path}" --tool=data-recovery'
    cwd = str(script_path.parents[3]) if len(script_path.parents) > 3 else str(script_path.parent)
    return exe, params, cwd, show_cmd


def launch_data_recovery_elevated() -> bool:
    """Ask Windows UAC to launch ONLY Data Recovery with Administrator privileges.

    Returns True if elevation was approved and the process started; False if
    the user cancelled UAC or elevation failed.
    """
    if not IS_WINDOWS:
        return False
    exe, params, cwd, show_cmd = _build_elevated_launch_command()
    try:
        from ctypes import wintypes

        shell32 = ctypes.windll.shell32
        shell32.ShellExecuteW.argtypes = [
            wintypes.HWND,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            wintypes.LPCWSTR,
            ctypes.c_int,
        ]
        shell32.ShellExecuteW.restype = ctypes.c_void_p
        rc = shell32.ShellExecuteW(
            None,
            "runas",
            exe,
            params,
            cwd,
            show_cmd,
        )
        return bool(rc and int(rc) > 32)
    except Exception:
        return False


def _default_output_dir(selected_drive_root: str = "") -> Path:
    """Choose a safe default output folder (preferring a different drive when available)."""
    downloads = Path.home() / "Downloads" / "Recovered Files"
    if not selected_drive_root:
        return downloads
    try:
        src_drive = Path(selected_drive_root).drive.upper()
        if src_drive and downloads.drive.upper() != src_drive:
            return downloads
    except Exception as _exc:
        log_swallowed("data_recovery_app._default_output_dir", _exc)
    return downloads


class DataRecoveryWindow:
    """Clean, Material-themed Data Recovery UI."""

    def __init__(self, master: tk.Misc, *, standalone: bool = False):
        self.master = master
        self.standalone = standalone
        self._is_admin = is_admin()
        self._drives: list[DriveInfo] = []
        self._drive_by_label: dict[str, DriveInfo] = {}

        self._all_items: list[RecoverableItem] = []
        self._item_by_id: dict[str, RecoverableItem] = {}
        self._checked_ids: set[str] = set()
        self._active_category = "All"

        self._ui_queue: queue.Queue = queue.Queue()
        self._cancel_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._scanning = False
        self._recovering = False
        self._poll_job = None

        self.master.title("Data Recovery" + (" (Administrator)" if self._is_admin else ""))
        self.master.configure(bg=BG_MAIN)
        self.master.minsize(920, 620)
        self.master.geometry("1040x680")
        apply_window_icon(self.master, app_id="needyamin.media_downloader")

        self._configure_styles()
        self._build_ui()
        self._refresh_drives()
        self._poll_queue()

    def _configure_styles(self):
        style = ttk.Style(self.master)
        try:
            style.theme_use("clam")
        except Exception as _exc:
            log_swallowed("data_recovery_app.DataRecoveryWindow._configure_styles", _exc)
        style.configure(
            "DR.Treeview",
            background=BG_MAIN,
            fieldbackground=BG_MAIN,
            foreground=TEXT_MAIN,
            rowheight=26,
            bordercolor=BORDER,
            font=("Segoe UI", 9),
        )
        style.configure(
            "DR.Treeview.Heading",
            background=BG_CARD,
            foreground=TEXT_MAIN,
            relief="flat",
            font=("Segoe UI", 9, "bold"),
        )
        style.map(
            "DR.Treeview",
            background=[("selected", "#E3F2FD")],
            foreground=[("selected", TEXT_MAIN)],
        )
        style.configure(
            "DR.Horizontal.TProgressbar",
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

        title_col = tk.Frame(header, bg=BG_MAIN)
        title_col.pack(side="left", fill="x", expand=True)
        tk.Label(
            title_col,
            text="Data Recovery",
            font=("Segoe UI", 17, "bold"),
            bg=BG_MAIN,
            fg=PRIMARY,
        ).pack(anchor="w")
        tk.Label(
            title_col,
            text="Read-only drive scanner for Recycle Bin, NTFS deleted files, and raw media carving.",
            font=("Segoe UI", 9),
            bg=BG_MAIN,
            fg=TEXT_MUTED,
        ).pack(anchor="w")

        badge_col = tk.Frame(header, bg=BG_MAIN)
        badge_col.pack(side="right", anchor="n")
        if self._is_admin:
            tk.Label(
                badge_col,
                text="  Administrator Mode — Full Drive Access  ",
                font=("Segoe UI", 8, "bold"),
                bg="#E8F5E9",
                fg="#2E7D32",
                padx=8,
                pady=5,
            ).pack(side="right")
        else:
            tk.Label(
                badge_col,
                text="  Standard User (Recycle Bin Only)  ",
                font=("Segoe UI", 8, "bold"),
                bg="#FFF3E0",
                fg="#E65100",
                padx=8,
                pady=5,
            ).pack(side="left", padx=(0, 8))
            if IS_WINDOWS:
                self._make_btn(
                    badge_col,
                    "Run as Administrator",
                    self._relaunch_as_admin,
                    bg=PRIMARY,
                    fg="#ffffff",
                    hover=PRIMARY_HOVER,
                    bold=True,
                    padx=10,
                    pady=4,
                ).pack(side="left")

        # ── Scan Controls Card ────────────────────────────────────────────
        ctrl_card = tk.Frame(
            root,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=14,
            pady=12,
        )
        ctrl_card.pack(fill="x", pady=(0, 10))

        row1 = tk.Frame(ctrl_card, bg=BG_CARD)
        row1.pack(fill="x")

        tk.Label(row1, text="Drive:", font=("Segoe UI", 9, "bold"), bg=BG_CARD, fg=TEXT_MAIN).pack(side="left", padx=(0, 6))
        self.drive_var = tk.StringVar()
        self.drive_combo = ttk.Combobox(row1, textvariable=self.drive_var, state="readonly", width=36, font=("Segoe UI", 9))
        self.drive_combo.pack(side="left", padx=(0, 6))

        self._make_btn(row1, "↻", self._refresh_drives, padx=8, pady=4).pack(side="left", padx=(0, 14))

        tk.Label(row1, text="Scan Mode:", font=("Segoe UI", 9, "bold"), bg=BG_CARD, fg=TEXT_MAIN).pack(side="left", padx=(0, 6))
        default_mode = SCAN_LABEL_BY_KEY["ntfs"] if self._is_admin else SCAN_LABEL_BY_KEY["quick"]
        self.mode_var = tk.StringVar(value=default_mode)
        self.mode_combo = ttk.Combobox(
            row1,
            textvariable=self.mode_var,
            values=[label for _k, label in SCAN_MODES],
            state="readonly",
            width=36,
            font=("Segoe UI", 9),
        )
        self.mode_combo.pack(side="left", padx=(0, 12))

        self.scan_btn = self._make_btn(
            row1,
            "Start Scan",
            self.start_scan,
            bg=PRIMARY,
            fg="#ffffff",
            hover=PRIMARY_HOVER,
            bold=True,
            padx=16,
            pady=5,
        )
        self.scan_btn.pack(side="right")

        self.stop_btn = self._make_btn(
            row1,
            "Stop",
            self.stop_operation,
            bg=DANGER,
            fg="#ffffff",
            hover=DANGER_HOVER,
            bold=True,
            padx=12,
            pady=5,
        )
        self.stop_btn.configure(state="disabled")
        self.stop_btn.pack(side="right", padx=(0, 8))

        # ── Filter & Search Bar ───────────────────────────────────────────
        filter_bar = tk.Frame(root, bg=BG_MAIN)
        filter_bar.pack(fill="x", pady=(0, 8))

        self._cat_buttons: dict[str, tk.Button] = {}
        for cat in CATEGORIES:
            btn = tk.Button(
                filter_bar,
                text=cat,
                command=lambda c=cat: self._select_category(c),
                font=("Segoe UI", 8, "bold"),
                bg=PRIMARY if cat == "All" else BG_CARD,
                fg="#ffffff" if cat == "All" else TEXT_MAIN,
                relief="flat",
                bd=0,
                padx=10,
                pady=4,
                cursor="hand2",
            )
            btn.pack(side="left", padx=(0, 4))
            self._cat_buttons[cat] = btn

        self._make_btn(filter_bar, "Clear", self._clear_selection, padx=8, pady=3).pack(side="right")
        self._make_btn(filter_bar, "Select All", self._select_all_visible, padx=8, pady=3).pack(side="right", padx=(0, 6))

        self.hide_corrupted_var = tk.BooleanVar(value=True)
        tk.Checkbutton(
            filter_bar,
            text="Intact only",
            variable=self.hide_corrupted_var,
            command=self._rebuild_tree,
            font=("Segoe UI", 8, "bold"),
            bg=BG_MAIN,
            fg=TEXT_MAIN,
            activebackground=BG_MAIN,
            selectcolor="#ffffff",
            highlightthickness=0,
        ).pack(side="right", padx=(0, 8))

        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *_a: self._rebuild_tree())
        search_entry = tk.Entry(
            filter_bar,
            textvariable=self.search_var,
            font=("Segoe UI", 9),
            bg="#ffffff",
            fg=TEXT_MAIN,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
            width=22,
        )
        search_entry.pack(side="right", padx=(0, 10), ipady=3)
        tk.Label(filter_bar, text="Filter:", font=("Segoe UI", 9), bg=BG_MAIN, fg=TEXT_MUTED).pack(side="right", padx=(0, 4))

        # ── Results Table ─────────────────────────────────────────────────
        table_frame = tk.Frame(root, bg=BORDER, padx=1, pady=1)
        table_frame.pack(fill="both", expand=True, pady=(0, 10))

        cols = ("chk", "name", "category", "size", "date", "health", "path")
        self.tree = ttk.Treeview(table_frame, columns=cols, show="headings", style="DR.Treeview", selectmode="browse")
        self.tree.heading("chk", text="✓")
        self.tree.heading("name", text="File Name")
        self.tree.heading("category", text="Type")
        self.tree.heading("size", text="Size")
        self.tree.heading("date", text="Date")
        self.tree.heading("health", text="Health")
        self.tree.heading("path", text="Original Location / Offset")

        self.tree.column("chk", width=36, minwidth=36, anchor="center", stretch=False)
        self.tree.column("name", width=240, minwidth=140, anchor="w")
        self.tree.column("category", width=85, minwidth=70, anchor="center", stretch=False)
        self.tree.column("size", width=88, minwidth=70, anchor="e", stretch=False)
        self.tree.column("date", width=125, minwidth=105, anchor="center", stretch=False)
        self.tree.column("health", width=80, minwidth=65, anchor="center", stretch=False)
        self.tree.column("path", width=320, minwidth=140, anchor="w")

        vsb = ttk.Scrollbar(table_frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.pack(side="left", fill="both", expand=True)
        vsb.pack(side="right", fill="y")

        self.tree.bind("<Button-1>", self._on_tree_click)
        self.tree.bind("<Double-1>", self._on_tree_double_click)
        self.tree.bind("<space>", self._on_tree_space)

        # ── Progress + Destination + Recover Footer ───────────────────────
        footer_card = tk.Frame(
            root,
            bg=BG_CARD,
            highlightthickness=1,
            highlightbackground=BORDER,
            padx=14,
            pady=10,
        )
        footer_card.pack(fill="x")

        dest_row = tk.Frame(footer_card, bg=BG_CARD)
        dest_row.pack(fill="x", pady=(0, 8))

        tk.Label(dest_row, text="Save Recovered Files To:", font=("Segoe UI", 9, "bold"), bg=BG_CARD, fg=TEXT_MAIN).pack(side="left", padx=(0, 8))
        self.dest_var = tk.StringVar(value=str(_default_output_dir()))
        dest_entry = tk.Entry(
            dest_row,
            textvariable=self.dest_var,
            font=("Segoe UI", 9),
            bg="#ffffff",
            fg=TEXT_MAIN,
            relief="flat",
            highlightthickness=1,
            highlightbackground=BORDER,
        )
        dest_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)

        self._make_btn(dest_row, "Browse...", self._choose_dest_folder, padx=10, pady=4).pack(side="left", padx=(0, 6))
        self._make_btn(dest_row, "Open Folder", self._open_dest_folder, padx=10, pady=4).pack(side="left")

        action_row = tk.Frame(footer_card, bg=BG_CARD)
        action_row.pack(fill="x")

        left_prog = tk.Frame(action_row, bg=BG_CARD)
        left_prog.pack(side="left", fill="x", expand=True, padx=(0, 14))

        self.status_var = tk.StringVar(value="Select a drive and click Start Scan. Tip: Always recover to a different drive.")
        tk.Label(
            left_prog,
            textvariable=self.status_var,
            font=("Segoe UI", 8),
            bg=BG_CARD,
            fg=TEXT_MUTED,
            anchor="w",
        ).pack(fill="x", pady=(0, 4))

        self.progress = ttk.Progressbar(
            left_prog,
            orient="horizontal",
            mode="determinate",
            maximum=100.0,
            style="DR.Horizontal.TProgressbar",
        )
        self.progress.pack(fill="x")

        self.recover_btn = self._make_btn(
            action_row,
            "Recover Selected (0)",
            self.start_recovery,
            bg=SUCCESS,
            fg="#ffffff",
            hover=SUCCESS_HOVER,
            bold=True,
            padx=18,
            pady=7,
        )
        self.recover_btn.pack(side="right")

    def _relaunch_as_admin(self):
        if launch_data_recovery_elevated():
            self.close()
        else:
            messagebox.showinfo(
                "Administrator Permission",
                "Administrator permission was cancelled. You can still use Quick Scan (Recycle Bin).",
                parent=self.master,
            )

    def _refresh_drives(self):
        self._drives = list_drives()
        self._drive_by_label = {d.display_name: d for d in self._drives}
        labels = [d.display_name for d in self._drives]
        self.drive_combo.configure(values=labels)
        if labels and self.drive_var.get() not in self._drive_by_label:
            self.drive_var.set(labels[0])

    def _selected_drive(self) -> DriveInfo | None:
        return self._drive_by_label.get(self.drive_var.get())

    def _select_category(self, category: str):
        self._active_category = category
        for cat, btn in self._cat_buttons.items():
            if cat == category:
                btn.configure(bg=PRIMARY, fg="#ffffff")
            else:
                btn.configure(bg=BG_CARD, fg=TEXT_MAIN)
        self._rebuild_tree()

    def _matches_filter(self, item: RecoverableItem) -> bool:
        if getattr(self, "hide_corrupted_var", None) is not None and self.hide_corrupted_var.get():
            if item.health in ("TRIM / Zeroed", "Overwritten"):
                return False
        if self._active_category != "All":
            if self._active_category == "Other":
                if item.category in ("Images", "Videos", "Audio", "Documents", "Archives"):
                    return False
            elif item.category != self._active_category:
                return False
        query = self.search_var.get().strip().lower()
        if query:
            if query not in item.name.lower() and query not in item.original_path.lower():
                return False
        return True

    def _insert_tree_item(self, item: RecoverableItem):
        chk = "☑" if item.item_id in self._checked_ids else "☐"
        self.tree.insert(
            "",
            "end",
            iid=item.item_id,
            values=(
                chk,
                item.name,
                item.category,
                format_size(item.size),
                item.deleted_or_modified,
                item.health,
                item.original_path,
            ),
        )

    def _rebuild_tree(self):
        self.tree.delete(*self.tree.get_children())
        for item in self._all_items:
            if self._matches_filter(item):
                self._insert_tree_item(item)
        self._update_recover_button()

    def _toggle_item(self, item_id: str):
        if not item_id or item_id not in self._item_by_id:
            return
        if item_id in self._checked_ids:
            self._checked_ids.remove(item_id)
            chk = "☐"
        else:
            self._checked_ids.add(item_id)
            chk = "☑"
        if self.tree.exists(item_id):
            vals = list(self.tree.item(item_id, "values"))
            vals[0] = chk
            self.tree.item(item_id, values=vals)
        self._update_recover_button()

    def _on_tree_click(self, event):
        region = self.tree.identify_region(event.x, event.y)
        if region != "cell":
            return
        col = self.tree.identify_column(event.x)
        row = self.tree.identify_row(event.y)
        if row and col == "#1":
            self._toggle_item(row)

    def _on_tree_double_click(self, event):
        row = self.tree.identify_row(event.y)
        if row:
            self._toggle_item(row)

    def _on_tree_space(self, _event):
        sel = self.tree.selection()
        if sel:
            self._toggle_item(sel[0])
            return "break"

    def _select_all_visible(self):
        for iid in self.tree.get_children():
            self._checked_ids.add(iid)
            vals = list(self.tree.item(iid, "values"))
            vals[0] = "☑"
            self.tree.item(iid, values=vals)
        self._update_recover_button()

    def _clear_selection(self):
        self._checked_ids.clear()
        for iid in self.tree.get_children():
            vals = list(self.tree.item(iid, "values"))
            vals[0] = "☐"
            self.tree.item(iid, values=vals)
        self._update_recover_button()

    def _update_recover_button(self):
        count = len(self._checked_ids)
        self.recover_btn.configure(text=f"Recover Selected ({count})")

    def _choose_dest_folder(self):
        chosen = filedialog.askdirectory(
            parent=self.master,
            title="Select Folder to Save Recovered Files (Prefer a Different Drive)",
            initialdir=self.dest_var.get() or str(Path.home()),
        )
        if chosen:
            self.dest_var.set(chosen)

    def _open_dest_folder(self):
        path = Path(self.dest_var.get().strip())
        path.mkdir(parents=True, exist_ok=True)
        try:
            if IS_WINDOWS:
                os.startfile(str(path))
            else:
                subprocess.Popen(["xdg-open", str(path)])
        except Exception as exc:
            messagebox.showerror("Open Folder", f"Could not open folder:\n{exc}", parent=self.master)

    def _set_busy(self, busy: bool):
        self.scan_btn.configure(state="disabled" if busy else "normal")
        self.stop_btn.configure(state="normal" if busy else "disabled")
        self.recover_btn.configure(state="disabled" if busy else "normal")
        self.drive_combo.configure(state="disabled" if busy else "readonly")
        self.mode_combo.configure(state="disabled" if busy else "readonly")

    def start_scan(self):
        if self._scanning or self._recovering:
            return
        drive = self._selected_drive()
        if drive is None:
            messagebox.showwarning("Data Recovery", "Please select a drive to scan.", parent=self.master)
            return

        mode_key = SCAN_MODE_BY_LABEL.get(self.mode_var.get(), "quick")
        if mode_key in ("ntfs", "raw") and IS_WINDOWS and not self._is_admin:
            ask = messagebox.askyesno(
                "Administrator Required",
                "Deep NTFS Scan and Raw Carving require Administrator permission to read raw drive sectors.\n\n"
                "Restart Data Recovery as Administrator now?",
                parent=self.master,
            )
            if ask:
                self._relaunch_as_admin()
            return

        if mode_key == "ntfs" and drive.filesystem and drive.filesystem != "NTFS":
            messagebox.showinfo(
                "Non-NTFS Drive",
                f"{drive.root} uses {drive.filesystem} (not NTFS).\n\n"
                "Switching to Raw Carving automatically so deleted files can still be scanned.",
                parent=self.master,
            )
            mode_key = "raw"
            self.mode_var.set(SCAN_LABEL_BY_KEY["raw"])

        self._all_items.clear()
        self._item_by_id.clear()
        self._checked_ids.clear()
        self.tree.delete(*self.tree.get_children())
        self._update_recover_button()
        self.progress["value"] = 0
        self.status_var.set(f"Starting {SCAN_LABEL_BY_KEY[mode_key]} on {drive.root}...")

        self._cancel_event.clear()
        self._scanning = True
        self._set_busy(True)

        def _worker():
            batch: list[RecoverableItem] = []

            def _on_item(item: RecoverableItem):
                batch.append(item)
                if len(batch) >= 40:
                    self._ui_queue.put(("items", list(batch)))
                    batch.clear()

            def _on_progress(pct: float, msg: str):
                self._ui_queue.put(("progress", pct, msg))

            try:
                if mode_key == "quick":
                    scan_recycle_bin(drive.root, cancel_event=self._cancel_event, on_item=_on_item, on_progress=_on_progress)
                elif mode_key == "ntfs":
                    scan_ntfs_deleted(drive.device_path, cancel_event=self._cancel_event, on_item=_on_item, on_progress=_on_progress)
                else:
                    scan_raw_carving(drive.device_path, cancel_event=self._cancel_event, on_item=_on_item, on_progress=_on_progress)
                if batch:
                    self._ui_queue.put(("items", list(batch)))
                    batch.clear()
                self._ui_queue.put(("scan_done", self._cancel_event.is_set(), None))
            except Exception as exc:
                if batch:
                    self._ui_queue.put(("items", list(batch)))
                self._ui_queue.put(("scan_done", False, str(exc)))

        self._worker_thread = threading.Thread(target=_worker, daemon=True)
        self._worker_thread.start()

    def stop_operation(self):
        self._cancel_event.set()
        self.status_var.set("Stopping...")

    def start_recovery(self):
        if self._scanning or self._recovering:
            return
        if not self._checked_ids:
            messagebox.showinfo("Data Recovery", "Check at least one file to recover.", parent=self.master)
            return

        dest_text = self.dest_var.get().strip()
        if not dest_text:
            messagebox.showwarning("Data Recovery", "Please choose a destination folder.", parent=self.master)
            return
        dest_dir = Path(dest_text)

        drive = self._selected_drive()
        if drive is not None and IS_WINDOWS:
            try:
                if dest_dir.drive.upper() == Path(drive.root).drive.upper():
                    proceed = messagebox.askyesno(
                        "Same Drive Warning",
                        f"You are saving recovered files onto {dest_dir.drive}\\ — the SAME drive you scanned.\n\n"
                        "Writing to the same drive can overwrite other deleted data.\n"
                        "It is strongly recommended to save to a different drive or USB stick.\n\n"
                        "Continue anyway?",
                        parent=self.master,
                    )
                    if not proceed:
                        return
            except Exception as _exc:
                log_swallowed("data_recovery_app.DataRecoveryWindow.start_recovery", _exc)

        items = [self._item_by_id[iid] for iid in self._checked_ids if iid in self._item_by_id]
        if not items:
            return

        self._cancel_event.clear()
        self._recovering = True
        self._set_busy(True)
        self.progress["value"] = 0
        self.status_var.set(f"Recovering {len(items)} file(s)...")

        def _worker():
            ok_count = 0
            fail_count = 0
            last_err = ""
            total = len(items)
            for idx, item in enumerate(items, start=1):
                if self._cancel_event.is_set():
                    break
                try:
                    recover_item(item, dest_dir)
                    ok_count += 1
                except Exception as exc:
                    fail_count += 1
                    last_err = str(exc)
                pct = (idx / total) * 100.0
                self._ui_queue.put(("progress", pct, f"Recovered {ok_count}/{total}: {item.name}"))
            self._ui_queue.put(("recover_done", ok_count, fail_count, str(dest_dir), last_err))

        self._worker_thread = threading.Thread(target=_worker, daemon=True)
        self._worker_thread.start()

    def _poll_queue(self):
        try:
            for _ in range(50):
                msg = self._ui_queue.get_nowait()
                kind = msg[0]
                if kind == "items":
                    for item in msg[1]:
                        self._all_items.append(item)
                        self._item_by_id[item.item_id] = item
                        if self._matches_filter(item):
                            self._insert_tree_item(item)
                elif kind == "progress":
                    self.progress["value"] = msg[1]
                    self.status_var.set(msg[2])
                elif kind == "scan_done":
                    cancelled, err = msg[1], msg[2]
                    self._scanning = False
                    self._set_busy(False)
                    if err:
                        self.status_var.set(f"Scan error: {err}")
                        messagebox.showerror("Scan Error", err, parent=self.master)
                    elif cancelled:
                        self.status_var.set(f"Scan stopped — {len(self._all_items):,} item(s) found so far.")
                    else:
                        self.progress["value"] = 100
                        intact_cnt = sum(1 for it in self._all_items if it.health not in ("TRIM / Zeroed", "Overwritten"))
                        corrupt_cnt = len(self._all_items) - intact_cnt
                        if intact_cnt == 0 and corrupt_cnt > 0:
                            self.status_var.set(
                                f"0 intact files found ({corrupt_cnt:,} deleted entries were erased by SSD TRIM or overwritten)."
                            )
                        elif corrupt_cnt > 0:
                            self.status_var.set(
                                f"Scan finished — {intact_cnt:,} intact file(s) ready ({corrupt_cnt:,} TRIM-zeroed/overwritten hidden)."
                            )
                        else:
                            self.status_var.set(f"Scan finished — {len(self._all_items):,} recoverable item(s) found.")
                elif kind == "recover_done":
                    ok_count, fail_count, dest_path, last_err = msg[1], msg[2], msg[3], msg[4]
                    self._recovering = False
                    self._set_busy(False)
                    self.progress["value"] = 100
                    summary = f"Recovered {ok_count} file(s) to:\n{dest_path}"
                    if fail_count:
                        summary += f"\n\n{fail_count} file(s) could not be recovered.\nLast error: {last_err}"
                    self.status_var.set(f"Recovery complete — {ok_count} recovered, {fail_count} failed.")
                    messagebox.showinfo("Data Recovery", summary, parent=self.master)
        except queue.Empty:
            pass
        if self.master.winfo_exists():
            self._poll_job = self.master.after(60, self._poll_queue)

    def close(self):
        global data_recovery_window
        self._cancel_event.set()
        if self._poll_job is not None:
            try:
                self.master.after_cancel(self._poll_job)
            except Exception as _exc:
                log_swallowed("data_recovery_app.DataRecoveryWindow.close", _exc)
            self._poll_job = None
        try:
            self.master.destroy()
        except Exception as _exc:
            log_swallowed("data_recovery_app.DataRecoveryWindow.close", _exc)
        if data_recovery_window is self.master:
            data_recovery_window = None


def _is_msix_packaged() -> bool:
    """Return True when running inside a Windows MSIX / Microsoft Store package."""
    if not IS_WINDOWS:
        return False
    try:
        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return rc == 122 and length.value > 0
    except Exception:
        return False


def open_data_recovery(parent=None, *, prompt_elevation: bool = True):
    """Open Data Recovery — prompting Windows UAC for Admin ONLY for this tool."""
    global data_recovery_window

    if IS_WINDOWS and prompt_elevation and not is_admin():
        if _is_msix_packaged():
            # Store / MSIX packages cannot self-elevate via ShellExecuteW("runas")
            messagebox.showinfo(
                "Data Recovery (Microsoft Store Build)",
                "Opening in Standard mode (Recycle Bin Quick Scan).\n\n"
                "Deep NTFS $MFT and raw drive scanning require Administrator rights, "
                "which Microsoft Store packages cannot request automatically. "
                "For deep drive recovery, use the standalone Windows installer (MediaDownloader_Setup.exe).",
                parent=parent if (parent is not None and parent.winfo_exists()) else None,
            )
        else:
            if launch_data_recovery_elevated():
                return None
            fallback = messagebox.askyesno(
                "Data Recovery",
                "Administrator permission was not granted.\n\n"
                "Open Data Recovery in Standard mode (Recycle Bin Quick Scan only)?",
                parent=parent if (parent is not None and parent.winfo_exists()) else None,
            )
            if not fallback:
                return None

    if data_recovery_window is not None and data_recovery_window.winfo_exists():
        data_recovery_window.deiconify()
        center_window(data_recovery_window, parent)
        data_recovery_window.lift()
        data_recovery_window.focus_force()
        return data_recovery_window

    if parent is None:
        win = tk.Tk()
        standalone = True
    else:
        win = tk.Toplevel(parent)
        standalone = False

    data_recovery_window = win
    app = DataRecoveryWindow(win, standalone=standalone)
    win.protocol("WM_DELETE_WINDOW", app.close)
    if parent is not None:
        win.after_idle(lambda: center_window(win, parent))
    else:
        win.after_idle(lambda: center_window(win))
    win.lift()
    win.focus_force()
    return win


def force_close_data_recovery_if_open() -> None:
    """Close Data Recovery window if open inside the hub process."""
    global data_recovery_window
    win = data_recovery_window
    if win is None:
        return
    try:
        if win.winfo_exists():
            win.destroy()
    except Exception as _exc:
        log_swallowed("data_recovery_app.force_close_data_recovery_if_open", _exc)
    data_recovery_window = None


def run_standalone_data_recovery() -> None:
    """Entrypoint used by the elevated ``--tool=data-recovery`` process."""
    try:
        win = open_data_recovery(parent=None, prompt_elevation=False)
        if win is not None:
            try:
                win.deiconify()
                win.attributes("-topmost", True)
                win.lift()
                win.focus_force()
                win.after(250, lambda: win.attributes("-topmost", False) if win.winfo_exists() else None)
            except Exception as _exc:
                log_swallowed("data_recovery_app.run_standalone_data_recovery", _exc)
            win.mainloop()
    except Exception as exc:
        if IS_WINDOWS:
            try:
                ctypes.windll.user32.MessageBoxW(
                    None,
                    f"Data Recovery could not start:\n\n{exc}",
                    "Data Recovery Error",
                    0x10,  # MB_ICONERROR
                )
            except Exception as _exc:
                log_swallowed("data_recovery_app.run_standalone_data_recovery", _exc)
        raise


if __name__ == "__main__":
    run_standalone_data_recovery()
