"""Per-user data locations and uninstall cleanup paths for Media Downloader tools."""

from __future__ import annotations

import shutil
from pathlib import Path
import tempfile

from desktop_tools.shared.resources import get_user_data_dir

APP_USER_DATA_NAME = "Media Downloader"
ANIKA_DATA_DIRNAME = "anika"
LEGACY_ANIKA_DIR = Path.home() / ".yamos_witch_mate"


def get_app_user_data_dir() -> Path:
    """Writable app folder: settings, ffmpeg, Anika config, updates."""
    return get_user_data_dir(APP_USER_DATA_NAME)


def get_anika_user_dir() -> Path:
    """Directory for Anika desktop assistant settings and session files."""
    target = get_app_user_data_dir() / ANIKA_DATA_DIRNAME
    target.mkdir(parents=True, exist_ok=True)
    _migrate_tree(LEGACY_ANIKA_DIR, target)
    return target


def iter_uninstall_cleanup_paths() -> list[Path]:
    """
    Paths removed by the Windows uninstaller (app data + legacy caches).

    Does not include the user's download folder (e.g. Downloads/AnsNewTech Downloads).
    """
    paths = [
        get_app_user_data_dir(),
        LEGACY_ANIKA_DIR,
    ]
    unique: list[Path] = []
    for path in paths:
        normalized = path.resolve()
        if normalized not in unique:
            unique.append(normalized)
    return unique


def _migrate_tree(source_dir: Path, target_dir: Path) -> None:
    if not source_dir.is_dir():
        return
    if any(target_dir.iterdir()):
        return
    for item in source_dir.iterdir():
        destination = target_dir / item.name
        try:
            if item.is_dir():
                shutil.copytree(item, destination, dirs_exist_ok=True)
            elif item.is_file():
                shutil.copy2(item, destination)
        except OSError:
            pass
