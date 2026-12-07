# Media Downloader

Desktop suite by **ANSNEW TECH.** for downloading video and audio, managing direct downloads (IDM-style), converting video/audio/images, merging images & PDFs, recovering deleted files, extracting screen text via OCR, taking annotated & scrolling screenshots, recording the screen, and looking up word meanings & phonetics anywhere with **LingoLearn**. Includes **Anika**, an optional desktop assistant for break reminders, daily tasks, a workday timer, and playful modes.

<img width="883" height="896" alt="Screenshot 2026-11-29 151448" src="https://github.com/user-attachments/assets/4ad182c0-4768-40de-8823-46b34ae1d95c" />

Free, MIT licensed, no account. **Version 4.2.6**. Windows and Linux.

Site downloads use **yt-dlp**. Conversion and recording use **FFmpeg**. Image conversion and anti-aliased screenshot annotation use **Pillow**. PDF merging uses **pypdf**. Screen OCR uses **Tesseract OCR** or **Windows Built-in OCR**. LingoLearn speech uses **Windows SAPI TTS**.

## Tools

| Tool | What it does |
|---|---|
| Downloads & Download Manager | Video or audio from public links, plus an IDM-style **Download Manager** with a crisp icon toolbar, collapsible **Categories** tree (`Compressed`, `Documents`, `Music`, `Programs`, `Video`, `Images`, `Unfinished`, `Finished`, `Queues`), search filter, batch URLs, pause/resume queue, dedicated **Download Manager Options**, and automatic IDM-style **Add Direct Download** prompts when copying direct media/audio/file links |
| Video Converter | Remux or re-encode video files with FFmpeg |
| Audio Converter | Batch-convert audio or video into MP3, M4A, FLAC, WAV, OGG, OPUS, WMA, or AIFF. "Same as source" stream-copies when the codec matches |
| Image Converter | Batch-convert images to PNG, JPG, WEBP, GIF, BMP, TIFF, ICO, or AVIF — and convert video clips into palette-quality GIFs |
| Data Recovery | Read-only drive scanner with Quick Scan (Recycle Bin), Deep NTFS `$MFT` deleted-file recovery (with 512-byte header & SSD TRIM verification), and Raw Signature Carving for USB/FAT32/exFAT drives. Prompts Windows UAC **only** for Data Recovery |
| Migrate PDF | Combine any mix of images and PDFs into a single PDF with auto-numbered serial badges (`#1`, `#2`, …), inline thumbnail previews, drag-to-reorder rows, and selectable page sizing |
| Screen OCR | YScreenshot-style region selector that extracts text via **Tesseract OCR** (when installed) or **Windows Built-in OCR** out-of-the-box into an editable GUI with Copy & Save `.txt` |
| YScreenshot | Capture a region with 8-handle drag-to-resize and drag-to-move selection, a unified 2-row smart-placed annotation dock (Pen, Highlighter, Line, Arrow, Box, Circle, Triangle, Text, Move, Eraser), 3× anti-aliased rendering, `⇕ Scroll` long-screenshot stitching, Copy/Save auto-close, and zero app windows in captures |
| YScreenRecorder | Record a screen region or full screen with pause/resume segments and global hotkeys. Automatically closes the overlay and opens the saved video folder (with the MP4 highlighted) when finished. App windows never appear in recordings |
| Anika | Desktop companion with break reminders, Today tasks, Workday timer, edge-peeking hide-and-seek, 6-frame physical walk motion with footstep puffs, dynamic multi-frame dance support, and custom sprite auto-discovery |
| LingoLearn | Background **Ctrl + Select Text** (or **Select Text + Ctrl**) Lens popup that works in any app — shows IPA phonetics, translated meaning, English definitions, instant Windows SAPI pronunciation, and a one-click **Google Translate** button. Clicking **Tools → LingoLearn** opens TTS voice, speed, volume, target language, and trigger key (`Ctrl` / `Alt` / `Shift`) settings; toggleable ON/OFF in **Settings → Preferences...** |

## Run

```powershell
python run.py
```

Install the runtime packages from `src/desktop_tools/app/requirements.txt` first if they are missing. `yt-dlp` and `FFmpeg` are found through installed tools, `PATH`, or copies the app manages under your user data folder.

Settings stay in `%LOCALAPPDATA%\Media Downloader` (on Linux, the user data directory of the same name). Default flags such as blocked domains and shortcuts live in `app_flags.json`. Clipboard monitoring retains only the single most recently copied link (with SHA-256 fingerprinting so large copied text is never held in RAM).

## Shortcuts

All tool shortcuts can be customized in **Tools → Shortcut Settings...** (with live key-combo recording and per-tool Clear / Reset Defaults).

| Default Shortcut | Action |
|---|---|
| `Ctrl+Shift+V` | Video Converter |
| `Ctrl+Shift+M` | Audio Converter |
| `Ctrl+Shift+I` | Image Converter |
| `Ctrl+Shift+D` | Data Recovery |
| `Ctrl+Shift+G` | Migrate PDF |
| `Ctrl+Shift+O` | Screen OCR |
| `Ctrl+Shift+Y` | YScreenshot |
| `Ctrl+Shift+R` | YScreenRecorder |
| `Ctrl+Shift+A` | Anika |
| `Ctrl+Shift+L` | LingoLearn (lookup selected text or open settings) |
| `Ctrl + Select` / `Select + Ctrl` | LingoLearn instant phonetics & meaning Lens popup |
| `Ctrl+Shift+P` | Pause or resume recording |
| `Ctrl+Shift+S` | Finish recording |
| `Ctrl+,` | Preferences |

## Updates & Security

**Help → Check for Updates** checks for a newer app release, FFmpeg build, and yt-dlp release.

- **Microsoft Store (MSIX) builds** receive app updates through Microsoft Store; the in-app NSIS installer updater is automatically disabled in MSIX packages.
- **yt-dlp updates** (`Settings → Preferences... → Auto-update yt-dlp in background`) verify the downloaded PyPI wheel against its published **SHA-256** digest and **fail closed** if no digest is provided. Every update is smoke-tested before activation and rolled back automatically on failure.
- **FFmpeg downloads** ask for consent on first launch (`Download Now (~100 MB)` / `Locate Existing` / `Later`), verify every mirror (`BtbN/FFmpeg-Builds` and `www.gyan.dev`) against its published **SHA-256** checksum (plus exact `Content-Length`) before extraction, and **fail closed** if a checksum is missing or mismatched.
- **URL & redirect guard** validates schemes (`http`/`https`), hostnames, and resolved public IP addresses upfront and on every redirect hop for both direct downloads and URL previews, blocking loopback, private, and link-local targets.

## Supported Platforms & Builds

| Platform / Build | Status | Notes |
|---|---|---|
| Windows 10/11 x64 — NSIS Installer (`.exe`) | Native (Full) | Full suite including in-app NSIS updates, Windows UAC elevation for NTFS `$MFT` Deep Scan in Data Recovery, Windows Built-in OCR, and SAPI TTS |
| Windows 10/11 x64 — Microsoft Store (`.msix`) | Native (Sandboxed) | Updates managed by Microsoft Store; Start with Windows uses `windows.startupTask`; Data Recovery runs Recycle Bin Quick Scan without UAC self-relaunch |
| Windows 11 ARM64 | Emulated (x64) | Runs via Windows x64 emulation |
| Linux x64 — AppImage | Supported | Core downloader, converters, PDF migrator, and screenshots; Windows-only features (SAPI TTS, WinRT OCR, NTFS `$MFT` raw volume scan) are gracefully unavailable |

## Releases

Pushing a version tag (`v4.2.6`) to GitHub runs the release workflow, which builds the Windows setup (`.exe`, NSIS), the Store MSIX, and the Linux AppImage, then publishes all three on the GitHub Releases page with checksums.

## Privacy

The app stores downloads, settings, FFmpeg, and yt-dlp updates locally on your PC. Screenshots, OCR captures, and screen recordings exclude the app's own windows automatically. See [privacy.html](privacy.html).

License: [MIT](LICENSE). Publisher: **ANSNEW TECH.** · Author: [Md. Yamin Hossain](https://github.com/needyamin).
