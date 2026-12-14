# Architecture & Design Decisions

- **Long polling, single process, no database**
  - **Decision:** Run as a single-process `python-telegram-bot` long-polling app with in-memory state and temp files.
  - **Why:** Personal bot running on the owner's Windows home PC; no public webhook endpoint or persistence is needed.
  - **Consequence:** Pending choices and probe cache reset on restart; zero external infrastructure to maintain.

- **50 MB upload cap & resolution step-down**
  - **Decision:** Cap downloads at 50 MB (`MAX_FILE_SIZE_BYTES`) and step down `720p` -> `480p` -> `360p` -> `240p`.
  - **Why:** Telegram Bot API rejects bot uploads over 50 MB.
  - **Consequence:** Larger videos automatically retry at lower resolutions instead of failing immediately.

- **Confirm before download**
  - **Decision:** Show a preview with owner-only inline buttons and a 15-minute TTL (`PENDING_TTL_SECONDS = 900`); can be disabled via `CONFIRM_BEFORE_DOWNLOAD`, in which case `auto_pick()` never picks `likely_ad`.
  - **Why:** Prevents unwanted downloads and accidental ad downloads.
  - **Consequence:** Extra round-trip per link when confirmation is on.

- **Public-network socket guard**
  - **Decision:** Allow any public HTTP/HTTPS site via `yt-dlp`, wrapped in `public_network_only()` (`install_network_guard()`).
  - **Why:** The bot runs on a home LAN and must never reach loopback, RFC1918, link-local, or CGNAT addresses (even via redirects or DNS tricks).
  - **Consequence:** All `downloaders/` network code must run inside `public_network_only()`.

- **Playwright Edge behind `GuardProxy`**
  - **Decision:** Use headless Microsoft Edge (`channel="msedge"`) behind local `GuardProxy`, one browser at a time (`MAX_BROWSERS = 1`), with `service_workers="block"`.
  - **Why:** Playwright request routing does not see HTTP redirects, and Chromium is a separate process outside the Python socket guard.
  - **Consequence:** All browser traffic is IP-checked by `GuardProxy`; never launch a browser without it.

- **In-Python stream metadata & `hls_prefer_native`**
  - **Decision:** Parse HLS/DASH/MP4 metadata in Python (`streaminfo.py`), and set `hls_prefer_native=True` with `pycryptodomex` installed.
  - **Why:** External tools (`ffprobe`/`ffmpeg` on remote URLs) would bypass the socket guard (audit #1).
  - **Consequence:** `ffmpeg` is only ever invoked on local files in `TEMP_DIR`.

- **5-minute probe cache & single-flight**
  - **Decision:** Cache successful `ProbeResult`s for `PROBE_CACHE_TTL_SECONDS = 300` and share concurrent in-flight probes; never cache errors or `info_unavailable`.
  - **Why:** Avoids redundant `yt-dlp` / browser work when the same link is sent multiple times.
  - **Consequence:** Transient failures are retried immediately on the next request.

- **Semaphore scope**
  - **Decision:** `state.semaphore` wraps only `probe_ytdlp`, not `probe_with_browser` (audit #9).
  - **Why:** The browser already has its own `_browser_slots` (`MAX_BROWSERS = 1`); holding both would starve `yt-dlp` jobs.
  - **Consequence:** `yt-dlp` probes can proceed while a browser probe is waiting or running.

- **150 MB free-disk guard**
  - **Decision:** Check `free_disk_bytes(TEMP_DIR)` before starting a download; abort with `ErrorCode.DISK_FULL` below `MIN_FREE_DISK_BYTES` (`3 * MAX_FILE_SIZE_BYTES` = 150 MB).
  - **Why:** Prevents mid-download disk-full crashes and gives the user a clear message.
  - **Consequence:** Downloads refuse cleanly when the host disk is low.

- **TikTok video fallback & photo slideshows**
  - **Decision:** Use `ssstik.io` fallback for TikTok videos; for photo slideshows (`tiktok_photos.py`), rewrite `/photo/<id>` to `/video/<id>` and use `TikTokIE._extract_web_data_and_status()` with a `requests.Session` fallback.
  - **Why:** `yt-dlp` treats `/photo/` as out of scope and only exposes background audio on `/video/`.
  - **Consequence:** Slideshows work end-to-end, with a fallback if `yt-dlp`'s private method changes.

- **Slideshow photo albums**
  - **Decision:** Send slideshow images in slide order as Telegram photo albums of up to 10 (`send_photo_set()`), falling back to documents if oversized or rejected.
  - **Why:** Telegram groups up to 10 photos cleanly in chat and recompresses photos; oversized/non-standard images need document fallback.
  - **Consequence:** Very large slideshows arrive as multiple albums or documents.

- **Preview lifecycle**
  - **Decision:** Delete the confirmation preview after a successful download or cancel; keep it on failure.
  - **Why:** Keeps the chat tidy on success while letting the user see what failed.
  - **Consequence:** Failed downloads leave their preview message in chat.

- **Windows tray app**
  - **Decision:** Use `tray_app.pyw` (`pystray` + `tkinter`) instead of `start_bot.bat` / `stop_bot.bat` / `start_bot_hidden.vbs`; turn blue only after `bot.ready` matches the process PID.
  - **Why:** Reliable single-instance supervision, graceful stop, log rotation, and accurate readiness status.
  - **Consequence:** Legacy batch/VBS launchers were removed.

- **`config.py` loading quirk**
  - **Decision:** Execute `config.py` only when `TELEGRAM_BOT_TOKEN` is not set in the environment.
  - **Why:** Allows the owner to keep `os.environ.setdefault(...)` options alongside the token in `config.py`.
  - **Consequence:** `load_token()` must always run before `load_settings()`.

- **SemVer & GitHub web UI releases**
  - **Decision:** Version with SemVer starting at `v1.0.0`; create tags and GitHub Releases from the GitHub web UI.
  - **Why:** Simple, explicit release flow for a personal repo.
  - **Consequence:** Release commits (`chore(release): vX.Y.Z`) do not include git tags.

- **Git commit history**
  - **Decision:** Keep old non-conventional commit messages as-is; enforce Conventional Commits going forward.
  - **Why:** Rewriting public history is not worth the disruption.
  - **Consequence:** Early history is mixed; new commits follow `type(section): description`.

- **Out of scope unless requested**
  - **Decision:** Do not add CI, Linux-safe tray tests, or history rewrites unless the owner explicitly asks.
  - **Why:** Personal Windows-hosted project; keep maintenance minimal.
  - **Consequence:** Tray process-tree tests remain Windows-only.
