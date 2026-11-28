"""Sanity checks for the managed library updater (shared/pip_updater.py)."""

from __future__ import annotations

import sys
from pathlib import Path


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_import_and_registry() -> None:
    from desktop_tools.shared import pip_updater

    names = [entry["pip"] for entry in pip_updater.MANAGED_PACKAGES]
    if names != ["yt-dlp", "pillow", "rembg"]:
        raise SystemExit(f"Unexpected managed package list: {names}")
    for entry in pip_updater.MANAGED_PACKAGES:
        if not entry.get("verify_snippet"):
            raise SystemExit(f"{entry['pip']} is missing a verify snippet")
    print("OK library_update: managed package registry")


def check_installed_versions() -> None:
    from desktop_tools.shared import pip_updater

    missing = []
    for entry in pip_updater.MANAGED_PACKAGES:
        version = pip_updater.installed_version(entry["pip"])
        if not version:
            missing.append(entry["pip"])
            continue
        ok, reported = pip_updater.verify_package(entry)
        if not ok:
            raise SystemExit(f"{entry['pip']} failed fresh-interpreter verification")
        print(f"OK library_update: {entry['pip']} {version} verifies (reports {reported})")
    if missing:
        print(f"WARN library_update: not installed: {', '.join(missing)} (skipped)")


def check_state_round_trip() -> None:
    from desktop_tools.shared import pip_updater

    original = pip_updater.read_state()
    probe = dict(original)
    try:
        pip_updater.record_package_state("_check_probe", current="0.0.0", status="pending")
        state = pip_updater.read_state()
        if state.get("_check_probe", {}).get("status") != "pending":
            raise SystemExit("pip_versions.json state round-trip failed")
        print("OK library_update: state file round-trip")
    finally:
        if original:
            pip_updater.write_state(original)
        else:
            probe_path = pip_updater.get_state_file()
            if probe_path.exists():
                probe_path.unlink()
        print("OK library_update: state file restored")


def check_unsafe_names_rejected() -> None:
    from desktop_tools.shared import pip_updater

    for bad in ("../evil", "pkg; rm -rf", ""):
        try:
            pip_updater._pypi_request(bad)
        except ValueError:
            continue
        raise SystemExit(f"Unsafe package name was not rejected: {bad!r}")
    print("OK library_update: package-name validation")


def main() -> None:
    _ensure_src_on_path()
    check_import_and_registry()
    check_installed_versions()
    check_state_round_trip()
    check_unsafe_names_rejected()
    print("Library update checks passed.")


if __name__ == "__main__":
    main()
