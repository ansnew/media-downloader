"""Regression checks for disk-space preflight, byte formatting, and static invariants."""

from __future__ import annotations

import ast
import tempfile
from pathlib import Path

from desktop_tools.shared.direct_download import DirectDownloadError, check_disk_space_for_download


def check_disk_space_preflight() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        # Small size should pass on any normal system
        check_disk_space_for_download(tmp, expected_bytes=1024)

        # Absurdly large size must fail with a clear error naming the folder
        huge_bytes = 1024 ** 6  # 1 exabyte
        try:
            check_disk_space_for_download(tmp, expected_bytes=huge_bytes)
        except DirectDownloadError as exc:
            message = str(exc)
            if tmp not in message or "short by" not in message:
                raise SystemExit(f"Disk space error missing folder/shortfall detail: {message}")
        else:
            raise SystemExit("check_disk_space_for_download failed to reject 1 EB requirement")
    print("OK preview: disk-space preflight verified")


def check_no_bare_excepts_in_src() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src_root = repo_root / "src"
    offenders: list[str] = []
    for py_file in sorted(src_root.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler) and node.type is None:
                offenders.append(f"{py_file.relative_to(repo_root)}:{node.lineno}")
    if offenders:
        raise SystemExit("Bare except: clauses found:\n  " + "\n  ".join(offenders))
    print("OK preview: zero bare except clauses in src/")


def check_no_silent_except_pass_in_src() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src_root = repo_root / "src"
    offenders: list[str] = []
    for py_file in sorted(src_root.rglob("*.py")):
        if "__pycache__" in py_file.parts:
            continue
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.ExceptHandler)
                and isinstance(node.type, ast.Name)
                and node.type.id == "Exception"
                and len(node.body) == 1
                and (
                    isinstance(node.body[0], ast.Pass)
                    or (
                        isinstance(node.body[0], ast.Expr)
                        and isinstance(node.body[0].value, ast.Constant)
                        and node.body[0].value.value is Ellipsis
                    )
                )
            ):
                offenders.append(f"{py_file.relative_to(repo_root)}:{node.lineno}")
    if offenders:
        raise SystemExit(
            "Silent 'except Exception: pass' clauses found:\n  " + "\n  ".join(offenders)
        )
    print("OK preview: zero silent 'except Exception: pass' clauses in src/")


def check_media_download_hardening_symbols() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    source = (repo_root / "src" / "desktop_tools" / "app" / "media_download.py").read_text(
        encoding="utf-8"
    )
    required_snippets = [
        "def format_byte_size(",
        "def runtime_kind(",
        "def _acquire_single_instance_or_focus(",
        "def _enqueue_url_preview(",
        "chcp 65001 >NUL",
        "ffmpeg_auto_download_consent",
    ]
    for snippet in required_snippets:
        if snippet not in source:
            raise SystemExit(f"Missing expected symbol/snippet in media_download.py: {snippet}")
    forbidden_snippets = [
        "requests.get(thumbnail_url",
    ]
    for snippet in forbidden_snippets:
        if snippet in source:
            raise SystemExit(f"Forbidden unguarded snippet in media_download.py: {snippet}")
    print("OK preview: media_download hardening symbols verified")


def main() -> None:
    check_disk_space_preflight()
    check_no_bare_excepts_in_src()
    check_no_silent_except_pass_in_src()
    check_media_download_hardening_symbols()
    print("Preview and preflight checks passed.")


if __name__ == "__main__":
    main()
