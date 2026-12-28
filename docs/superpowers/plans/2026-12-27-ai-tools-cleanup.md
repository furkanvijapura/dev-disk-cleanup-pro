# Codex, Cursor and Gemini Cleanup Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Offer caches and old chats for Codex, Cursor, Gemini CLI and Antigravity, the same way the audit already does for Claude.

**Architecture:** A new `_sessions.py` describes each chat folder layout, so the existing session-trashing code accepts those folders and nothing else. A new recognizer `rec_ai_tools.py` offers the candidates.

**Tech Stack:** Python 3.9+, standard library, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-27-ai-tools-cleanup-design.md`

All paths below are under `plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/`.

## Global Constraints

- Run tests with `/usr/bin/python3 -m unittest discover -s tests`; all existing tests keep passing.
- Tests use a fake home (see `Base` in `tests/test_rec_claude.py`); never touch the real one.
- Old chats: risk `c.HISTORY`, `--history-days` (default 30), `--confirm-history`.
- Never offered: `state.vscdb`, sign-ins, credentials, settings, rules, memory, knowledge, skills, plugins, extensions, MCP config, `~/.cursor/worktrees`.
- Chat contents are never read. Symlinks are never followed.
- No commits unless the developer asks.

## Layouts and where they were confirmed

| Tool | One session is | Source |
|---|---|---|
| Codex | a `rollout-*` file under `~/.codex/sessions/YYYY/MM/DD/`, or flat in `~/.codex/archived_sessions/` | openai/codex source |
| Codex logs | `~/.codex/log/` | openai/codex config doc comment |
| Gemini CLI | a file directly in `~/.gemini/tmp/<hash>/chats/` | geminicli.com session docs |
| Cursor | the folder `~/.cursor/projects/<p>/agent-transcripts/<uuid>/` | real install |
| Antigravity | `conversations/<uuid>.db` (plus `-wal`, `-shm`), `annotations/<uuid>.pbtxt`, `brain/<uuid>/`, under `~/.gemini/antigravity` or `~/.gemini/antigravity-cli` | real install |

No Codex or Gemini cache folder could be confirmed, so none is offered. `state.vscdb.backup` being safe to delete comes from Cursor forum replies, not official docs.

## Review Focus

- Run from inside Cursor's or Antigravity's own terminal: the app is a parent process and must still count as running. (Task 2)
- A session resumed lately sits in an old date folder: it stays. (Task 1)
- An Antigravity database with `-wal`/`-shm` files: they move together or not at all. (Task 1)
- A symlinked chat folder: skipped. (Task 1)
- A hand-edited audit pointing at another folder: refused. (Task 1)

---

### Task 1: Chat folder layouts

**Files:** Create `scripts/_sessions.py`, `tests/test_sessions.py`. Modify `scripts/_core.py` (`trash_sessions`).

**Interfaces — Produces:**
- `chat_folders(home: Path) -> list[tuple[str, Path]]`: `(kind, folder)` for each existing, non-symlinked folder. Kinds: `claude`, `codex`, `gemini`, `cursor`, `antigravity`. `folder` is the Claude project folder, `.codex/sessions`, `.codex/archived_sessions`, a `chats` folder, an `agent-transcripts` folder, or a `conversations` folder.
- `groups(kind: str, folder: Path) -> dict[str, list[Path]]`: session key to its paths. `claude` delegates to `c.session_groups`.
- `trash_sessions(cand, home)` in `_core.py` keeps its signature. It accepts `cand["path"]` only when it appears in `chat_folders(home)`, else raises `RuntimeError("... refusing")`. The running-session check stays for `claude`. Import `_sessions` inside the function to avoid a cycle.

- [ ] **Step 1: Write failing tests** in `tests/test_sessions.py`:
  - `test_codex_groups_each_rollout`: two `rollout-*.jsonl` in date folders and one `notes.txt` give exactly two groups.
  - `test_antigravity_group_holds_all_parts`: `.db`, `-wal`, `-shm`, `.pbtxt` and `brain/<uuid>/` form one group; `knowledge/` is in none.
  - `test_cursor_group_is_the_uuid_folder`.
  - `test_recently_changed_session_stays`: old date folder, new mtime, not moved.
  - `test_recent_wal_keeps_whole_group`: only `-wal` is new, nothing moves.
  - `test_symlinked_folder_not_listed`.
  - `test_unknown_folder_refused`: `trash_sessions` with `path=home/"Documents"` raises `RuntimeError`.
- [ ] **Step 2:** Run the tests; expect `ModuleNotFoundError: _sessions`.
- [ ] **Step 3:** Implement the two functions and change `trash_sessions`. A group's age is `c.session_mtime(all its paths)`; each group moves whole. Moved names that collide in Trash are already handled by `unique_trash_destination`.
- [ ] **Step 4:** Run all tests; expect OK.

### Task 2: Candidates

**Files:** Create `scripts/rec_ai_tools.py`, `tests/test_rec_ai_tools.py`. Modify `scripts/_core.py`, `scripts/dev_disk_cleanup.py`.

**Interfaces:**
- Consumes: `_sessions.chat_folders`, `_sessions.groups`.
- Produces: `rec_ai_tools.inspect(home, scan_roots, history_days=30) -> list[c.Candidate]`, registered in `RECOGNIZERS` before `rec_userdata` and given `history_days` like `rec_claude`.
- In `_core.py`: `CURSOR_BLOCKERS = [r"/Cursor\.app/Contents/MacOS/Cursor($| -)"]`, `ANTIGRAVITY_BLOCKERS = [r"/Antigravity\.app/Contents/MacOS/"]`, both matched against parent processes the way `CLAUDE_APP_BLOCKERS` is. `Candidate.requires_path: str | None = None`; `apply_cleanup` skips the item when that path is missing.

Candidates:

| ID | Path | Risk, action, blockers |
|---|---|---|
| `codex:cache:logs` | `.codex/log` | regenerable, trash |
| `cursor:cache:<slug>` | `Dawn*Cache` in Cursor's app support; `Cache`, `Code Cache`, `GPUCache`, `Dawn*Cache` in each `Partitions/*` | regenerable, trash, Cursor |
| `antigravity:cache:<slug>` | `Cache`, `Code Cache`, `CachedData`, `GPUCache`, `Dawn*Cache`, also in each `Partitions/*` | regenerable, trash, Antigravity |
| `<kind>:history:<slug>` | each folder from `chat_folders` except `claude`, old sessions only | history, trash-sessions, app blockers for cursor and antigravity |
| `cursor:history:database-backup` | `.../Cursor/User/globalStorage/state.vscdb.backup` | history, trash, Cursor, `requires_path` = `state.vscdb` beside it |

Caches under 1 MiB are not listed (as `rec_claude.MIN_BYTES`). The backup's evidence reads: "Spare copy of the database that holds your Cursor chats and settings. The live database stays." History `reason` and `regeneration_cost` follow `rec_claude._history`.

- [ ] **Step 1: Write failing tests:**
  - `test_offers_only_the_listed_paths`: build every path in the table plus `auth.json`, `config.toml`, `memories/`, `knowledge/`, `extensions/`, `worktrees/`, `Local Storage`, `state.vscdb`; assert the set of candidate paths equals the table's.
  - `test_history_respects_age`: a 10-day-old session is listed with `history_days=7`, not with 30.
  - `test_history_needs_its_own_confirmation`: `apply_cleanup` without `confirm_history` raises `RuntimeError`, for a chat candidate and for the database backup.
  - `test_backup_needs_live_database`: not listed without `state.vscdb`; skipped at apply if it vanished after the audit.
  - `test_running_app_skips`: patch `c.blocking_processes` to report a hit; result is `skipped`.
  - `test_parent_app_counts_as_running`: patch `c._process_table` so Cursor is an ancestor; `blocking_processes(c.CURSOR_BLOCKERS)` is non-empty.
- [ ] **Step 2:** Run; expect `ModuleNotFoundError: rec_ai_tools`.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Run all tests; expect OK.

### Task 3: Docs

**Files:** Modify `SKILL.md`, `references/user-data.md`, `references/safety-model.md`, `../../README.md`, and the repository's `README.md` and `CHANGELOG.md`.

- [ ] **Step 1:** Change every "Claude only" statement about these two exceptions to cover the four tools, list the never-offered items from Global Constraints, and add the changelog entry.
- [ ] **Step 2:** Run all tests; then `grep -rn "Claude only" . ` in the skill folder prints nothing.
