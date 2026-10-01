# Media Downloader — project notes

## What this project is
A Windows/Linux desktop app (downloads, converter, BG remover, screenshot,
recorder, Anika assistant). It is mid-migration from Python (`src/`, `run.py`)
to Rust (`rust/crates/{md-core,md-app,anika}`). The migration plan lives in
`plan.md`; live status + deviations live in `PARITY.md`.

## Hard rules (from plan.md)
- The Python app under `src/` + `run.py` is the **oracle** — never edit, rename,
  or delete it during migration. Cutover needs owner sign-off.
- Where Rust differs from Python, **Python wins**.
- No feature invention; no silent feature drops (record deviations in `PARITY.md`).
- `md-core` must never depend on egui/eframe.
- Settings written by Python must load unchanged in Rust and vice-versa
  (`%LOCALAPPDATA%\Media Downloader`).

## Build / test commands (see skill `media-downloader-rust-build`)
```bash
# Test + run loop — MUST use a local-disk target dir (Y: cannot execute binaries)
CARGO_TARGET_DIR=C:/md-target cargo test --workspace
CARGO_TARGET_DIR=C:/md-target cargo clippy --workspace --all-targets -- -D warnings
cargo fmt --all --check
cargo build --workspace          # default target (rust/target) is fine for building
```
If `cargo test`/`cargo run` fails with `0xc0000020`, run
`powershell -File scripts/fix-ort-runtime.ps1 -TargetDir C:\md-target`.

## Conventions
- External tools: bundled `yt-dlp` (downloads) and FFmpeg (conversion/recording),
  loaded from `rust/resources/bin` in dev and beside the exe in release.
- BG remover uses the same rembg ONNX models (`u2net` default); premium models
  download only after explicit consent.
- Settings defaults: `download_root=~/Downloads/AnsNewTech Downloads`,
  `video_quality=best`, `audio_quality=320`, `format=mp4`, `max_files="100"`.
- QA: no screenshot-based verification. Use code review + `cargo test` + short
  headless runs (`md-app --check`, `--dump-settings <path>`, `--check-url <url>`).
