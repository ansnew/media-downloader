"""Regression checks for URL/redirect guard, SSRF blocking, and updater integrity."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import tempfile
import threading
from urllib.parse import urlparse

from desktop_tools.shared.direct_download import DirectDownloadError, probe_direct_download
from desktop_tools.shared import ffmpeg
from desktop_tools.shared import pip_updater
from desktop_tools.shared.url_guard import RELEASE_HOSTS, URLBlockedError, validate_http_url


def check_loopback_probe_blocked() -> None:
    """Ensure probe_direct_download blocks loopback URLs with 0 HTTP requests received."""
    hit_count = 0

    class _CountingHandler(BaseHTTPRequestHandler):
        def do_HEAD(self):
            nonlocal hit_count
            hit_count += 1
            self.send_response(200)
            self.end_headers()

        def do_GET(self):
            nonlocal hit_count
            hit_count += 1
            self.send_response(200)
            self.end_headers()

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), _CountingHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        try:
            probe_direct_download(f"http://127.0.0.1:{port}/secret.bin")
        except DirectDownloadError:
            pass
        else:
            raise SystemExit("probe_direct_download unexpectedly allowed a loopback URL")
        if hit_count != 0:
            raise SystemExit(f"Loopback server received {hit_count} request(s); expected 0")
    finally:
        server.shutdown()
        server.server_close()
    print("OK url_guard: loopback probe blocked with 0 requests")


def check_blocked_schemes_and_ips() -> None:
    blocked_urls = [
        "file:///C:/Windows/win.ini",
        "ftp://example.com/file.zip",
        "http://127.0.0.1/test",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/admin",
    ]
    for candidate in blocked_urls:
        try:
            validate_http_url(candidate)
        except URLBlockedError:
            continue
        raise SystemExit(f"validate_http_url failed to block: {candidate}")
    if "www.gyan.dev" not in RELEASE_HOSTS:
        raise SystemExit("www.gyan.dev missing from RELEASE_HOSTS")
    print("OK url_guard: schemes, private IPs, and RELEASE_HOSTS verified")


def check_wheel_updater_fail_closed_sha256() -> None:
    class _FakeResp:
        status_code = 200

        def json(self):
            return {
                "info": {"version": "9999.99.99"},
                "urls": [
                    {
                        "packagetype": "bdist_wheel",
                        "filename": "yt_dlp-9999.99.99-py3-none-any.whl",
                        "url": "https://files.pythonhosted.org/packages/yt_dlp-9999.99.99-py3-none-any.whl",
                        "digests": {"sha256": ""},
                    }
                ],
            }

    orig_req = pip_updater._pypi_request
    logs: list[str] = []
    try:
        pip_updater._pypi_request = lambda _pkg: _FakeResp()
        result = pip_updater.update_packaged_ytdlp(log=logs.append)
    finally:
        pip_updater._pypi_request = orig_req

    if result.get("action") != "unchanged" or not any("refusing unverified update" in m for m in logs):
        raise SystemExit(f"Wheel updater did not fail closed on empty SHA-256: {result!r} logs={logs!r}")
    print("OK url_guard: pip wheel updater fails closed on empty SHA-256")


def check_ffmpeg_mirrors_and_checksum_parsers() -> None:
    if len(ffmpeg.FFMPEG_DOWNLOAD_URLS) < 2:
        raise SystemExit(f"Expected >=2 FFmpeg mirrors, got {ffmpeg.FFMPEG_DOWNLOAD_URLS!r}")
    for mirror in ffmpeg.FFMPEG_DOWNLOAD_URLS:
        if "GyanD/codexffmpeg" in mirror:
            raise SystemExit(f"Dead 404 mirror still present: {mirror}")
        host = (urlparse(mirror).hostname or "").lower()
        if host not in RELEASE_HOSTS:
            raise SystemExit(f"FFmpeg mirror host not in RELEASE_HOSTS: {mirror}")

    btbn_manifest = (
        "87061489faf000443dd6d4e61132a14f5d79ddd1e8ee6c64f8d59b51ca358c16  ffmpeg-master-latest-win64-gpl-shared.zip\n"
        "9690838eea9d79510e7d58ab75f3154ffd1f1ba3bff69a2120fd112233445566  *ffmpeg-master-latest-win64-gpl.zip\n"
        "not-a-valid-hex  ffmpeg-bad.zip\n"
    )
    parsed_btbn = ffmpeg._parse_btbn_checksums(btbn_manifest, "ffmpeg-master-latest-win64-gpl.zip")
    if parsed_btbn != "9690838eea9d79510e7d58ab75f3154ffd1f1ba3bff69a2120fd112233445566":
        raise SystemExit(f"Unexpected BtbN parsed digest: {parsed_btbn!r}")
    if ffmpeg._parse_btbn_checksums(btbn_manifest, "ffmpeg-bad.zip") != "":
        raise SystemExit("BtbN parser accepted invalid non-hex digest")

    gyan_digest = "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd"
    if ffmpeg._parse_single_sha256(f"  {gyan_digest}  ffmpeg-release-essentials.zip\n") != gyan_digest:
        raise SystemExit("gyan.dev single SHA-256 parser failed")
    if ffmpeg._parse_single_sha256("<html>404 Not Found</html>") != "":
        raise SystemExit("gyan.dev parser accepted invalid non-hex input")
    print("OK url_guard: FFmpeg mirrors and checksum parsers verified")


def check_ffmpeg_download_fail_closed_and_corrupt_rejected() -> None:
    orig_is_win = ffmpeg.IS_WINDOWS
    orig_get_dir = ffmpeg.get_managed_ffmpeg_dir
    orig_fetch_sha = ffmpeg._fetch_expected_ffmpeg_sha256
    orig_open_stream = ffmpeg.open_validated_stream

    with tempfile.TemporaryDirectory() as tmp_str:
        tmp = Path(tmp_str)

        # Case A: Missing checksum must fail closed BEFORE opening download stream
        stream_called = False
        logs_a: list[str] = []

        def _fake_stream(*_args, **_kwargs):
            nonlocal stream_called
            stream_called = True
            raise AssertionError("open_validated_stream should not be called when checksum is missing")

        try:
            ffmpeg.IS_WINDOWS = True
            ffmpeg.get_managed_ffmpeg_dir = lambda: tmp
            ffmpeg._fetch_expected_ffmpeg_sha256 = lambda _u: ""
            ffmpeg.open_validated_stream = _fake_stream
            res_a = ffmpeg.download_managed_ffmpeg(logger=logs_a.append)
        finally:
            ffmpeg.IS_WINDOWS = orig_is_win
            ffmpeg.get_managed_ffmpeg_dir = orig_get_dir
            ffmpeg._fetch_expected_ffmpeg_sha256 = orig_fetch_sha
            ffmpeg.open_validated_stream = orig_open_stream

        if res_a != (None, None) or stream_called or not any("refusing unverified FFmpeg download" in m for m in logs_a):
            raise SystemExit(f"FFmpeg downloader did not fail closed on missing checksum: res={res_a!r} logs={logs_a!r}")

        # Case B: Corrupted archive must be rejected and unlinked before extraction
        class _CorruptResp:
            headers = {"content-length": "11"}

            def raise_for_status(self):
                return None

            def iter_content(self, _chunk_size):
                yield b"corrupt-zip"

            def close(self):
                return None

        logs_b: list[str] = []
        try:
            ffmpeg.IS_WINDOWS = True
            ffmpeg.get_managed_ffmpeg_dir = lambda: tmp
            ffmpeg._fetch_expected_ffmpeg_sha256 = lambda _u: "0" * 64
            ffmpeg.open_validated_stream = lambda *_args, **_kwargs: _CorruptResp()
            res_b = ffmpeg.download_managed_ffmpeg(logger=logs_b.append)
        finally:
            ffmpeg.IS_WINDOWS = orig_is_win
            ffmpeg.get_managed_ffmpeg_dir = orig_get_dir
            ffmpeg._fetch_expected_ffmpeg_sha256 = orig_fetch_sha
            ffmpeg.open_validated_stream = orig_open_stream

        if (
            res_b != (None, None)
            or (tmp / "ffmpeg.zip").exists()
            or not any("SHA-256 checksum mismatch" in m for m in logs_b)
        ):
            raise SystemExit(f"Corrupt FFmpeg archive was not rejected/unlinked: res={res_b!r} logs={logs_b!r}")

    print("OK url_guard: FFmpeg downloader fails closed and rejects corrupt zip")


def main() -> None:
    check_loopback_probe_blocked()
    check_blocked_schemes_and_ips()
    check_wheel_updater_fail_closed_sha256()
    check_ffmpeg_mirrors_and_checksum_parsers()
    check_ffmpeg_download_fail_closed_and_corrupt_rejected()
    print("URL guard checks passed.")


if __name__ == "__main__":
    main()
