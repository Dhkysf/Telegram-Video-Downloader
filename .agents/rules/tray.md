---
trigger: glob
globs: "tray_app.pyw, tgbot_tray/*.py, create_shortcuts.ps1"
description: "Windows tray controller UI, supervisor lifecycle, IPC, and tests"
---

## Tray UI & `pystray` rules (`tray_app.pyw`)

- **Tk thread owns `pystray` updates:** `_schedule_ui()` marshals callbacks onto the Tk
  thread via `root.after(0, ...)`. `pystray.Icon.run(setup=_on_icon_ready)` runs on a
  daemon thread; `_on_icon_ready()` sets `icon.visible = True` and schedules `_sync_icon()`.
  `_sync_icon()` updates `icon`, `title`, and `update_menu()` only when visible (not in
  `--selftest` or `_closing`) and `_desired_icon_key != _shown_icon_key`. `_tick()` runs
  every 1 s on the Tk thread to update uptime and call `_sync_icon()` to heal any mismatch.
- **Status colours (`STATUS_COLORS`):**
  - Blue `#229ED9`: `BotStatus.RUNNING`
  - Yellow `#F1C40F`: `BotStatus.STARTING`, `BotStatus.RESTARTING`, `BotStatus.STOPPING`
  - Red `#E74C3C`: `BotStatus.STOPPED`, `BotStatus.CRASHED`
  - `assets/app.ico` is generated with 16/32/48/256 px sizes in `#229ED9`
    (`ensure_app_icon()`, `--regen-icon`).
- **Venv relaunch & CLI flags:** `ensure_venv()` relaunches via `.venv\Scripts\pythonw.exe`
  (GUI) or `.venv\Scripts\python.exe` (CLI `--stop`, `--selftest`, `--regen-icon`,
  `RELAUNCH_CLI_TIMEOUT = 60`), guarded by `TVB_RELAUNCHED=1`. Supported flags:
  `--hidden`, `--start`, `--stop`, `--selftest`, `--regen-icon`.

## Supervisor & lifecycle (`tgbot_tray/controller.py`)

- **Readiness (`bot.ready`):** Before launching `bot.py`, `_run_loop()` deletes stale
  `stop.request` and `bot.ready`, rotates `bot.console.log` -> `bot.console.prev.log`,
  and sets `STARTING`. `STARTING` -> `RUNNING` happens only when `_is_ready_for_process(proc.pid)`
  matches `bot.ready` PID directly or (on Windows) as a descendant via Win32 Toolhelp32
  (`_is_descendant_pid_win32`, covering the `.venv` shim + real interpreter). Logs one
  warning after `DEFAULT_READY_TIMEOUT` (120 s) and stays `STARTING`. Removes `bot.ready`
  on exit.
- **Graceful stop & process-tree kill:** `_stop_process()` writes `stop.request`, waits
  `DEFAULT_STOP_TIMEOUT` (15 s), then calls `_kill_tree(proc.pid)` (`taskkill /PID <pid> /T /F`
  with `_kill_tree_win32` fallback on Windows; `SIGKILL` on POSIX) to terminate both the
  venv shim and real interpreter/children, then deletes `stop.request` and `bot.ready`.
  `stop_standalone_bot()` uses `bot.lock` + `stop.request`, then on Windows kills the
  verified `bot.py` PID from `bot.pid` or matching Python processes under `project_root`
  (ignoring stale PIDs and bots in other folders).
- **Restarts:** Backoff `DEFAULT_BACKOFF_SECONDS = (10, 30, 60, 300)` s, reset after
  `DEFAULT_STABLE_RUN_SECONDS` (600 s). Exit code `1` sets `CRASHED` and does not restart.
  User stop cancels backoff immediately via `_wake_event`.
- **Single-instance lock & IPC (`SingleInstance`):** `tray.lock` holds an exclusive
  non-blocking byte-0 lock (`msvcrt.locking` / `fcntl.flock`). The listener binds
  `127.0.0.1:0` and writes `<port> <16-byte-hex-nonce>` to `tray.ipc`. Allowed commands:
  `SHOW`, `START`, `SHOW_START`, `STOP`. `tray_settings.json` stores `auto_start` atomically.
- **Daily `yt-dlp` update:** `_maybe_update_ytdlp()` runs at most once per
  `DEFAULT_UPDATE_INTERVAL_SECONDS` (86400 s, also checked via `bot.update.log` mtime)
  with `DEFAULT_UPDATE_TIMEOUT` (90 s), sets `STARTING` (`"Updating yt-dlp..."`), logs to
  `bot.update.log`, and is non-fatal on error.
- **Logs & shortcuts:** `tray.log` (512 KB × 3, redacts `TELEGRAM_BOT_TOKEN` if in env,
  safe when `sys.stderr is None`). `create_shortcuts.ps1` creates `Telegram Video Bot.lnk`
  in project root, Desktop, and Startup (`--hidden --start`) and removes legacy `.vbs`
  Startup shortcuts.
- **Tests:** Windows-only process-tree / venv-shim standalone-stop tests in
  `tests/test_tray_controller.py` are decorated with `@unittest.skipUnless(os.name == "nt", ...)`
  and skipped on non-Windows.
