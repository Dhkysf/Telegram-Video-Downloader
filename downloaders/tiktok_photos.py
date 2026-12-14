"""TikTok photo-slideshow fetcher and downloader.

yt-dlp treats TikTok ``/photo/<id>`` URLs as unsupported, while the same post
under ``/video/<id>`` exposes only the background audio. This module extracts
``imagePost`` metadata via yt-dlp's TikTok extractor (with a plain
``requests`` + ``__UNIVERSAL_DATA_FOR_REHYDRATION__`` fallback) and streams
the slide images into ``TEMP_DIR``. Never imports ``telegram`` and never raises.
"""

from __future__ import annotations

import errno
import json
import logging
import re
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlparse

import requests
import yt_dlp
from yt_dlp.utils import DownloadError, ExtractorError

from .common import (
    BLOCKED_ADDRESS_MESSAGE,
    BROWSER_USER_AGENT,
    HTTP_CONNECT_TIMEOUT,
    HTTP_READ_TIMEOUT,
    MAX_FILE_SIZE_BYTES,
    MAX_PHOTO_SIZE_BYTES,
    MAX_SOURCE_ATTEMPTS,
    TEMP_DIR,
    BlockedAddressError,
    DownloadResult,
    ErrorCode,
    PhotoFile,
    backoff_delay,
    cleanup_job,
    public_network_only,
)
from .tiktok import normalize_tiktok_url

logger = logging.getLogger(__name__)

MAX_TIKTOK_PHOTOS: int = 35
DOWNLOAD_CHUNK_SIZE: int = 256 * 1024
REQUEST_TIMEOUT: tuple[float, float] = (HTTP_CONNECT_TIMEOUT, HTTP_READ_TIMEOUT)
REHYDRATION_SCRIPT_RE = re.compile(
    r'<script[^>]+id=["\']__UNIVERSAL_DATA_FOR_REHYDRATION__["\'][^>]*>(.*?)</script>',
    re.DOTALL | re.IGNORECASE,
)
IMAGE_MIME_TO_EXT: dict[str, str] = {
    "image/jpeg": "jpg",
    "image/jpg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}
PRIVATE_STATUS_CODES: frozenset[int] = frozenset({10203, 10222, 10223})


@dataclass(frozen=True)
class PhotoPost:
    """Metadata and slide URLs for a TikTok photo-slideshow post."""

    post_id: str
    title: str
    cover_url: str
    image_urls: tuple[tuple[str, ...], ...]
    widths: tuple[int, ...] = ()
    heights: tuple[int, ...] = ()


def _sleep_cancel(delay: float, cancel_event: Optional[threading.Event]) -> bool:
    """Sleep for ``delay`` seconds; return True if cancelled."""
    if cancel_event is not None:
        return cancel_event.wait(delay)
    time.sleep(delay)
    return False


def _extract_via_ytdlp_ie(
    video_url: str, post_id: str
) -> tuple[Optional[dict[str, Any]], Optional[int]]:
    """Use yt-dlp's TikTok extractor to bypass TikTok's web challenge."""
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "socket_timeout": 30}) as ydl:
        ie = ydl.get_info_extractor("TikTok")
        # Private yt-dlp API: caller falls back to requests on AttributeError/TypeError/ExtractorError.
        return ie._extract_web_data_and_status(video_url, post_id, fatal=False)


def _extract_via_requests(
    video_url: str, cancel_event: Optional[threading.Event]
) -> tuple[Optional[dict[str, Any]], Optional[int], ErrorCode, str]:
    """Fetch ``video_url`` with a persistent Session and parse rehydration JSON."""
    last_code = ErrorCode.NETWORK
    last_detail = "no attempt"
    with requests.Session() as session:
        session.headers.update(
            {"User-Agent": BROWSER_USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
        )
        for attempt in range(1, MAX_SOURCE_ATTEMPTS + 1):
            if cancel_event is not None and cancel_event.is_set():
                return None, None, ErrorCode.TIMEOUT, "cancelled"
            try:
                response = session.get(video_url, timeout=REQUEST_TIMEOUT, allow_redirects=True)
            except (requests.Timeout, requests.ConnectionError) as exc:
                if BLOCKED_ADDRESS_MESSAGE in str(exc):
                    return None, None, ErrorCode.UNSUPPORTED, BLOCKED_ADDRESS_MESSAGE
                last_code, last_detail = ErrorCode.NETWORK, type(exc).__name__
            except requests.RequestException as exc:
                return None, None, ErrorCode.UNKNOWN, f"request failed: {type(exc).__name__}"
            else:
                try:
                    status = response.status_code
                    final_url = (response.url or "").lower()
                    if "/login" in final_url or status in (401, 403):
                        return None, None, ErrorCode.PRIVATE_OR_LOGIN, f"HTTP {status} / login redirect"
                    if status == 404:
                        return None, None, ErrorCode.NOT_FOUND, "HTTP 404"
                    if status == 429 or status >= 500:
                        last_code = ErrorCode.RATE_LIMITED if status == 429 else ErrorCode.NETWORK
                        last_detail = f"HTTP {status}"
                    elif status >= 400:
                        return None, None, ErrorCode.UNKNOWN, f"HTTP {status}"
                    else:
                        match = REHYDRATION_SCRIPT_RE.search(response.text or "")
                        if match:
                            data = json.loads(match.group(1))
                            detail = data.get("__DEFAULT_SCOPE__", {}).get("webapp.video-detail", {})
                            item_struct = detail.get("itemInfo", {}).get("itemStruct")
                            status_code = detail.get("statusCode")
                            status_msg = str(detail.get("statusMsg") or "")
                            if isinstance(item_struct, dict) and item_struct:
                                return item_struct, status_code, ErrorCode.OK, "requests"
                            if status_code not in (None, 0):
                                code = _map_status_code(status_code, status_msg)
                                return None, status_code, code, status_msg or f"statusCode={status_code}"
                        last_code = ErrorCode.UNKNOWN
                        last_detail = "challenge or missing rehydration data"
                except (ValueError, TypeError) as exc:
                    last_code, last_detail = ErrorCode.UNKNOWN, f"parse error: {type(exc).__name__}"
                finally:
                    response.close()
            if attempt < MAX_SOURCE_ATTEMPTS and _sleep_cancel(backoff_delay(attempt), cancel_event):
                return None, None, ErrorCode.TIMEOUT, "cancelled during backoff"
    return None, None, last_code, last_detail


def _map_status_code(status_code: Any, message: str = "") -> ErrorCode:
    """Map TikTok's ``statusCode`` to an ``ErrorCode``."""
    lowered = message.lower()
    if status_code in PRIVATE_STATUS_CODES or "private" in lowered or "login" in lowered:
        return ErrorCode.PRIVATE_OR_LOGIN
    return ErrorCode.NOT_FOUND


def _first_http_url(url_list: Any) -> str:
    """Return the first http(s) URL from a TikTok ``urlList``."""
    if not isinstance(url_list, list):
        return ""
    for item in url_list:
        if isinstance(item, str) and item.startswith(("http://", "https://")):
            return item
    return ""


def _parse_photo_post(item_struct: dict[str, Any], fallback_post_id: str) -> Optional[PhotoPost]:
    """Build a ``PhotoPost`` from ``itemStruct``, or return None if not a photo post."""
    image_post = item_struct.get("imagePost")
    if not isinstance(image_post, dict):
        return None
    raw_images = image_post.get("images")
    if not isinstance(raw_images, list) or not raw_images:
        return None

    image_urls: list[tuple[str, ...]] = []
    widths: list[int] = []
    heights: list[int] = []
    for entry in raw_images:
        if not isinstance(entry, dict):
            continue
        raw_list = (entry.get("imageURL") or {}).get("urlList") or []
        urls = tuple(u for u in raw_list if isinstance(u, str) and u.startswith(("http://", "https://")))
        if not urls:
            continue
        image_urls.append(urls)
        widths.append(int(entry.get("imageWidth") or 0))
        heights.append(int(entry.get("imageHeight") or 0))

    if not image_urls:
        return None

    cover_url = _first_http_url(((image_post.get("cover") or {}).get("imageURL") or {}).get("urlList"))
    if not cover_url:
        cover_url = _first_http_url(((image_post.get("shareCover") or {}).get("imageURL") or {}).get("urlList"))
    if not cover_url:
        cover_url = image_urls[0][0]

    title = str(image_post.get("title") or item_struct.get("desc") or "").strip()
    post_id = str(item_struct.get("id") or fallback_post_id)
    return PhotoPost(
        post_id=post_id,
        title=title,
        cover_url=cover_url,
        image_urls=tuple(image_urls),
        widths=tuple(widths),
        heights=tuple(heights),
    )


def _fetch_photo_post_detailed(
    url: str, cancel_event: Optional[threading.Event]
) -> tuple[Optional[PhotoPost], ErrorCode, str]:
    """Fetch and parse a TikTok photo post, returning ``(post, error_code, detail)``."""
    with public_network_only():
        canonical_url, post_id, _ = normalize_tiktok_url(url, cancel_event)
        if not post_id:
            return None, ErrorCode.UNSUPPORTED, "not a TikTok post URL"
        if cancel_event is not None and cancel_event.is_set():
            return None, ErrorCode.TIMEOUT, "cancelled"

        item_struct: Optional[dict[str, Any]] = None
        status_code: Optional[int] = None
        try:
            item_struct, status_code = _extract_via_ytdlp_ie(canonical_url, post_id)
        except BlockedAddressError:
            return None, ErrorCode.UNSUPPORTED, BLOCKED_ADDRESS_MESSAGE
        except (AttributeError, TypeError, ExtractorError, DownloadError) as exc:
            logger.debug("yt-dlp TikTok IE extract failed, falling back to requests: %s", exc)

        if isinstance(item_struct, dict) and item_struct:
            return _parse_photo_post(item_struct, post_id), ErrorCode.OK, "ytdlp_ie"
        if status_code not in (None, 0):
            return None, _map_status_code(status_code), f"ytdlp_ie statusCode={status_code}"

        item_struct, _sc, code, detail = _extract_via_requests(canonical_url, cancel_event)
        if isinstance(item_struct, dict) and item_struct:
            return _parse_photo_post(item_struct, post_id), ErrorCode.OK, detail
        return None, code, detail


def fetch_tiktok_photo_post(
    url: str, cancel_event: Optional[threading.Event] = None
) -> Optional[PhotoPost]:
    """Fetch metadata and slide URLs for a TikTok photo post (blocking; never raises)."""
    try:
        post, _code, _detail = _fetch_photo_post_detailed(url, cancel_event)
        return post
    except Exception:
        logger.warning("fetch_tiktok_photo_post crashed for %s", urlparse(url).path, exc_info=True)
        return None


def _ext_from_content_type(content_type: str) -> tuple[str, bool]:
    """Return ``(extension, document_only)`` for an HTTP ``Content-Type`` header."""
    mime = content_type.split(";", 1)[0].strip().lower()
    ext = IMAGE_MIME_TO_EXT.get(mime)
    if ext:
        return ext, False
    return "bin", True


def _is_disk_full(exc: OSError) -> bool:
    """Return True if ``exc`` indicates ENOSPC / disk full."""
    return exc.errno == errno.ENOSPC or getattr(exc, "winerror", None) in (39, 112)


def download_tiktok_photos(
    post: PhotoPost, job_id: str, cancel_event: Optional[threading.Event] = None
) -> DownloadResult:
    """Download all slides of ``post`` into ``TEMP_DIR`` under ``job_id`` prefix.

    Never raises; cleans up all ``job_id`` files on fatal abort (``TOO_LARGE``,
    ``TIMEOUT``, ``DISK_FULL``, ``UNSUPPORTED``, or all slides failing).
    """
    slides = post.image_urls[:MAX_TIKTOK_PHOTOS]
    if not slides:
        return DownloadResult(None, ErrorCode.NOT_FOUND, "no slides in PhotoPost")

    photos: list[PhotoFile] = []
    total_written = 0
    skipped = 0
    last_fail_code = ErrorCode.UNKNOWN
    last_fail_detail = "all slides failed"

    try:
        TEMP_DIR.mkdir(parents=True, exist_ok=True)
        with public_network_only(), requests.Session() as session:
            session.headers.update(
                {"User-Agent": BROWSER_USER_AGENT, "Accept-Language": "en-US,en;q=0.9"}
            )
            for idx, raw_mirrors in enumerate(slides, start=1):
                mirrors = (raw_mirrors,) if isinstance(raw_mirrors, str) else raw_mirrors
                part_path = TEMP_DIR / f"{job_id}_{idx:02d}.part"
                slide_saved: Optional[PhotoFile] = None

                for mirror_url in mirrors:
                    if cancel_event is not None and cancel_event.is_set():
                        cleanup_job(job_id)
                        return DownloadResult(None, ErrorCode.TIMEOUT, "cancelled")

                    try:
                        response = session.get(mirror_url, timeout=REQUEST_TIMEOUT, stream=True)
                    except (requests.Timeout, requests.ConnectionError) as exc:
                        if BLOCKED_ADDRESS_MESSAGE in str(exc):
                            cleanup_job(job_id)
                            return DownloadResult(None, ErrorCode.UNSUPPORTED, BLOCKED_ADDRESS_MESSAGE)
                        last_fail_code = ErrorCode.NETWORK
                        last_fail_detail = type(exc).__name__
                        continue
                    except requests.RequestException as exc:
                        last_fail_code = ErrorCode.UNKNOWN
                        last_fail_detail = type(exc).__name__
                        continue

                    try:
                        if response.status_code == 429:
                            last_fail_code = ErrorCode.RATE_LIMITED
                            last_fail_detail = "HTTP 429"
                            continue
                        if response.status_code >= 500:
                            last_fail_code = ErrorCode.NETWORK
                            last_fail_detail = f"HTTP {response.status_code}"
                            continue
                        if response.status_code >= 400:
                            last_fail_detail = f"HTTP {response.status_code}"
                            continue

                        declared = response.headers.get("Content-Length")
                        if declared and declared.isdigit():
                            if total_written + int(declared) > MAX_FILE_SIZE_BYTES:
                                cleanup_job(job_id)
                                return DownloadResult(None, ErrorCode.TOO_LARGE, "total size exceeds 50 MB")

                        ext, doc_only = _ext_from_content_type(response.headers.get("Content-Type", ""))
                        slide_written = 0
                        aborted: Optional[DownloadResult] = None
                        with open(part_path, "wb") as handle:
                            for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                                if cancel_event is not None and cancel_event.is_set():
                                    aborted = DownloadResult(None, ErrorCode.TIMEOUT, "cancelled")
                                    break
                                if not chunk:
                                    continue
                                slide_written += len(chunk)
                                if total_written + slide_written > MAX_FILE_SIZE_BYTES:
                                    aborted = DownloadResult(None, ErrorCode.TOO_LARGE, "total size exceeded 50 MB")
                                    break
                                handle.write(chunk)
                        if aborted is not None:
                            cleanup_job(job_id)
                            return aborted

                        if slide_written == 0:
                            part_path.unlink(missing_ok=True)
                            last_fail_detail = "empty image response"
                            continue

                        if slide_written > MAX_PHOTO_SIZE_BYTES:
                            doc_only = True

                        final_path = TEMP_DIR / f"{job_id}_{idx:02d}.{ext}"
                        part_path.replace(final_path)
                        total_written += slide_written
                        slide_saved = PhotoFile(final_path, document_only=doc_only)
                        break
                    except requests.RequestException as exc:
                        part_path.unlink(missing_ok=True)
                        last_fail_code = ErrorCode.NETWORK
                        last_fail_detail = type(exc).__name__
                    except OSError as exc:
                        part_path.unlink(missing_ok=True)
                        if _is_disk_full(exc):
                            cleanup_job(job_id)
                            return DownloadResult(None, ErrorCode.DISK_FULL, f"disk full: {exc}")
                        raise
                    finally:
                        response.close()

                if slide_saved is not None:
                    photos.append(slide_saved)
                else:
                    skipped += 1

        if not photos:
            cleanup_job(job_id)
            return DownloadResult(None, last_fail_code, last_fail_detail)

        if skipped:
            logger.warning("Job %s: %d of %d TikTok photo(s) skipped", job_id, skipped, len(slides))
            detail = f"tiktok_photos:{len(photos)}/{len(slides)} ({skipped} skipped)"
        else:
            detail = f"tiktok_photos:{len(photos)}"
        return DownloadResult(photos[0].path, ErrorCode.OK, detail, photos=tuple(photos))
    except Exception as exc:
        logger.warning("download_tiktok_photos crashed for job %s", job_id, exc_info=True)
        cleanup_job(job_id)
        return DownloadResult(None, ErrorCode.UNKNOWN, f"{type(exc).__name__}: {exc}"[:500])


def download_tiktok_photos_job(
    url: str, job_id: str, cancel_event: Optional[threading.Event] = None
) -> DownloadResult:
    """Fetch a TikTok photo post and download its slides in one call."""
    try:
        post, code, detail = _fetch_photo_post_detailed(url, cancel_event)
        if post is None:
            return DownloadResult(None, ErrorCode.NOT_FOUND if code is ErrorCode.OK else code, detail)
        return download_tiktok_photos(post, job_id, cancel_event)
    except Exception as exc:
        logger.warning("download_tiktok_photos_job crashed for job %s", job_id, exc_info=True)
        cleanup_job(job_id)
        return DownloadResult(None, ErrorCode.UNKNOWN, f"{type(exc).__name__}: {exc}"[:500])
