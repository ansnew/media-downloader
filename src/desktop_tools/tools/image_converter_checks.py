"""Logic checks for the image converter tool (real Pillow round-trips included)."""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

from PIL import Image


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_format_mapping() -> None:
    from desktop_tools.app.ui.image_converter_app import (
        FORMAT_LABEL_TO_EXT,
        normalize_output_ext,
    )

    if normalize_output_ext("JPG") != ".jpg" or normalize_output_ext("GIF") != ".gif":
        raise SystemExit("Format labels did not map to extensions")
    if normalize_output_ext(".jpeg") != ".jpg":
        raise SystemExit("jpeg should normalize to .jpg")
    if normalize_output_ext("nonsense") != ".png":
        raise SystemExit("Unknown format should fall back to .png")
    if "PNG" not in FORMAT_LABEL_TO_EXT:
        raise SystemExit("PNG missing from format list")
    print("OK image_converter: format labels map to extensions")


def check_quality_params() -> None:
    from desktop_tools.app.ui.image_converter_app import resolve_image_params

    params = resolve_image_params("Same as source", ".png", ".jpg")
    if params.get("quality") != 95:
        raise SystemExit(f"Same as source JPG should be quality 95: {params}")
    params = resolve_image_params("Same as source", ".png", ".webp")
    if not params.get("lossless") or params.get("quality") != 90:
        raise SystemExit(f"Lossless source to WEBP should be lossless: {params}")
    params = resolve_image_params("Same as source", ".jpg", ".webp")
    if params.get("lossless"):
        raise SystemExit(f"Lossy source to WEBP should not be lossless: {params}")
    params = resolve_image_params("High (85)", ".png", ".jpg")
    if params.get("quality") != 85:
        raise SystemExit(f"Explicit quality not honored: {params}")
    if resolve_image_params("Same as source", ".png", ".png") != {}:
        raise SystemExit("Lossless target should carry no params")
    print("OK image_converter: quality parameter resolution")


def check_gif_command() -> None:
    from desktop_tools.app.ui.image_converter_app import build_video_gif_command

    cmd = build_video_gif_command("ffmpeg", "in.mp4", "out.gif", "Same as source", "Original", "Same as source", "30000/1001")
    filter_value = cmd[cmd.index("-filter_complex") + 1]
    if "fps=24" not in filter_value:
        raise SystemExit(f"30fps source should clamp to 24: {filter_value}")
    if "scale=" in filter_value:
        raise SystemExit(f"Original width should skip scaling: {filter_value}")
    if "palettegen=max_colors=256" not in filter_value or "paletteuse" not in filter_value:
        raise SystemExit(f"Palette filters missing: {filter_value}")

    cmd = build_video_gif_command("ffmpeg", "in.mp4", "out.gif", "12 fps", "480 px", "High (85)", None)
    filter_value = cmd[cmd.index("-filter_complex") + 1]
    if "fps=12" not in filter_value or "scale=480:-2" not in filter_value or "max_colors=128" not in filter_value:
        raise SystemExit(f"GIF options not applied: {filter_value}")

    from desktop_tools.app.ui.image_converter_app import parse_fps_probe
    if abs(parse_fps_probe("30000/1001") - 30000 / 1001) > 1e-9:
        raise SystemExit("fps fraction parse is wrong")
    if parse_fps_probe("0/0") is not None or parse_fps_probe("garbage") is not None:
        raise SystemExit("fps probe should tolerate bad values")
    print("OK image_converter: video to GIF command + fps parsing")


def check_pil_round_trip() -> None:
    from desktop_tools.app.ui.image_converter_app import convert_image_with_pil

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        # PNG with alpha
        source = tmp / "art.png"
        Image.new("RGBA", (64, 64), (10, 200, 90, 128)).save(source)

        ok, _ = convert_image_with_pil(str(source), str(tmp / "art.webp"), "Same as source")
        with Image.open(tmp / "art.webp") as webp:
            if not ok or webp.mode not in ("RGBA", "RGB"):
                raise SystemExit("png -> webp conversion failed")
            alpha_kept = webp.mode == "RGBA" and webp.getpixel((0, 0))[3] < 255
        if not alpha_kept:
            raise SystemExit("WEBP should keep the alpha channel")

        ok, _ = convert_image_with_pil(str(source), str(tmp / "art.jpg"), "Same as source")
        with Image.open(tmp / "art.jpg") as jpg:
            if not ok or jpg.mode != "RGB":
                raise SystemExit(f"png -> jpg should flatten to RGB, got {jpg.mode}")

        ok, _ = convert_image_with_pil(str(source), str(tmp / "art.gif"), "Same as source")
        with Image.open(tmp / "art.gif") as gif:
            if not ok or gif.mode != "P":
                raise SystemExit("png -> gif conversion failed")

        ok, _ = convert_image_with_pil(str(source), str(tmp / "art.ico"), "Same as source")
        if not ok:
            raise SystemExit("png -> ico conversion failed")
    print("OK image_converter: Pillow round-trips (alpha kept, flatten, gif, ico)")


def check_output_path_rules() -> None:
    from desktop_tools.app.ui.image_converter_app import next_output_path

    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "art.png"
        source.write_bytes(b"x")
        first = Path(next_output_path(tmp, str(source), ".webp"))
        if first.name != "art.webp":
            raise SystemExit(f"First output should be art.webp, got {first.name}")
        first.write_bytes(b"x")
        second = Path(next_output_path(tmp, str(source), ".webp"))
        if second.name != "art_1.webp":
            raise SystemExit(f"Second output should avoid overwrite, got {second.name}")
        self_out = Path(next_output_path(tmp, str(source), ".png"))
        if self_out.name != "art_converted.png":
            raise SystemExit(f"Output must not overwrite the source, got {self_out.name}")
    print("OK image_converter: output path collision rules")


def main() -> None:
    _ensure_src_on_path()
    check_format_mapping()
    check_quality_params()
    check_gif_command()
    check_pil_round_trip()
    check_output_path_rules()
    print("Image converter checks passed.")


if __name__ == "__main__":
    main()
