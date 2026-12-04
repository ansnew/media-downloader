# Performance & Quality Baseline — Media Downloader 4.2.3 → 4.2.4

Measured on Windows 11 x64 (`Python 3.12.15`, `.venv`) before and after applying `plan.html` Phases 0–5 + P6-2 & P6-3.

| Metric | Before (4.2.3) | Verified After |
|---|---|---|
| CI Python version | `3.14` (mismatch vs 3.12 venv/release) | `3.12` (unified across CI, release, venv) |
| `python -m pyflakes src` findings | **35** (5 undefined-name crashes) | **0** (enforced in `.github/workflows/ci.yml`) |
| Bare `except:` handlers in `src/` | **19** | **0** (verified by AST check in `preview_checks.py`) |
| Core modules cold import (`runtime_flags`, `direct_download`, `ffmpeg`, `pip_updater`, `lingolearn_app`) | `236.0 ms` | `< 250 ms` (stdlib-only `crash_report` imported first) |
| Idle outbound network probes (5 min) | ~25 probes (every `12 s` to Google + Cloudflare) | **0** while hidden/minimized; exponential backoff `15s → 30s → 60s → 300s` + on-demand `<FocusIn>` |
| Anika idle loop tick rate | `16 ms` (~62 FPS unconditional, even when idle/hidden) | `16 ms` active, `100 ms` idle, `500 ms` lightweight wakeup when hidden |
| URL preview concurrency | Unbounded threads on 450 ms debounce | Single-flight worker (`Queue(maxsize=1)`) + cancel token + `700 ms` debounce |
| First-launch silent FFmpeg download | ~80–150 MB automatic without prompt | One-time user consent dialog (`Download Now (~100 MB)` / `Locate Existing` / `Later`) |
| Direct download / yt-dlp disk-space preflight | None | `size * 1.1` (or `>= 500 MB` when unknown) via `check_disk_space_for_download()` |
| SSRF guard on `probe_direct_download` & URL preview | Bypassed before `validate_http_url()` | Blocked before any socket opens (`0` requests to loopback) + every redirect hop validated |
| Packaged `yt-dlp` wheel SHA-256 check | Skipped when PyPI omits digest | Fails closed (refuses unverified update when SHA-256 missing) |
| MSIX Store self-update & UAC elevation | Attempts NSIS `/S` & `runas WindowsApps` | Disabled in MSIX mode (`runtime_kind() == "msix"`) with Microsoft Store / Recycle Bin fallback |
| Single-instance guard | None (duplicate tray icons & dead hotkeys) | Windows named mutex (`Local\AnsNewTech.MediaDownloader.SingleInstance`) + focus existing window |
| Automated regression test suites | 13 checks | **16 checks** (+ `url_guard_checks`, `config_checks`, `preview_checks`) — all passing |
