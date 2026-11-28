"""Logic checks for the audio converter tool (no FFmpeg run required)."""

from __future__ import annotations

import sys
from pathlib import Path


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_format_mapping() -> None:
    from desktop_tools.app.ui.audio_converter_app import TARGET_CODECS, normalize_output_ext

    expected = {
        "MP3": (".mp3", "libmp3lame"),
        "M4A (AAC)": (".m4a", "aac"),
        "FLAC": (".flac", "flac"),
        "WAV": (".wav", "pcm_s16le"),
        "OGG (Vorbis)": (".ogg", "libvorbis"),
        "OPUS": (".opus", "libopus"),
        "WMA": (".wma", "wmav2"),
        "AIFF": (".aiff", "pcm_s16be"),
    }
    for label, (ext, codec) in expected.items():
        if normalize_output_ext(label) != ext:
            raise SystemExit(f"Format label {label!r} did not map to {ext}")
        if TARGET_CODECS.get(ext) != codec:
            raise SystemExit(f"Target codec for {ext} is {TARGET_CODECS.get(ext)}, expected {codec}")
    if normalize_output_ext(".flac") != ".flac":
        raise SystemExit("Raw extension passthrough failed")
    if normalize_output_ext("nonsense") != ".mp3":
        raise SystemExit("Unknown format should fall back to .mp3")
    print("OK audio_converter: format labels map to codecs")


def check_same_codec_copy() -> None:
    from desktop_tools.app.ui.audio_converter_app import build_audio_convert_command

    cmd = build_audio_convert_command(
        "ffmpeg", "song.mp3", "out/song.mp3", "Same as source",
        probe={"codec_name": "mp3", "bit_rate": "128000"},
    )
    if "-c:a" not in cmd or "copy" not in cmd[cmd.index("-c:a") + 1:cmd.index("-c:a") + 2]:
        raise SystemExit(f"mp3->mp3 same-source should stream copy: {cmd}")
    if "-b:a" in cmd:
        raise SystemExit(f"Stream copy must not carry a bitrate flag: {cmd}")
    if "-vn" not in cmd:
        raise SystemExit(f"Audio-only output must always drop video: {cmd}")
    print("OK audio_converter: same-codec source stream-copies")


def check_same_source_bitrate_reencode() -> None:
    from desktop_tools.app.ui.audio_converter_app import build_audio_convert_command

    # mp3 source into M4A re-encodes at the probed bitrate.
    cmd = build_audio_convert_command(
        "ffmpeg", "song.mp3", "out/song.m4a", "Same as source",
        probe={"codec_name": "mp3", "bit_rate": "256000"},
    )
    idx = cmd.index("-b:a") if "-b:a" in cmd else -1
    if idx == -1 or cmd[idx + 1] != "256k":
        raise SystemExit(f"Same as source should reuse probed 256k bitrate: {cmd}")

    # Missing probe falls back to the default bitrate.
    cmd = build_audio_convert_command("ffmpeg", "song.mp3", "out/song.ogg", "Same as source", probe={})
    if cmd[cmd.index("-b:a") + 1] != "192k":
        raise SystemExit(f"Missing probe should fall back to 192k: {cmd}")

    # Lossless target never carries a bitrate flag.
    cmd = build_audio_convert_command(
        "ffmpeg", "song.mp3", "out/song.flac", "Same as source",
        probe={"codec_name": "mp3", "bit_rate": "128000"},
    )
    if "-b:a" in cmd or "copy" in cmd:
        raise SystemExit(f"Lossless target must be a plain re-encode: {cmd}")
    print("OK audio_converter: same-source bitrate + lossless rules")


def check_explicit_bitrate_and_video_input() -> None:
    from desktop_tools.app.ui.audio_converter_app import build_audio_convert_command

    cmd = build_audio_convert_command(
        "ffmpeg", "clip.mp4", "out/clip.mp3", "320 kbps",
        probe={"codec_name": "aac", "bit_rate": None},
    )
    idx = cmd.index("-b:a")
    if cmd[idx + 1] != "320k":
        raise SystemExit(f"Explicit 320 kbps not honored: {cmd}")
    if "-vn" not in cmd:
        raise SystemExit(f"Video input must get -vn for audio-only output: {cmd}")
    if "copy" in cmd:
        raise SystemExit(f"Explicit bitrate must not stream copy: {cmd}")

    # Lossless targets ignore explicit bitrates.
    cmd = build_audio_convert_command("ffmpeg", "a.wav", "b.wav", "96 kbps", probe={})
    if "-b:a" in cmd:
        raise SystemExit(f"Explicit bitrate should be ignored for lossless targets: {cmd}")
    print("OK audio_converter: explicit bitrate + video input handling")


def check_output_path_rules() -> None:
    import tempfile

    from desktop_tools.app.ui.audio_converter_app import next_output_path

    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "song.wav"
        source.write_bytes(b"x")
        first = Path(next_output_path(tmp, str(source), ".mp3"))
        if first.name != "song.mp3":
            raise SystemExit(f"First output should be song.mp3, got {first.name}")
        first.write_bytes(b"x")
        second = Path(next_output_path(tmp, str(source), ".mp3"))
        if second.name != "song_1.mp3":
            raise SystemExit(f"Second output should avoid overwrite, got {second.name}")
        self_out = Path(next_output_path(tmp, str(source), ".wav"))
        if self_out.name != "song_converted.wav":
            raise SystemExit(f"Output must not overwrite the source, got {self_out.name}")
    print("OK audio_converter: output path collision rules")


def check_parse_audio_probe() -> None:
    from desktop_tools.app.ui.audio_converter_app import format_bitrate, parse_audio_probe

    info = parse_audio_probe([
        "codec_name=mp3",
        "bit_rate=128000",
        "bit_rate=999000",
    ])
    if info != {"codec_name": "mp3", "bit_rate": "128000"}:
        raise SystemExit(f"Probe parse took wrong values: {info}")
    if format_bitrate("256000") != "256k" or format_bitrate("N/A") is not None or format_bitrate(None) is not None:
        raise SystemExit("format_bitrate handling is wrong")
    print("OK audio_converter: ffprobe output parsing")


def main() -> None:
    _ensure_src_on_path()
    check_format_mapping()
    check_same_codec_copy()
    check_same_source_bitrate_reencode()
    check_explicit_bitrate_and_video_input()
    check_output_path_rules()
    check_parse_audio_probe()
    print("Audio converter checks passed.")


if __name__ == "__main__":
    main()
