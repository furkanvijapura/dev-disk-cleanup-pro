# Changelog

## 1.1.0 (2026-12-06)

### Added

- **Works in more agents.** The same skill now installs into OpenAI Codex,
  Cursor, Gemini CLI, Google Antigravity and GitHub Copilot, as well as
  Claude Code. `install.sh` finds the agents on your machine and copies the
  skill into each one's skills folder, with `--tool`, `--all`, `--link`,
  `--dry-run`, `--list` and `--uninstall` options. It never replaces a
  folder it didn't create.
- `agents/openai.yaml` with display metadata for Codex.

### Changed

- `SKILL.md` explains `${SKILL_DIR}` for agents that don't fill it in, and
  falls back to plain paths where an agent can't show `file://` links.

## 1.0.1 (2026-12-06)

### Fixed

- **Protected folders no longer crash a cleanup.** Moving a folder macOS
  protects, such as `~/Library/Logs`, used to fall back to copy-and-delete:
  the contents were deleted, removing the folder itself failed, and the
  error stopped every later item in the batch. The plugin now only renames.
  When a folder can't be moved, its contents go to the Trash one by one and
  the empty folder stays in place.
- **One failing item no longer stops the batch.** Any file-system error is
  now reported as a skip for that item, and the remaining items carry on.

### Added

- Unit tests for both fixes (`skills/dev-disk-cleanup/tests/test_trash.py`).
- Marketplace listing, so the plugin installs with `/plugin install`.

## 1.0.0

- First release: audit-first cleanup for Xcode, Android, Flutter, React
  Native, web toolchains, Docker, Homebrew, language caches, editors, git
  and OS junk.
