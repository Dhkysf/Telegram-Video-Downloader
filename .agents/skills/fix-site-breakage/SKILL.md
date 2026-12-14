---
name: fix-site-breakage
description: Step-by-step procedure when yt-dlp breaks for a site.
---

# Fix Site Breakage

1. Update `yt-dlp` first:
   - `.venv\Scripts\python.exe -m pip install -U yt-dlp`
2. Bump the minimum `yt-dlp` version in `requirements.txt`.
3. Only write custom extraction if updating `yt-dlp` does not fix the site:
   - Run all network calls inside `public_network_only()`.
   - Check `cancel_event` in loops and use `cancel_event.wait(delay)` for backoff.
   - Return explicit `DownloadResult` / `ProbeResult` (never raise from workers).
4. Add or update tests in `tests/smoke_test.py` (offline) and run any relevant manual live check.
5. Verify:
   - `.venv\Scripts\python.exe tests/smoke_test.py`
   - `.venv\Scripts\python.exe -m compileall -q bot.py tgbot tgbot_tray downloaders tests`
