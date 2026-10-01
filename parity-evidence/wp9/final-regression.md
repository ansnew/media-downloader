# WP9 final regression evidence — 2026-10-01 (second audit pass)

## Scope

Closed the remaining `PARITY.md` §3 items and re-ran the full verification
suite. The Python tree (`src/`, `run.py`) was never modified.

## What changed this pass

| Area | Change | Files |
|---|---|---|
| Update System window | Rebuilt to Python `open_update_system` layout: Current/Latest/Runtime/Last check grid in a bordered card, colored status line, note line, dep-progress bar, Install Update / Check Again / Open Release / Close buttons | `rust/crates/md-app/src/main.rs` |
| Update event plumbing | `UpdateEvent::RefreshUi` (info/status/apply_enabled) mirrors `refresh_update_system_ui`; `SetStatus` mirrors `set_status_threadsafe`; `ShowError` mirrors `show_error_threadsafe` | `rust/crates/md-app/src/{app.rs,msg.rs}` |
| auto_apply | Help ▸ Check for Updates now passes `auto_apply=True` (Python `force_check_updates`); `should_apply = auto_apply || !user_initiated` honored | `rust/crates/md-app/src/app.rs` |
| Source-runtime updates | `check_and_apply_source_git_update` wired via `UpdateEvent::SourceApplied`; `is_packaged_runtime()` added to md-core | `rust/crates/md-core/src/{update.rs,paths.rs}`, `rust/crates/md-app/src/app.rs` |
| Open Release / Report Issue | `md_core::update::open_in_browser` (Python `webbrowser.open`) | `rust/crates/md-core/src/update.rs` |
| pyint | New `md-core::pyint::py_int` reproducing Python `int()` incl. PEP 515 `1_000`; used by both `sanitize_max_files` ports | `rust/crates/md-core/src/pyint.rs`, `settings.rs`, `ytdlp.rs`, `lib.rs` |
| Recorder tray icon | Dedicated `yscreenrecorder-session` icon while recording/paused with Show Controls / Pause-Resume / Finish & Save / Open Folder and Python's tooltip texts; 64×64 `_create_tray_image` reproduced per-pixel | `rust/crates/md-app/src/{app.rs,screens/recorder.rs}` |
| Playlist Detected | `askyesno("Playlist Detected", ...)` when the playlist box is unchecked and the URL matches Python's detection; No = first video only; removal log line reproduced | `rust/crates/md-app/src/screens/main.rs`, `rust/crates/md-app/src/app.rs` |
| Download Busy | `showinfo("Download Busy", "A direct download is already active…")` gate before site downloads | `rust/crates/md-app/src/screens/main.rs` |

## Investigated and documented as not reproducible (PARITY.md §3)

- Anika pet per-pixel click-through: `SetWindowRgn` COMPLEXREGION applied but
  DWM input routing ignores it; winit rebuilds `GWL_EXSTYLE` so
  `LWA_COLORKEY` cannot be kept, and egui's only passthrough primitive
  (`ViewportCommand::MousePassthrough`) is all-or-nothing. Probes run against
  a live pet window confirmed both findings.
- Anika Settings as a separate Toplevel: equivalent controls exist in the
  pet's Settings/Today/Workday panels on the same config keys; the hub action
  that opened the Python window is itself unreachable from the Python hub UI.

## Gate results

- `cargo fmt --all --check` — clean
- `cargo clippy --workspace --all-targets --offline -- -D warnings` — zero warnings
- `cargo test --workspace --offline` — **168 passed, 0 failed, 1 ignored**
  (anika 8 · md-app 18 · md-core 142)
- Headless render dump — Main 45 / DownloadList 42 / Converter 31 /
  Remover 1444 / Screenshot 5 / Recorder 30 shapes, 0 overflow runs
- `md-app.exe` GUI launch — alive after 7 s, window title "Media Downloader";
  `md-app --check` prints version 3.0.0 and normalized settings
- `py -3.14 run.py` — Python oracle launches and stays alive
  (the environment's default Python 3.13 lacks tkinter; 3.14 runs the oracle)

## Oracle rule compliance

`git status` confirms no modifications under `src/` or to `run.py`; all edits
are in `rust/`, `PARITY.md`, and this evidence folder.
