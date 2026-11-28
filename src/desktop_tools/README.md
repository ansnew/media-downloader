# Desktop Tools Architecture

This package contains the desktop product for Media Downloader.

## Folder map

```text
src/desktop_tools/
├── app/                           # Main app package
│   ├── media_download.py          # Main desktop hub window
│   ├── app_windowing.py           # Shared startup/window lifecycle helpers
│   ├── config/                    # Runtime flags and app settings helpers
│   ├── hub/                       # Hub-level UI actions
│   ├── platform/                  # Platform integration constants/helpers
│   ├── services/                  # Service-layer orchestration helpers
│   ├── ui/                        # Tool UIs + centralized UI entrypoints
│   │   ├── converter_app.py
│   │   ├── background_remover_app.py
│   │   ├── screenshot_app.py
│   │   ├── yscreenrecorder_app.py
│   │   └── entrypoints.py
│   ├── build_tools/               # Build scripts and module entrypoints
│   ├── assets/                    # Icons and images
│   └── installer/                 # Windows NSIS installer + MSIX Store package
├── shared/                        # Reusable non-UI services (ffmpeg, capture, downloads)
└── tools/                         # Stable, import-friendly launch/entrypoint API
    └── media_downloader/
        ├── main.py                # Canonical main app entrypoint
        └── launchers.py           # Canonical tool launcher functions
```

## Anika custom sprites

The pet auto-discovers any PNG in `src/desktop_tools/anika/resources/`:
a file named `name.png` becomes sprite key `name`, and numbered files
`name_0.png`, `name_1.png`, ... become an animation cycle. Drop in your
own renders (transparent background, character faces left) and they load
with no code changes; a matching mode such as `zen` picks up `zen.png`
or a `zen_0..n` cycle automatically when present.

Stylish starter frames for the newer modes are derived from the original
renders and can be regenerated with:

```powershell
python -m desktop_tools.tools.anika_sprite_gen   # run from src/
```

The generator never overwrites files that already exist, so your custom
renders always win; pass `--force` to redraw the derived ones.

## Recommended engineering workflow

- Keep concrete GUI logic in `app/`.
- Keep cross-tool reusable logic in `shared/`.
- Import from `tools/media_downloader` in scripts/tests/integrations to avoid hardcoding app file paths.
- Treat `tools/media_downloader` as the stable API surface; `app/` internals may change.

## Quick validation commands

- `python -c "import sys; sys.path.insert(0, 'src'); import desktop_tools.tools.architecture_guard as guard; guard.main()"`
- `python -c "import sys; sys.path.insert(0, 'src'); import desktop_tools.tools.smoke_checks as smoke; smoke.main()"`

