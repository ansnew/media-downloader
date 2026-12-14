"""Regression checks for the main GUI yt-dlp download pipeline."""

from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path


def _ensure_src_on_path() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    src = repo_root / "src"
    if str(src) not in sys.path:
        sys.path.insert(0, str(src))


def check_static_download_invariants() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    source = (repo_root / "src" / "desktop_tools" / "app" / "media_download.py").read_text(
        encoding="utf-8"
    )
    if "Chrome/91.0.4472.124" in source:
        raise SystemExit("Stale Chrome/91 User-Agent override must not be present in media_download.py")
    required = [
        "'ignoreerrors': False",
        "ydl_opts['remote_components'] = ['ejs:github']",
        "def _is_browser_cookie_read_error(",
        "def _show_messagebox_error_threadsafe(",
        "'ffmpeg_location': ffmpeg_path",
    ]
    for snippet in required:
        if snippet not in source:
            raise SystemExit(f"Missing expected download hardening snippet in media_download.py: {snippet}")
    print("OK download: static yt-dlp configuration invariants verified")


def check_error_classification_and_cookie_fallback() -> None:
    os.environ.setdefault("MEDIA_DOWNLOADER_ALLOW_MULTI_INSTANCE", "1")
    import desktop_tools.app.media_download as hub

    # Anti-bot / login / 403 / 429 / cookie prompts must trigger cookie fallback
    positive_samples = [
        "ERROR: [youtube] abc: Sign in to confirm you’re not a bot. Use --cookies-from-browser",
        "ERROR: [youtube] abc: Sign in to confirm you're not a bot.",
        "ERROR: [vimeo] 123: The web client only works when logged-in. Use --cookies",
        "HTTP Error 403: Forbidden",
        "HTTP Error 429: Too Many Requests",
        "No supported JavaScript runtime could be found",
    ]
    for msg in positive_samples:
        if not hub.is_youtube_bot_or_login_error(Exception(msg)):
            raise SystemExit(f"Expected bot/login classifier to match: {msg}")

    if hub.is_youtube_bot_or_login_error(Exception("HTTP Error 404: Not Found")):
        raise SystemExit("Bot/login classifier should not match plain 404 errors")

    # Local cookie DB errors must be detected and must not overwrite the real site error
    for local_msg in (
        "Failed to decrypt with DPAPI",
        "Could not copy Chrome cookie database",
    ):
        if not hub._is_browser_cookie_read_error(Exception(local_msg)):
            raise SystemExit(f"Expected local cookie DB error classifier to match: {local_msg}")

    orig_sources = hub.get_available_browser_cookie_sources
    orig_ydl = hub.yt_dlp.YoutubeDL
    seen_opts = []

    class FakeYDLPreserveError:
        def __init__(self, opts):
            self.params = dict(opts)
            seen_opts.append(dict(opts))

        def extract_info(self, url, download=False):
            browser = (self.params.get("cookiesfrombrowser") or ("",))[0]
            if browser == "chrome":
                raise RuntimeError("Failed to decrypt with DPAPI")
            raise RuntimeError("Could not copy Chrome cookie database")

    try:
        hub.get_available_browser_cookie_sources = lambda: ["edge", "chrome"]
        hub.yt_dlp.YoutubeDL = FakeYDLPreserveError
        orig_err = RuntimeError("The web client only works when logged-in. Use --cookies")
        res_ydl, res_info, res_err = hub.try_extract_info_with_youtube_fallbacks(
            "https://vimeo.com/1084537",
            {"ignoreerrors": True},
            orig_err,
        )
        if res_ydl is not None or res_info is not None:
            raise SystemExit("Expected cookie fallback to fail when all browsers fail to read DB")
        if res_err is not orig_err:
            raise SystemExit(f"Local DPAPI/DB error overwrote real site error: {res_err!r}")
        if not seen_opts or any(opt.get("ignoreerrors") is not False for opt in seen_opts):
            raise SystemExit(f"Cookie fallback did not force ignoreerrors=False: {seen_opts}")
    finally:
        hub.get_available_browser_cookie_sources = orig_sources
        hub.yt_dlp.YoutubeDL = orig_ydl

    # Verify fallback succeeds when a browser works
    class FakeYDLSuccess:
        def __init__(self, opts):
            self.params = dict(opts)

        def extract_info(self, url, download=False):
            if self.params.get("cookiesfrombrowser") == ("firefox",):
                return {"title": "Sample Video", "id": "abc123"}
            raise RuntimeError("Failed to decrypt with DPAPI")

    try:
        hub.get_available_browser_cookie_sources = lambda: ["firefox", "chrome"]
        hub.yt_dlp.YoutubeDL = FakeYDLSuccess
        res_ydl, res_info, res_err = hub.try_extract_info_with_youtube_fallbacks(
            "https://www.youtube.com/watch?v=jNQXAC9IVRw",
            {"ignoreerrors": False},
            RuntimeError("Sign in to confirm you're not a bot"),
        )
        if res_ydl is None or not res_info or res_err is not None:
            raise SystemExit(f"Expected firefox cookie fallback to succeed, got {(res_ydl, res_info, res_err)}")
        if res_ydl.params.get("cookiesfrombrowser") != ("firefox",):
            raise SystemExit(f"Expected firefox cookies in returned YDL params: {res_ydl.params}")
    finally:
        hub.get_available_browser_cookie_sources = orig_sources
        hub.yt_dlp.YoutubeDL = orig_ydl

    print("OK download: bot/login classifier and browser-cookie fallback verified")


def check_download_media_pipeline_and_thread_safety() -> None:
    os.environ.setdefault("MEDIA_DOWNLOADER_ALLOW_MULTI_INSTANCE", "1")
    import desktop_tools.app.media_download as hub

    # 1. Verify download_media propagates cookies and ffmpeg_location into fallback_opts
    with tempfile.TemporaryDirectory(prefix="md_dl_check_") as tmp_str:
        tmp = Path(tmp_str)
        fake_ffmpeg = tmp / "ffmpeg.exe"
        fake_ffmpeg.write_bytes(b"stub")

        saved_state = (
            hub.downloads_path,
            hub.video_output_dir,
            hub.audio_output_dir,
            hub.playlist_output_dir,
            hub.ffmpeg_path,
            hub.get_available_browser_cookie_sources,
            hub.yt_dlp.YoutubeDL,
            hub.open_path_in_file_manager,
            hub.show_error_dialog,
        )
        recorded_opts = []
        opened_folders = []
        shown_errors = []

        class FakePipelineYDL:
            def __init__(self, opts):
                self.params = dict(opts)
                recorded_opts.append(dict(opts))

            def extract_info(self, url, download=False):
                if not self.params.get("cookiesfrombrowser"):
                    raise hub.yt_dlp.utils.DownloadError(
                        "ERROR: [youtube] jNQXAC9IVRw: Sign in to confirm you're not a bot"
                    )
                return {"title": "Me at the zoo", "id": "jNQXAC9IVRw"}

            def download(self, urls):
                # Fail primary format so fallback_opts path is exercised too
                if self.params.get("format") != "bv*+ba/b":
                    raise hub.yt_dlp.utils.DownloadError("Requested format is not available")
                (tmp / "video" / "Me_at_the_zoo.mp4").write_bytes(b"mp4data")
                return 0

        try:
            hub.downloads_path = tmp
            hub.video_output_dir = tmp / "video"
            hub.audio_output_dir = tmp / "audio"
            hub.playlist_output_dir = tmp / "playlist"
            hub.ffmpeg_path = str(fake_ffmpeg)
            hub.get_available_browser_cookie_sources = lambda: ["firefox"]
            hub.yt_dlp.YoutubeDL = FakePipelineYDL
            hub.open_path_in_file_manager = lambda p: opened_folders.append(p)
            hub.show_error_dialog = lambda title, summary, details="", suggestion="": shown_errors.append(
                (title, summary, details, suggestion)
            )

            hub.download_media(
                False,
                "https://www.youtube.com/watch?v=jNQXAC9IVRw",
                download_options={
                    "video_quality": "best",
                    "audio_quality": "320",
                    "format": "mp4",
                    "is_playlist": False,
                    "max_files": 100,
                },
            )

            if shown_errors:
                raise SystemExit(f"Unexpected error dialog during mocked fallback download: {shown_errors}")
            if len(recorded_opts) < 3:
                raise SystemExit(f"Expected initial + cookie retry + fallback YDL calls, got {len(recorded_opts)}")
            primary_opts = recorded_opts[0]
            fallback_opts = recorded_opts[-1]
            if primary_opts.get("ignoreerrors") is not False:
                raise SystemExit(f"Primary ydl_opts must set ignoreerrors=False, got {primary_opts.get('ignoreerrors')}")
            if "http_headers" in primary_opts:
                raise SystemExit(f"Primary ydl_opts should not override http_headers: {primary_opts['http_headers']}")
            if fallback_opts.get("ffmpeg_location") != str(fake_ffmpeg):
                raise SystemExit(f"Fallback opts missing ffmpeg_location: {fallback_opts}")
            if fallback_opts.get("cookiesfrombrowser") != ("firefox",):
                raise SystemExit(f"Fallback opts did not preserve working cookies: {fallback_opts}")
            if not opened_folders:
                raise SystemExit("Expected output folder to open after successful mocked download")

            # 2. Verify unexpected download exception shows error and does NOT open folder
            opened_folders.clear()
            shown_errors.clear()

            class FakeCrashYDL:
                def __init__(self, opts):
                    self.params = dict(opts)

                def extract_info(self, url, download=False):
                    return {"title": "Crash Case", "id": "crash1"}

                def download(self, urls):
                    raise RuntimeError("Simulated unexpected post-hook failure")

            hub.yt_dlp.YoutubeDL = FakeCrashYDL
            hub.download_media(
                False,
                "https://example.com/watch?v=1",
                download_options={
                    "video_quality": "best",
                    "audio_quality": "320",
                    "format": "mp4",
                    "is_playlist": False,
                    "max_files": 100,
                },
            )
            if not shown_errors:
                raise SystemExit("Expected Unexpected Error dialog on non-DownloadError failure")
            if opened_folders:
                raise SystemExit("Unexpected error must return early and NOT open output folder")
        finally:
            (
                hub.downloads_path,
                hub.video_output_dir,
                hub.audio_output_dir,
                hub.playlist_output_dir,
                hub.ffmpeg_path,
                hub.get_available_browser_cookie_sources,
                hub.yt_dlp.YoutubeDL,
                hub.open_path_in_file_manager,
                hub.show_error_dialog,
            ) = saved_state

    # 3. Verify worker-thread calls to UI helpers marshal via ui_queue instead of touching Tk
    while not hub.ui_queue.empty():
        hub.ui_queue.get_nowait()

    worker_errors = []

    def worker():
        try:
            hub.update_progress(42, "Worker progress")
            hub.hide_loading()
            hub.show_error_dialog("T", "S", "D", "G")
            hub._show_messagebox_error_threadsafe("T2", "M2")
        except Exception as exc:
            worker_errors.append(exc)

    t = threading.Thread(target=worker)
    t.start()
    t.join(timeout=5)
    if worker_errors:
        raise SystemExit(f"Thread-safe UI helpers raised on worker thread: {worker_errors}")
    queued = 0
    while not hub.ui_queue.empty():
        hub.ui_queue.get_nowait()
        queued += 1
    if queued < 4:
        raise SystemExit(f"Expected at least 4 queued UI tasks from worker thread, got {queued}")

    print("OK download: pipeline fallback, error short-circuit, and worker thread-safety verified")


def main() -> None:
    _ensure_src_on_path()
    check_static_download_invariants()
    check_error_classification_and_cookie_fallback()
    check_download_media_pipeline_and_thread_safety()
    print("Download checks passed.")


if __name__ == "__main__":
    main()
