# User data: never a cleanup candidate, visible anyway

This is the one category in the whole plugin where "looks big and unused"
is the wrong question. These paths are either a developer's own
irreplaceable work (an AI coding tool's conversation history and memory)
or a deliberate download they chose to keep (a local model's weights).
Deleting either is not "freeing a cache" — it's destroying something or
re-paying a real cost the developer already paid once.

## What's in this category

| Candidate ID | Path | What's actually there |
|---|---|---|
| `userdata:ai-tools:.claude` | `~/.claude` | Claude Code sessions, memory, project history |
| `userdata:ai-tools:Claude` | `~/Library/Application Support/Claude` | Claude desktop app data |
| `userdata:ai-tools:.codex` | `~/.codex` | Codex CLI sessions/config |
| `userdata:ai-tools:.gemini` | `~/.gemini` | Gemini CLI sessions/config |
| `userdata:ai-tools:.cursor` | `~/.cursor` | Cursor CLI/agent state |
| `userdata:ai-tools:Cursor` | `~/Library/Application Support/Cursor` | Cursor app data, which can include chat history |
| `userdata:ml-models:models` | `~/.ollama/models` | Downloaded Ollama model weights |
| `userdata:ml-models:hub` | `~/.cache/huggingface/hub` | Downloaded Hugging Face models/datasets |
| `userdata:ml-models:hub` (torch) | `~/.cache/torch/hub` | Downloaded PyTorch Hub models |

Every one of these has `risk: "userdata"`. Every one shows up in the
audit and its size counts toward the report's "preserve/user-data size"
total — so a developer wondering where their disk space went can see it —
but **`apply`'s normal `--ids` flow refuses `risk: "userdata"`
unconditionally**, before it even looks at whether the candidate still
exists or what action was requested. Passing one of these IDs to `apply`
is always a no-op reported as `skipped`, by design, not by omission.

## The exceptions: caches and old chats

The two whole Claude folders stay `userdata`. Inside them, and in Claude's
cache and log folders, the audit offers:

- **Caches** (`claude:cache:*`, `regenerable`): the desktop app's web cache,
  the browser pane's `Cache.noindex`, `Code Cache.noindex`, `GPUCache` and
  `Service Worker` folders, iOS Simulator builds, app logs and the CLI cache.
  The app's own folders are skipped while the Claude app is running, even when
  the app is what runs this skill. Tell the developer to quit it and run the
  `apply` command from Terminal.
- **Old chats** (`claude:history:<project>`, `history`): session files under
  `~/.claude/projects/<project>/` where nothing changed for 30 days
  (`--history-days`). They move to the Trash only with `--confirm-history`.
  Sessions that are still running, or whose open files can't be checked, stay.
  The script never reads their contents.

Never offered: memory folders, sign-ins (cookies, `Local Storage`,
`IndexedDB`, `Session Storage`, credential files), settings, skills, plugins
and scheduled tasks. The virtual machine (`vm_bundles`) and linked-session
notes (`side-session-notes`) are only counted in the Claude app folder's size.

### Codex, Cursor, Gemini CLI and Antigravity

The same two levels apply.

- **Caches** (`regenerable`): `~/.codex/log`, Cursor's `Dawn*` caches and the
  caches inside its `Partitions/`, and Antigravity's app caches. Cursor's other
  caches come from the editor rules. Quit Cursor or Antigravity first.
- **Old chats** (`history`, `--history-days`): Codex session and archived
  session files, Gemini CLI `chats` folders, Cursor agent transcripts, and
  Antigravity conversations with their notes and uploads.
- **Cursor's spare database** (`cursor:history:database-backup`, `history`):
  `state.vscdb.backup`, only while `state.vscdb` is beside it and Cursor is
  closed. It is left alone when the live database is empty or less than half
  the size of the spare. Cursor forum replies say it is safe to delete; there is no official
  documentation.

Never offered: `state.vscdb` itself (chats stored inside it stay), sign-ins,
credentials, settings, rules, memory, knowledge, skills, plugins, extensions,
MCP config and `~/.cursor/worktrees`.

## The one way to actually remove one

There is exactly one path, and it exists specifically so a developer who
really does want to clear out, say, one Ollama model they're done with
isn't stuck with no option at all — it is just never reachable through a
category sweep:

```bash
/usr/bin/python3 "${SKILL_DIR}/scripts/dev_disk_cleanup.py" remove-user-data \
  --audit-file .dev-disk-cleanup-audit/audit.json \
  --path "/Users/<them>/.ollama/models" \
  --confirm I_UNDERSTAND_THIS_IS_MY_OWN_DATA_NOT_A_CACHE
```

Only use this when:

- The developer named **that exact path** themselves, in their own words —
  never because a category looked big during a general cleanup pass.
- It is genuinely one of the paths this audit already listed as
  `userdata` (the script re-checks this against the audit file and
  refuses otherwise).
- You've said plainly, before running it, what's actually there and that
  it cannot be regenerated for free (a model re-download costs bandwidth;
  a tool's own conversation history and memory cannot be regenerated at
  all) — this is the same bar as any other permanent-ish deletion, not a
  lighter one just because the command exists.

The script adds two more layers on top of that confirmation, as defense
in depth even if a recognizer somehow mis-tagged something: the target
path must match one of a small fixed set of recognized user-data root
patterns (so this command can never be pointed at an arbitrary path just
because the audit file was edited by hand), and the move still goes to
Trash, not a permanent delete — say that too, since "this is reversible
until Trash is emptied" is still true here and worth saying.

## What this deliberately does not cover

- Browser extension storage, shell history, and other tools' own
  conversation-style state that isn't in the table above. If a developer
  names one specifically, treat it with the same standard as above (their
  own words, confirmed consequence, Trash not permanent delete) even
  though no recognizer here lists it — don't refuse just because it isn't
  in this file's table, and don't invent a path for it either.
- Deciding *for* a developer whether an old conversation or an old model
  is worth keeping. That's exactly the kind of call this whole file exists
  to keep out of a "clean my machine" sweep.
