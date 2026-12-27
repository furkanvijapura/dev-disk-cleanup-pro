# Safety model

## Permission boundary

A request to inspect, audit, find space, or clean developer storage
authorizes read-only discovery. Mutation begins only after the agent
presents the fully enumerated, current candidate ID set. A subsequent
unambiguous request to remove a category is the single approval of that
exact frozen set. After revalidation, execute in the same turn — no magic
phrase, repeated IDs, or extra confirmation is required from the developer
(the script's `--confirm` phrase is the agent attesting that approval
exists in the conversation, not something the developer types).

Approval expires when:

- The candidate's path, inode, or identity changes.
- A build, install, sync, or simulator starts using the candidate.
- The audit is stale and a refresh can't prove the same ID, identity,
  risk, and action. An unchanged refreshed audit preserves approval.
- The proposed action changes (Trash → a `run-command` clean, or
  reversible → `irreversible`).

An irreversible candidate (today: only a stale simulator runtime) still
needs explicit, category-specific intent after its identifier and the
permanent-loss consequence are shown — a distinct clause in the same
message that approves everything else is enough; it does not require a
second message.

## Risk tiers, exactly as the script enforces them

| Tier | Meaning | Who can approve it |
|---|---|---|
| `regenerable` | Rebuilds/re-resolves with no real cost beyond time | Normal category approval |
| `expensive` | Regenerable, but a real network re-download or long rebuild | Normal category approval — say the cost out loud |
| `destructive` | Local state is lost, not just rebuild time (an AVD's app data, an old symbol set, superseded IDE settings) | Normal approval, but always name the loss plainly |
| `history` | Old AI tool chats and Cursor's spare database; they cannot be rebuilt | Normal approval **plus** `--confirm-history` |
| `irreversible` | A supported delete API with no undo at all | Normal approval **plus** `--confirm-irreversible` |
| `preserve` | Never a candidate, no matter what | Nothing — the script refuses it unconditionally |
| `userdata` | Looks like a cache, is actually the developer's own work/download | Nothing via `--ids` — see [user-data.md](user-data.md) for the one separate path |

`apply_cleanup` checks `preserve`/`userdata` **before** doing anything
else with a candidate, so an agent mistake (passing one of these IDs) is a
no-op reported as `skipped`, not a close call that happened to work out.

## The bugs this plugin specifically exists to not repeat

Three narrowly-scoped predecessor skills (`android-disk-cleanup`,
`flutter-clean`, `xcode-disk-cleanup`) proved the audit-first design out in
real use, and real use also found four implementation bugs worth stating
plainly so a future edit doesn't quietly reintroduce them:

1. **Trash name collisions used to nest one folder inside another.** Two
   different projects' same-named artifact (two `.dart_tool`s, two
   `android/.gradle`s) moved to Trash one after another could land as
   `Trash/name` then, on a second collision within the same clock second,
   get moved *inside* that first folder instead of becoming its own
   sibling — because `shutil.move` silently moves into an existing
   directory rather than erroring. Fixed by always computing a destination
   name that provably does not exist yet (`unique_trash_destination` in
   `_core.py`), never relying on that fallback. Verified with two
   same-named directories moved back to back in one test run: both land as
   separate, non-nested entries.
2. **One bad candidate used to abort the entire batch.** A candidate that
   had changed, vanished, or had a process open on it raised an exception
   that killed every other, still-valid candidate in the same `apply`
   call — so one unlucky item cost the whole approved set. Fixed by
   isolating each candidate's mutation in its own `try`/`except` inside
   `apply_cleanup`; only a handful of truly global preconditions (a wrong
   confirmation phrase, zero IDs, a missing irreversible confirmation)
   abort before anything runs at all.
3. **The process guard could match its own invocation.** A loose
   substring check against the process table could match the agent's own
   shell wrapper (the harness's shell-snapshot sourcing line showed up
   looking like a "GradleDaemon" hit once, purely from appearing in a
   command string). Fixed by excluding the current process and every one
   of its ancestors by pid, and by dropping any process whose argv
   contains this script's own filename or "shell-snapshots" as a final
   guard. Verified live: a pattern guaranteed to match the harness's own
   wrapper returns zero hits, while a pattern matching an unrelated real
   process (`WindowServer`) still returns a hit — so the fix suppresses
   false positives without going blind.
4. **Free space was only ever measured on the home volume.** A cleanup
   that only touched an external project drive reported "no change" on
   the wrong volume. Fixed by measuring every distinct volume the
   *selected* candidates actually live on, before and after, and reporting
   each separately.

Two more surfaced while building this plugin specifically, from scanning a
real multi-project machine rather than one project at a time:

5. **IDs collided across projects that share a basename.** Every
   Flutter/React-Native project has an `android/` folder; an ID scheme
   built only from `project.name` (`project:jvm-gradle:android:.gradle`)
   silently collided across every such project. Fixed by folding a short
   stable hash of the full project path into the ID.
6. **A git-candidate ID used Python's randomized `hash()`,** which differs
   between process runs by design (hash randomization) — so the exact same
   repository would get a different ID on a re-audit, breaking the
   "refresh preserves approval for an unchanged candidate" rule. Fixed by
   using a deterministic `hashlib.sha1` digest instead.
7. **A folder macOS protects (`~/Library/Logs`) crashed the batch and was
   emptied by copy-and-delete.** `trash()` used `shutil.move`, which, when
   the rename is refused, copies the folder into Trash and then removes the
   original. The contents were deleted but the folder itself could not be,
   so the call raised `PermissionError`, which `apply_cleanup` did not
   catch, and every later item in the batch was skipped. Fixed (1.0.1):
   `trash()` only ever renames; a folder that cannot be moved has its
   contents moved into a new Trash folder one by one and is left in place,
   empty, and any `OSError` is now reported as a per-item skip. Covered by
   `tests/test_trash.py`.
8. **No DerivedData folder with an `info.plist`, and no archive, was ever
   offered.** `read_plist()` used `plutil -convert json`, which refuses any
   plist that holds a date or raw data. Every DerivedData `info.plist`
   holds `LastAccessedDate` and every `.xcarchive` `Info.plist` holds
   `CreationDate`, so both came back empty and no rule matched. Fixed for
   DerivedData in 1.2.0 and for every plist in 1.2.1: when the JSON conversion fails, `read_plist()` takes plutil's
   XML output, turns each `<date>`/`<data>` value into a `<string>`, and has
   plutil convert that to JSON. Python still parses no XML itself. Covered
   by `tests/test_rec_xcode.py`.
9. **The open-file check trusted `lsof`'s exit code.** `lsof +D` exits 1
   whenever it hits any error during its walk, even after finding and
   printing open files, so a folder with a file open could pass the check.
   Fixed (1.2.0): `open_paths_under()` reads the files `lsof` printed and
   ignores the exit code. Covered by `tests/test_leave_in_place.py`.
10. **A hand-made `build/` or `vendor/` outside git could be offered.** The
   generic-name rule asked `git check-ignore`, but the helper answered
   "ignored" whenever there was no git repo at all, so in a project without
   git any folder with a generic name passed. Fixed (1.3.0): with no repo
   there is no proof, and only a `CACHEDIR.TAG` can stand in for git.
11. **`~/.ivy2` and `~/.sbt` were offered whole.** Both commonly hold
   `.credentials` files, and `~/.sbt` holds global settings and plugins.
   Fixed (1.3.0): only `~/.ivy2/cache` and `~/.sbt/boot` are offered.
12. **Cleaning `node_modules` left an empty shell behind.** Since 1.2.0 a
   nested candidate is left in place by its parent, and `node_modules/.cache`
   was listed next to `node_modules`, so cleaning `node_modules` alone left
   `node_modules/.cache` on disk. Fixed (1.3.0): an artifact inside another
   offered artifact of the same project is not listed on its own.
   Covered by `tests/test_project_artifacts.py`.

A real audit on a 80-project, multi-ecosystem development machine
(described in this plugin's own commit history) also turned up two
intentional, lower-severity findings worth knowing about rather than
"fixing" away:

- **The same physical path can legitimately be found by two different
  recognizers** (a Flutter project's `android/.gradle` also looks like a
  plain Gradle project to the JVM recognizer). Rather than suppress one
  recognizer's otherwise-correct logic, `dedupe_by_path` in `_core.py`
  folds the duplicate into one candidate's evidence instead of listing the
  same bytes under two different IDs. A candidate *inside* another one's
  folder (`~/Library/Logs/CoreSimulator` inside `~/Library/Logs`) is
  handled by `carve_out_nested`: the parent's size drops by the child's,
  and the child goes into the parent's `exclude_paths`, which apply leaves
  in place (and whose open files don't block the parent).
- **A full-machine audit takes a couple of minutes.** `directory_size`
  walks each candidate tree in pure Python rather than shelling out to
  `du`, which keeps behavior identical across macOS/Linux without parsing
  `du`'s locale-dependent output — at the cost of being slower on a truly
  huge tree (tens of GB of `~/Library/Developer`). This is a known,
  accepted tradeoff, not a bug to chase.

## Mutation rules

- Prefer the ecosystem's own supported clean command (`run-command`
  candidates: `brew cleanup`, `docker system prune`, `go clean -cache`,
  `pnpm store prune`, `git gc`, …) over a raw path delete wherever one
  exists and is safe to run unattended.
- Move ordinary paths to the Trash of the volume they live on; never
  follow symlinks; never `rm -rf`, never `sudo`.
- Refuse any path git tracks, at audit time (excluded from ever becoming a
  candidate) and, implicitly, again at apply time (its fingerprint will
  not have changed only if nothing moved it — a `git`-tracked path is
  simply never in the candidate list to begin with).
- Do not empty Trash without separate confirmation; warn that it purges
  the developer's pre-existing Trash contents too.
- Reject wildcard IDs and broad path prefixes — every `--ids` value must
  be an exact ID from the audit.
- Recheck processes immediately before mutation, scoped to the categories
  of the IDs actually being applied, not a global list run once at the
  start. An in-flight build blocks any level that needs it; an idle IDE or
  daemon is context, not a blocker, for most categories.
- Refuse a path when its device/inode no longer matches the audit
  (`validate_fingerprint`): it moved, or was deleted and recreated, since
  the audit ran.
- Never manually touch `/Library/Developer/CoreSimulator`,
  `/System/Library/AssetsV2`, or an entire CoreSimulator device set; never
  disable SIP to reach a protected asset.

## Never touch, full stop (enforced in code, not just in prose)

- Anything git tracks, anywhere under a candidate path — checked with
  `git ls-files`, not by guessing from the name. The one exception is outside
  the disk audit: [tidy-project.md](tidy-project.md) deletes approved, clean
  tracked files on a new branch, leaving the working folder untouched.
- A generic artifact name (`build`, `dist`, `out`, `vendor`, `bin`, `obj`,
  `target`) additionally needs proof a tool made it before it's trusted,
  since these names are also used for hand-written content in plenty of
  real projects: `git check-ignore` confirms it, or the folder carries a
  `CACHEDIR.TAG`. Outside a git repo with no tag it is never offered.
- Credentials that live next to a cache: only the cache folder is ever a
  candidate (`~/.ivy2/cache`, never `~/.ivy2` with its `.credentials`;
  `~/.sbt/boot`, never `~/.sbt`; `~/.composer/cache`, never `auth.json`).
- A project with uncommitted changes or unpushed commits is never treated
  as stale, regardless of file age.
- Secrets and identity: `.env*`, `~/.ssh`, `~/.gnupg`, `~/.aws`,
  `~/.kube`, `~/.docker/config.json`, `~/.npmrc`, `~/.yarnrc.yml`,
  `~/.pypirc`, `~/.netrc`, `~/.m2/settings.xml`, `~/.gradle/gradle.properties`,
  `~/.cargo/credentials.toml`, keychains, signing assets
  (`*.jks`/`*.keystore`/`*.p12`/`*.mobileprovision`), provisioning
  profiles, `~/.fastlane/spaceship` cookies, `~/.android/adbkey*`.
- Lockfiles, always: `package-lock.json`, `yarn.lock`, `pnpm-lock.yaml`,
  `bun.lock(b)`, `Cargo.lock`, `poetry.lock`, `uv.lock`, `Gemfile.lock`,
  `composer.lock`, `go.sum`, `Package.resolved`, `Podfile.lock`,
  `pubspec.lock`, `.terraform.lock.hcl`. A lockfile is what *proves* an
  artifact is regenerable; deleting the lockfile itself changes resolved
  versions, which is the opposite of safe.
- Docker/Podman **volumes**, always report-only — the one category here
  that can hold a database with no other backup.
- Editor **user data**: VS Code/Cursor `User/settings.json`,
  `keybindings.json`, `snippets`, extensions, and `workspaceStorage` for a
  workspace that still exists (a missing workspace's state is a
  candidate — see [editors-git-os.md](editors-git-os.md)); JetBrains
  config for the *current* installed version.
- Everything in [user-data.md](user-data.md).
