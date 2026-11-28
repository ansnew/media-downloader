"""Derive stylish starter sprites for Anika from the existing renders.

Transforms existing sprites (mirrors, brightness/saturation/warmth shifts)
into new PNG frames inside the anika resources folder. Files are derived,
not replaced: an existing output file is never overwritten unless --force
is passed, so custom renders dropped in by hand always win.

Usage (from the src directory):
    python -m desktop_tools.tools.anika_sprite_gen [--force]
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from PIL import Image, ImageEnhance

RESOURCES_DIR = Path(__file__).resolve().parents[1] / "anika" / "resources"


def _load(name: str) -> Image.Image | None:
    path = RESOURCES_DIR / name
    if not path.is_file():
        print(f"SKIP {name}: base sprite missing")
        return None
    return Image.open(path).convert("RGBA")


def _adjust(
    img: Image.Image,
    brightness: float = 1.0,
    saturation: float = 1.0,
    warmth: float = 0.0,
) -> Image.Image:
    """Brightness/saturation shift plus a warm (positive) or cool tint."""
    if warmth:
        r, g, b, a = img.split()
        r = r.point(lambda v: min(255, int(v * (1 + warmth))))
        b = b.point(lambda v: int(v * max(0.0, 1 - warmth)))
        img = Image.merge("RGBA", (r, g, b, a))
    if saturation != 1.0:
        img = ImageEnhance.Color(img).enhance(saturation)
    if brightness != 1.0:
        img = ImageEnhance.Brightness(img).enhance(brightness)
    return img


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--force", action="store_true",
        help="overwrite derived files even if they already exist",
    )
    args = parser.parse_args()

    derived: list[tuple[str, str, Image.Image]] = []

    # Party: dance frames with a warm flash, mirrored on odd steps for a
    # longer left-right routine.
    for i in range(4):
        base = _load(f"dance_{i}.png")
        if base is None:
            continue
        if i % 2:
            base = base.transpose(Image.Transpose.FLIP_LEFT_RIGHT)
        derived.append((
            f"party_{i}.png",
            f"dance_{i}.png mirrored={bool(i % 2)} brightness=1.12 saturation=1.15 warmth=0.06",
            _adjust(base, brightness=1.12, saturation=1.15, warmth=0.06),
        ))

    # Magic: the cast-spell pose pulsing brighter, like a building spell.
    for i, brightness in enumerate((0.95, 1.10, 1.25)):
        base = _load("action.png")
        if base is None:
            continue
        derived.append((
            f"magic_{i}.png",
            f"action.png brightness={brightness} saturation=1.12",
            _adjust(base, brightness=brightness, saturation=1.12),
        ))

    # Zen: tea time dimmed and warmed into a calm candle-lit sit.
    zen = _load("tea.png")
    if zen is not None:
        derived.append((
            "zen.png",
            "tea.png brightness=0.92 saturation=0.9 warmth=0.08",
            _adjust(zen, brightness=0.92, saturation=0.9, warmth=0.08),
        ))

    # Love: blush with a soft pink boost.
    love = _load("blush.png")
    if love is not None:
        derived.append((
            "love.png",
            "blush.png brightness=1.06 saturation=1.10 warmth=0.10",
            _adjust(love, brightness=1.06, saturation=1.10, warmth=0.10),
        ))

    created = 0
    skipped = 0
    for out_name, recipe, img in derived:
        out_path = RESOURCES_DIR / out_name
        if out_path.exists() and not args.force:
            print(f"KEEP {out_name} (exists; use --force to redraw)")
            skipped += 1
            continue
        img.save(out_path)
        print(f"WROTE {out_name} <- {recipe}")
        created += 1

    print(f"Done. {created} written, {skipped} kept in {RESOURCES_DIR}")
    sys.exit(0)


if __name__ == "__main__":
    main()
