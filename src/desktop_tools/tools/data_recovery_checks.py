"""Unit and smoke checks for the Data Recovery engine and UI."""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import struct
import sys
import tempfile
import tkinter as tk
from pathlib import Path


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_recycle_bin_roundtrip() -> None:
    from desktop_tools.shared.data_recovery import parse_recycle_bin_metadata, recover_item, scan_recycle_bin

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        sid_dir = root / "$Recycle.Bin" / "S-1-5-21-test"
        sid_dir.mkdir(parents=True)

        orig_path = r"D:\Photos\vacation.jpg"
        payload_bytes = b"\xff\xd8\xff\xe0TEST_JPEG_DATA\xff\xd9"
        (sid_dir / "$RABC123.jpg").write_bytes(payload_bytes)

        encoded_path = (orig_path + "\x00").encode("utf-16-le")
        meta = struct.pack("<QQQI", 2, len(payload_bytes), 133500000000000000, len(orig_path) + 1) + encoded_path
        parsed = parse_recycle_bin_metadata(meta)
        assert parsed is not None
        assert parsed[0] == len(payload_bytes)
        assert parsed[2] == orig_path
        (sid_dir / "$IABC123.jpg").write_bytes(meta)

        items = scan_recycle_bin(str(root))
        assert len(items) == 1
        assert items[0].name == "vacation.jpg"
        assert items[0].category == "Images"

        out_dir = root / "recovered"
        saved = recover_item(items[0], out_dir)
        assert saved.read_bytes() == payload_bytes
    print("OK data_recovery: Recycle Bin $I/$R scan and recovery")


def check_ntfs_mft_and_runlist() -> None:
    from desktop_tools.shared.data_recovery import (
        parse_ntfs_boot_sector,
        parse_ntfs_data_runs,
        parse_ntfs_mft_record,
        recover_item,
    )

    # Synthetic 512-byte NTFS boot sector
    boot = bytearray(512)
    boot[3:11] = b"NTFS    "
    struct.pack_into("<H", boot, 11, 512)   # bytes_per_sector
    boot[13] = 8                             # sectors_per_cluster (4096 bytes)
    struct.pack_into("<Q", boot, 40, 10000)  # total_sectors
    struct.pack_into("<Q", boot, 48, 4)      # mft_lcn
    struct.pack_into("<b", boot, 64, -10)    # 2^10 = 1024-byte MFT record
    info = parse_ntfs_boot_sector(bytes(boot))
    assert info is not None
    assert info.cluster_size == 4096
    assert info.mft_record_size == 1024

    # Runlist decoding: 2 clusters at LCN 10, then 3 clusters at LCN 15 (+5)
    runs = parse_ntfs_data_runs(bytes([0x11, 0x02, 0x0A, 0x11, 0x03, 0x05, 0x00]))
    assert runs == [(10, 2), (15, 3)]

    # Build a synthetic deleted MFT record with resident $DATA
    rec = bytearray(1024)
    rec[0:4] = b"FILE"
    struct.pack_into("<HH", rec, 4, 48, 3)   # USA at offset 48, count 3
    struct.pack_into("<H", rec, 20, 56)      # first attr at offset 56
    struct.pack_into("<H", rec, 22, 0x0000)  # flags = 0 (deleted file)
    usn = b"\x34\x12"
    rec[48:50] = usn
    rec[510:512] = usn
    rec[1022:1024] = usn

    # $FILE_NAME attribute at offset 56
    pos = 56
    fname_utf16 = "secret_notes.txt".encode("utf-16-le")
    fn_val = bytearray(66 + len(fname_utf16))
    fn_val[64] = len("secret_notes.txt")
    fn_val[65] = 1  # Win32 namespace
    fn_val[66:] = fname_utf16
    fn_attr_len = ((24 + len(fn_val) + 7) // 8) * 8
    struct.pack_into("<IIBBHHHIH", rec, pos, 0x30, fn_attr_len, 0, 0, 0, 0, 0, len(fn_val), 24)
    rec[pos + 24 : pos + 24 + len(fn_val)] = fn_val
    pos += fn_attr_len

    # Resident $DATA attribute
    secret_payload = b"Hello recovered NTFS resident data!"
    data_attr_len = ((24 + len(secret_payload) + 7) // 8) * 8
    struct.pack_into("<IIBBHHHIH", rec, pos, 0x80, data_attr_len, 0, 0, 0, 0, 0, len(secret_payload), 24)
    rec[pos + 24 : pos + 24 + len(secret_payload)] = secret_payload
    pos += data_attr_len
    struct.pack_into("<I", rec, pos, 0xFFFFFFFF)

    item = parse_ntfs_mft_record(bytes(rec), 42, info, "synthetic.img")
    assert item is not None
    assert item.name == "secret_notes.txt"
    assert item.source_kind == "ntfs_resident"
    assert item.size == len(secret_payload)

    with tempfile.TemporaryDirectory() as tmp:
        saved = recover_item(item, Path(tmp))
        assert saved.read_bytes() == secret_payload

    from desktop_tools.shared.data_recovery import verify_file_header

    assert verify_file_header("photo.jpg", b"\xff\xd8\xff\xe0" + b"\x01" * 20) == "Intact"
    assert verify_file_header("photo.jpg", b"\x00" * 512) == "TRIM / Zeroed"
    assert verify_file_header("photo.jpg", b"NOT_A_JPEG_DATA" * 10) == "Overwritten"
    assert verify_file_header("notes.txt", b"Hello readable text\n") == "Intact"
    print("OK data_recovery: NTFS boot sector, runlist, MFT record, header verify & resident recovery")


def check_raw_carving() -> None:
    from desktop_tools.shared.data_recovery import recover_item, scan_raw_carving

    with tempfile.TemporaryDirectory() as tmp:
        img = Path(tmp) / "disk.img"
        png_bytes = b"\x89PNG\r\n\x1a\n" + b"\x01\x02\x03\x04" * 20 + b"IEND\xaeB`\x82"
        pdf_bytes = b"%PDF-1.7\nhello pdf\n%%EOF"
        buf = bytearray(32768)
        buf[4096 : 4096 + len(png_bytes)] = png_bytes
        buf[12288 : 12288 + len(pdf_bytes)] = pdf_bytes
        img.write_bytes(bytes(buf))

        items = scan_raw_carving(str(img), max_scan_bytes=len(buf))
        exts = {Path(it.name).suffix.lower() for it in items}
        assert ".png" in exts and ".pdf" in exts

        out_dir = Path(tmp) / "carved"
        for it in items:
            saved = recover_item(it, out_dir)
            if saved.suffix == ".png":
                assert saved.read_bytes() == png_bytes
            elif saved.suffix == ".pdf":
                assert saved.read_bytes() == pdf_bytes
    print("OK data_recovery: raw signature carving (PNG + PDF)")


def check_ui_builds() -> None:
    from desktop_tools.app.ui.data_recovery_app import DataRecoveryWindow, _build_elevated_launch_command

    exe, params, cwd, _show_cmd = _build_elevated_launch_command()
    assert exe and "--tool=data-recovery" in params and cwd

    root = tk.Tk()
    root.withdraw()
    try:
        app = DataRecoveryWindow(root, standalone=True)
        root.update_idletasks()
        app.close()
    except Exception:
        try:
            root.destroy()
        except Exception as _exc:
            log_swallowed("data_recovery_checks.check_ui_builds", _exc)
        raise
    print("OK data_recovery: UI builds and elevated launch command resolves")


def main() -> None:
    _ensure_src_on_path()
    check_recycle_bin_roundtrip()
    check_ntfs_mft_and_runlist()
    check_raw_carving()
    check_ui_builds()
    print("Data recovery checks passed.")


if __name__ == "__main__":
    main()
