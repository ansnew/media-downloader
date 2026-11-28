# Media Downloader

Desktop app for downloading video and audio, queuing direct files, converting media, removing image backgrounds, taking screenshots, and recording the screen. Anika, a small desktop assistant, handles break reminders, today's tasks, and a workday timer.

Free, MIT licensed, no account. Version 3.0.0. Windows and Linux.

Site downloads use **yt-dlp**. Conversion and recording use **FFmpeg**. Background removal uses ONNX models (`u2net` by default) through rembg.

## Tools

| Tool | What it does |
|---|---|
| Downloads | Video or audio from a public link, plus a pause/resume file queue |
| Converter | Remux or re-encode with FFmpeg |
| BG Remover | Transparent PNG. Premium models download only after you confirm |
| Screenshot | Capture a region, save a PNG, or copy it |
| Recorder | Record a screen region. Pause and finish with the shortcuts below |
| Anika | Break reminders, Today tasks, Workday timer |

## Run

```powershell
python run.py
```

Install the runtime packages from `src/desktop_tools/app/requirements.txt` first if they are missing. yt-dlp and FFmpeg are found through installed tools, `PATH`, or copies the app manages under your user data folder.

Settings stay in `%LOCALAPPDATA%\Media Downloader` (on Linux, the user data directory of the same name). Behavior such as blocked domains and shortcuts is in `app_flags.json`.

## Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+Shift+V` | Converter |
| `Ctrl+Shift+B` | Background remover |
| `Ctrl+Shift+Y` | Screenshot |
| `Ctrl+Shift+R` | Screen recorder |
| `Ctrl+Shift+A` | Anika |
| `Ctrl+Shift+P` | Pause or resume recording |
| `Ctrl+Shift+S` | Finish recording |

## Updates

**Check for updates** on the hub looks for a newer app release, FFmpeg build, and yt-dlp release. FFmpeg and yt-dlp are replaced only when a newer one is published.

The Settings menu also has **Auto-update yt-dlp, Pillow & rembg**: when enabled, the app keeps those libraries on the latest PyPI release in the background (source runs only, checked at most once every 24 hours). Every update is verified in a fresh interpreter first; if it fails or the new version is broken, the previous working version is restored automatically. Use **Update yt-dlp & libraries now** to run the same process on demand.

## Privacy

The app stores downloads, settings, FFmpeg, yt-dlp updates, and background-removal models on your PC. See [privacy.html](privacy.html).

License: [MIT](LICENSE). Author: [Md Yamin Hossain](https://github.com/needyamin).
