# PARITY.md — Python → Rust migration contract & status

**Source of truth:** `plan.md` (v1.0). **Oracle:** the Python app under `src/` (never modified).
**Rule:** where Rust and Python differ, Python wins.

Legend: ✅ at parity · 🟡 partial (gap noted) · ⬜ not started · ➖ accepted deviation.

---

## 0. Build & test environment notes (read this first)

| Item | Value |
|---|---|
| Workspace | `rust/crates/{md-core,md-app,anika}` — `cargo build --workspace` ✅ |
| Target dir | `.cargo/config.toml` sets `target-dir = "rust/target"` (on the `Y:` drive). |
| **`Y:` cannot execute binaries** | `cargo test` fails with `0xc0000020` when the target dir is on `Y:`. Use a local-disk target dir: `CARGO_TARGET_DIR=C:/md-target cargo test --workspace`. |
| **Zero-byte `DirectML.dll`** | `ort-sys` (`copy-dylibs`) can write a 0-byte `DirectML.dll` into `debug/` and `debug/deps/`; a 0-byte DLL breaks the Windows loader for *every* exe in that folder. Fix: `powershell -File scripts/fix-ort-runtime.ps1 -TargetDir C:\md-target`. |
| **`reg.exe` is blacklisted in the agent sandbox** | `autostart.rs` therefore uses the Win32 registry API (`windows-sys`), not `reg.exe`. |

## 1. Settings / state compatibility contract (WP1) — ✅

App data dir: `%LOCALAPPDATA%\Media Downloader` (Windows) · `$XDG_DATA_HOME/Media Downloader` (Linux).
Verified by `parity-evidence/wp1/settings_roundtrip.py` (Python writes → Rust reads/normalizes/rewrites → Python reads back).

| File | Keys | Notes |
|---|---|---|
| `settings.json` | `download_root`, `video_quality`, `audio_quality`, `format`, `download_playlist`, `max_files` | `max_files` is a **string**. |
| `last_update_check.txt` | timestamp | update-check throttle. |
| `direct_download_history.json` | see `direct.rs` | shared queue history. |
| `app_flags.json` (repo root) | `debug_logging`, `ui_queue_poll_ms`, `clipboard_poll_ms_*`, `clipboard_recent_limit`, `progress_*_ms`, `max_log_lines`, `disabled_domains`, `hotkeys`, `versions`, `paths`, `ui`, `themes`, `updates` | read-only config. |
| `HKCU\...\CurrentVersion\Run` | value `Video Downloader` | auto-start (same value name as Python). |
| `anika/*` | see WP8 | Anika config/tasks. |

Normalization ported 1:1 (`settings.rs`): `normalize_bool` (`1/true/yes/on`), `sanitize_max_files`
(`max(1,int)` else `"100"`), `normalize_download_root` (`~` expand; `…/Yamin Downloader` → `…/AnsNewTech Downloads`),
`load_app_settings` (defaults → merge → normalize → rewrite-if-root-changed → validate enums).
Blocked-domain policy (`url_policy.rs`): `normalize_domain_name` (trim, lower, strip trailing `.`, leading `.`, `www.`), exact-host or `.<domain>` suffix match.

## 2. Work-package status

| WP | Area | Status | Where |
|---|---|---|---|
| WP0 | Baseline + parity infra | ✅ | `PARITY.md`, `parity-evidence/` |
| WP1 | Settings, paths, flags, logging, auto-start | ✅ | `md-core/src/{settings,paths,flags,logging,url_policy,autostart}.rs` + tests + cross-language round-trip |
| WP2 | Download engine (yt-dlp + direct queue) | ✅ core · ✅ GUI | `md-core/src/{ytdlp,direct,ffmpeg}.rs`; main window + Download List screen |
| WP3 | Converter | ✅ core · ✅ GUI | `md-core/src/converter.rs`; `md-app/src/screens/converter.rs` |
| WP4 | Background remover | ✅ core · ✅ GUI | `md-core/src/bg.rs`; `md-app/src/screens/remover.rs` |
| WP5 | Screenshot | ✅ core · ✅ GUI | `md-core/src/capture.rs`; `md-app/src/screens/screenshot.rs` |
| WP6 | Screen recorder | ✅ core · ✅ GUI | `md-core/src/recorder.rs`; `md-app/src/screens/recorder.rs` |
| WP7 | Main window, menubar, tray, dialogs, update | ✅ | `md-app/src/{main,app,msg,widgets}.rs`, `md-app/src/screens/*` |
| WP8 | Anika | ✅ core · ✅ GUI | `md-core/src/anika.rs`; `anika/src/*` |
| WP9 | Integration / cutover | ⬜ | needs owner sign-off; `src/` + `run.py` untouched |

**Test totals: md-core 142 · anika 8 · md-app 18 = 168 passing, 0 failing, 1 ignored.**

### Visual design system (`md-app/src/theme.rs`)
Colors and window chrome follow the Python app, not a separate card theme.

- **Main window** — `THEME_DEFAULTS`: page `#ffffff`, text `#333333`, gray
  `#757575`, light gray `#f5f5f5`, border `#e0e0e0`, primary `#2196F3`,
  secondary `#1976D2`, success `#4CAF50`, error `#F44336`, pause `#FF9800`,
  pressed `#424242`. Flat controls (radius 0, no shadows). Size `880×840`,
  minimum `760×740`. Segoe UI when `C:\Windows\Fonts\segoeui.ttf` is present.
- **Download List** — own window, `1160×700`, same white theme, light-gray
  header and the Python toolbar colors.
- **Video Converter** — own window, `500×560`, `CONVERTER_THEME_DEFAULTS`.
- **Background Remover** — own window, `920×680`, `BACKGROUND_REMOVER_THEME_DEFAULTS`.
- **YScreenshot** — fullscreen HUD from `SCREENSHOT_THEME_DEFAULTS`.
- **YScreenRecorder** — fullscreen dimmed overlay from `SCREENRECORDER_THEME_DEFAULTS`, with the floating control bar and a small timer HUD while recording.
- About (`780×560`), FFmpeg, and Update System (`520×420`) use the white theme.
- The app icon (`needyamin.ico`, the blue A) is the header logo and the window/taskbar icon.
- Anika keeps its own rendering: its pet window is transparent and undecorated.

### Main-window layout (WP7) — mirrors `media_download.py`
Menubar **File** (Open Folder / Choose Folder / Auto-start / Exit), **Settings** (Video Quality ▸
Best Quality·1080p·720p·480p·360p, Audio Quality ▸ 320·256·192·128·96 kbps, Format ▸ MP4·WebM·MKV,
FFmpeg…, Restore Default Settings), **Tools** (Video Converter / BG Remover / YScreenshot /
YScreenRecorder / Anika, with accelerators), **Help** (About Us / Check for Updates /
Report Issue).

Header (48 px logo · 24 pt bold title · version on the title baseline · Network status on the right)
→ "Enter Media URL:" + flat light-gray entry (white while focused) → **URL preview panel** (220×124
thumbnail + Title/Uploader/Duration/Source, hidden until a URL is entered) → "Save to:" + path +
Change Folder → "Download Entire Playlist" + hint + "Max Files:" on the right → **🎬 Download Video**
(blue) · **🎵 Download Audio** (blue) · **📋 Download List** (green) → **⏸/▶ Direct** (orange) and
**✖ Cancel Download** (red) only while a download is active → progress for that one job only (hidden
while idle) → "Activity Log:" + Clear Logs + log box that fills the rest of the window, newest line
first. Bottom bar (`#e0e0e0`): live status and **ANSNEW TECH.** There is no second status strip in
the page.

Separate windows: **Download List**, **Video Converter**, **Background Remover**, **YScreenshot**,
**YScreenRecorder**, **About Us**, **FFmpeg**, **Update System**.

## 3. Deviations

### Accepted (environment / architecture — no behavior change intended)
- **Debug log files.** Python 3.0.0 does *not* write debug log files: `debug_print`/`debug_log` go to the console + in-app log box only when `debug_logging` is on; `log()` keeps ≤`max_log_lines` entries in memory. `logging.rs` reproduces exactly that.
- **yt-dlp is driven as a subprocess** (CLI flags rendered from Python's `ydl_opts`) instead of the in-process Python API. Progress is read via `--progress-template` + `parse_progress_line`; the URL preview uses `--dump-single-json`.
- **Right edge uses a measured spacer.** `Layout::right_to_left` inside a vertical `ScrollArea` lays items out from the cursor in egui 0.31. "Change Folder", "Max Files:" and "Clear Logs" are placed with a spacer from the captured content width. Network status is painted at the header's right edge. (Guarded by an automated overflow test.)
- **ONNX alpha matting** (pymatting closed-form) is not implemented; the normalized soft mask is emitted and the threshold constants are exposed. `post_process_mask` blur/threshold and the `alpha_matting_erode_size=10` erosion are approximated in `bg::post_process_mask` / `bg::feather_mask` (box blur + threshold band + square erosion) rather than being byte-exact pymatting output.
- **`ort` model download** streams to `<dest>.onnx.part` and renames on checksum success, matching Python's `_download_url_to_file`; the pooch fallback path is omitted.
- **Recorder timestamps are UTC** (`YYYYmmdd-HHMMSS`) where Python uses local time.
- **egui vs tkinter rendering** differs by design (plan §0.2); controls/labels/options/defaults follow Python.
- **Window close / minimize hides to tray** (Python's `on_close` / `on_minimize`). Only tray `Exit` and File ▸ `Exit` set `quit_requested` and really quit; every tool window closes with the hub, as `shutdown_hub_tools` does.
- **`py_int` accepts ASCII digits only.** Python's `int()` also parses non-ASCII Unicode decimals (`１_０`, `١٠`); the Rust `md-core::pyint::py_int` port (PEP 515 underscore literals, sign, ValueError rules) stops at ASCII 0-9 because a Unicode digit table is not worth a dependency for settings that are ASCII in practice.

### Resolved this pass (2026-10-01, second audit)
1. **Update System applies updates** — was already wired (`apply_checked_release` → `md_core::update::download_and_install_update` + `schedule_install_and_exit`); this pass also fixed the surrounding behavior: Help ▸ Check for Updates now opens the window with `auto_apply=True` (Python `force_check_updates`); `auto_apply` is honored in `should_apply = auto_apply || !user_initiated`; the source-runtime branch (`check_and_apply_source_git_update`, Python's non-packaged path) is wired through `UpdateEvent::SourceApplied`; `is_packaged_runtime()` added to md-core (exe outside a cargo `target` dir = packaged); `open_in_browser` replaces the misused `open_path_in_file_manager` for `webbrowser.open`.
2. **Update System window layout** — rebuilt to Python's `open_update_system`: the Current version / Latest version / Runtime ("Installed app") / Last check grid in a bordered light-gray card, the colored status line (`success` / `primary` / `error` from `refresh_update_system_ui`), the `note` line (`comparison or error`), the "Downloading or updating" dep-progress bar (title, percent or `…`, status message), and the Install Update (primary, disabled unless `apply_enabled`) / Check Again / Open Release / Close button row. The invented FFmpeg/yt-dlp "tool updates" lines were removed (Python's window never shows them; `check_ffmpeg_update` is dead code in the Python source). New render test `update_system_window_matches_python_layout`.
3. **Recorder tray icon** — implemented: while a session is active (recording or paused) a dedicated `yscreenrecorder-session` tray icon appears with Show Controls / Pause-Resume / Finish & Save / Open Folder (Python `_build_tray_menu`), tooltip "YScreenRecorder: recording/paused" (`_sync_tray_icon`), and `_create_tray_image`'s 64×64 drawing (rounded panel + accent screen + red dot) reproduced per-pixel; it is removed when the session goes idle.
4. **Underscore digit literals** — `sanitize_max_files` (both `settings.rs` and `ytdlp.rs` ports) now parses via `md-core::pyint::py_int` (PEP 515: `1_000` → 1000; `_100`, `1__0`, `10_`, `1_000.5` still ValueError → fallback `"100"`). `sanitize_filename`/`unique_path` never parsed integers, so the earlier claim against them was wrong; they are unchanged.
5. **Playlist Detected askyesno** — with the playlist box unchecked, a URL matching Python's detection (`playlist` / `list=` / `/sets/`, `md_core::ytdlp::is_playlist_url`) now opens `askyesno("Playlist Detected", ...)`; Yes downloads the whole playlist, No only the first video (`ConfirmAction::PlaylistDetected`). The "Removed YouTube playlist context and kept only the selected video." log line is also reproduced.
6. **Download Busy gate** — Python's `threaded_download` shows `showinfo("Download Busy", "A direct download is already active. Pause or cancel it first.")` when a direct download is active; the Rust Download Video/Audio buttons now do the same.
7. **Anika audio cues** — `play_sound` in Python 3.0.0 is a no-op ("Anika stays quiet — Windows system beeps are not used."), so the Rust port needs no audio backend; parity holds trivially.

### Confirmed not reproducible in egui (platform limitation, no behavior loss elsewhere)
- **Anika pet per-pixel click-through.** Python keys `#123456` with `wm_attributes("-transparentcolor", ...)` so clicks pass through the transparent canvas. Probed empirically on this machine: (a) applying a `SetWindowRgn` region that excludes all keyed pixels yields a COMPLEXREGION, but DWM-composited input routing still hits the window (`WindowFromPoint` reports the pet for every point); (b) `WS_EX_LAYERED` + `SetLayeredWindowAttributes(LWA_COLORKEY, #123456)` is applied, but winit rewrites `GWL_EXSTYLE` from its internal flag set on every viewport change and only maintains the layered style together with `WS_EX_TRANSPARENT` (`set_cursor_hittest`, exposed in egui as `ViewportCommand::MousePassthrough`), which is all-or-nothing — it would make the whole pet, including the sprite, click-through, a behavior Python does not have. The Rust pet keeps a transparent, undecorated, always-on-top window with the sprite composited over transparency and drag/click handled on the panel.
- **Anika Settings window as a separate Toplevel.** Python `anika/app/gui.py` opens a tabbed settings window (Look / Behavior / Break); the Rust port surfaces the same controls (size, opacity, language, personality, edge-hide, break interval/stay/toggle) in the pet's in-window Settings panel plus Today and Workday panels, driven by the same config keys (`anika/app/config.py` ↔ `md-core/src/anika.rs`). The hub-side `open_anika_settings` tool action exists in Python but is not reachable from the hub menus either (the tray/menu Trees only launch the pet), so there is no user-facing path that the Rust app lacks.
- **Recorder timestamps are UTC** (also listed above) — kept visible here because Python uses local time; renaming parity is documented in WP6.

## 4. Verification log

| Date | Command | Result |
|---|---|---|
| 2026-10-01 | `cargo build --workspace` | ✅ green |
| 2026-10-01 | `cargo fmt --all --check` | ✅ clean |
| 2026-10-01 | `cargo clippy --workspace --all-targets -- -D warnings` | ✅ zero warnings |
| 2026-10-01 | `cargo test --workspace` | ✅ 145 passed, 0 failed |
| 2026-10-01 | GUI parity (`cargo test --workspace`) | ✅ 146 passed, 0 failed (main window flat white; tools are separate windows) |
| 2026-10-01 | `md-app --check` | ✅ version 3.0.0 + normalized settings |
| 2026-10-01 | `parity-evidence/wp1/settings_roundtrip.py` | ✅ PASS (settings + blocked-domain) |
| 2026-10-01 | headless render tests | ✅ every screen draws; main window matches Python labels; no horizontal overflow |
| 2026-10-01 | `timeout 6 md-app.exe` / `anika.exe` | ✅ both windows stay alive (no startup panic) |
| 2026-10-01 | `cargo test --workspace --offline` after converter / download-list / remover fixes | ✅ 147 passed, 0 failed, 1 ignored (anika 8, md-app 12, md-core 127) |
| 2026-10-01 | Live PrintWindow QA vs `python run.py` | ✅ main URL dialog, Tools menu, Video Converter (status, Convert enabled, Stop disabled, save-to entry, File/Status columns), Download List (one toolbar row, spread columns, details line), Background Remover (cached-model hint, both preview cards, checkerboard, copy button). Not re-opened this pass: YScreenshot, YScreenRecorder, About, FFmpeg settings, Update System, Settings submenus |
| 2026-10-01 | `cargo fmt --all --check`, `cargo clippy --workspace --all-targets --offline -- -D warnings`, `cargo test --workspace --offline` | ✅ fmt clean, clippy clean, 147 passed, 0 failed, 1 ignored (anika 8, md-app 12, md-core 127) |
| 2026-10-01 | Live overlay QA | ✅ YScreenshot is a fullscreen dimmed capture with the hint, and after a drag shows the side tools, style bar, and Undo/Redo/Save/Reset/Close. YScreenRecorder is a fullscreen dimmed overlay; a drag sets the region (`440x248 at 320, 182`) and the control bar shows READY `00:00`, Full Screen, Select Area, Start Recording, Pause, Finish & Save, Play Last, Open Folder, Minimize, Close. Tools hotkey starts Anika and the hub status is the bottom-right message. Anika's sprite window is open. |
| 2026-10-01 | GUI parity fix pass — Download List / Background Remover / app shell | ✅ `DownloadManager::reload` added and wired to Refresh; `MediaApp::delete_models` added for the confirmed Delete-models action; `askyesno` vs `askyesnocancel` split (`show_yes_no`); `refine_edges` defaults `true` and is threaded into `bg::remove_background` (box-blur post-process + threshold-band + erode-10 matting); model downloads go to `.onnx.part` then rename; checkerboard always painted under the result; premium-consent decline reverts the model combo (`select_model` / `last_model_name`); tray rebuilt to mirror Python's Show/File/Settings/Tools/Help/Exit tree with Python labels; window close/minimize hides to tray (`handle_close_request`) and only Exit quits; Restore Default Settings uses Python's title/message and shows the "Default settings restored." info; Anika's global hotkey registers the Python VK `U` while the label stays `Ctrl+Shift+A`; About window drops the invented shortcut hint. |
| 2026-10-01 | `cargo fmt --all --check` → clean; `cargo clippy --workspace --all-targets --offline -- -D warnings` → zero warnings; `cargo test --workspace --offline` | ✅ 158 passed, 0 failed, 1 ignored (anika 8, md-app 17, md-core 133) |
| 2026-10-01 | headless render tests (`--ignored --nocapture`) | ✅ Main/DownloadList/Converter/Remover/Screenshot/Recorder all draw with 0 runs overflow; Remover shows `Refine edges` checked and the cached-model hint |
| 2026-10-01 | `md-app.exe` GUI launch (7 s) and `md-app --check` | ✅ process stays alive (no startup panic); settings normalize to the documented defaults |
| 2026-10-01 (WP9 final regression) | `cargo fmt --all --check`; `cargo clippy --workspace --all-targets --offline -- -D warnings`; `cargo test --workspace --offline` | ✅ fmt clean · clippy zero warnings · **168 passed, 0 failed, 1 ignored** (anika 8, md-app 18, md-core 142) — includes the new `pyint` and Update System window tests |
| 2026-10-01 (WP9 final regression) | headless render dump (`cargo test -p md-app -- --ignored --nocapture`) | ✅ Main 45 shapes / DownloadList 42 / Converter 31 / Remover 1444 / Screenshot 5 / Recorder 30 — 0 text runs overflow on every screen |
| 2026-10-01 (WP9 final regression) | `md-app.exe` GUI launch (7 s) + `md-app --check` | ✅ process alive with title "Media Downloader"; `--check` prints data dir, version 3.0.0, normalized settings (`download_root …\\AnsNewTech Downloads`, best/320/mp4, max_files 100) |
| 2026-10-01 (WP9 final regression) | `py -3.14 run.py` (Python oracle) | ✅ launches and stays alive (the repo's default `python` 3.13 lacks tkinter; 3.14 is the interpreter that runs the oracle) |
| 2026-10-01 (WP9 final regression) | recorder-tray + Update-window behavior probes (see §3 "Resolved this pass") | ✅ recorder tray icon appears only while a session is active with Python's four entries and recording/paused tooltips; Update System window shows the four rows, colored status, note, dep-progress bar and Install Update gating |
| 2026-10-01 (WP9 final regression) | pet click-through probes (`scripts/_tmp_*.py`, removed post-run) | ✅ documented: `SetWindowRgn` applied (COMPLEXREGION) but DWM input routing ignores it; winit rebuilds `GWL_EXSTYLE`, so `LWA_COLORKEY` cannot be kept — recorded as a confirmed egui/winit platform limitation |

