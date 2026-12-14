# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [1.2.0] - 2026-12-14

### Added
- TikTok photo slideshows:
  - Preview shows the cover photo, photo count, and `🖼️ Unduh N foto` button.
  - Downloads and sends slides in slide order as Telegram albums of up to 10 photos (falling back to documents for oversized or rejected images).
  - Supports `🎵 Audio saja` for slideshows, `/photo/` URLs, and short links (`vm.`, `vt.`, `/t/`).

## [1.1.0] - 2026-12-02

### Changed
- Confirmation preview is deleted after a successful download or cancel, and kept on failure so the user can see what failed.
- Pressing `🔍 Bukan ini, cari pakai browser` replaces the old preview only after the new browser preview is sent.

## [1.0.0] - 2026-11-26

### Added
- First stable release.
- Multi-site video downloads via `yt-dlp` (TikTok with `ssstik.io` fallback, Instagram with optional cookie file, X/Twitter, YouTube, SoundCloud, and generic public HTTP/HTTPS links).
- Probe-before-download preview with inline confirmation buttons and `🎵 Audio saja` option.
- Headless Microsoft Edge browser fallback (Playwright) with stream capture and `⚠️ kemungkinan iklan` ad-detection heuristic.
- Automatic 50 MB Bot API upload cap enforcement with resolution step-down (`720p` -> `480p` -> `360p` -> `240p`) and 150 MB free-disk guard.
- Public-network socket guard and `GuardProxy` blocking loopback, private LAN, link-local, and CGNAT IP ranges.
- 5-minute probe cache (`PROBE_CACHE_TTL_SECONDS = 300`) and single-flight in-flight probe sharing.
- `/ping` and `/health` commands, user allow-list (`ALLOWED_USER_IDS`), per-user cooldown, and one-active-job-per-user abuse protection.
- Windows system-tray controller (`tray_app.pyw`) with status colours, auto-restart backoff, daily `yt-dlp` updates, and Startup shortcut (`create_shortcuts.ps1`).

[Unreleased]: https://github.com/Dhkysf/Telegram-Video-Downloader/compare/v1.2.0...HEAD
[1.2.0]: https://github.com/Dhkysf/Telegram-Video-Downloader/compare/v1.1.0...v1.2.0
[1.1.0]: https://github.com/Dhkysf/Telegram-Video-Downloader/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/Dhkysf/Telegram-Video-Downloader/releases/tag/v1.0.0
