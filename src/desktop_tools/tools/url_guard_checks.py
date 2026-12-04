"""Regression checks for URL/redirect guard, SSRF blocking, and updater integrity."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

from desktop_tools.shared.direct_download import DirectDownloadError, probe_direct_download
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


def main() -> None:
    check_loopback_probe_blocked()
    check_blocked_schemes_and_ips()
    check_wheel_updater_fail_closed_sha256()
    print("URL guard checks passed.")


if __name__ == "__main__":
    main()
