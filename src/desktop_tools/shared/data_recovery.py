"""Read-only Windows & cross-platform Data Recovery engine.

Supports three real recovery modes with zero external dependencies:
1. Quick Scan (Recycle Bin) — parses Windows ``$Recycle.Bin`` ``$I*`` metadata
   headers and pairs them with ``$R*`` payloads (no Admin required).
2. Deep NTFS Scan (``$MFT``) — opens the raw NTFS volume read-only (Admin
   required on Windows), walks the Master File Table (including fragmented MFT
   extents), applies USA fixups, and extracts deleted files with resident data
   or non-resident cluster runlists.
3. Raw Signature Carving — scans raw volume clusters (Admin required on
   Windows) for common file headers/footers (JPG, PNG, GIF, PDF, ZIP/Office,
   MP4, MP3, WAV, BMP) even when file-table metadata is missing.
"""

from __future__ import annotations
from desktop_tools.shared.crash_report import log_swallowed

import ctypes
import os
import shutil
import struct
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO, Callable

IS_WINDOWS = sys.platform.startswith("win")

# Windows FILETIME epoch offset (1601-01-01 to 1970-01-01 in 100-ns ticks)
_FILETIME_EPOCH_DIFF = 116444736000000000

# File categories for UI filtering
CATEGORY_EXTENSIONS: dict[str, set[str]] = {
    "Images": {
        ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tiff", ".tif",
        ".ico", ".heic", ".heif", ".raw", ".cr2", ".nef", ".dng", ".svg", ".psd",
    },
    "Videos": {
        ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".flv", ".webm", ".m4v",
        ".mpeg", ".mpg", ".3gp", ".ts", ".m2ts",
    },
    "Audio": {
        ".mp3", ".wav", ".flac", ".aac", ".m4a", ".ogg", ".opus", ".wma",
        ".aiff", ".mid", ".midi",
    },
    "Documents": {
        ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".ppt", ".pptx", ".txt",
        ".rtf", ".csv", ".odt", ".ods", ".odp", ".md", ".json", ".xml",
        ".html", ".htm", ".py", ".js", ".ts", ".c", ".cpp", ".java", ".sql",
    },
    "Archives": {
        ".zip", ".rar", ".7z", ".tar", ".gz", ".bz2", ".xz", ".iso", ".cab",
    },
}


def categorize_filename(name: str) -> str:
    ext = Path(name).suffix.lower()
    for category, exts in CATEGORY_EXTENSIONS.items():
        if ext in exts:
            return category
    return "Other"


def format_size(size_bytes: int) -> str:
    value = float(max(0, int(size_bytes)))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024.0 or unit == "TB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024.0
    return f"{int(size_bytes)} B"


def filetime_to_str(filetime: int) -> str:
    if not filetime or filetime <= _FILETIME_EPOCH_DIFF:
        return "Unknown"
    try:
        unix_ts = (filetime - _FILETIME_EPOCH_DIFF) / 10_000_000.0
        dt = datetime.fromtimestamp(unix_ts, tz=timezone.utc).astimezone()
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return "Unknown"


def is_admin() -> bool:
    """Return True if the current process has Administrator / root privileges."""
    if IS_WINDOWS:
        try:
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        except Exception:
            return False
    try:
        return os.geteuid() == 0
    except AttributeError:
        return False


@dataclass
class DriveInfo:
    root: str          # e.g. "C:\\" or "/"
    device_path: str   # e.g. "\\\\.\\C:"
    label: str
    filesystem: str    # e.g. "NTFS", "FAT32", "exFAT"
    drive_type: str    # e.g. "Fixed", "Removable", "Network"
    total_bytes: int
    free_bytes: int

    @property
    def display_name(self) -> str:
        letter = self.root.rstrip("\\/") or self.root
        lbl = f" {self.label}" if self.label else ""
        fs = f" [{self.filesystem}]" if self.filesystem else ""
        size = f" ({format_size(self.total_bytes)})" if self.total_bytes > 0 else ""
        return f"{letter}{lbl}{fs}{size} — {self.drive_type}"


@dataclass
class RecoverableItem:
    item_id: str
    name: str
    category: str
    size: int
    deleted_or_modified: str
    source_kind: str       # "recycle_bin" | "ntfs_resident" | "ntfs_runs" | "raw_carve"
    health: str            # "Excellent" | "Good" | "Fair" | "Poor"
    original_path: str
    volume_device: str = ""
    recycle_payload_path: str = ""
    resident_data: bytes = b""
    cluster_size: int = 4096
    data_runs: list[tuple[int, int]] = field(default_factory=list)  # [(lcn, cluster_count)]
    raw_offset: int = 0
    is_directory: bool = False


def list_drives() -> list[DriveInfo]:
    """Enumerate available drives with label, filesystem, type, and capacity."""
    drives: list[DriveInfo] = []
    if IS_WINDOWS:
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_unicode_buffer(512)
        length = kernel32.GetLogicalDriveStringsW(len(buf), buf)
        # GetLogicalDriveStringsW returns NUL-separated strings
        drive_roots = [d for d in buf[:length].split("\x00") if d] if length else []
        drive_type_map = {
            2: "Removable",
            3: "Fixed",
            4: "Network",
            5: "CD-ROM",
            6: "RAM Disk",
        }
        for root in drive_roots:
            dtype_code = int(kernel32.GetDriveTypeW(root))
            if dtype_code in (0, 1, 5):  # unknown / no root / CD-ROM
                continue
            drive_type = drive_type_map.get(dtype_code, "Drive")
            vol_name_buf = ctypes.create_unicode_buffer(261)
            fs_name_buf = ctypes.create_unicode_buffer(261)
            ok = kernel32.GetVolumeInformationW(
                root,
                vol_name_buf,
                len(vol_name_buf),
                None,
                None,
                None,
                fs_name_buf,
                len(fs_name_buf),
            )
            label = vol_name_buf.value.strip() if ok else ""
            filesystem = fs_name_buf.value.strip().upper() if ok else ""
            total_bytes = 0
            free_bytes = 0
            try:
                usage = shutil.disk_usage(root)
                total_bytes = int(usage.total)
                free_bytes = int(usage.free)
            except OSError:
                pass
            letter = root.rstrip("\\")
            device_path = f"\\\\.\\{letter}"
            drives.append(
                DriveInfo(
                    root=root,
                    device_path=device_path,
                    label=label,
                    filesystem=filesystem,
                    drive_type=drive_type,
                    total_bytes=total_bytes,
                    free_bytes=free_bytes,
                )
            )
        return drives

    # Non-Windows fallback
    try:
        usage = shutil.disk_usage("/")
        drives.append(
            DriveInfo(
                root="/",
                device_path="/",
                label="Root",
                filesystem="POSIX",
                drive_type="Fixed",
                total_bytes=int(usage.total),
                free_bytes=int(usage.free),
            )
        )
    except OSError:
        pass
    return drives


# ── Mode 1: Quick Scan (Windows Recycle Bin $I / $R) ─────────────────────────

def parse_recycle_bin_metadata(data: bytes) -> tuple[int, str, str] | None:
    """Parse a Windows ``$I*`` Recycle Bin header.

    Returns ``(original_size, deleted_time_str, original_path)`` or None.
    Supports header version 1 (Vista/7/8) and version 2 (Windows 10/11).
    """
    if len(data) < 28:
        return None
    header_version, original_size, deleted_ft = struct.unpack_from("<QQQ", data, 0)
    deleted_str = filetime_to_str(deleted_ft)

    if header_version == 1:
        raw_path = data[24:]
    elif header_version == 2:
        if len(data) < 28:
            return None
        path_chars = struct.unpack_from("<I", data, 24)[0]
        raw_path = data[28 : 28 + path_chars * 2]
    else:
        return None

    try:
        orig_path = raw_path.decode("utf-16-le", errors="ignore").rstrip("\x00").strip()
    except Exception:
        orig_path = ""
    if not orig_path:
        return None
    return (int(original_size), deleted_str, orig_path)


def scan_recycle_bin(
    drive_root: str,
    *,
    cancel_event: threading.Event | None = None,
    on_item: Callable[[RecoverableItem], None] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
) -> list[RecoverableItem]:
    """Scan ``$Recycle.Bin`` on ``drive_root`` (works without Admin for current user)."""
    results: list[RecoverableItem] = []
    recycle_dir = Path(drive_root) / "$Recycle.Bin"
    if not recycle_dir.exists():
        if on_progress:
            on_progress(100.0, f"No $Recycle.Bin found on {drive_root}")
        return results

    sid_dirs: list[Path] = []
    try:
        for child in recycle_dir.iterdir():
            if child.is_dir():
                sid_dirs.append(child)
    except PermissionError:
        sid_dirs = [recycle_dir]
    except OSError:
        return results

    meta_files: list[Path] = []
    for sdir in sid_dirs:
        try:
            for entry in sdir.iterdir():
                if entry.name.startswith("$I") and entry.is_file():
                    meta_files.append(entry)
        except OSError:
            continue

    total = max(1, len(meta_files))
    for idx, meta_path in enumerate(meta_files, start=1):
        if cancel_event is not None and cancel_event.is_set():
            break
        if on_progress and (idx == 1 or idx % 10 == 0 or idx == total):
            on_progress((idx / total) * 100.0, f"Scanning Recycle Bin ({idx}/{total})...")

        payload_path = meta_path.with_name("$R" + meta_path.name[2:])
        if not payload_path.exists():
            continue

        try:
            meta_bytes = meta_path.read_bytes()
        except OSError:
            continue

        parsed = parse_recycle_bin_metadata(meta_bytes)
        if parsed is None:
            continue
        orig_size, deleted_str, orig_path = parsed
        is_dir = payload_path.is_dir()
        actual_size = orig_size
        if not is_dir:
            try:
                actual_size = payload_path.stat().st_size
            except OSError:
                pass

        name = Path(orig_path).name or payload_path.name
        item = RecoverableItem(
            item_id=f"rb:{idx}:{meta_path.name}",
            name=name + (" (Folder)" if is_dir else ""),
            category="Folder" if is_dir else categorize_filename(name),
            size=actual_size,
            deleted_or_modified=deleted_str,
            source_kind="recycle_bin",
            health="Excellent",
            original_path=orig_path,
            recycle_payload_path=str(payload_path),
            is_directory=is_dir,
        )
        results.append(item)
        if on_item:
            on_item(item)

    if on_progress:
        on_progress(100.0, f"Quick Scan complete — {len(results)} item(s) found in Recycle Bin.")
    return results


# ── Low-level Read-Only Raw Volume Reader (Windows) ──────────────────────────

class RawVolumeReader:
    """Strict read-only, sector-aligned reader for Windows raw volumes (e.g. ``\\\\.\\D:``) or disk images."""

    def __init__(self, device_path: str, sector_size: int = 512):
        self.device_path = device_path
        self.sector_size = max(512, int(sector_size))
        self._handle = None
        self._py_file: BinaryIO | None = None

    def __enter__(self) -> "RawVolumeReader":
        if IS_WINDOWS and self.device_path.startswith("\\\\.\\"):
            from ctypes import wintypes

            kernel32 = ctypes.windll.kernel32
            GENERIC_READ = 0x80000000
            FILE_SHARE_READ = 0x00000001
            FILE_SHARE_WRITE = 0x00000002
            FILE_SHARE_DELETE = 0x00000004
            OPEN_EXISTING = 3
            FILE_FLAG_SEQUENTIAL_SCAN = 0x08000000
            INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

            kernel32.CreateFileW.argtypes = [
                wintypes.LPCWSTR,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.LPVOID,
                wintypes.DWORD,
                wintypes.DWORD,
                wintypes.HANDLE,
            ]
            kernel32.CreateFileW.restype = ctypes.c_void_p
            kernel32.SetFilePointerEx.argtypes = [
                ctypes.c_void_p,
                ctypes.c_longlong,
                ctypes.POINTER(ctypes.c_longlong),
                wintypes.DWORD,
            ]
            kernel32.SetFilePointerEx.restype = wintypes.BOOL
            kernel32.ReadFile.argtypes = [
                ctypes.c_void_p,
                wintypes.LPVOID,
                wintypes.DWORD,
                ctypes.POINTER(wintypes.DWORD),
                wintypes.LPVOID,
            ]
            kernel32.ReadFile.restype = wintypes.BOOL
            kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
            kernel32.CloseHandle.restype = wintypes.BOOL

            handle = kernel32.CreateFileW(
                self.device_path,
                GENERIC_READ,
                FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
                None,
                OPEN_EXISTING,
                FILE_FLAG_SEQUENTIAL_SCAN,
                None,
            )
            if handle is None or handle == INVALID_HANDLE_VALUE:
                err = ctypes.get_last_error() or kernel32.GetLastError()
                if err == 5:
                    raise PermissionError(
                        f"Access denied opening {self.device_path}. Run Data Recovery as Administrator."
                    )
                raise OSError(f"Could not open raw volume {self.device_path} (Win32 error {err}).")
            self._handle = handle
        else:
            self._py_file = open(self.device_path, "rb")
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    def close(self) -> None:
        if self._handle is not None:
            try:
                ctypes.windll.kernel32.CloseHandle(ctypes.c_void_p(self._handle))
            except Exception as _exc:
                log_swallowed("data_recovery.RawVolumeReader.close", _exc)
            self._handle = None
        if self._py_file is not None:
            try:
                self._py_file.close()
            except Exception as _exc:
                log_swallowed("data_recovery.RawVolumeReader.close", _exc)
            self._py_file = None

    def read_at(self, offset: int, length: int) -> bytes:
        if length <= 0:
            return b""
        if self._py_file is not None:
            self._py_file.seek(offset)
            return self._py_file.read(length)

        if self._handle is None:
            raise OSError("Volume handle is closed.")

        # Windows raw volumes require sector-aligned offsets and read sizes
        sec = self.sector_size
        aligned_start = (offset // sec) * sec
        lead = offset - aligned_start
        aligned_len = ((lead + length + sec - 1) // sec) * sec

        kernel32 = ctypes.windll.kernel32
        new_pos = ctypes.c_longlong(0)
        ok_seek = kernel32.SetFilePointerEx(
            ctypes.c_void_p(self._handle),
            ctypes.c_longlong(aligned_start),
            ctypes.byref(new_pos),
            0,  # FILE_BEGIN
        )
        if not ok_seek:
            return b""

        buf = ctypes.create_string_buffer(aligned_len)
        bytes_read = ctypes.c_ulong(0)
        ok_read = kernel32.ReadFile(
            ctypes.c_void_p(self._handle),
            buf,
            aligned_len,
            ctypes.byref(bytes_read),
            None,
        )
        if not ok_read or bytes_read.value == 0:
            return b""

        raw = buf.raw[: bytes_read.value]
        return raw[lead : lead + length]


# ── Mode 2: Deep NTFS $MFT Deleted-File Scanner ──────────────────────────────

@dataclass
class NTFSBootInfo:
    bytes_per_sector: int
    sectors_per_cluster: int
    cluster_size: int
    total_sectors: int
    mft_lcn: int
    mft_record_size: int


def parse_ntfs_boot_sector(boot: bytes) -> NTFSBootInfo | None:
    """Parse a 512-byte NTFS Volume Boot Record (VBR)."""
    if len(boot) < 512 or boot[3:11] != b"NTFS    ":
        return None
    bytes_per_sector = struct.unpack_from("<H", boot, 11)[0]
    sectors_per_cluster = boot[13]
    total_sectors = struct.unpack_from("<Q", boot, 40)[0]
    mft_lcn = struct.unpack_from("<Q", boot, 48)[0]
    clusters_per_mft_record = struct.unpack_from("<b", boot, 64)[0]

    if bytes_per_sector < 512 or sectors_per_cluster == 0:
        return None
    cluster_size = bytes_per_sector * sectors_per_cluster
    if clusters_per_mft_record < 0:
        mft_record_size = 1 << (-clusters_per_mft_record)
    else:
        mft_record_size = clusters_per_mft_record * cluster_size

    if mft_record_size not in (512, 1024, 2048, 4096):
        mft_record_size = 1024

    return NTFSBootInfo(
        bytes_per_sector=bytes_per_sector,
        sectors_per_cluster=sectors_per_cluster,
        cluster_size=cluster_size,
        total_sectors=total_sectors,
        mft_lcn=mft_lcn,
        mft_record_size=mft_record_size,
    )


def apply_ntfs_usa_fixup(record: bytearray, bytes_per_sector: int = 512) -> bool:
    """Apply NTFS Update Sequence Array (USA) fixups to a raw MFT record in-place."""
    if len(record) < 48 or record[0:4] != b"FILE":
        return False
    usa_offset, usa_count = struct.unpack_from("<HH", record, 4)
    if usa_count < 2 or usa_offset + usa_count * 2 > len(record):
        return True  # Allow records without valid USA if header is intact
    usn = record[usa_offset : usa_offset + 2]
    for idx in range(1, usa_count):
        sector_end = idx * bytes_per_sector - 2
        if sector_end + 2 > len(record):
            break
        if record[sector_end : sector_end + 2] != usn:
            return False
        fixup_pos = usa_offset + idx * 2
        record[sector_end : sector_end + 2] = record[fixup_pos : fixup_pos + 2]
    return True


def parse_ntfs_data_runs(run_bytes: bytes) -> list[tuple[int, int]]:
    """Decode an NTFS non-resident attribute runlist into ``[(lcn, cluster_count), ...]``.

    Sparse runs (where ``offset_len == 0``) are encoded with ``lcn = -1``.
    """
    runs: list[tuple[int, int]] = []
    pos = 0
    current_lcn = 0
    n = len(run_bytes)
    while pos < n:
        header = run_bytes[pos]
        pos += 1
        if header == 0:
            break
        len_size = header & 0x0F
        off_size = (header >> 4) & 0x0F
        if len_size == 0 or pos + len_size + off_size > n:
            break
        cluster_count = int.from_bytes(run_bytes[pos : pos + len_size], "little", signed=False)
        pos += len_size
        if off_size == 0:
            runs.append((-1, cluster_count))
        else:
            delta = int.from_bytes(run_bytes[pos : pos + off_size], "little", signed=True)
            pos += off_size
            current_lcn += delta
            if current_lcn < 0:
                break
            runs.append((current_lcn, cluster_count))
    return runs


def parse_ntfs_mft_record(
    raw_record: bytes,
    record_index: int,
    boot: NTFSBootInfo,
    volume_device: str,
    *,
    include_in_use: bool = False,
) -> RecoverableItem | None:
    """Parse a single MFT record and return a ``RecoverableItem`` if it's a deleted file."""
    if len(raw_record) < 48 or raw_record[0:4] != b"FILE":
        return None
    flags = struct.unpack_from("<H", raw_record, 22)[0]
    in_use = bool(flags & 0x0001)
    is_dir = bool(flags & 0x0002)
    if is_dir:
        return None
    if in_use and not include_in_use:
        return None

    record = bytearray(raw_record)
    if not apply_ntfs_usa_fixup(record, boot.bytes_per_sector):
        return None

    attr_offset = struct.unpack_from("<H", record, 20)[0]
    rec_len = len(record)

    best_name = ""
    best_namespace = -1  # Prefer 1 (Win32) or 3 (Win32+DOS) over 2 (DOS 8.3)
    modified_ft = 0
    file_size = 0
    resident_data = b""
    data_runs: list[tuple[int, int]] = []
    found_data = False

    pos = attr_offset
    while pos + 16 <= rec_len:
        attr_type = struct.unpack_from("<I", record, pos)[0]
        if attr_type == 0xFFFFFFFF:
            break
        attr_len = struct.unpack_from("<I", record, pos + 4)[0]
        if attr_len < 16 or pos + attr_len > rec_len:
            break

        non_resident = record[pos + 8]
        name_len = record[pos + 9]

        if attr_type == 0x10 and non_resident == 0:
            # $STANDARD_INFORMATION
            val_len, val_off = struct.unpack_from("<IH", record, pos + 16)
            vstart = pos + val_off
            if val_len >= 16 and vstart + 16 <= pos + attr_len:
                modified_ft = struct.unpack_from("<Q", record, vstart + 8)[0]

        elif attr_type == 0x30 and non_resident == 0:
            # $FILE_NAME
            val_len, val_off = struct.unpack_from("<IH", record, pos + 16)
            vstart = pos + val_off
            if val_len >= 66 and vstart + 66 <= pos + attr_len:
                fn_len = record[vstart + 64]
                fn_ns = record[vstart + 65]
                fn_end = vstart + 66 + fn_len * 2
                if fn_end <= pos + attr_len:
                    try:
                        candidate_name = bytes(record[vstart + 66 : fn_end]).decode("utf-16-le", errors="ignore")
                    except Exception:
                        candidate_name = ""
                    # Namespace priority: Win32 (1) / Win32+DOS (3) > POSIX (0) > DOS (2)
                    prio = {1: 4, 3: 4, 0: 3, 2: 1}.get(fn_ns, 0)
                    if candidate_name and prio > best_namespace:
                        best_name = candidate_name
                        best_namespace = prio

        elif attr_type == 0x80 and name_len == 0:
            # Unnamed default $DATA stream — skip NTFS-compressed / EFS-encrypted streams
            attr_flags = struct.unpack_from("<H", record, pos + 12)[0]
            if attr_flags & 0x4001:
                pos += attr_len
                continue
            if non_resident == 0:
                val_len, val_off = struct.unpack_from("<IH", record, pos + 16)
                vstart = pos + val_off
                if vstart + val_len <= pos + attr_len:
                    file_size = val_len
                    resident_data = bytes(record[vstart : vstart + val_len])
                    found_data = True
            else:
                if pos + 64 <= rec_len:
                    run_off = struct.unpack_from("<H", record, pos + 32)[0]
                    real_size = struct.unpack_from("<Q", record, pos + 48)[0]
                    runs = parse_ntfs_data_runs(bytes(record[pos + run_off : pos + attr_len]))
                    if runs and real_size > 0:
                        file_size = int(real_size)
                        data_runs = runs
                        found_data = True

        pos += attr_len

    if not best_name or best_name.startswith("$") or not found_data or file_size <= 0:
        return None

    source_kind = "ntfs_resident" if resident_data else "ntfs_runs"
    health = "Excellent" if resident_data else ("Good" if len(data_runs) <= 4 else "Fair")

    return RecoverableItem(
        item_id=f"mft:{record_index}",
        name=best_name,
        category=categorize_filename(best_name),
        size=file_size,
        deleted_or_modified=filetime_to_str(modified_ft),
        source_kind=source_kind,
        health=health,
        original_path=f"{volume_device}\\MFT#{record_index}\\{best_name}",
        volume_device=volume_device,
        resident_data=resident_data,
        cluster_size=boot.cluster_size,
        data_runs=data_runs,
    )


def _extract_mft_extents(mft0_record: bytes, boot: NTFSBootInfo) -> list[tuple[int, int]]:
    """Read the ``$DATA`` runlist of MFT record #0 (``$MFT``) to find all MFT extents."""
    rec = bytearray(mft0_record)
    if not apply_ntfs_usa_fixup(rec, boot.bytes_per_sector):
        return [(boot.mft_lcn, 1024)]
    attr_offset = struct.unpack_from("<H", rec, 20)[0]
    pos = attr_offset
    while pos + 16 <= len(rec):
        attr_type = struct.unpack_from("<I", rec, pos)[0]
        if attr_type == 0xFFFFFFFF:
            break
        attr_len = struct.unpack_from("<I", rec, pos + 4)[0]
        if attr_len < 16 or pos + attr_len > len(rec):
            break
        if attr_type == 0x80 and rec[pos + 8] == 1 and rec[pos + 9] == 0:
            run_off = struct.unpack_from("<H", rec, pos + 32)[0]
            runs = parse_ntfs_data_runs(bytes(rec[pos + run_off : pos + attr_len]))
            if runs:
                return runs
        pos += attr_len
    return [(boot.mft_lcn, 1024)]


_TEXT_EXTENSIONS = {
    ".txt", ".json", ".xml", ".html", ".htm", ".css", ".js", ".ts",
    ".py", ".md", ".csv", ".ini", ".cfg", ".log", ".yaml", ".yml", ".sql",
}

_MAGIC_VALIDATORS: dict[str, Callable[[bytes], bool]] = {
    ".jpg": lambda b: b.startswith(b"\xff\xd8\xff"),
    ".jpeg": lambda b: b.startswith(b"\xff\xd8\xff"),
    ".png": lambda b: b.startswith(b"\x89PNG\r\n\x1a\n"),
    ".gif": lambda b: b.startswith((b"GIF87a", b"GIF89a")),
    ".webp": lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP",
    ".bmp": lambda b: b.startswith(b"BM"),
    ".ico": lambda b: b.startswith(b"\x00\x00\x01\x00"),
    ".pdf": lambda b: b.lstrip().startswith(b"%PDF-"),
    ".zip": lambda b: b.startswith((b"PK\x03\x04", b"PK\x05\x06")),
    ".docx": lambda b: b.startswith(b"PK\x03\x04"),
    ".xlsx": lambda b: b.startswith(b"PK\x03\x04"),
    ".pptx": lambda b: b.startswith(b"PK\x03\x04"),
    ".odt": lambda b: b.startswith(b"PK\x03\x04"),
    ".rar": lambda b: b.startswith(b"Rar!"),
    ".7z": lambda b: b.startswith(b"7z\xbc\xaf\x27\x1c"),
    ".gz": lambda b: b.startswith(b"\x1f\x8b"),
    ".mp4": lambda b: len(b) >= 12 and b[4:8] == b"ftyp",
    ".m4v": lambda b: len(b) >= 12 and b[4:8] == b"ftyp",
    ".m4a": lambda b: len(b) >= 12 and b[4:8] == b"ftyp",
    ".mov": lambda b: len(b) >= 12 and b[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free"),
    ".mkv": lambda b: b.startswith(b"\x1a\x45\xdf\xa3"),
    ".webm": lambda b: b.startswith(b"\x1a\x45\xdf\xa3"),
    ".avi": lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"AVI ",
    ".wav": lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WAVE",
    ".mp3": lambda b: b.startswith((b"ID3", b"\xff\xfb", b"\xff\xf3", b"\xff\xf2", b"\xff\xe3")),
    ".flac": lambda b: b.startswith(b"fLaC"),
    ".ogg": lambda b: b.startswith(b"OggS"),
    ".opus": lambda b: b.startswith(b"OggS"),
    ".exe": lambda b: b.startswith(b"MZ"),
    ".dll": lambda b: b.startswith(b"MZ"),
    ".sqlite": lambda b: b.startswith(b"SQLite format 3\x00"),
    ".db": lambda b: b.startswith(b"SQLite format 3\x00"),
}


def verify_file_header(filename: str, sample: bytes) -> str:
    """Verify whether the first bytes of a deleted file are intact, TRIM-zeroed, or overwritten."""
    if not sample or not any(sample):
        return "TRIM / Zeroed"

    ext = Path(filename).suffix.lower()
    validator = _MAGIC_VALIDATORS.get(ext)
    if validator is not None:
        return "Intact" if validator(sample) else "Overwritten"

    if ext in _TEXT_EXTENSIONS:
        if b"\x00" in sample:
            return "Overwritten"
        printable = sum(1 for ch in sample if 32 <= ch <= 126 or ch in (9, 10, 13) or ch >= 128)
        return "Intact" if (printable / len(sample)) >= 0.85 else "Overwritten"

    return "Good"


def scan_ntfs_deleted(
    device_path: str,
    *,
    max_records: int = 500_000,
    max_results: int = 25_000,
    verify_headers: bool = True,
    cancel_event: threading.Event | None = None,
    on_item: Callable[[RecoverableItem], None] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
) -> list[RecoverableItem]:
    """Walk the NTFS ``$MFT`` in read-only mode to find permanently deleted files."""
    results: list[RecoverableItem] = []

    with RawVolumeReader(device_path) as vol:
        boot_bytes = vol.read_at(0, 512)
        boot = parse_ntfs_boot_sector(boot_bytes)
        if boot is None:
            raise ValueError(
                f"{device_path} is not an NTFS volume. Use 'Raw Carving' for FAT32/exFAT/USB drives."
            )
        vol.sector_size = boot.bytes_per_sector

        mft0_offset = boot.mft_lcn * boot.cluster_size
        mft0 = vol.read_at(mft0_offset, boot.mft_record_size)
        extents = _extract_mft_extents(mft0, boot)

        total_clusters = sum(cnt for lcn, cnt in extents if lcn >= 0)
        est_records = min(max_records, max(1, (total_clusters * boot.cluster_size) // boot.mft_record_size))

        rec_size = boot.mft_record_size
        records_per_chunk = max(64, (1024 * 1024) // rec_size)
        chunk_bytes = records_per_chunk * rec_size

        record_index = 0
        intact_count = 0
        for lcn, cluster_count in extents:
            if cancel_event is not None and cancel_event.is_set():
                break
            if lcn < 0:
                record_index += (cluster_count * boot.cluster_size) // rec_size
                continue

            extent_start = lcn * boot.cluster_size
            extent_bytes = cluster_count * boot.cluster_size
            extent_pos = 0

            while extent_pos < extent_bytes and record_index < max_records and len(results) < max_results:
                if cancel_event is not None and cancel_event.is_set():
                    break
                to_read = min(chunk_bytes, extent_bytes - extent_pos)
                block = vol.read_at(extent_start + extent_pos, to_read)
                if not block:
                    break

                count_in_block = len(block) // rec_size
                for i in range(count_in_block):
                    if record_index >= max_records or len(results) >= max_results:
                        break
                    # Skip NTFS system metadata records 0..23
                    if record_index >= 24:
                        raw_rec = block[i * rec_size : (i + 1) * rec_size]
                        item = parse_ntfs_mft_record(raw_rec, record_index, boot, device_path)
                        if item is not None:
                            if verify_headers:
                                if item.source_kind == "ntfs_resident":
                                    sample = item.resident_data[:512]
                                else:
                                    first_lcn = next((r_lcn for r_lcn, _cnt in item.data_runs if r_lcn >= 0), -1)
                                    if first_lcn >= 0:
                                        sample = vol.read_at(first_lcn * boot.cluster_size, min(512, item.size))
                                    else:
                                        sample = b""
                                item.health = verify_file_header(item.name, sample)
                            if item.health in ("Intact", "Excellent", "Good"):
                                intact_count += 1
                            results.append(item)
                            if on_item:
                                on_item(item)
                    record_index += 1

                extent_pos += len(block)
                if on_progress:
                    pct = min(99.5, (record_index / est_records) * 100.0)
                    on_progress(
                        pct,
                        f"Scanning NTFS MFT: {record_index:,} records checked — {intact_count:,} intact / {len(results):,} total deleted...",
                    )

    if on_progress:
        on_progress(100.0, f"Deep NTFS Scan complete — {intact_count:,} intact file(s) out of {len(results):,} deleted entries.")
    return results


# ── Mode 3: Raw Signature Carving (FAT32 / exFAT / USB / Formatted Drives) ───

_CARVE_SIGNATURES: tuple[dict, ...] = (
    {"ext": ".jpg", "header": b"\xff\xd8\xff\xe0", "footer": b"\xff\xd9", "max_size": 15 * 1024 * 1024},
    {"ext": ".jpg", "header": b"\xff\xd8\xff\xe1", "footer": b"\xff\xd9", "max_size": 15 * 1024 * 1024},
    {"ext": ".png", "header": b"\x89PNG\r\n\x1a\n", "footer": b"IEND\xaeB`\x82", "max_size": 20 * 1024 * 1024},
    {"ext": ".gif", "header": b"GIF89a", "footer": b"\x00;", "max_size": 10 * 1024 * 1024},
    {"ext": ".pdf", "header": b"%PDF-", "footer": b"%%EOF", "max_size": 25 * 1024 * 1024},
    {"ext": ".zip", "header": b"PK\x03\x04", "footer": b"PK\x05\x06", "max_size": 30 * 1024 * 1024},
    {"ext": ".mp3", "header": b"ID3\x03\x00", "footer": None, "max_size": 8 * 1024 * 1024},
    {"ext": ".mp4", "header": b"\x00\x00\x00\x18ftyp", "footer": None, "max_size": 30 * 1024 * 1024},
    {"ext": ".mp4", "header": b"\x00\x00\x00\x20ftyp", "footer": None, "max_size": 30 * 1024 * 1024},
    {"ext": ".wav", "header": b"RIFF", "footer": None, "max_size": 20 * 1024 * 1024},
)


def scan_raw_carving(
    device_path: str,
    *,
    max_scan_bytes: int = 8 * 1024 * 1024 * 1024,  # 8 GB cap by default for speed
    max_results: int = 5000,
    sector_step: int = 4096,
    cancel_event: threading.Event | None = None,
    on_item: Callable[[RecoverableItem], None] | None = None,
    on_progress: Callable[[float, str], None] | None = None,
) -> list[RecoverableItem]:
    """Scan raw volume clusters for known file headers (works on FAT32/exFAT/USB/NTFS)."""
    results: list[RecoverableItem] = []
    chunk_size = 2 * 1024 * 1024  # 2 MB aligned chunks
    offset = 0
    carve_counter = 0

    with RawVolumeReader(device_path) as vol:
        while offset < max_scan_bytes and len(results) < max_results:
            if cancel_event is not None and cancel_event.is_set():
                break
            block = vol.read_at(offset, chunk_size)
            if not block:
                break

            blen = len(block)
            pos = 0
            while pos + 16 <= blen and len(results) < max_results:
                head = block[pos : pos + 12]
                matched = None
                for sig in _CARVE_SIGNATURES:
                    if head.startswith(sig["header"]):
                        if sig["ext"] == ".wav" and block[pos + 8 : pos + 12] != b"WAVE":
                            continue
                        matched = sig
                        break
                if matched is not None:
                    carve_size = 256 * 1024  # default fallback size
                    footer = matched["footer"]
                    if matched["ext"] == ".wav" and pos + 8 <= blen:
                        riff_len = struct.unpack_from("<I", block, pos + 4)[0] + 8
                        carve_size = max(1024, min(matched["max_size"], riff_len))
                    elif footer is not None:
                        fpos = block.find(footer, pos + len(matched["header"]))
                        if fpos != -1:
                            extra = 22 if matched["ext"] == ".zip" else len(footer)
                            carve_size = min(matched["max_size"], (fpos - pos) + extra)
                        else:
                            carve_size = min(matched["max_size"], 2 * 1024 * 1024)
                    else:
                        carve_size = min(matched["max_size"], 2 * 1024 * 1024)

                    carve_counter += 1
                    name = f"carved_{carve_counter:05d}{matched['ext']}"
                    item = RecoverableItem(
                        item_id=f"raw:{offset + pos}",
                        name=name,
                        category=categorize_filename(name),
                        size=carve_size,
                        deleted_or_modified="Carved",
                        source_kind="raw_carve",
                        health="Good" if footer is not None else "Fair",
                        original_path=f"{device_path} @ 0x{offset + pos:X}",
                        volume_device=device_path,
                        raw_offset=offset + pos,
                    )
                    results.append(item)
                    if on_item:
                        on_item(item)
                    # Advance past the start of this carved object
                    pos += max(sector_step, ((carve_size + sector_step - 1) // sector_step) * sector_step)
                else:
                    pos += sector_step

            offset += blen
            if on_progress:
                pct = min(99.5, (offset / max(1, max_scan_bytes)) * 100.0)
                on_progress(
                    pct,
                    f"Raw Carving: {format_size(offset)} scanned, {len(results):,} files found...",
                )

    if on_progress:
        on_progress(100.0, f"Raw Carving complete — {len(results):,} files found.")
    return results


# ── Safe File Recovery ───────────────────────────────────────────────────────

def _unique_dest_path(dest_dir: Path, filename: str) -> Path:
    safe_name = "".join("_" if ch in '<>:"/\\|?*' else ch for ch in filename).strip() or "recovered_file"
    candidate = dest_dir / safe_name
    if not candidate.exists():
        return candidate
    stem = candidate.stem
    suffix = candidate.suffix
    counter = 1
    while True:
        alt = dest_dir / f"{stem}_{counter}{suffix}"
        if not alt.exists():
            return alt
        counter += 1


def recover_item(item: RecoverableItem, dest_dir: Path) -> Path:
    """Recover a single ``RecoverableItem`` into ``dest_dir`` without overwriting existing files."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    clean_name = item.name.removesuffix(" (Folder)")
    target = _unique_dest_path(dest_dir, clean_name)

    if item.source_kind == "recycle_bin":
        src = Path(item.recycle_payload_path)
        if not src.exists():
            raise FileNotFoundError(f"Recycle Bin payload no longer exists: {src}")
        if item.is_directory or src.is_dir():
            shutil.copytree(src, target)
        else:
            shutil.copy2(src, target)
        return target

    if item.source_kind == "ntfs_resident":
        target.write_bytes(item.resident_data[: item.size])
        return target

    if item.source_kind == "ntfs_runs":
        remaining = item.size
        csize = max(512, item.cluster_size)
        with RawVolumeReader(item.volume_device) as vol, target.open("wb") as out:
            for lcn, cluster_count in item.data_runs:
                if remaining <= 0:
                    break
                run_bytes = min(remaining, cluster_count * csize)
                if lcn < 0:
                    # Sparse run -> write zeros
                    zero_chunk = b"\x00" * min(1024 * 1024, run_bytes)
                    written = 0
                    while written < run_bytes:
                        step = min(len(zero_chunk), run_bytes - written)
                        out.write(zero_chunk[:step])
                        written += step
                else:
                    vol_offset = lcn * csize
                    read_so_far = 0
                    while read_so_far < run_bytes:
                        step = min(1024 * 1024, run_bytes - read_so_far)
                        chunk = vol.read_at(vol_offset + read_so_far, step)
                        if not chunk:
                            break
                        out.write(chunk)
                        read_so_far += len(chunk)
                remaining -= run_bytes
        return target

    if item.source_kind == "raw_carve":
        remaining = item.size
        with RawVolumeReader(item.volume_device) as vol, target.open("wb") as out:
            read_so_far = 0
            while read_so_far < remaining:
                step = min(1024 * 1024, remaining - read_so_far)
                chunk = vol.read_at(item.raw_offset + read_so_far, step)
                if not chunk:
                    break
                out.write(chunk)
                read_so_far += len(chunk)
        return target

    raise ValueError(f"Unsupported recovery source kind: {item.source_kind}")
