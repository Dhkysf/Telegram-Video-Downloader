#!/usr/bin/env python3
"""Live manual test for TikTok photo-slideshow fetching and downloading.

Skipped unless ``--live`` is passed. Not run by ``tests/smoke_test.py``.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from downloaders import (  # noqa: E402
    TEMP_DIR,
    cleanup_job,
    download_tiktok_photos,
    fetch_tiktok_photo_post,
    install_network_guard,
    new_job_id,
)


def main() -> int:
    """Fetch and download a public TikTok photo slideshow, then clean up."""
    parser = argparse.ArgumentParser(description="Live test for TikTok photo slideshows.")
    parser.add_argument("url", nargs="?", default="", help="Public TikTok photo/video slideshow URL")
    parser.add_argument("--live", action="store_true", help="Actually hit the network")
    args = parser.parse_args()

    if not args.live:
        print("Skipped (pass --live <url> to run against the network).")
        return 0
    if not args.url:
        print("Error: a TikTok URL is required with --live.", file=sys.stderr)
        return 2

    install_network_guard()
    job_id = new_job_id("live_tt_photo")
    try:
        post = fetch_tiktok_photo_post(args.url)
        if post is None:
            print("Failed: fetch_tiktok_photo_post returned None.", file=sys.stderr)
            return 1
        print(f"Post {post.post_id}: {len(post.image_urls)} slides, title={post.title!r}")
        result = download_tiktok_photos(post, job_id)
        if not result.ok:
            print(f"Failed: {result.error.name} ({result.detail})", file=sys.stderr)
            return 1
        print(f"Downloaded {len(result.photos)} files ({result.detail}):")
        for idx, photo in enumerate(result.photos, start=1):
            size = photo.path.stat().st_size
            print(f"  [{idx}] {photo.path.name}: {size} bytes (document_only={photo.document_only})")
    finally:
        cleanup_job(job_id)

    leftovers = list(TEMP_DIR.glob(f"{job_id}*"))
    if leftovers:
        print(f"Error: leftovers remain in TEMP_DIR: {leftovers}", file=sys.stderr)
        return 1
    print("Cleanup verified: 0 leftovers.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
