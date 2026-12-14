---
trigger: glob
globs: "bot.py, tgbot/*.py"
description: "Probe/confirmation flow and Telegram API rules for bot.py and tgbot"
---

## Probe and confirmation flow (tgbot/)

- `handle_text`:
  1. `extract_first_url` + `detect_platform`.
  2. `try_start_job` (cooldown + one active job; no `await` between check and
     set).
  3. `check_link`, which shows the "Memeriksa..." status, then runs
     `probe_link`.
  4. Then either `send_preview`, or `process_download` directly when
     confirmation is off.
  5. Release the user in `finally`.
- `probe_link`:
  1. Hold `state.semaphore` ONLY around `probe_ytdlp`.
  2. If `should_try_browser(platform, result)`, release `state.semaphore`,
     signal any single-flight `on_browser` event, edit the status to
     `BROWSER_TEXT` (swallowing any `TelegramError` so one user's Telegram
     failure cannot abort a shared probe), and run `probe_with_browser`
     outside `state.semaphore` (it already has `_browser_slots`,
     `MAX_BROWSERS=1`). `force_browser=True` also runs without
     `state.semaphore`. This applies only to generic sites, only for
     UNSUPPORTED/NOT_FOUND/UNKNOWN, never for blocked-address or DRM errors,
     and only if Playwright is installed.
  3. If both fail, report the more informative error.
- **Probe cache & single-flight:** `check_link` caches successful `ProbeResult`
  (`error == OK` and non-empty `candidates`) in `state.probe_cache` for
  `PROBE_CACHE_TTL_SECONDS=300` (max `PROBE_CACHE_MAX_ENTRIES=50`, oldest
  evicted). Key is `(normalized URL, platform, mode)` where `mode` is `"auto"`
  or `"browser"` (lowercase scheme+host, `#fragment` dropped, path/query kept).
  Concurrent probes for the same key share `(asyncio.Future, asyncio.Event)`
  in `state.in_flight_probes` (single-flight; no `await` between check and
  set, cleaned up in `finally`). Setting the event wakes waiters so they also
  edit their own status to `BROWSER_TEXT` (best-effort). Errors are never cached.
- For TikTok, a failed yt-dlp probe still returns one candidate marked
  `info_unavailable`, because the scraper may download it anyway.
- **Preview** (`build_preview`):
  - yt-dlp results show title, site, uploader, duration, quality (shortest
    side, so portrait 720x1280 = 720p), and estimated size, with buttons
    ✅ / 🔍 browser (generic only) / ❌. `audio_only` candidates use
    `CONFIRM_AUDIO_QUESTION` and audio wording on the confirm button, chosen
    note, and status text without changing `make_runner(..., audio=...)`.
  - Photo slideshow candidates (`is_photo_set`) show cover photo,
    "🖼️ Slideshow {site} — {n} foto", title, and `CONFIRM_PHOTOS_QUESTION`,
    with `🖼️ Unduh {n} foto` (`ph:TOKEN`), optional `🎵 Audio saja`
    (`au:TOKEN:0` when `audio_available`), and `❌ Batal` (`cx:TOKEN`).
  - Browser results show a page screenshot plus up to 5 numbered candidates
    (⚠️ = likely ad), with buttons "Video N (m:ss)" / ❌.
  - Captions are capped at 1024 chars. If the text is longer, or Telegram
    rejects the thumbnail (`BadRequest`), fall back to a text message.
  - Escape every dynamic value with `html.escape`, and use `parse_mode=HTML`.
- **Buttons:**
  - `callback_data` is `dl:<token>:<index>`, `au:<token>:<index>`, `ph:<token>`, `br:<token>`, or `cx:<token>`.
    It must stay under 64 bytes.
  - `PendingChoice` entries live in `state.pending`. They are one-shot and
    owner-only (compare `update.effective_user.id`), expire after
    `PENDING_TTL_SECONDS`, and are purged whenever a new preview is stored.
  - `handle_choice` re-applies the active-job check-and-set.
  - `finish_preview` removes the keyboard and appends a note. On `dl`/`au`/`ph`,
    `process_download(..., delete_after_success=pending.preview)` deletes the
    preview after a successful upload (kept on any failure). On `cx`,
    `safe_delete(pending.preview)` deletes it right away, falling back to
    `finish_preview(CANCELLED_NOTE)` if `safe_delete` returns `False`. On `br`,
    `check_link(..., replace_preview=pending.preview)` deletes the old preview
    only after the new browser preview is sent (kept if browser probing fails).
  - Always answer the callback query (`_answer`), even on errors.
- **Commands:** `/start`, `/help`, `/ping`, `/health` (registered in
  `build_application()` and `post_init` via `set_my_commands`).
- **Graceful stop & readiness:** `post_init` starts `watch_stop_request(application.stop_running)`
  to poll `stop.request` every 1 s and writes `bot.ready` (`os.getpid()`);
  `post_shutdown` cancels it and removes `bot.ready`, and `main()` clears any
  stale `stop.request` or `bot.ready` at startup.
- **Download runner:** `make_runner()` returns `DOWNLOADERS[platform]` for
  yt-dlp candidates, or `download_browser_stream(candidate, probe, ...)` for
  browser candidates.
- **Disk guard:** `process_download()` checks `free_disk_bytes(TEMP_DIR)` via
  `asyncio.to_thread` before starting a worker; if below `MIN_FREE_DISK_BYTES`
  (`3 * MAX_FILE_SIZE_BYTES`), it aborts with `ErrorCode.DISK_FULL` (`None`
  proceeds). `/health` shows `⚠️` next to free disk when below the minimum.

## Telegram rules (tgbot/)

- `concurrent_updates(True)` is on. Every check-and-set on `state` (cooldown,
  active users, pending) must stay free of `await` between check and set.
- **Retry wrapper `tg_call()`, in this order:**
  1. `RetryAfter`: sleep `retry_after` (int or timedelta), max 2 retries.
  2. `(BadRequest, Forbidden)`: re-raise, never retry. `BadRequest` subclasses
     `NetworkError`, so this order matters.
  3. `(TimedOut, NetworkError)`: backoff, max 2 retries.
- **Uploads** reopen the file inside the retried callable. Use
  `write_timeout=120` and `read_timeout=60`. Use
  `reply_parameters=ReplyParameters(..., allow_sending_without_reply=True)`.
  Link previews are disabled with `LinkPreviewOptions(is_disabled=True)`, not
  `disable_web_page_preview`.
  - `send_photo_set()` sends slideshow images in slide order in chunks of up
    to 10 (`send_media_group` for 2–10 items, `send_photo`/`send_document` for
    1 item), never mixing photos and `document_only` items in one album,
    pausing ~1 s between albums, and resending a chunk as documents if
    Telegram rejects it with `BadRequest`.
- **BadRequest on edit/delete** of status or preview messages is ignored with
  a DEBUG log. `Forbidden` (user blocked the bot) is logged at INFO and the
  flow stops. `safe_delete` also swallows `TelegramError` (WARNING) and returns
  `bool` (`True` on success, `False` otherwise).
- **Error handler** logs `NetworkError`/`TimedOut` (other than `BadRequest`) as a
  1-line `WARNING`, logs other errors with `exc_info=context.error`, and sends a
  generic apology.
- **User-facing strings** live in the `*_TEXT`/`*_NOTE`/`*_QUESTION`
  constants and `ERROR_MESSAGES`: Indonesian, friendly, no paths, tokens, or
  raw errors. New `ErrorCode` values need an `ERROR_MESSAGES` entry.

