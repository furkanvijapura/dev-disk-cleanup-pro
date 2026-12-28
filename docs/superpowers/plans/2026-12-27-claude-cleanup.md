# Claude Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans. Steps use checkbox syntax.

**Goal:** Offer Claude's rebuildable caches, and old chat history behind its own yes.

**Architecture:** A new recognizer `scripts/rec_claude.py` lists candidates. `_core.py` gains a `history` risk and a `trash-sessions` action. The two whole Claude folders stay `userdata`; the existing nested-folder carving keeps sizes from being counted twice.

**Tech Stack:** Python 3.9 standard library, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-27-claude-cleanup-design.md`

All paths below are relative to `plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/`.
Tests: `/usr/bin/python3 -m unittest discover -s tests` (54 pass before this work).

## Global Constraints

- Python 3.9, no third-party packages.
- Never read or print chat content.
- Never offer memory folders, cookies, `Local Storage`, `IndexedDB`, `Session Storage`, credentials, settings, skills, plugins, scheduled tasks.
- No git commits (the owner commits only on request).

## Review Focus

- A chat resumed after the audit: that session stays, the rest still move.
- A hand-edited audit that points a history item at `memory/` or outside the project: refused.
- A symlink among the sessions: never followed, never offered.
- `--history-days 0` or a negative number: rejected.
- No Claude folders at all: the audit runs and lists nothing.

### Task 1: Claude caches

**Files:** Create `scripts/rec_claude.py`, `tests/test_rec_claude.py`; modify `scripts/dev_disk_cleanup.py`.

**Produces:** `rec_claude.inspect(home: Path, scan_roots: list[Path], history_days: int = 30) -> list[c.Candidate]`, `CLAUDE_APP_BLOCKERS`, `MIN_BYTES = 1 MiB`.

- [ ] Failing tests: `test_offers_only_cache_folders` (Cache.noindex, each partition's `Cache.noindex`, `Code Cache.noindex`, `GPUCache`, `Service Worker`, `simulator-builds`, `Library/Logs/Claude`, `Library/Caches/claude-cli-nodejs`; all `regenerable`, `trash-path`; nothing under Cookies, Local Storage, IndexedDB, Session Storage, vm_bundles, side-session-notes), `test_tiny_folders_are_not_listed`, `test_symlinked_cache_is_skipped`, `test_no_claude_folders_lists_nothing`.
- [ ] Run, expect import failure. Implement. Run, expect pass.

App-owned caches carry `blocking_patterns=CLAUDE_APP_BLOCKERS` (`r"/Claude\.app/Contents/MacOS/Claude$"`); the evidence says to quit the app first. The CLI cache carries none.

### Task 2: Old chat history

**Files:** modify `scripts/rec_claude.py`, `scripts/_core.py`, `scripts/dev_disk_cleanup.py`; test `tests/test_rec_claude.py`.

**Produces:** `c.HISTORY = "history"`, `c.ACTION_TRASH_SESSIONS = "trash-sessions"`, `c.CONFIRM_HISTORY_PHRASE = "I_APPROVED_DELETING_OLD_CHAT_HISTORY"`, `Candidate.unchanged_since: float | None`, `apply_cleanup(..., confirm_history: str | None = None)`, CLI `--history-days` (audit, default 30, at least 1) and `--confirm-history` (apply).

A history candidate: `id="claude:history:<project folder name>"`, `path` = the project folder, `sidecar_paths` = the old `<uuid>.jsonl` files and `<uuid>/` folders, `unchanged_since` = the cutoff time. Evidence gives session count and oldest and newest dates.

- [ ] Failing tests: `test_old_sessions_listed_per_project`, `test_recent_session_and_memory_not_listed`, `test_session_is_recent_if_its_folder_is`, `test_apply_needs_history_phrase`, `test_apply_moves_old_sessions_and_keeps_memory`, `test_resumed_session_stays`, `test_tampered_paths_are_refused`, `test_symlink_session_not_offered`, `test_summary_shows_history_separately`, `test_history_days_below_one_rejected`.
- [ ] Run, expect failures. Implement. Run, expect pass.

At apply each path must have the candidate's `path` as parent, have a UUID name (optionally `.jsonl`), not be a symlink, be unchanged since the cutoff (checked for the file and its folder together) and not be open. Failures are reported per path in `left_in_place`.

`summary_lines` gets an "Old chat history" line and keeps history out of "Biggest".

### Task 3: Docs

**Files:** `SKILL.md`, `references/user-data.md`, `references/safety-model.md`, `README.md`, `CHANGELOG.md` (`## Unreleased`), `plugins/dev-disk-cleanup-pro/README.md` if it repeats the promise.

- [ ] Replace every "Claude data is never touched" promise with the exact new rule. `grep -rn "\.claude" *.md references` must show no stale claim.

### Task 4: Verify

- [ ] Full tests pass.
- [ ] Read-only `audit` on this Mac, output to the scratchpad; check the Claude items and sizes. Do not run `apply`.
