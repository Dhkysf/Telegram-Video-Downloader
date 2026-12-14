---
name: tune-browser-and-ads
description: Step-by-step procedure to tune browser capture timing or ad-detection heuristics.
---

# Tune Browser Timing and Ad Detection

1. **Ad detection:** Edit `AD_HOST_SUFFIXES` / `AD_PATH_PATTERN` in `downloaders/common.py`, or `SHORT_AD_*` constants in `downloaders/streaminfo.py`.
2. **Browser timing:** Edit the capture timing constants at the top of `downloaders/browser.py` (`MIN_CAPTURE_SECONDS`, `MAX_CAPTURE_SECONDS`, etc.).
   - Keep `BROWSER_PROBE_TIMEOUT` in `tgbot/flows.py` comfortably above `MAX_CAPTURE_SECONDS` + 30 s analysis budget + `BROWSER_SLOT_WAIT_SECONDS`.
3. Add or update unit tests in `tests/smoke_test.py` for any changed ad heuristic.
4. Verify:
   - `.venv\Scripts\python.exe tests/smoke_test.py`
   - Live IMA sample page check (optional, requires network): probe `https://googleads.github.io/googleads-ima-html5/vsi/` with `install_network_guard()` and confirm the ad stream is flagged `likely_ad`.
