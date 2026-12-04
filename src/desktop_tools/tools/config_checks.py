"""Regression checks for runtime flag coercion and crash logging."""

from __future__ import annotations

import json
from pathlib import Path

from desktop_tools.app.config import runtime_flags
from desktop_tools.shared import crash_report


def check_runtime_flag_coercers() -> None:
    assert runtime_flags._as_int(None, 42, 1, 1000) == 42
    assert runtime_flags._as_int("not-a-number", 42, 1, 1000) == 42
    assert runtime_flags._as_int("", 42, 1, 1000) == 42
    assert runtime_flags._as_int(True, 42, 1, 1000) == 42
    assert runtime_flags._as_int(-10, 42, 1, 1000) == 1
    assert runtime_flags._as_int(99999, 42, 1, 1000) == 1000
    assert runtime_flags._as_int("250", 42, 1, 1000) == 250

    assert runtime_flags._as_float(None, 3.5, 0.5, 10.0) == 3.5
    assert runtime_flags._as_float("bad", 3.5, 0.5, 10.0) == 3.5
    assert runtime_flags._as_float(-2.0, 3.5, 0.5, 10.0) == 0.5
    assert runtime_flags._as_float(99.0, 3.5, 0.5, 10.0) == 10.0
    print("OK config: runtime_flags safe coercers verified")


def check_app_flags_defaults() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    flags_path = repo_root / "app_flags.json"
    data = json.loads(flags_path.read_text(encoding="utf-8"))
    disabled = data.get("disabled_domains")
    if disabled != []:
        raise SystemExit(f"Expected disabled_domains to be [], got {disabled!r}")
    print("OK config: app_flags.json defaults verified")


def check_crash_report_helpers() -> None:
    crash_report.install_crash_hooks()
    crash_report.log_swallowed("config_checks.probe", ValueError("synthetic test"))
    log_dir = crash_report.get_log_dir()
    if not log_dir.exists():
        raise SystemExit(f"Expected crash log dir to exist: {log_dir}")
    print("OK config: crash_report hooks and debug.log verified")


def main() -> None:
    check_runtime_flag_coercers()
    check_app_flags_defaults()
    check_crash_report_helpers()
    print("Config checks passed.")


if __name__ == "__main__":
    main()
