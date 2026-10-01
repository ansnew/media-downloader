# Media Downloader

Desktop app for downloading video and audio, queuing direct files, converting media, removing image backgrounds, taking screenshots, and recording the screen. Anika, a small desktop assistant, handles break reminders, today's tasks, and a workday timer.

Free, MIT licensed, no account. Version 3.0.0. Windows and Linux.

The window is a Rust app. Site downloads use the bundled **yt-dlp** program. Conversion and recording use the bundled **FFmpeg**. Background removal runs the same ONNX models as before (`u2net` by default).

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

The original app:

```powershell
python run.py
```

The Rust window, from this folder:

```powershell
cargo run -p md-app
```

FFmpeg and yt-dlp are loaded from `rust/resources/bin` while developing, and from beside `md-app.exe` in a release build. If that folder is empty:

```powershell
powershell -File rust\packaging\fetch-tools.ps1
```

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

## Windows installer

```powershell
powershell -File rust\packaging\build.ps1
```

Then compile `rust/packaging/setup.iss` with [Inno Setup](https://jrsoftware.org/isinfo.php). The setup includes the app, Anika, FFmpeg, and yt-dlp.

## Privacy

The app stores downloads, settings, FFmpeg, yt-dlp updates, and background-removal models on your PC. See [privacy.html](privacy.html).

License: [MIT](LICENSE). Author: [Md Yamin Hossain](https://github.com/needyamin).
