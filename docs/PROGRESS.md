# Project Progress

## Current version

- **Released:** `v1.1.0` (`2026-12-02`)
- **Unreleased on `main`:** TikTok photo slideshows (preview with photo count, `Unduh N foto`, albums of 10, document fallback, `Audio saja`, `/photo/` and short links).

## Next

- Release `v1.2.0` using [the release skill](../.agents/skills/release/SKILL.md).

## Known issues / backlog

- Browser audio candidates are labelled `"audio dari video #N"` while the button says `"Audio N"`.
- 2 tray tests in `tests/test_tray_controller.py` are Windows-only and fail on Linux (process-tree / venv-shim tests are skipped on non-Windows, but other tests may still assume Windows behaviour).
- *(Found by agent)* Local git clone has no fetched tags (`git tag` is empty; `v1.0.0` and `v1.1.0` exist on GitHub).

## Recently done

- `18f7230` feat(preview): download tiktok slideshow photos as albums
- `205bae3` feat(tiktok): fetch and download photo slideshow posts
- `6f2cc04` feat(preview): delete confirmation preview after download or cancel
- `c06c7a7` feat(tray): telegram-blue running colour and starting state
- `0e9495b` fix(tray): sync tray icon after pystray is visible
- `605dba0` feat(flows): abort downloads when disk space is low
- `45f20b0` fix(preview): use audio wording for audio-only sources
- `b78fadd` fix(flows): release download slot during browser probe
- `d102ba8` fix(tray): wait for relaunched --stop and --selftest
- `73d14b4` fix(tray): kill standalone bot by pid and process tree
