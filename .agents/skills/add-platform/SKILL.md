---
name: add-platform
description: Step-by-step procedure to add a dedicated media platform to the bot.
---

# Add a Dedicated Platform

1. Add the platform's domains to `PLATFORM_DOMAINS` and its display name to `PLATFORM_NAMES` in `tgbot/links.py`.
   - Keep exact host matching (`host == domain or host.endswith("." + domain)` on `urlparse(url).hostname`).
2. Add `get_<name>(url, job_id, cancel_event) -> DownloadResult` in `downloaders/ytdlp.py` and export it in `downloaders/__init__.py` (`__all__`).
3. Register `<name>: get_<name>` in `DOWNLOADERS` in `tgbot/workers.py`.
4. Decide whether failed probes should still offer a download (like TikTok's `info_unavailable` placeholder in `downloaders/ytdlp.py`).
5. Add unit tests in `tests/smoke_test.py` covering `detect_platform()`, `site_name()`, and `DOWNLOADERS` wiring.
6. Verify:
   - `.venv\Scripts\python.exe tests/smoke_test.py`
   - `.venv\Scripts\python.exe -m compileall -q bot.py tgbot tgbot_tray downloaders tests`
