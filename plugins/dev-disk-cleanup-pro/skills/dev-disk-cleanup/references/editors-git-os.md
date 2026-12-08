# Editors, git, and OS-level junk

## Editors (`ecosystem: "editors"`)

VS Code, Cursor, and Windsurf share the same on-disk shape under
`~/Library/Application Support/<App>/`. Only the parts every vendor
documents as disposable are candidates: `Cache`, `CachedData`,
`CachedExtensionVSIXs`, `GPUCache`, `logs`. **Never** touched: `User/`
(settings, keybindings, snippets), installed extensions, and
`workspaceStorage` for a workspace that still exists on disk.

`editor:<app>-workspacestorage-<id>` is the one exception: when a
`workspaceStorage` entry's own `workspace.json` records a folder that no
longer exists anywhere on disk, that entry is a `destructive`-tier
candidate — explicitly called out in its evidence as possibly holding an
AI extension's chat history **for that workspace**, which is gone for
good once removed. Present this one more carefully than the plain cache
entries; it's the one editor candidate that can destroy something
unrecoverable, specifically because the folder it belonged to is already
gone.

JetBrains products (IntelliJ, Android Studio's own IDE shell, PyCharm,
WebStorm, …) keep three separate trees per version:
`~/Library/Caches/JetBrains/<Product><Version>` (indexes — always
regenerable, re-indexes on next launch),
`~/Library/Logs/JetBrains/<Product><Version>` (logs), and
`~/Library/Application Support/JetBrains/<Product><Version>` (settings
and plugins). Only the **current** version's Application Support is
`preserve`; older versions' are `destructive` (JetBrains' own docs say
these "will remain forever, unless you remove them manually" — nothing
auto-expires them, unlike their caches/logs which JetBrains itself trims
after 180 days).

## Git maintenance (`ecosystem: "git"`)

Only two things are ever candidates here, both purely additive/safe:

- `git:gc:*` — `git gc` on a `.git` directory over 200 MB. Repacks loose
  objects; git keeps its own grace period before anything is actually
  pruned. No history is lost.
- `git:worktree-prune:*` — `git worktree prune`, only proposed when
  `git worktree prune -n -v` already reports something to clean (i.e.
  administrative records for a worktree directory that's already gone).

**Deliberately not candidates, by design, not by oversight:** merged
branches, stashes, and a worktree whose directory still exists but is
dirty. Each of those needs a human to look at the specific branch or
stash and decide — which is exactly what happened by hand earlier in this
skill's own development session (each worktree's state, PR status, and
uncommitted changes were checked individually before anything was
removed). If a developer wants those cleaned up, do that the same way:
look at each one (`git log --oneline main..<branch>`, `git stash show`,
`git -C <worktree> status`) and ask, rather than trying to make this
script decide for them. This is an intentional scope boundary, not a
missing feature to add casually — see `safety-model.md`'s note on git
LFS and stashes as user work.

## OS-level junk (`ecosystem: "os"`)

- `os:library-logs` — `~/Library/Logs`. Grows without bound, regrows
  automatically. Folders inside it that have their own candidate
  (`os:diagnostic-reports`, `xcode:coresimulator-logs`) are subtracted from
  its size and left alone when it is applied.
- `os:diagnostic-reports` — `~/Library/Logs/DiagnosticReports`. Historical
  crash logs; only worth keeping if actively mid-investigation on one.
- `os:core-dumps` — `/cores`, only when non-empty. Can be several GB each.
- `os:tm-local-snapshots` — **always** `preserve`/report-only,
  informational only. This exists to explain a confusing symptom, not to
  be cleaned: local Time Machine snapshots hold deleted blocks, which is
  why free space can stay low right after a cleanup that should have
  freed plenty. macOS normally thins these on its own;
  `tmutil thinlocalsnapshots / <bytes> <1-4>` exists if a developer
  specifically wants to force it, but that's their call, named here only
  so the "why didn't my free space go up" question has an answer.

`.DS_Store` files are real but trivially small and are not surfaced as
individual candidates — recommend `find . -name .DS_Store -delete` by
hand if a developer specifically wants them gone, rather than treating
them as a disk-space finding.
