---
name: add-config-option
description: Step-by-step procedure to add a new environment configuration option.
---

# Add a Config Option

1. Add the field to `Settings` and read it in `load_settings()` in `tgbot/settings.py` with a safe default.
   - Never move `load_settings()` before `load_token()` (preserves the `config.py` `os.environ.setdefault(...)` quirk).
2. Log the non-secret setting at startup if helpful (never log tokens, cookies, or secrets).
3. Document the new variable in `.agents/rules/core.md` (under `### Configuration (environment variables)`) and in `README.md` (under `### Environment Variables`).
4. Add a test in `tests/smoke_test.py` for default and overridden parsing.
5. Verify:
   - `.venv\Scripts\python.exe tests/smoke_test.py`
   - `.venv\Scripts\python.exe -m compileall -q bot.py tgbot tgbot_tray downloaders tests`
