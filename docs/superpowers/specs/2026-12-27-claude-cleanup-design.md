# Cleaning up Claude's own files

## What and why

Claude's folders took about 18 GB on the Mac this was measured on (names and sizes only). Today the audit lists `~/.claude` and `~/Library/Application Support/Claude` as protected and offers nothing from them. Developers should be able to clear the rebuildable parts, and old chat history if they ask for it.

## Approaches

| | What it does | Trade-off |
|---|---|---|
| A. Caches only | Frees about 3.3 GB, history stays protected | Safest, but the biggest items stay |
| **B. Caches and old history (chosen)** | Caches, plus old chats listed separately with their own yes | More control, a little more risk. On the measured Mac, chats older than 30 days were only 289 MB |
| C. Everything | Frees the most | One hasty approval wipes history and memory |

## What gets offered

**Caches** (normal approval, moved to Trash):

- `~/Library/Application Support/Claude/Cache.noindex`
- In each folder under `.../Claude/Partitions/`: `Cache.noindex`, `Code Cache.noindex`, `GPUCache`, `Service Worker`
- `.../Claude/simulator-builds`
- `~/Library/Logs/Claude`
- `~/Library/Caches/claude-cli-nodejs`

They are skipped while the Claude app is running, with a message that says to quit it first.

**Old chat history** (its own yes, moved to Trash):

- A session is `~/.claude/projects/<project>/<id>.jsonl` plus the `<id>/` folder beside it.
- Offered only when nothing in that session changed for N days. N is 30 by default and can be changed with an audit option.
- Listed one item per project, with the session count, size and oldest and newest dates. The audit never reads or prints what a chat says.
- A new risk level, `history`. `apply` refuses it unless a separate confirmation phrase is passed, the same way it treats permanent deletions. A category or "clean everything" approval never includes it.

## What is never offered

- Memory folders (`~/.claude/projects/<project>/memory`)
- Sign-ins: cookies, `Local Storage`, `IndexedDB`, `Session Storage`, credential files
- Settings, skills, plugins and scheduled tasks

## Listed with its size, not offered

- The virtual machine (`.../Claude/vm_bundles`, 7.1 GB). It is not confirmed that it holds none of the developer's work.
- Linked-session notes (`.../Claude/side-session-notes`, 2.1 GB). Contents not yet known.
- Everything else in the two Claude folders.

## Not included

- Codex, Cursor and Gemini data: they stay fully protected.
- Project clean-up (unused files, dead code). Each gets its own design.
- Emptying the Trash: unchanged, still a separate approval.

## Also has to change

`SKILL.md`, `references/user-data.md`, `references/safety-model.md`, the README and the changelog all currently say Claude's data is never touched.

## Left to the builder

Module layout, candidate IDs, how one project item carries several session paths, and the wording of the confirmation phrase. New behavior is written test-first.
