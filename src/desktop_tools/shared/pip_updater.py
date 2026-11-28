"""Runtime updater for the managed pip libraries (yt-dlp, Pillow, rembg).

Each managed package is upgraded to the newest PyPI release, verified in a
fresh interpreter, and automatically rolled back to the previous version
when the upgrade fails or the verification shows the new copy is broken.
The last-known-good versions are recorded in a state JSON inside the app
user data folder so a later run can self-heal a bad state.

GUI-independent by design; the hub window in app/media_download.py owns
the threading and progress reporting around run_library_sync().
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import time
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Callable

import requests

from desktop_tools.shared.resources import get_user_data_dir

# PyPI is the only host this module ever talks to. The URL is built from a
# validated package name over fixed HTTPS, without following redirects.
PYPI_HOST = "https://pypi.org"
PYPI_PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
STATE_FILE_NAME = "pip_versions.json"
UPDATE_CHECK_THROTTLE_SECS = 24 * 3600
PIP_TIMEOUT_SECS = 600
VERIFY_TIMEOUT_SECS = 180

# Packages the hub keeps current. verify_snippet runs in a fresh interpreter
# because the app process has already imported (and cached) the old module.
MANAGED_PACKAGES = (
    {
        "pip": "yt-dlp",
        "import": "yt_dlp",
        "verify_snippet": "import yt_dlp; print(yt_dlp.version.__version__)",
    },
    {
        "pip": "pillow",
        "import": "PIL",
        "verify_snippet": (
            "from PIL import Image; "
            "Image.new('RGB', (2, 2)).tobytes(); "
            "print(Image.__version__)"
        ),
    },
    {
        "pip": "rembg",
        "import": "rembg",
        "verify_snippet": "import rembg; print(rembg.__version__)",
    },
)

LogFn = Callable[[str], None]


def _noop_log(_message: str) -> None:
    pass


def _pypi_request(pip_name: str) -> requests.Response:
    """GET the PyPI JSON metadata with a validated name and pinned host.

    Raises ValueError on a malformed name; requests errors propagate to the
    caller, which treats them as "no version info" and skips the update.
    """
    if not PYPI_PACKAGE_NAME_RE.match(pip_name):
        raise ValueError(f"Unsafe package name: {pip_name!r}")
    return requests.get(
        f"{PYPI_HOST}/pypi/{pip_name}/json",
        timeout=15,
        allow_redirects=False,
        headers={"User-Agent": "media-downloader-library-updater"},
    )


def get_state_file() -> Path:
    return get_user_data_dir("Media Downloader") / STATE_FILE_NAME


def read_state() -> dict:
    """Load the package state JSON, tolerating a missing/corrupt file."""
    path = get_state_file()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(state: dict) -> None:
    path = get_state_file()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(state, indent=2), encoding="utf-8")
    except OSError:
        pass


def record_package_state(pip_name: str, **fields) -> None:
    state = read_state()
    entry = state.get(pip_name, {})
    entry.update(fields)
    entry["updated_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
    state[pip_name] = entry
    write_state(state)


def installed_version(pip_name: str) -> str | None:
    """Installed version via package metadata (never imports the package)."""
    try:
        return importlib_metadata.version(pip_name)
    except importlib_metadata.PackageNotFoundError:
        return None


def latest_version(pip_name: str, log: LogFn = _noop_log) -> str | None:
    """Latest version on PyPI, or None when offline/unavailable."""
    try:
        response = _pypi_request(pip_name)
        response.raise_for_status()
        return response.json()["info"]["version"]
    except (requests.RequestException, ValueError, KeyError) as exc:
        log(f"[Lib Update] Could not query PyPI for {pip_name}: {exc}")
        return None


def _in_virtualenv() -> bool:
    return sys.prefix != getattr(sys, "base_prefix", sys.prefix)


def _ensure_pip_available(log: LogFn = _noop_log) -> bool:
    """pip may be missing in bare virtualenvs (e.g. uv-created ones).

    Bootstraps it from the stdlib ensurepip module when needed.
    """
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        probe = subprocess.run(
            [sys.executable, "-m", "pip", "--version"],
            capture_output=True,
            text=True,
            timeout=60,
            creationflags=creationflags,
        )
        if probe.returncode == 0:
            return True
    except (OSError, subprocess.TimeoutExpired):
        return False

    log("[Lib Update] pip is unavailable; bootstrapping with ensurepip...")
    try:
        bootstrap = subprocess.run(
            [sys.executable, "-m", "ensurepip", "--upgrade"],
            capture_output=True,
            text=True,
            timeout=PIP_TIMEOUT_SECS,
            creationflags=creationflags,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if bootstrap.returncode != 0:
        log(f"[Lib Update] ensurepip failed: {bootstrap.stderr.strip()[-300:]}")
        return False
    log("[Lib Update] pip bootstrapped successfully")
    return True


def run_pip(args: list[str], log: LogFn = _noop_log) -> subprocess.CompletedProcess:
    """Run pip for this interpreter; --user only outside virtualenvs."""
    if not _ensure_pip_available(log):
        return subprocess.CompletedProcess(args, returncode=1, stdout="", stderr="pip is unavailable in this interpreter")
    cmd = [sys.executable, "-m", "pip", *args]
    if not _in_virtualenv():
        cmd.append("--user")
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=PIP_TIMEOUT_SECS,
        creationflags=creationflags,
    )


def _pip_failure_detail(result: subprocess.CompletedProcess) -> str:
    output = (result.stderr or "") + (result.stdout or "")
    return output.strip()[-400:]


def verify_package(entry: dict) -> tuple[bool, str | None]:
    """Import + exercise the package in a fresh interpreter."""
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        result = subprocess.run(
            [sys.executable, "-c", entry["verify_snippet"]],
            capture_output=True,
            text=True,
            timeout=VERIFY_TIMEOUT_SECS,
            creationflags=creationflags,
        )
    except subprocess.TimeoutExpired:
        return False, None
    version = (result.stdout or "").strip().splitlines()[-1] if result.stdout else None
    if result.returncode != 0:
        return False, version
    return True, version


def update_package(entry: dict, log: LogFn = _noop_log, requested: str | None = None) -> dict:
    """Upgrade one package to `requested` (default: latest) with rollback.

    Returns {"pip", "action", "from", "to"} where action is one of
    "updated", "up_to_date", "rolled_back", "broken", "failed".
    """
    pip_name = entry["pip"]
    previous = installed_version(pip_name)
    summary = {"pip": pip_name, "from": previous, "to": previous, "action": "failed"}

    latest = requested or latest_version(pip_name, log)
    if not latest:
        if previous:
            summary["action"] = "up_to_date"
        log(f"[Lib Update] {pip_name}: no version info available; skipping")
        return summary
    if previous == latest:
        summary["action"] = "up_to_date"
        log(f"[Lib Update] {pip_name}: already at {latest}")
        return summary

    log(f"[Lib Update] {pip_name}: {previous or '(missing)'} -> {latest}")
    record_package_state(
        pip_name, previous=previous, current=previous, status="pending"
    )

    def _rollback(reason: str) -> dict:
        if not previous:
            log(f"[Lib Update] {pip_name}: {reason}; no previous version to restore")
            record_package_state(pip_name, current=None, status="broken")
            summary["action"] = "broken"
            return summary
        log(f"[Lib Update] {pip_name}: {reason}; restoring {previous}")
        restore = run_pip(["install", f"{pip_name}=={previous}"], log)
        ok, _version = verify_package(entry)
        if restore.returncode == 0 and ok:
            record_package_state(
                pip_name, previous=previous, current=previous, status="rolled_back"
            )
            summary["action"] = "rolled_back"
            return summary
        record_package_state(
            pip_name, previous=previous, current=previous, status="broken"
        )
        summary["action"] = "broken"
        log(f"[Lib Update] {pip_name}: rollback failed — install is broken")
        return summary

    try:
        result = run_pip(["install", f"{pip_name}=={latest}"], log)
    except subprocess.TimeoutExpired:
        return _rollback("upgrade timed out")

    if result.returncode != 0:
        return _rollback(f"upgrade failed ({_pip_failure_detail(result)})")

    ok, reported = verify_package(entry)
    if not ok:
        detail = _pip_failure_detail(result)
        log(f"[Lib Update] {pip_name}: {latest} failed verification{': ' + detail if detail else ''}")
        return _rollback("new version failed verification")
    if reported and reported != latest:
        log(f"[Lib Update] {pip_name}: expected {latest}, interpreter reports {reported}")
        return _rollback("version mismatch after upgrade")

    record_package_state(
        pip_name, previous=previous, current=latest, status="ok"
    )
    summary["action"] = "updated"
    summary["to"] = latest
    log(f"[Lib Update] {pip_name}: updated to {latest}")
    return summary


def restore_previous(pip_name: str, log: LogFn = _noop_log) -> bool:
    """Reinstall the recorded previous version (startup self-heal)."""
    state = read_state()
    entry_state = state.get(pip_name, {})
    previous = entry_state.get("previous")
    if not previous:
        return False
    entry = next((e for e in MANAGED_PACKAGES if e["pip"] == pip_name), None)
    if entry is None:
        return False
    if installed_version(pip_name) == previous:
        record_package_state(pip_name, current=previous, status="ok")
        return True
    log(f"[Lib Update] {pip_name}: restoring previous working version {previous}")
    result = run_pip(["install", f"{pip_name}=={previous}"], log)
    ok, _version = verify_package(entry)
    if result.returncode == 0 and ok:
        record_package_state(pip_name, current=previous, status="ok")
        return True
    record_package_state(pip_name, current=None, status="broken")
    log(f"[Lib Update] {pip_name}: automatic restore failed")
    return False


def _should_run_sync(state: dict) -> bool:
    try:
        last = float(state.get("_last_sync", 0))
    except (TypeError, ValueError):
        last = 0.0
    return (time.time() - last) >= UPDATE_CHECK_THROTTLE_SECS


def run_library_sync(force: bool = False, log: LogFn = _noop_log) -> dict:
    """Bring every managed package up to date, rolling back broken updates.

    force=True bypasses the 24-hour throttle (manual "update now").
    """
    state = read_state()
    if not force and not _should_run_sync(state):
        log("[Lib Update] Skipped: last check ran within 24 hours")
        return {"ran": False}

    results: list[dict] = []
    # Self-heal first: an interrupted or failed update from an earlier run.
    for entry in MANAGED_PACKAGES:
        status = state.get(entry["pip"], {}).get("status")
        if status in ("pending", "broken"):
            log(f"[Lib Update] {entry['pip']}: recovering from '{status}' state")
            if restore_previous(entry["pip"], log):
                previous = state.get(entry["pip"], {}).get("previous")
                results.append(
                    {"pip": entry["pip"], "action": "restored", "to": previous}
                )

    for entry in MANAGED_PACKAGES:
        results.append(update_package(entry, log))

    record_package_state("_last_sync", current=time.time())
    updated = [r for r in results if r.get("action") == "updated"]
    repaired = [r for r in results if r.get("action") in ("rolled_back", "broken", "restored")]
    log(
        f"[Lib Update] Done: {len(updated)} updated, "
        f"{len(repaired)} repaired, "
        f"{len(results) - len(updated) - len(repaired)} unchanged"
    )
    return {"ran": True, "results": results}
