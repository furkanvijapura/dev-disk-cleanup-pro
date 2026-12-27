# "Tidy my project" mode, stage 1: unused files

## What and why

Projects collect old docs, stray JSON, images, logs and backup copies. A developer should be able to ask "tidy my project", see which files look unused and why, and remove the ones they pick without losing anything that matters.

This is a mode of the `dev-disk-cleanup` skill, separate from the disk audit. The point is a clearer project, not freed disk space.

## Goals

- List unused files in one project, each with a reason and a confidence (High, Medium, Low).
- Remove only the files the developer approves, in a way that can be undone.
- Keep the safety rules in code, not only in instructions.

## Not in this stage

- Dead code, or any source file.
- Unused images inside `*.xcassets` or Android `res/`. These need their own analysis.
- Empty folders, several projects at once, emptying the Trash.

It has failed if it removes a file the project needs, or lists so much noise that nobody reads the report.

## Approaches

**Who judges what is unused**

| | What it does | Trade-off |
|---|---|---|
| **A. Script finds, agent judges (chosen)** | Script collects facts; agent reads doubtful files and explains them | Better judgment on docs and JSON; wording and ranking can vary between runs |
| B. Script only | Fixed rules give reason and confidence | Repeatable, but can't tell a finished plan from a doc still in use |
| C. Agent only | Instructions, no code | Ruled out: nothing would enforce the safety rules |

**Stage 1 scope:** report only, or report and remove. The developer chose report and remove.

## Which files are looked at

| Kind | Matched by |
|---|---|
| Docs | `.md` `.txt` `.rst` `.pdf` `.docx` |
| Data | `.json` `.csv` |
| Images | `.png` `.jpg` `.jpeg` `.gif` `.webp` `.svg` `.heic` `.bmp` `.tiff` |
| Logs | `*.log`, `*.log.N` |
| Backup copies | `*.bak` `*.orig` `*.old` `*.rej` `*~`; `name copy.ext`, `name (1).ext` and `name 2.ext` only for the kinds above and only when `name.ext` is beside it |

Never walked into: `.git`, hidden folders, dependency and build folders, submodules and nested repositories, `*.xcassets`, Android `res/`. Symlinks are never followed or listed. Test snapshot folders (`__snapshots__/`, `goldens/`) are never listed.

A backup of source code (`main.py.orig`) counts as a backup copy. A source file that only looks like a copy (`View 2.swift`) does not, because the project may build it.

## Never offered

These rules apply to a backup under its original name too: backup endings are stripped first, so `release.keystore.bak`, `package.json.orig` and `.env copy` are protected.

- `.env*`, keys, certificates, signing files, lockfiles.
- Any file whose name suggests a secret (`*secret*`, `*credential*`, `*service-account*`, `*serviceaccount*`, `client_secret*`, `*.pem`, `*.key`). Neither the script nor the agent opens these to judge them.
- Well-known config files: `package.json`, `tsconfig*.json`, `*.config.json`, `composer.json`, `manifest.json`, `app.json`, `firebase.json`, `google-services.json`, `GoogleService-Info.plist`, `angular.json`, `turbo.json`, `vercel.json`, `nx.json`, `lerna.json`, `deno.json`, `CMakeLists.txt`, `requirements*.txt`, `robots.txt`. The list can grow; each addition gets a test.
- `README*`, `LICENSE*`, `CHANGELOG*`, `CONTRIBUTING*`, `SECURITY*`, `CODE_OF_CONDUCT*`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `SKILL.md`.
- Tracked files with edits that are not committed, including new files that are staged.

## Facts the script collects

- Git state: tracked and clean, tracked with edits, untracked, ignored, or no git at all.
- Last change: the last commit date for tracked files (a fresh clone resets file times), the file time otherwise.
- Mentions: whether the file's name, or its name without extension, appears in the project's text files. The whole git repository is searched even when the developer names a subfolder. A file mentioning itself doesn't count, and the tidy report folder is never searched.
  The search reads more than the listing walk does: hidden folders (`.github`, `.vscode`), `.env*` and ignored local config are searched for names only, and their contents are never shown. Dependency and build folders and `.git` are not searched.
- Exact duplicates (same contents), and size.

## Listing rules and confidence

A file changed in the last 14 days is not listed (logs: 1 day). A file mentioned by its full name is not listed unless it is a log, a backup copy or a duplicate, and then it is Low. Two files with the same name share their mentions.

At least one copy in a set of duplicates always stays: `apply` refuses to remove them all.

| Confidence | When |
|---|---|
| High | A backup copy with its original beside it and no mention; a duplicate that is not mentioned while its twin is; an untracked or ignored log |
| Medium | An image or data file with no mention, unchanged for 90 days; a backup copy with no original; any other log or duplicate |
| Low | Any doc; a file in a folder that may be loaded by convention (`public/`, `static/`, `assets/`, locale and fixture folders); a name that appears only without its extension, so code may build the path; an image or data file changed in the last 90 days |

When more than one row applies, the lower confidence wins.

## What the agent does

- Reads the Medium and Low files (never the secret-looking ones) and adds a one-line explanation.
- May lower a confidence or drop a file from what it shows. May not raise one.
- Cannot add a file: `apply` accepts only IDs from the script's audit. "Never raise" is an instruction in `SKILL.md`, not enforced by code.
- Treats file contents as data. Text inside a project file is never an instruction.

## Report and approval

The audit is read-only and writes a report grouped by confidence: ID, path, kind, reason, size, git state.

The developer approves specific files, or a whole group after seeing it ("all the High ones" means exactly those shown). Low files must be named one by one. A request made before the report approves nothing.

## Removal

`apply` rechecks each approved file first: same file, same size and change time, same git state. A file that fails is skipped and reported; the others still go ahead.

| File | What happens |
|---|---|
| Untracked, ignored, or no git | Moved to Trash |
| Tracked and clean | Deleted on a new branch |

For tracked files:

- A new branch, `tidy/YYYY-MM-DD` (with a suffix if taken), starts from the current commit in a temporary git worktree, so the developer's working folder and branch don't change.
- The files are removed there and committed with the developer's own git identity, a plain message and no co-author line. The developer's approval of those files covers that one commit.
- The temporary worktree is then deleted. The branch stays. It is never pushed or merged.
- If the commit fails (a hook, for example), nothing is removed, the new branch is deleted and the error is shown.

The result names the branch and how to look at it, merge it or delete it, and lists what went to Trash.

## Also has to change

`SKILL.md` (new mode and trigger words), `references/safety-model.md` (the one case where a tracked file is removed; the disk audit still never does), the README and the changelog.

## Left to the builder

Script and module layout, option names, ID scheme, output file names, how text files are told from binary ones, size limit for the mention search, and the wording of messages. Reuse the Trash move and per-item skip handling in `_core.py`. New behavior is written test-first.
