"""WP1 acceptance: settings round-trip between the Python oracle and the Rust port.

Python writes a `settings.json` exactly as `save_app_settings()` would (same keys,
same `json.dump(indent=2)`), including legacy/invalid values. The Rust `md-app`
reads it, normalizes it, and rewrites it when the download root changed. Python
then reads the file back and asserts the values and key set.

Run:  python parity-evidence/wp1/settings_roundtrip.py
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

MD_APP = Path(r"C:\md-target\debug\md-app.exe")

VALID_VIDEO = {"best", "1080", "720", "480", "360"}
VALID_AUDIO = {"320", "256", "192", "128", "96"}
VALID_FORMATS = {"mp4", "webm", "mkv"}


def python_normalize(raw: dict) -> dict:
    """Mirror of default_app_settings/load_app_settings normalization (oracle)."""

    def normalize_bool(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.strip().lower() in {"1", "true", "yes", "on"}
        return bool(value)

    def sanitize_max_files(value):
        try:
            return str(max(1, int(str(value).strip())))
        except (TypeError, ValueError):
            return "100"

    root = Path(str(raw.get("download_root") or ""))
    if root.name == "Yamin Downloader":
        root = root.parent / "AnsNewTech Downloads"
    return {
        "download_root": str(root),
        "video_quality": raw["video_quality"] if raw.get("video_quality") in VALID_VIDEO else "best",
        "audio_quality": raw["audio_quality"] if raw.get("audio_quality") in VALID_AUDIO else "320",
        "format": raw["format"] if raw.get("format") in VALID_FORMATS else "mp4",
        "download_playlist": normalize_bool(raw.get("download_playlist")),
        "max_files": sanitize_max_files(raw.get("max_files")),
    }


def main() -> int:
    if not MD_APP.is_file():
        print(f"FAIL: md-app binary not found at {MD_APP}")
        return 1

    tmp = Path(tempfile.mkdtemp(prefix="md-parity-wp1-"))
    settings_path = tmp / "settings.json"

    raw = {
        "download_root": str(Path.home() / "Downloads" / "Yamin Downloader"),
        "video_quality": "9999",
        "audio_quality": "1",
        "format": "avi",
        "download_playlist": "yes",
        "max_files": "x",
    }
    settings_path.write_text(json.dumps(raw, indent=2), encoding="utf-8")
    expected = python_normalize(raw)

    out = subprocess.run(
        [str(MD_APP), "--dump-settings", str(settings_path)],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rust = dict(
        line.split("=", 1) for line in out.strip().splitlines() if "=" in line
    )

    failures: list[str] = []

    def check(name: str, got: str, want: str) -> None:
        if got != want:
            failures.append(f"{name}: rust={got!r} python={want!r}")

    check("video_quality", rust["video_quality"], expected["video_quality"])
    check("audio_quality", rust["audio_quality"], expected["audio_quality"])
    check("format", rust["format"], expected["format"])
    check("max_files", rust["max_files"], expected["max_files"])
    check("download_playlist", rust["download_playlist"].lower(), str(expected["download_playlist"]).lower())
    if not Path(rust["download_root"]).name == "AnsNewTech Downloads":
        failures.append(f"download_root not renamed: {rust['download_root']!r}")

    # Rust rewrote the file (root changed). Read it back the Python way.
    rewritten = json.loads(settings_path.read_text(encoding="utf-8"))
    if set(rewritten) != set(expected):
        failures.append(f"key set mismatch: {sorted(rewritten)} vs {sorted(expected)}")
    if not isinstance(rewritten.get("max_files"), str):
        failures.append("max_files must stay a string")
    if not isinstance(rewritten.get("download_playlist"), bool):
        failures.append("download_playlist must stay a bool")
    if Path(rewritten["download_root"]).name != "AnsNewTech Downloads":
        failures.append("rewritten download_root not renamed")

    # Blocked-domain parity against the repo app_flags.json.
    for url, want_blocked in [
        ("https://www.youtubes.com/watch", True),
        ("https://youtube.com/watch", False),
    ]:
        out = subprocess.run(
            [str(MD_APP), "--check-url", url], capture_output=True, text=True, check=True
        ).stdout.strip()
        got_blocked = bool(out.split("=", 1)[1])
        if got_blocked != want_blocked:
            failures.append(f"blocked({url}) rust={got_blocked} python={want_blocked}")

    if failures:
        print("FAIL")
        for line in failures:
            print("  -", line)
        return 1
    print("PASS: settings round-trip + blocked-domain parity")
    print(f"  temp dir: {tmp}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
