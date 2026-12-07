# Performance & Quality Baseline — Media Downloader 4.2.3 → 4.2.6

Measured on **Windows 11 x64** (`Windows-11-10.0.26300-SP0`, **20 logical CPU cores**, **Python 3.12.15** `.venv`) on **2026-12-08**.

---

## 1. Runtime Performance (Measured)

| Target | Cold Start to Window-Visible (3 trials) | Median Cold Start | Idle CPU (System / 1-Core) | Idle RAM (Working Set / Private) |
|---|---|---|---|---|
| **Hub (`run.py`)** | `1022.6 ms`, `876.2 ms`, `902.1 ms` | **902.1 ms** | `0.62%` (`12.34%` 1-core) | `117.0 MB` WS / `94.5 MB` Private |
| **Anika (`anika/main.py`)** | `435.9 ms`, `433.8 ms`, `437.3 ms` | **435.9 ms** | `0.46%` (`9.22%` 1-core) | `98.7 MB` WS / `79.7 MB` Private |
| **Core modules cold import** (`crash_report`, `runtime_flags`, `direct_download`, `ffmpeg`, `pip_updater`, `lingolearn_app`) | — | **223.2 ms** | — | — |

> **Methodology:** Cold-start trials launch a fresh `.venv` Python process, traverse the Windows `venvlauncher.exe` process tree via `CreateToolhelp32Snapshot`, and poll `EnumWindows` + `IsWindowVisible` every `20 ms` until the Tk window maps. After `3 s` settle time, `GetProcessTimes` and `GetProcessMemoryInfo` are sampled over a `10 s` idle window on the window-owning Python PID (`MEDIA_DOWNLOADER_ALLOW_MULTI_INSTANCE=1` for `run.py`).

---

## 2. Built Package & Executable Sizes (`release/windows/`)

| Artifact | Size (Bytes) | Size (MB) | Notes |
|---|---|---|---|
| `MediaDownloader_4.2.4.0_x64.msix` | `109,739,767` | **104.66 MB** | Signed Store/MSIX bundle |
| `msix-package/` (unpacked total) | `145,598,124` | **138.85 MB** | Full PyInstaller + runtime payload |
| `msix-package/Media-Downloader.exe` | `13,686,449` | **13.05 MB** | Main Hub executable |
| `msix-package/Anika.exe` | `45,999,829` | **43.87 MB** | Standalone desktop companion |

> **Note:** NSIS `MediaDownloader_Setup.exe` and Linux AppImage are built by `.github/workflows/release.yml` on GitHub Actions and are not present in this local checkout.

---

## 3. Quality, Security & Hardening Verification

| Metric | Before (4.2.3) | Verified After (4.2.6) |
|---|---|---|
| CI Python version | `3.14` (mismatch vs 3.12 venv/release) | `3.12` (unified across CI, release, venv) |
| `python -m pyflakes src` findings | **35** (5 undefined-name crashes) | **0** (enforced in `.github/workflows/ci.yml`) |
| Bare `except:` handlers in `src/` | **19** | **0** (enforced by AST check in `preview_checks.py`) |
| Silent `except Exception: pass` handlers in `src/` | **267** (297 pre-hardening) | **0** (routed through rate-limited `log_swallowed()`, enforced by AST check in `preview_checks.py`) |
| Core modules cold import time | `236.0 ms` | **223.2 ms** (stdlib-only `crash_report` imported first) |
| Idle outbound network probes (5 min) | ~25 probes (every `12 s` to Google + Cloudflare) | **0** while hidden/minimized; exponential backoff `15s → 30s → 60s → 300s` + on-demand `<FocusIn>` |
| Anika idle loop tick rate | `16 ms` (~62 FPS unconditional, even when idle/hidden) | `16 ms` active, `100 ms` idle, `500 ms` lightweight wakeup when hidden |
| URL preview concurrency | Unbounded threads on 450 ms debounce | Single-flight worker (`Queue(maxsize=1)`) + cancel token + `700 ms` debounce |
| First-launch silent FFmpeg download | ~80–150 MB automatic without prompt | One-time user consent dialog (`Download Now (~100 MB)` / `Locate Existing` / `Later`) |
| Direct download / yt-dlp disk-space preflight | None | `size * 1.1` (or `>= 500 MB` when unknown) via `check_disk_space_for_download()` |
| SSRF guard on `probe_direct_download`, URL preview & thumbnails | Bypassed before `validate_http_url()` | Blocked before any socket opens (`0` requests to loopback) + every redirect hop validated (including preview thumbnails, 5 MB cap) |
| Packaged `yt-dlp` wheel SHA-256 check | Skipped when PyPI omits digest | Fails closed (refuses unverified update when SHA-256 missing) |
| FFmpeg archive SHA-256 check & mirrors | No hash check; dead 404 GyanD mirror | Dead mirror removed; **fail-closed** SHA-256 verification on both `BtbN/FFmpeg-Builds` and `www.gyan.dev` mirrors |
| MSIX Store self-update & UAC elevation | Attempts NSIS `/S` & `runas WindowsApps` | Disabled in MSIX mode (`runtime_kind() == "msix"`) with Microsoft Store / Recycle Bin fallback |
| Single-instance guard | None (duplicate tray icons & dead hotkeys) | Windows named mutex (`Local\AnsNewTech.MediaDownloader.SingleInstance`) + `ShowRequest` event focus |
| Automated regression test suites | 13 checks | **16 checks** (+ `url_guard_checks`, `config_checks`, `preview_checks`) — all passing |
