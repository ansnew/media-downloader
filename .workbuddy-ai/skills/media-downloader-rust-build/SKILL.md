---
name: media-downloader-rust-build
description: Build, test, and verify the Media Downloader Rust workspace (md-core / md-app / anika) during the Python→Rust migration. Use whenever a task touches rust/crates/**, plan.md, or PARITY.md in this repo — covers the Y:-drive execution limitation, the zero-byte DirectML.dll loader failure, the exact gate commands, and the QA helpers.
agent_created: true
---

# Media Downloader — Rust build & verification

Workspace: `rust/crates/{md-core,md-app,anika}` (edition 2021, egui/eframe 0.31).
`.cargo/config.toml` pins `target-dir = "rust/target"`, which lives on the `Y:` drive.

## The two traps (read before running anything)

### 1. `Y:` cannot execute binaries
Any exe run from `Y:\...` fails immediately with exit code `0xc0000020`
(STATUS_INVALID_IMAGE_FORMAT). `cargo build` works fine there; `cargo test` and
`cargo run` do not.

**Fix:** always point the target dir at a local disk for test/run:
```bash
CARGO_TARGET_DIR=C:/md-target cargo test --workspace
```

### 2. Zero-byte `DirectML.dll` breaks the loader
`ort-sys` (features `download-binaries` + `copy-dylibs`) writes `DirectML.dll`
into `debug/` and `debug/deps/`. On this machine that copy sometimes lands as a
**0-byte file**, and because the statically-linked onnxruntime imports DirectML,
every exe in that folder then fails to start.

**Fix:**
```bash
powershell -File scripts/fix-ort-runtime.ps1 -TargetDir C:\md-target
```
(It copies the real ~18 MB DLL from
`%LOCALAPPDATA%\ort.pyke.io\dfbin\x86_64-pc-windows-msvc\*\DirectML.dll`.)
Re-run it after any `cargo build` that recreates the file.

## Gate commands (run all four before claiming done)
```bash
cargo fmt --all --check
CARGO_TARGET_DIR=C:/md-target cargo clippy --workspace --all-targets -- -D warnings
CARGO_TARGET_DIR=C:/md-target cargo test --workspace
cargo build --workspace
```

## QA helpers (no screenshots — text only)
```bash
CARGO_TARGET_DIR=C:/md-target cargo run -p md-app -- --check
CARGO_TARGET_DIR=C:/md-target cargo run -p md-app -- --dump-settings <settings.json>
CARGO_TARGET_DIR=C:/md-target cargo run -p md-app -- --check-url <url>
```
Cross-language settings round-trip:
`python parity-evidence/wp1/settings_roundtrip.py`

## Rules
- `src/` and `run.py` are the read-only Python oracle. Never modify them.
- Python behavior wins over the Rust skeleton. Record every deviation in `PARITY.md`.
- `md-core` must not depend on egui/eframe.
- GUI runtime verification needs an interactive desktop; use a short
  `timeout 6 ./md-app.exe` smoke run (exit 124 = healthy) instead of screenshots.

## UI verification without screenshots
`md-app/src/main.rs` has a `render_tests` module that runs each screen headlessly
(`egui::Context::run`) and inspects the produced shapes:
- `main_window_matches_python_layout` — asserts the Python labels are drawn.
- `every_screen_draws_text_without_overflow` — fails if any text lands past the
  window width.
- `cargo test -p md-app dump_screens -- --ignored --nocapture` prints every text
  run per screen plus any overflowing rects. Use this instead of a screenshot.

## egui 0.31 layout gotchas (all three caused real bugs here)
1. **`available_width()` is unbounded inside a vertical `ScrollArea`.** Any widget
   sized from it stretches the page past the window. Capture the panel width
   before the ScrollArea (`MediaApp::content_width`) and size from that.
2. **`Layout::right_to_left` inside a vertical `ScrollArea` lays items out from the
   cursor, not the right edge**, pushing them off-screen — nesting it inside
   `ui.horizontal`, or using `allocate_ui_with_layout`, does not help. Place those
   items inline with a separator instead.
3. **egui culls shapes outside the viewport.** A headless render test only sees
   content that fits, so render at a tall virtual size (e.g. `1000 x 1800`) when
   asserting that a scrollable page draws all of its labels.

## Design system
`md-app/src/theme.rs` is the single source of visual truth — palette, metrics and
a widget kit (`primary_button`, `card`, `section_card`, `badge`, `progress`,
`load_logo`, `window_icon`). New UI should use it rather than raw `egui::Button`
or hand-picked colors. `apply()` runs every frame so a desktop theme change can
never wash out the colors.
Anika keeps its own rendering: its pet window is transparent and undecorated, so
installing a global egui style there would make it opaque.

## Sandbox notes
- **`reg.exe` is blacklisted** by the agent sandbox. `md-core/src/autostart.rs`
  uses the Win32 registry API (`windows-sys`, feature `Win32_System_Registry`)
  instead of shelling out.
- Don't use PowerShell `Add-Type` (blocked) or launch GUI processes from
  PowerShell; use the Bash tool for that.

