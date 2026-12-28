# Cleaning up Codex, Cursor and Gemini files

## What and why

The tool can clear Claude's caches and old chats. Developers should get the same for Codex, Cursor and Gemini (including Antigravity), in the same tool, with tests. This replaces the "stay fully protected" line in the Claude cleanup design.

## Approach

Same as the choice made for Claude: rebuildable caches with a normal approval, old chats listed separately with their own yes, everything else left alone. Caches only would leave the biggest items behind; removing whole folders would wipe history, memory and sign-ins.

## Measured on this Mac (names and sizes only)

- Cursor app data: 2.1 GB. Of that, `User/globalStorage/state.vscdb` is 900 MB, its `state.vscdb.backup` another 900 MB, and caches and logs about 230 MB.
- `~/.cursor`: 292 MB, mostly extensions (166 MB) and worktrees (119 MB).
- `~/.gemini`: 56 MB, all Antigravity or shared config. Gemini CLI is not installed.
- Codex is not installed.

## What gets offered

**Caches** (normal approval, moved to Trash, skipped while the app is running):

- Cursor: the audit already offers `Cache`, `CachedData`, `CachedExtensionVSIXs`, `GPUCache` and `logs`. Add the `Dawn*` caches and the cache folders inside `Partitions/`.
- Antigravity: the same kinds of cache folder in its app support folder.
- Codex and Gemini CLI: their cache and log folders.

**Old chats** (the `history` level and its separate confirmation, untouched for `--history-days`, default 30):

- Codex session files.
- Cursor agent transcripts under `~/.cursor/projects/<project>/`.
- Antigravity and Gemini CLI conversation files.

**Cursor's database backup** (`history` level, its own yes): `state.vscdb.backup`, only when `state.vscdb` is beside it and Cursor is closed. It is the spare copy of a database holding chats and settings, and the report says so.

## Never offered

- `state.vscdb` itself. Chats stored inside it can't be removed without editing the database, which is out of scope.
- Sign-ins, credential files, settings, rules, memory and knowledge folders, skills, plugins, extensions, MCP config.
- `~/.cursor/worktrees` (may hold uncommitted work). Its size is shown.

The whole-folder `userdata` entries and `remove-user-data` stay as they are.

## Check before building

The Codex and Gemini CLI layouts, the Antigravity and Cursor chat file layouts, and whether Cursor recreates `state.vscdb.backup` are **not verified**. Confirm each from official docs or a real install before writing its rule. Anything that can't be confirmed is not offered.

## Testing

Written test-first against a fake home folder. For each tool: what is offered, what is never offered, the age cut-off, the running-app skip, and that history is refused without its confirmation. All existing tests still pass.

## Also has to change

`SKILL.md`, `references/user-data.md`, `references/safety-model.md`, the README and the changelog. The session-trashing code in `_core.py` currently accepts only Claude project folders and needs to cover the new locations just as strictly.

## Left to the builder

Module layout, candidate IDs and message wording.
