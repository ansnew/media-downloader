# Media Downloader

Desktop app for downloading video and audio, queuing direct files, converting video, audio, and images, removing image backgrounds, taking screenshots, and recording the screen. Anika, a small desktop assistant, handles break reminders, today's tasks, a workday timer, and playful modes like party, magic, zen, and love.

Free, MIT licensed, no account. Version 4.1.0. Windows and Linux.

Site downloads use **yt-dlp**. Conversion and recording use **FFmpeg**. Background removal uses ONNX models (`u2net` by default) through rembg. Image conversion uses Pillow.

## Tools

| Tool | What it does |
|---|---|
| Downloads | Video or audio from a public link, plus a pause/resume file queue. Files save straight into the Windows Downloads folder (or any folder you pick in File → Choose Folder — created only when it doesn't exist) |
| Video Converter | Remux or re-encode with FFmpeg |
| Audio Converter | Batch-convert any media file (audio or video) into MP3, M4A, FLAC, WAV, OGG, OPUS, WMA, or AIFF. "Same as source" stream-copies when the codec already matches |
| Image Converter | Batch-convert images to PNG, JPG, WEBP, GIF, BMP, TIFF, ICO, or AVIF — and turn video clips into GIFs with palette-quality frames |
| BG Remover | Transparent PNG. Premium models download only after you confirm |
| Screenshot | Capture a region, annotate, save a PNG, or copy it. The app's own windows never appear in the capture |
| Recorder | Record a screen region. Pause and finish with the shortcuts below. The app's own windows never appear in the recording |
| Anika | Break reminders, Today tasks, Workday timer, custom sprite support |

## Run

```powershell
python run.py
```

Install the runtime packages from `src/desktop_tools/app/requirements.txt` first if they are missing. yt-dlp and FFmpeg are found through installed tools, `PATH`, or copies the app manages under your user data folder.

Settings stay in `%LOCALAPPDATA%\Media Downloader` (on Linux, the user data directory of the same name). Behavior such as blocked domains and shortcuts is in `app_flags.json`.

## Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+Shift+V` | Video converter |
| `Ctrl+Shift+B` | Background remover |
| `Ctrl+Shift+Y` | Screenshot |
| `Ctrl+Shift+R` | Screen recorder |
| `Ctrl+Shift+A` | Anika |
| `Ctrl+Shift+P` | Pause or resume recording |
| `Ctrl+Shift+S` | Finish recording |

The Audio Converter and Image Converter open from the **Tools** menu or the tray icon.

## Updates

**Check for updates** on the hub looks for a newer app release, FFmpeg build, and yt-dlp release. FFmpeg and yt-dlp are replaced only when a newer one is published.

The Settings menu also has **Auto-update yt-dlp, Pillow & rembg**: when enabled, the app keeps those libraries on the latest PyPI release in the background (source runs only, checked at most once every 24 hours). Every update is verified in a fresh interpreter first; if it fails or the new version is broken, the previous working version is restored automatically. Use **Update yt-dlp & libraries now** to run the same process on demand.

## Releases

Pushing a version tag (`v4.0.1`) to GitHub runs the release workflow, which builds the Windows setup (`.exe`, NSIS), the Store MSIX, and the Linux AppImage, then publishes all three on the GitHub Releases page with checksums.

## Privacy

The app stores downloads, settings, FFmpeg, yt-dlp updates, and background-removal models on your PC. Screenshots and recordings exclude the app's own windows automatically. See [privacy.html](privacy.html).

License: [MIT](LICENSE). Author: [Md Yamin Hossain](https://github.com/needyamin).
