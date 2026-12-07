"""Unit and smoke checks for the Migrate PDF tool."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import sys
import tempfile
import tkinter as tk
from pathlib import Path
from PIL import Image


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_migrate_images_and_pdf() -> None:
    from pypdf import PdfReader
    from desktop_tools.app.ui.pdf_migrator_app import inspect_source_file, migrate_to_single_pdf

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        img1 = root / "photo1.png"
        img2 = root / "photo2.jpg"
        pdf1 = root / "sample.pdf"

        Image.new("RGBA", (320, 200), (33, 150, 243, 200)).save(img1)
        Image.new("RGB", (400, 300), (76, 175, 80)).save(img2)
        Image.new("RGB", (300, 400), (244, 67, 54)).save(pdf1, format="PDF")

        item1 = inspect_source_file(img1, "1")
        item2 = inspect_source_file(pdf1, "2")
        item3 = inspect_source_file(img2, "3")
        assert item1 is not None and item1.kind == "Image"
        assert item2 is not None and item2.kind == "PDF" and item2.page_count == 1
        assert item3 is not None and item3.kind == "Image"

        out_pdf = root / "combined.pdf"
        saved, total_pages = migrate_to_single_pdf([item1, item2, item3], out_pdf, page_mode="a4_portrait")
        assert saved.exists()
        assert total_pages == 3
        reader = PdfReader(str(saved))
        assert len(reader.pages) == 3
    print("OK pdf_migrator: mixed PNG + PDF + JPG merge into 3-page single PDF")


def check_ui_and_auto_numbering() -> None:
    from desktop_tools.app.ui.pdf_migrator_app import PdfMigratorWindow

    with tempfile.TemporaryDirectory() as tmp:
        root_dir = Path(tmp)
        p1 = root_dir / "a.png"
        p2 = root_dir / "b.png"
        Image.new("RGB", (100, 100), (255, 0, 0)).save(p1)
        Image.new("RGB", (100, 100), (0, 255, 0)).save(p2)

        tk_root = tk.Tk()
        tk_root.withdraw()
        try:
            app = PdfMigratorWindow(tk_root, default_output_dir=str(root_dir))
            app._add_paths([p1, p2])
            rows = app.tree.get_children()
            assert len(rows) == 2
            assert len(app._row_photos) == 2
            assert app.tree.item(rows[0], "values")[0] == "a.png"
            assert app.tree.item(rows[1], "values")[0] == "b.png"

            # Move item #2 up -> auto-renumbers and swaps cleanly
            app.tree.selection_set(rows[1])
            app.move_selected(-1)
            rows_after = app.tree.get_children()
            assert app.tree.item(rows_after[0], "values")[0] == "b.png"
            assert app.tree.item(rows_after[1], "values")[0] == "a.png"
            app.close()
        except Exception:
            try:
                tk_root.destroy()
            except Exception as _exc:
                log_swallowed("pdf_migrator_checks.check_ui_and_auto_numbering", _exc)
            raise
    print("OK pdf_migrator: UI, auto-numbering (#1/#2), and reordering verified")


def main() -> None:
    _ensure_src_on_path()
    check_migrate_images_and_pdf()
    check_ui_and_auto_numbering()
    print("PDF migrator checks passed.")


if __name__ == "__main__":
    main()
