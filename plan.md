# Media Downloader — Full Python → Rust Migration Plan

**Version:** 1.0 · **Date:** 2026-10-01 · **Status:** Ready for execution by AI agents

---

## 0. Mission and ground rules

### 0.1 Mission
Replace the entire Python application (`run.py` + `src/desktop_tools/`, ~913 KB / 65 files) with the existing Rust workspace (`rust/crates/`), so that after migration **every user-facing behavior of the shipped app is preserved**, and Python is no longer needed to build, run, or release the app.

### 0.2 Decisions already made by the owner (do not revisit)
1. **GUI strategy:** Continue the existing **egui** port (`rust/crates/md-app`) to **full behavioral parity** with the Python tkinter/customtkinter app. Widgets do not have to be pixel-identical (they already differ in the current Rust window); **layouts, controls, options, flows, defaults, and results must match 1:1**.
2. **Scope:** **Shipped app features only** — GUI, downloads, converter, BG remover, screenshot, recorder, Anika, settings paths, update flow, hotkeys, tray. The Python *build/packaging* scripts (`app/build_tools/`) and the `tools/*_checks.py` self-test scripts are **out of scope** for the port (they may remain in the repo as reference).

### 0.3 Iron rules for every agent (violating any of these fails the task)
- **No feature invention.** If the Python app does not do it, the Rust app must not do it. If the Python app does it, the Rust app must do it (or the gap must be recorded in `PARITY.md` with a reason).
- **Behavior comes from Python source, not from the current Rust skeleton.** Where `md-app`/`md-core` already behave differently from Python, **Python wins** and the Rust code is corrected.
- **Read before porting.** For every Python module listed in a work package, read it fully (in chunks) and write a behavior contract into `PARITY.md` *before* writing Rust.
- **Never break the running Python app.** Do not edit, rename, or delete anything under `src/` or `run.py` during migration. The Python app is the live oracle for side-by-side comparison.
- **Settings compatibility.** Users must be able to run the Rust app against the same `%LOCALAPPDATA%\Media Downloader` (Linux: user data dir of same name) state the Python app created: same file names, same JSON/TXT keys, same defaults, same migration/normalization behavior. A settings file written by Python must load unchanged in Rust, and vice versa.
- **External tools unchanged.** Downloads still go through bundled **yt-dlp**; conversion/recording through bundled **FFmpeg**; BG removal through the same **ONNX models** (`u2net` default). The Rust app must spawn these with equivalent command lines and read the same resource layout (`rust/resources/bin` in dev; beside `md-app.exe` in release; see `README.md`).
- **One PR-sized unit per work package stage**, `cargo fmt` + `cargo clippy -- -D warnings` clean, `cargo build` green before commit.
- **Every deviation or open question is recorded in `PARITY.md`** under "Deviations" — never silently dropped.

### 0.4 Definition of parity (used in every acceptance test)
A feature is at parity when, for the same inputs and same settings/files on disk, the Rust app produces: (a) the same user-visible flow (dialogs, prompts, ordering of steps), (b) the same outputs (files created, their names/locations/format), (c) the same persisted state changes, (d) the same error handling (message shown, action offered), within reasonable rendering differences of egui vs tkinter.

### 0.5 Working method for every work package
1. **Contract:** Read the Python source; write the behavior contract (inputs → outputs, states, edge cases, exact strings used in the UI, exact file/key names) into `PARITY.md`.
2. **Port:** Implement in the crate(s) named by the work package. Prefer extending `md-core` (pure logic, no GUI) and keep `md-app`/`anika` GUI-only.
3. **Verify:** Run the Python app and the Rust app side by side (`python run.py` vs `cargo run -p md-app`); execute the acceptance checklist from the work package against both; record evidence (screenshots + notes) in `parity-evidence/`.
4. **Record:** Tick the item in `PARITY.md` or file a deviation with reason.

---

## 1. Current state (verified 2026-10-01)

### 1.1 Python side (the oracle — do not modify)
| Area | Files (under `src/desktop_tools/`) | Size / surface |
|---|---|---|
| Main downloader GUI + logic | `app/media_download.py` | 5,866 lines, 2 classes, 264 functions — settings, URL validation dialog, update system UI, FFmpeg management, yt-dlp orchestration, download queue UI |
| Background remover | `app/ui/background_remover_app.py` | 2,051 lines, 2 classes — ONNX models, premium model download consent |
| Screen recorder | `app/ui/yscreenrecorder_app.py` | 1,991 lines, 1 class — region recorder, pause/finish shortcuts |
| Screenshot | `app/ui/screenshot_app.py` | 1,129 lines — region capture, save/copy |
| Converter | `app/ui/converter_app.py` | 663 lines — remux/re-encode |
| Anika launcher/settings | `app/ui/anika_app.py`, `app/ui/anika_settings_app.py`, `app/services/anika_config.py` | 681 lines |
| Hub glue | `app/hub/tool_actions.py`, `app/hub/tool_lifecycle.py`, `app/ui/entrypoints.py`, `app/app_windowing.py`, `app/platform/hotkeys.py`, `app/config/runtime_flags.py` | ~540 lines |
| Shared services | `shared/ffmpeg.py` (508), `shared/direct_download.py` (412), `shared/direct_download_manager.py` (432), `shared/resources.py` (395), `shared/capture_support.py` (284), `shared/dependency_progress.py` (245), `shared/user_data_paths.py` (115) | ~2,390 lines |
| Anika (desktop pet/assistant) | `anika/app/pet.py` (2,014), `anika/app/gui.py` (1,064), `anika/app/config.py` (911), `anika/app/particles.py` (410), `anika/app/assets.py` (119), `anika/app/edge_hide.py` (96), `anika/app/window_icon.py` (167), `anika/app/window_detector.py` (128), `anika/app/tray.py` (128), `anika/app/hotkey.py` (28), `anika/app/menu_actions.py` (71), `anika/app/ui_theme.py` (125), `anika/main.py` (55) | ~5,280 lines |
| Launcher | `run.py`, `tools/media_downloader/main.py`, `tools/media_downloader/launchers.py` | small |
| Dev-only (out of scope) | `app/build_tools/*`, `tools/*_checks.py`, `scripts/` | keep as reference |

### 1.2 Rust side (the target — extend, do not trust as-is)
| Crate | Files | Status |
|---|---|---|
| `md-core` | `flags.rs`, `paths.rs`, `url_policy.rs`, `ytdlp.rs`, `direct.rs`, `ffmpeg.rs`, `converter.rs`, `bg.rs` (ONNX via `ort`), `recorder.rs`, `update.rs`, `anika.rs` | Core services exist but are compact (~94 KB total) vs Python (~8,000 lines of logic). Expect large gaps in settings, yt-dlp options, queue management, update system. |
| `md-app` | `main.rs` (42 KB) | egui window with Hub / Downloads / Converter / Remover / Screenshot / Recorder screens, tray, hotkeys, update check. UI flows are simplified vs Python. |
| `anika` | `main.rs` (12 KB) | Minimal assistant; Python Anika is ~5,300 lines (pet, particles, edge-hide, window detection, tray, config). Largest gap in the project. |

Workspace: `Cargo.toml` (members `md-core`, `md-app`, `anika`, edition 2021). Toolchain per crates: `eframe/egui 0.31`, `ort 2.0.0-rc.10`, `image 0.25`, `xcap 0.4`, `arboard`, `rfd`, `tray-icon`, `global-hotkey`, `reqwest` (blocking, rustls), `serde/serde_json`, `zip`, `md-5`, `sha2`, `uuid`, `ndarray`, `windows-sys`.

### 1.3 Known parity gaps (from inventory — refine per work package)
- Main downloader: URL validation dialog, YouTube fallbacks (`try_extract_info_with_youtube_fallbacks`, bot/login error detection, JS runtimes, browser cookie sources), playlist handling (`strip_youtube_playlist_context`), download queue limits (`sanitize_max_files`), output-dir display/choose-folder, auto-start toggle, profile avatar, error dialog, loading overlay, update-system window with apply, debug report copy — Rust has little or none of this.
- Direct downloads: pause/resume queue manager with per-file state — Python `shared/direct_download_manager.py` (432 lines) vs Rust `direct.rs` (~28 KB, likely simpler; compare and align).
- Recorder: pause/resume/finish shortcut flow (`Ctrl+Shift+P` / `Ctrl+Shift+S`), region recording details.
- Anika: pet window, particles, edge-hide, window detection, tray, config persistence, break reminders, today tasks, workday timer — Rust `anika` is a stub.
- FFmpeg management: managed download, version line, winget install help, custom ffmpeg/ffprobe paths settings.
- Global exception handler + debug log files (`debug_print`, `debug_log`, `ffmpeg_log`, `setup_debugging`) — decide equivalent logging (see WP1).

---

## 2. Target architecture

```
rust/
  crates/
    md-core/            # all non-GUI logic (no egui dependency)
      settings.rs       # WP1: app settings load/save/normalize (from media_download.py)
      paths.rs          # WP1: user data paths (shared/user_data_paths.py)  [exists, align]
      flags.rs          # WP1: app_flags.json / runtime flags                [exists, align]
      ffmpeg.rs         # WP2: ffmpeg discovery/managed download/paths       [exists, extend]
      ytdlp.rs          # WP2: yt-dlp orchestration, options, fallbacks      [exists, extend]
      direct.rs         # WP2: direct download queue manager                 [exists, align]
      converter.rs      # WP3                                                [exists, align]
      bg.rs             # WP4                                                [exists, align]
      capture.rs        # WP5: screenshot support (shared/capture_support.py)
      recorder.rs       # WP6                                                [exists, align]
      update.rs         # WP7: release check/apply for app+ffmpeg+yt-dlp     [exists, extend]
      logging.rs        # WP1: debug log equivalents
    md-app/             # egui GUI; one module per screen
      main.rs           # app shell, tray, hotkeys, screen router            [exists, extend]
      screens/hub.rs, downloads.rs, converter.rs, remover.rs, screenshot.rs, recorder.rs
      widgets/dialog.rs # modal equivalents of messagebox/filedialog/simpledialog
    anika/              # WP8: full Anika parity
      main.rs, config.rs, pet.rs, particles.rs, edge_hide.rs, window_detector.rs,
      tray.rs, hotkey.rs, assets.rs, theme.rs
  packaging/            # existing (release builds keep working)
```

Rules: `md-core` must not depend on egui/eframe. GUI crates only orchestrate and render. All behavior lives in md-core so `anika` and `md-app` can share it.

---

## 3. Work packages (execute in order; each ends with acceptance evidence)

### WP0 — Baseline and parity infrastructure
**Goal:** Make verification possible before any porting.
1. Create `PARITY.md` (contract + status + deviations log) and `parity-evidence/` directory.
2. Verify both apps currently build/run: `python run.py` and `cargo run -p md-app` (fetch tools first: `powershell -File rust\packaging\fetch-tools.ps1` if `rust/resources/bin` is empty).
3. Capture baseline screenshots of every Python screen: Hub, Downloads (site + direct tabs), Converter, BG Remover (incl. premium model consent), Screenshot overlay, Recorder, Anika window + pet + settings window, error dialog, update window.
4. Record current settings directory contents (`%LOCALAPPDATA%\Media Downloader`) — file list + JSON key names — as the compatibility contract for WP1.

**Accept:** `PARITY.md` exists with per-module contract stubs; evidence screenshots saved; both apps run.

### WP1 — Settings, paths, flags, logging (foundation)
**Python sources to read fully:** `app/media_download.py` lines ~131–545 (`default_app_settings`, `normalize_bool`, `sanitize_max_files`, `normalize_download_root`, `load_app_settings`, `collect_app_settings`, `save_app_settings`, `apply_download_root`), `shared/user_data_paths.py`, `app/config/runtime_flags.py`, `app/platform/hotkeys.py`, `shared/resources.py`, `app/media_download.py` `setup_debugging`/`debug_print`/`debug_log`/`ffmpeg_log`.
**Port to:** `md-core/src/settings.rs`, `paths.rs` (align), `flags.rs` (align), `logging.rs`.
**Contract highlights to preserve:**
- Settings file location and name identical to Python; every key, default, and normalization rule (bool coercion, max-files clamping, download-root fallback) identical.
- `app_flags.json` semantics (blocked domains, shortcut overrides) identical; blocked-domain matching (`normalize_domain_name`, `_get_disabled_domain_match`, `get_blocked_domain`) byte-for-byte logic in `url_policy.rs`.
- Auto-start toggle state check/toggle behavior (`is_auto_start_enabled`, `toggle_auto_start`).
- Logging: reproduce debug log file paths and what gets logged (app, ffmpeg, errors) using a simple file logger; keep the global-exception-handler behavior (log then continue/exit like Python).
**Accept:**
- Start Rust app against a settings dir created by Python → all values load correctly; change a setting in Rust → Python app reads the same value back.
- Blocked domain list rejects/permits the same URLs in both apps (test with a URL from `app_flags.json`).
- `cargo test -p md-core` covers normalization + blocked-domain matching.

### WP2 — Download engine (site + direct queue) — largest core package
**Python sources:** `app/media_download.py` yt-dlp sections (`create_progress_hook`/`progress_hook`, `is_youtube_url`, `strip_youtube_playlist_context`, `get_available_ytdlp_js_runtimes`, `get_available_browser_cookie_sources`, `is_youtube_bot_or_login_error`, `try_extract_info_with_youtube_fallbacks`, `check_internet_connection`, `open_path_in_file_manager`, `focus_url_entry`/URL dialog family: `show_url_validation_dialog`, `paste_clipboard_into_url_entry`, `validate_main_download_url`), `shared/ffmpeg.py` (progress percent parsing, managed download, custom paths, winget help), `shared/direct_download.py` + `shared/direct_download_manager.py` (queue, pause/resume, retries, per-file state).
**Port to:** `md-core/src/ytdlp.rs`, `direct.rs`, `ffmpeg.rs`; GUI wiring in `md-app/screens/downloads.rs`.
**Contract highlights:**
- Identical yt-dlp CLI construction: format/quality mapping, audio-only, output template, cookie source option, playlist handling, extra Python-fallback retries (JS runtime detection, browser cookies) with the same trigger conditions (bot/login error strings).
- Progress parsing: same percent/message extraction from yt-dlp and ffmpeg output lines (`parse_progress_percent`).
- Direct queue: same states (queued/downloading/paused/done/failed), pause+resume (HTTP Range), retry, max-files limit, file naming/collision behavior, download root resolution.
- Error surfacing: same user-visible messages and dialog structure as Python (port text verbatim).
**Accept:**
- Same URL → same chosen format label and file output path in both apps (site download).
- Kill network mid-download → both show equivalent failure and recovery; pause/resume a large direct download in Rust produces a byte-identical file to Python's.
- A YouTube bot-error simulation path logs and falls back exactly like Python (unit test with canned error text).

### WP3 — Converter
**Python sources:** `app/ui/converter_app.py` (663 lines), `shared/ffmpeg.py` (remux/re-encode command building), `shared/dependency_progress.py` (dependency progress window during first-run installs).
**Port to:** `md-core/src/converter.rs`, `md-app/screens/converter.rs`.
**Contract highlights:** identical operation list (remux vs re-encode combos), same output naming, same progress reporting, same cancel behavior, same ffmpeg missing/dependency-download UX (`show_loading`/`hide_loading` equivalent as an egui modal).
**Accept:** same input file + settings → same output container/codec choice and file name in both apps; cancel works at same points.

### WP4 — Background remover
**Python sources:** `app/ui/background_remover_app.py` (2,051 lines).
**Port to:** `md-core/src/bg.rs` (align), `md-app/screens/remover.rs`.
**Contract highlights:** same model set (`u2net` default), same premium model download-with-consent flow and file layout, same post-processing (threshold/matting options if present in Python — check file), same output naming (transparent PNG), same image previews.
**Accept:** same input image + model → same output dimensions and visually equivalent alpha result; premium model never downloads without consent in Rust.

### WP5 — Screenshot
**Python sources:** `app/ui/screenshot_app.py` (1,129 lines), `shared/capture_support.py`.
**Port to:** `md-core/src/capture.rs`, `md-app/screens/screenshot.rs`.
**Contract highlights:** overlay region selection behavior (crosshair, drag, adjust), save-to-PNG with `unique_png` naming, copy-to-clipboard, shortcut `Ctrl+Shift+Y` triggers from anywhere, window exclusion from capture (`exclude_from_capture`).
**Accept:** identical save naming sequence; clipboard image equality; hotkey works when app unfocused.

### WP6 — Screen recorder
**Python sources:** `app/ui/yscreenrecorder_app.py` (1,991 lines), plus `run.py` shortcut contract (`Ctrl+Shift+P` pause/resume, `Ctrl+Shift+S` finish).
**Port to:** `md-core/src/recorder.rs`, `md-app/screens/recorder.rs`.
**Contract highlights:** region selection, ffmpeg capture backend and flags, pause/resume implementation, output file naming, tray/status indications, shortcut handling while recording (also when window hidden).
**Accept:** record → pause → resume → finish in Rust produces a playable file with same naming scheme; shortcuts work when window is hidden.

### WP7 — Hub GUI, dialogs, update system, packaging touchpoints
**Python sources:** `app/media_download.py` UI sections (main window layout, hub, settings widgets, update system: `open_update_system`, `refresh_update_system_ui`, `get_preferred_update_asset`, `get_runtime_update_mode`, `get_update_headers`, `debug_update_check`; error dialog `show_error_dialog`; loading overlay), `app/hub/tool_actions.py`, `app/hub/tool_lifecycle.py`, `app/ui/entrypoints.py`, `app/app_windowing.py`.
**Port to:** `md-app` screens + `md-core/src/update.rs` (align).
**Contract highlights:**
- Hub: same tool buttons/labels/shortcuts as Python main window (`Ctrl+Shift+V/B/Y/R/A`).
- Modal dialogs in egui for: URL validation, generic error (title/summary/details/suggestion + copy), loading overlay, simple inputs (file dialogs via `rfd`).
- Update system: check app release + FFmpeg build + yt-dlp release; apply only newer assets; same header strings and asset selection rules as Python; last-check label behavior.
- Tray menu parity (open tools, quit) — compare `shared/resources.py` and Python tray usage with current Rust tray.
**Accept:** walk every Python menu/dialog/flow in both apps; document any remaining visual-only difference in `PARITY.md` as accepted or fix it.

### WP8 — Anika (full port; biggest single-module gap)
**Python sources:** all of `anika/` (~5,300 lines): `config.py` (911), `pet.py` (2,014), `gui.py` (1,064), `particles.py` (410), `edge_hide.py`, `window_detector.py`, `tray.py`, `hotkey.py`, `menu_actions.py`, `assets.py`, `ui_theme.py`, `main.py`; plus launcher glue `app/services/anika_config.py`, `app/ui/anika_app.py`, `app/ui/anika_settings_app.py`, `shared/dependency_progress.py` (Anika dependency install UX).
**Port to:** `rust/crates/anika/` (new modules listed in §2) + `md-core/src/anika.rs` (align).
**Contract highlights:**
- Config: same file(s), keys, defaults, and migration behavior (`anika/app/config.py` + `app/services/anika_config.py`).
- Features: break reminders, today tasks, workday timer — same schedules, notifications, and UI controls.
- Pet window: transparency, always-on-top, edge hide, click-through where Python has it; particle effects (egui: use a transparent viewport + custom painting; if a Python effect cannot be replicated in egui, record as deviation — do not drop the feature).
- Window detector (detect fullscreen/focused app to suppress reminders), tray, `Ctrl+Shift+A` hotkey launch, assets loading.
- Settings window launched from the main app (`anika_settings_app.py`).
**Accept:** side-by-side: same reminder at same interval; tasks added/edited/deleted identically and persisted to the same config file; workday timer state machine transitions match Python for a scripted day; pet shows/hides/edges the same.

### WP9 — Integration, Linux, and cutover
1. Full regression: execute all acceptance checklists (WP1–WP8) once more, record in `PARITY.md`.
2. Linux check: `cargo run -p md-app` on Linux paths (user data dir, xcap capture, ffmpeg) matches Python Linux behavior (`linux_appimage` runtime expectations in `tools/appimage_checks.py` are the reference for data layout).
3. Performance sanity: startup time and memory of `md-app` ≤ Python app (rough check, record numbers).
4. Cutover prep (requires owner confirmation before touching `src/`): update `README.md` (remove `python run.py` as the primary path), decide `run.py` fate with owner, keep Python sources archived as reference.
**Accept:** `PARITY.md` shows zero unresolved deviations; README updated; owner sign-off.

---

## 4. Suggested execution order and sizing

| Order | Package | Depends on | Rough size |
|---|---|---|---|
| 1 | WP0 baseline | — | S |
| 2 | WP1 settings/paths/flags/logging | WP0 | M |
| 3 | WP2 downloads | WP1 | XL (split: 2a yt-dlp site flow, 2b direct queue, 2c dialogs/UX wiring) |
| 4 | WP3 converter | WP1 | S |
| 5 | WP4 bg remover | WP1 | M |
| 6 | WP5 screenshot | WP1 | S |
| 7 | WP6 recorder | WP1 | M |
| 8 | WP7 hub/dialogs/update | WP1 (screens after their feature WP) | M–L |
| 9 | WP8 Anika | WP1 (can start in parallel after WP1; GUI after WP7 dialog widgets) | XL (split: 8a config+features, 8b pet/particles/edge-hide, 8c settings window+integration) |
| 10 | WP9 integration/cutover | all | M |

Multiple agents can work in parallel after WP1: one on WP2, one on WP8a, one on WP3–WP6 sequentially. Never two agents editing the same file simultaneously; `md-app/src/main.rs` should be split into screen modules early (first task of WP7) to reduce conflicts.

---

## 5. Verification and safety net

- **Oracle rule:** any behavior question → read the Python source; if still ambiguous, run the Python app and observe.
- **Tests:** unit tests in `md-core` for every pure function ported (normalization, URL policy, progress parsing, format mapping, config migration). Integration smoke per WP via the acceptance checklist.
- **Command gates per commit:** `cargo fmt --all --check`, `cargo clippy --workspace -- -D warnings`, `cargo test --workspace`, `cargo build --workspace`.
- **Settings round-trip test** (automated where possible): load a fixture settings dir (copy of a real one) in Rust, assert equality of parsed values against Python's parsed output.
- **Evidence:** `parity-evidence/<wp>/<test>.md` with screenshots/notes; `PARITY.md` status table updated after every stage.

## 6. Risk register

| Risk | Mitigation |
|---|---|
| egui cannot reproduce a tkinter/customtkinter behavior (transparent pet, tray tooltips, window shapes) | WP8b: use eframe viewports with transparency; if impossible, record deviation in `PARITY.md` and propose the closest equivalent — never silently drop |
| yt-dlp output/flag drift between apps | Construct CLI from one shared function; unit-test against recorded command lines from Python runs |
| Settings corruption during cross-app testing | Test against copies of the settings dir; never point both apps at the same dir simultaneously mid-test |
| ONNX runtime (`ort`) behavior differences | Keep the exact model files and preprocessing from Python (`bg_remover_checks.py` documents expected artifacts); compare output images pixel-wise with tolerance |
| Scope creep into build/packaging | Out of scope per owner decision; only keep `rust/packaging` working (it already targets the Rust exe) |
| Hidden Python behaviors (defaults, timing, retry counts) | The contract-first workflow: every module gets read fully and documented before porting |

## 7. Open questions for the owner (answer before WP9 cutover)
1. After full parity: delete `src/` + `run.py`, or keep archived?
2. Version numbering: keep workspace version `3.0.0` in lockstep with the Python app's last version?
3. Any preference for logging verbosity in release builds (Python logs debug files — keep same files/levels?)
