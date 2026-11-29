# Media Downloader

Desktop suite for downloading video and audio, managing direct downloads (IDM-style), converting video/audio/images, merging images & PDFs, recovering deleted files, extracting screen text via OCR, taking annotated screenshots, and recording the screen. Includes **Anika**, an optional desktop assistant for break reminders, daily tasks, a workday timer, and playful modes.

<img width="883" height="896" alt="Screenshot 2026-11-29 151448" src="https://github.com/user-attachments/assets/4ad182c0-4768-40de-8823-46b34ae1d95c" />

Free, MIT licensed, no account. **Version 4.1.5**. Windows and Linux.

Site downloads use **yt-dlp**. Conversion and recording use **FFmpeg**. Image conversion and anti-aliased screenshot annotation use **Pillow**. PDF merging uses **pypdf**. Screen OCR uses **Tesseract OCR** or **Windows Built-in OCR**.

## Tools

| Tool | What it does |
|---|---|
| Downloads | Video or audio from public links, plus an IDM-style Download Manager with categories, search, batch URLs, speed limiter, pause/resume queue, and auto-shutdown. Files save to your Downloads folder (or any folder chosen in **File → Choose Folder**) |
| Video Converter | Remux or re-encode video files with FFmpeg |
| Audio Converter | Batch-convert audio or video into MP3, M4A, FLAC, WAV, OGG, OPUS, WMA, or AIFF. "Same as source" stream-copies when the codec matches |
| Image Converter | Batch-convert images to PNG, JPG, WEBP, GIF, BMP, TIFF, ICO, or AVIF — and convert video clips into palette-quality GIFs |
| Data Recovery | Read-only drive scanner with Quick Scan (Recycle Bin), Deep NTFS `$MFT` deleted-file recovery (with header & SSD TRIM verification), and Raw Signature Carving for USB/FAT32/exFAT drives. Prompts Windows UAC **only** for Data Recovery |
| Migrate PDF | Combine any mix of images and PDFs into a single PDF with auto-numbered serial badges (`#1`, `#2`, …), inline thumbnail previews, drag-to-reorder rows, and selectable page sizing |
| Screen OCR | YScreenshot-style region selector that extracts text via **Tesseract OCR** (when installed) or **Windows Built-in OCR** out-of-the-box into an editable GUI with Copy & Save `.txt` |
| YScreenshot | Capture a region with 8-handle drag-to-resize and drag-to-move selection, 3× anti-aliased annotation tools (Pen, Highlighter, Line, Arrow, Box, Circle, Triangle, Text, Move, Eraser), mouse-wheel sizing, copy to clipboard, and save PNG. App windows never appear in captures |
| YScreenRecorder | Record a screen region or full screen with pause/resume segments and global hotkeys. App windows never appear in recordings |
| Anika | Desktop companion with break reminders, Today tasks, Workday timer, edge-peeking hide-and-seek, and custom sprite support |

## Run

```powershell
python run.py
```

Install the runtime packages from `src/desktop_tools/app/requirements.txt` first if they are missing. `yt-dlp` and `FFmpeg` are found through installed tools, `PATH`, or copies the app manages under your user data folder.

Settings stay in `%LOCALAPPDATA%\Media Downloader` (on Linux, the user data directory of the same name). Default flags such as blocked domains and shortcuts live in `app_flags.json`.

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
| `Ctrl+Shift+P` | Pause or resume recording |
| `Ctrl+Shift+S` | Finish recording |
| `Ctrl+,` | Preferences |

## Updates

**Help → Check for Updates** checks for a newer app release, FFmpeg build, and yt-dlp release.

**Settings → Preferences...** also includes **Auto-update yt-dlp & Pillow in background** (source runs only, checked at most once every 24 hours). Every update is verified in a fresh interpreter first; if it fails or the new version is broken, the previous working version is restored automatically. Use **Update Libraries Now** to run the same process on demand.

## Releases

Pushing a version tag (`v4.1.5`) to GitHub runs the release workflow, which builds the Windows setup (`.exe`, NSIS), the Store MSIX, and the Linux AppImage, then publishes all three on the GitHub Releases page with checksums.

## Privacy

The app stores downloads, settings, FFmpeg, and yt-dlp updates locally on your PC. Screenshots, OCR captures, and screen recordings exclude the app's own windows automatically. See [privacy.html](privacy.html).

License: [MIT](LICENSE). Author: [Md Yamin Hossain](https://github.com/needyamin).
