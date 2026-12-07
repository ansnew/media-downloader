"""Runtime updater for managed pip libraries (yt-dlp).

Each managed package is upgraded to the newest PyPI release, verified in a
fresh interpreter, and automatically rolled back to the previous version
when the upgrade fails or the verification shows the new copy is broken.
The last-known-good versions are recorded in a state JSON inside the app
user data folder so a later run can self-heal a bad state.

GUI-independent by design; the hub window in app/media_download.py owns
the threading and progress reporting around run_library_sync().
"""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from importlib import metadata as importlib_metadata
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import requests

from desktop_tools.shared.resources import get_user_data_dir

# PyPI is the only host this module ever talks to. The URL is built from a
# validated package name over fixed HTTPS, without following redirects.
PYPI_HOST = "https://pypi.org"
ALLOWED_WHEEL_HOSTS = {"files.pythonhosted.org", "pypi.org"}
PYPI_PACKAGE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
STATE_FILE_NAME = "pip_versions.json"
UPDATE_CHECK_THROTTLE_SECS = 24 * 3600
PIP_TIMEOUT_SECS = 600
VERIFY_TIMEOUT_SECS = 180


def get_ytdlp_override_dir() -> Path:
    """Writable per-user folder where packaged builds store updated pure-Python yt_dlp."""
    return get_user_data_dir("Media Downloader") / "yt-dlp" / "override"


def activate_packaged_ytdlp_override() -> Path | None:
    """Insert the per-user yt-dlp override ahead of bundled modules (call before ``import yt_dlp``)."""
    override_dir = get_ytdlp_override_dir()
    if (override_dir / "yt_dlp" / "__init__.py").is_file():
        override_str = str(override_dir)
        if override_str not in sys.path:
            sys.path.insert(0, override_str)
        return override_dir
    return None


def clear_broken_ytdlp_override() -> None:
    """Remove a broken yt-dlp override directory so startup falls back to the bundled copy."""
    override_dir = get_ytdlp_override_dir()
    override_str = str(override_dir)
    if override_str in sys.path:
        try:
            sys.path.remove(override_str)
        except ValueError:
            pass
    try:
        if override_dir.exists():
            shutil.rmtree(override_dir, ignore_errors=True)
    except Exception as _exc:
        log_swallowed("pip_updater.clear_broken_ytdlp_override", _exc)

# Packages the hub keeps current. verify_snippet runs in a fresh interpreter
# because the app process has already imported (and cached) the old module.
MANAGED_PACKAGES = (
    {
        "pip": "yt-dlp",
        "import": "yt_dlp",
        "verify_snippet": "import yt_dlp; print(yt_dlp.version.__version__)",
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


def _current_loaded_ytdlp_version() -> str | None:
    try:
        import yt_dlp

        ver = getattr(getattr(yt_dlp, "version", None), "__version__", None)
        if ver:
            return str(ver).strip()
    except Exception as _exc:
        log_swallowed("pip_updater._current_loaded_ytdlp_version", _exc)
    return installed_version("yt-dlp")


def _extract_wheel_ytdlp(wheel_path: Path, target_dir: Path) -> None:
    """Safely extract only ``yt_dlp/`` and ``yt_dlp-*.dist-info/`` from a verified wheel."""
    if target_dir.exists():
        shutil.rmtree(target_dir, ignore_errors=True)
    target_dir.mkdir(parents=True, exist_ok=True)
    resolved_root = target_dir.resolve()

    with zipfile.ZipFile(wheel_path, "r") as zf:
        for member in zf.infolist():
            name = member.filename
            if not (name.startswith("yt_dlp/") or name.startswith("yt_dlp-")):
                continue
            if name.endswith("/"):
                continue
            dest = (target_dir / name).resolve()
            if not str(dest).startswith(str(resolved_root)):
                raise ValueError(f"Unsafe wheel path: {name}")
            dest.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(member, "r") as src, dest.open("wb") as dst:
                shutil.copyfileobj(src, dst)

    if not (target_dir / "yt_dlp" / "__init__.py").is_file() or not (target_dir / "yt_dlp" / "version.py").is_file():
        raise RuntimeError("Downloaded yt-dlp wheel is missing core yt_dlp files.")


def update_packaged_ytdlp(log: LogFn = _noop_log) -> dict:
    """Update yt-dlp inside a packaged (.exe) build by installing its pure-Python PyPI wheel
    into ``%LOCALAPPDATA%/Media Downloader/yt-dlp/override`` (no pip or Python needed).
    """
    pip_name = "yt-dlp"
    previous = _current_loaded_ytdlp_version()
    summary = {"pip": pip_name, "action": "unchanged", "from": previous, "to": previous}

    try:
        resp = _pypi_request(pip_name)
        if resp.status_code != 200:
            log(f"[Lib Update] {pip_name}: PyPI returned HTTP {resp.status_code}")
            return summary
        payload = resp.json()
    except Exception as exc:
        log(f"[Lib Update] {pip_name}: PyPI metadata lookup failed: {exc}")
        return summary

    latest = str((payload.get("info") or {}).get("version") or "").strip()
    if not latest:
        return summary
    if previous == latest:
        record_package_state(pip_name, current=previous, status="ok")
        log(f"[Lib Update] {pip_name}: already on latest ({previous})")
        return summary

    # Find the pure-Python wheel (py3-none-any.whl) + SHA-256 digest
    wheel_url = ""
    expected_sha256 = ""
    for item in payload.get("urls") or []:
        if item.get("packagetype") == "bdist_wheel" and str(item.get("filename") or "").endswith(".whl"):
            wheel_url = str(item.get("url") or "").strip()
            expected_sha256 = str((item.get("digests") or {}).get("sha256") or "").strip().lower()
            break

    if not wheel_url:
        log(f"[Lib Update] {pip_name}: no wheel found on PyPI for {latest}")
        return summary

    parsed_host = (urlparse(wheel_url).hostname or "").lower()
    if urlparse(wheel_url).scheme != "https" or parsed_host not in ALLOWED_WHEEL_HOSTS:
        log(f"[Lib Update] {pip_name}: blocked unexpected wheel host: {parsed_host}")
        return summary

    safe_latest = re.sub(r"[^A-Za-z0-9._-]", "_", str(latest or "unknown"))
    if not expected_sha256:
        log(f"[Lib Update] {pip_name}: PyPI omitted SHA-256 digest for {safe_latest}; refusing unverified update.")
        return summary

    log(f"[Lib Update] {pip_name}: downloading packaged wheel {previous or '?'} -> {safe_latest}")
    override_dir = get_ytdlp_override_dir()
    base_dir = override_dir.parent
    base_dir.mkdir(parents=True, exist_ok=True)
    staging_dir = base_dir / "override_staging"
    backup_dir = base_dir / "override_prev"

    fd, tmp_whl_str = tempfile.mkstemp(prefix=f"yt_dlp_{safe_latest}_", suffix=".whl")
    os.close(fd)
    tmp_whl = Path(tmp_whl_str)
    try:
        hasher = hashlib.sha256()
        with requests.get(
            wheel_url,
            stream=True,
            timeout=60,
            headers={"User-Agent": "media-downloader-library-updater"},
        ) as dl:
            dl.raise_for_status()
            with tmp_whl.open("wb") as out:
                for chunk in dl.iter_content(chunk_size=65536):
                    if chunk:
                        out.write(chunk)
                        hasher.update(chunk)

        if hasher.hexdigest().lower() != expected_sha256.lower():
            raise RuntimeError("SHA-256 checksum mismatch on downloaded yt-dlp wheel.")

        _extract_wheel_ytdlp(tmp_whl, staging_dir)

        # Atomic swap with rollback backup
        if backup_dir.exists():
            shutil.rmtree(backup_dir, ignore_errors=True)
        if override_dir.exists():
            override_dir.rename(backup_dir)
        staging_dir.rename(override_dir)

        record_package_state(pip_name, previous=previous, current=latest, status="ok")
        summary["action"] = "updated"
        summary["to"] = latest
        log(f"[Lib Update] {pip_name}: packaged override updated to {latest}")
        return summary
    except Exception as exc:
        log(f"[Lib Update] {pip_name}: packaged wheel update failed: {exc}")
        shutil.rmtree(staging_dir, ignore_errors=True)
        if not override_dir.exists() and backup_dir.exists():
            try:
                backup_dir.rename(override_dir)
            except Exception as _exc:
                log_swallowed("pip_updater.update_packaged_ytdlp", _exc)
        return summary
    finally:
        try:
            tmp_whl.unlink(missing_ok=True)
        except OSError:
            pass


def run_library_sync(force: bool = False, log: LogFn = _noop_log) -> dict:
    """Bring every managed package up to date, rolling back broken updates.

    Works in BOTH source runs (via pip) and packaged ``.exe`` builds (via
    verified pure-Python PyPI wheel overlay for ``yt-dlp``).
    force=True bypasses the 24-hour throttle (manual "update now").
    """
    state = read_state()
    if not force and not _should_run_sync(state):
        log("[Lib Update] Skipped: last check ran within 24 hours")
        return {"ran": False}

    if getattr(sys, "frozen", False):
        results = [update_packaged_ytdlp(log)]
        record_package_state("_last_sync", current=time.time())
        return {"ran": True, "results": results}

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
