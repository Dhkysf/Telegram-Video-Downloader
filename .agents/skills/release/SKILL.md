---
name: release
description: Step-by-step procedure to prepare a SemVer release commit and GitHub Release.
---

# Release Procedure

1. **Pick the SemVer version (`vX.Y.Z`):**
   - `fix` only -> patch (`X.Y.(Z+1)`)
   - `feat` (new user-facing capability) -> minor (`X.(Y+1).0`)
   - Breaking config or install change -> major (`(X+1).0.0`)
2. **Update `CHANGELOG.md`:**
   - Move items from `## [Unreleased]` into `## [X.Y.Z] - YYYY-MM-DD` (today's date).
   - Update the compare links at the bottom of `CHANGELOG.md`.
3. **Update `docs/PROGRESS.md`:**
   - Update **Current version** to `vX.Y.Z` and clear/update **Next**.
4. **Verify:** Run all offline checks from `.agents/rules/verification.md`:
   - `.venv\Scripts\python.exe -m compileall -q bot.py tgbot tgbot_tray downloaders tests`
   - `.venv\Scripts\python.exe -m py_compile tray_app.pyw`
   - `.venv\Scripts\python.exe tests/smoke_test.py`
   - `.venv\Scripts\python.exe tests/test_tray_controller.py`
   - `.venv\Scripts\python.exe tray_app.pyw --selftest`
5. **Review & commit:**
   - Review changes with `ponytail-review`.
   - Commit with `chore(release): vX.Y.Z` — do **not** create a git tag or `git push`.
6. **Owner creates the GitHub Release (web UI):**
   - Open **Releases -> Draft a new release** on GitHub.
   - Enter tag `vX.Y.Z` (create new tag on publish).
   - Paste the `## [X.Y.Z]` section from `CHANGELOG.md`.
   - Do **not** press **Generate release notes** (it overwrites the pasted text).
   - Publish the release.
7. **Sync local tags:** After the owner publishes the GitHub Release, run `git fetch --tags` so the local clone has the new tag.
