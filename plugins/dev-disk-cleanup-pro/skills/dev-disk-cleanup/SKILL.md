---
name: dev-disk-cleanup
description: >-
  Audit and safely clean developer storage across mobile/native (Xcode,
  Android, Flutter, React Native), frontend/web (node_modules, framework
  build caches, package manager stores, browser automation binaries), backend
  (Python venvs and tool caches, Conda, Ruby, PHP, Elixir, Scala, Rust, Go,
  JVM, .NET), infra (Docker, Terraform, CDK, Minikube) and general junk
  (Homebrew, editors, git, OS logs). Use whenever a developer mentions low
  disk space, a full disk, cleaning up their machine,
  node_modules/.venv/Pods/.gradle/DerivedData/target piling up, Docker
  Desktop eating storage, stale npm/pip/conda/Gradle/cargo caches, old
  simulator runtimes or AVDs, or wants a general "clean my dev machine" pass.
  Also use for "tidy my project": finding unused files (old docs, JSON,
  images, logs, backup copies) inside one project.
  Audit-first: a read-only report, then only the items the developer approves
  go to the macOS Trash. Replaces the older android-disk-cleanup,
  flutter-clean and xcode-disk-cleanup skills.
---

# Dev Disk Cleanup Pro

## How to ask the developer

Whenever you need a decision (what to remove, a separate yes, which folders to
scan), ask with your agent's option sheet (`AskUserQuestion` in Claude Code).
Never write the question as ordinary text or as a draft list of questions.

- Put your recommendation first, mark it "(Recommended)" and give the reason in
  one line.
- Each option says what it will do: which items, how much space, and whether it
  can be undone.
- One decision per question. Old chats, simulator runtimes and emptying the
  Trash each get their own; never bundle them with the ordinary approval.
- The picked option approves exactly what it names. No answer means nothing
  happens.
- Only if your agent has no option sheet, give the same options as a short
  numbered list, recommendation first.

## Tidy my project

If the developer asks to tidy a project or find unused files in it, follow
[references/tidy-project.md](references/tidy-project.md) instead of the
workflow below. It has its own script, report and approval rules.

## Safety contract

- Treat every cleanup request as permission to audit, not permission to
  delete. Never mutate storage before presenting exact candidate IDs, paths,
  measured sizes, risk, evidence, and regeneration cost.
- A category-level request made **after** a full audit (for example,
  "clear the stale node_modules" or "remove the orphaned DerivedData") is
  approval of the exact, currently-displayed set for that category — not a
  blank check for the category in general. Apply it in the same turn after
  revalidation; never require a magic phrase or another round of questions.
  A broad request made **before** an audit ("clean my machine", "delete
  everything") stays audit-only.
- Default every ordinary path to Trash. Space is not reclaimed until Trash
  is emptied, and files trashed from an external volume stay in that
  volume's own `.Trashes` — say so, and get separate approval before
  emptying (which purges the user's *entire* Trash, not just what this
  skill put there).
- **AI tool files** have narrow exceptions to the `userdata` rule below, for
  Claude, Codex, Cursor, Gemini CLI and Antigravity: rebuildable caches
  (`*:cache:*`, ordinary approval), and old chats plus Cursor's spare database
  (`*:history:*`, risk `history`, which needs its own yes). See
  [references/user-data.md](references/user-data.md).
- **Three risk tiers never get swept by a category approval, ever:**
  - `preserve` — pinned SDK components, in-use runtimes/wrapper versions,
    distributed archives, Docker volumes, anything of uncertain ownership.
  - `userdata` — AI coding tool history/memory (`~/.claude`, `~/.cursor`,
    `~/.codex`, `~/.gemini` and their app-support equivalents) and
    downloaded ML model weights (Ollama, Hugging Face, torch hub). These
    are listed in every audit, sized, and **never** offered for mutation
    through `apply`'s normal `--ids` flow — the script refuses them
    unconditionally regardless of what IDs are passed. See
    [references/user-data.md](references/user-data.md) for the one
    deliberate, separately-confirmed way to remove one by its literal path.
  - `irreversible` — only a stale simulator runtime deleted via
    `simctl runtime delete`. Needs a second, distinct confirmation on top
    of the ordinary one (see Workflow step 5).
- Revalidate identity (fingerprint) and process usage immediately before
  mutation. A single bad candidate (changed, gone, or in use) is skipped
  and reported — it never aborts the rest of an otherwise-valid batch.
- Never use wildcards, `sudo`, or a raw `rm -rf`. Every mutation goes
  through the bundled script's Trash move, a vendor-supported CLI clean
  command, or `simctl`.
- Report candidate size and actually-reclaimed space separately; sizes are
  not additive on APFS (clones/snapshots) and some tools (pnpm, yarn Berry)
  hardlink or clone into their store, so `du` can overstate real savings.

Read [references/safety-model.md](references/safety-model.md) before
applying anything — it covers the exact git-tracked hard stop, the process
guard, and why a handful of categories (Docker volumes, provisioning
profiles, lockfiles, lockfile-adjacent credential files) are never touched
no matter how the request is phrased.

## Workflow

### 1. Preflight

1. Confirm the bundled script is available and run it with the **system**
   interpreter when on macOS (`/usr/bin/python3`), not whatever `python3`
   happens to resolve to. The script itself never imports `plistlib` or
   `xml` (it shells out to `plutil` for plist reads instead), so it works
   under any Python 3.9+ — but a Homebrew Python can still be missing or
   mismatched against the system's `libexpat`, and there is no reason to
   depend on that when the system interpreter always works.
2. Ask about, or infer from the conversation, the developer's project
   roots. Pass each as its own `--scan-root`. Scope matters a lot here:
   - Project-level artifacts (`node_modules`, `.dart_tool`, `Pods`,
     `target`, `build`, …) are **only found inside scan roots** — with
     none given, that whole category of candidates is empty, not guessed.
   - Old AI tool chats means untouched for 30 days; pass `--history-days N`
     if the developer asks for a different age.
   - Old Flutter build caches (`.dart_tool/flutter_build/*`) are offered even
     in a project in use, once unchanged for 30 days; `--cache-days N` changes
     the age.
   - NDK pins, Gradle wrapper versions, and Node version pins are only
     "unused" relative to what was scanned: with no scan roots, every NDK
     and every Node version is preserved conservatively, exactly like the
     predecessor Android skill did.
3. Check for an in-flight build, test, archive, or package-resolution
   process the way the category-specific reference docs describe. An idle
   open Xcode/Android Studio/VS Code is context, not a blocker, for most
   categories — but several specific items need the owning daemon or app
   actually stopped (Gradle/Kotlin daemons for anything under `~/.gradle`,
   the Dart analysis server for `~/.dartServer`, Xcode/Simulator for
   anything simulator-related). The script's own process guard enforces
   this per candidate at apply time; don't skip presenting it just because
   the guard exists.

### 2. Run the read-only audit

`${SKILL_DIR}` in the commands below means the folder that contains this
`SKILL.md`. Claude Code fills it in; in other agents (Codex, Cursor,
Gemini CLI, Antigravity, Copilot) substitute that folder's absolute path
yourself, for example `~/.agents/skills/dev-disk-cleanup`. If your agent
asks before running shell commands, the audit is safe to approve: it only
reads.

```bash
/usr/bin/python3 "${SKILL_DIR}/scripts/dev_disk_cleanup.py" audit \
  --output-dir .dev-disk-cleanup-audit \
  --scan-root /path/to/projects \
  [--scan-root /path/to/more/projects ...]
```

Read both generated files:

- `.dev-disk-cleanup-audit/report.md`
- `.dev-disk-cleanup-audit/audit.json`

A full-machine audit genuinely takes a couple of minutes — it walks every
scan root once for project artifacts, and separately sizes every tool cache
it finds (some of those, like `~/Library/Developer`, can be tens of GB).
That is expected; don't re-run it repeatedly expecting it to be instant.

The audit never fails outright because one recognizer had a problem on an
unusual machine — `audit.json`'s `host.recognizer_errors` lists any module
that raised, and the rest of the audit still ran. Mention those if present.

### 3. Validate and enrich findings

Route each finding through the matching reference before presenting it —
don't mechanically accept a classification; the sizing is mechanical, the
judgment calls (is this archive really orphaned, is this Node version
really unused) are not:

| Finding | Reference |
|---|---|
| Xcode: DerivedData, DeviceSupport, simulators, SwiftPM/CocoaPods/Carthage, archives | [references/mobile-native.md](references/mobile-native.md) |
| Android/Gradle/Kotlin: NDKs, AVDs, system images, Gradle caches, Android Studio, Kotlin/Native | [references/mobile-native.md](references/mobile-native.md) |
| Flutter/Dart tool state, React Native/Expo/Metro/Watchman, project artifacts | [references/mobile-native.md](references/mobile-native.md) |
| JS/web project artifacts and framework caches, package manager stores (npm/yarn/pnpm/bun/deno), browser automation binaries | [references/frontend-toolchains.md](references/frontend-toolchains.md) |
| Backend projects and caches (Python venvs, Conda, Ruby, PHP, Elixir, Scala, Rust, Go, JVM, .NET), infra tools (Terraform, CDK, Minikube), Docker, Homebrew | [references/frontend-toolchains.md](references/frontend-toolchains.md) |
| Editors (VS Code/Cursor/JetBrains), git maintenance, OS-level junk, Time Machine snapshots | [references/editors-git-os.md](references/editors-git-os.md) |
| AI tool history, local ML model weights | [references/user-data.md](references/user-data.md) |
| Confirmation and deletion behavior, the exact bugs this plugin fixed relative to its predecessors | [references/safety-model.md](references/safety-model.md) |

Two blind spots worth checking by hand every time:

1. **A project artifact genuinely committed to git** (an old iOS project's
   `Pods/`, a vendored `vendor/` someone chose to commit) is a hard stop in
   the script itself (`git ls-files` under the path), but double-check the
   report's evidence line when a candidate looks unusually large for its
   category — that's the shape a missed exception takes.
2. **A version pinned through a variable, not a literal** (React Native's
   Gradle plugin setting `ndkVersion rootProject.ext.ndkVersion`, a
   monorepo's shared `.nvmrc` one level up from where you scanned) won't be
   caught by the regex pin-scanner. The audit protects conservatively when
   it sees this (keeps every version rather than guessing), so a
   project-outside-scan-roots situation only ever errs toward preserving
   too much, never too little.

### 4. Present the proposal

Open with the audit's summary (the "Summary" block at the top of
`report.md`, also printed when the audit finishes): how much is safe to
rebuild, how much needs a closer look, and the biggest items. Then sort by
recoverable GiB, one subheading per category (even a small one —
a category folded into a trailing paragraph gets overlooked and can't be
meaningfully approved). For each item show: a clickable `file://` path where your agent renders links, a plain path otherwise (or
the identifier for a `simctl`-only candidate), size, risk, a one-line "why
this is stale" phrase carried from the audit's own evidence, what has to
be rebuilt/re-downloaded, and the action. Hide individual items under
roughly 0.5 GiB from the chat summary — the full list stays in
`report.md`. State current free space per affected volume, and that a
later plain-language category request approves exactly the displayed set.

Call out explicitly, every time:

- Every `history` item, apart from the rest: how many sessions, their dates
  and size, and that they need a separate yes because chats cannot be rebuilt.
  Never open or quote a chat file. A "clean everything" approval does not
  include them.
- Every `userdata` item's size, with "never swept — see the user-data note
  below if you specifically want one of these gone."
- Any `irreversible` item (a stale simulator runtime) with "this needs a
  separate yes, since there's no undo once it's deleted."
- Any item whose evidence mentions a version pinned through a variable or
  "no scan roots given" — these are protected by default and only become
  candidates if the developer wants to widen the scan.

### 5. Apply only approved IDs

```bash
/usr/bin/python3 "${SKILL_DIR}/scripts/dev_disk_cleanup.py" apply \
  --audit-file .dev-disk-cleanup-audit/audit.json \
  --ids "<approved-id-1>" "<approved-id-2>" \
  --confirm I_APPROVED_THE_SELECTED_ITEMS \
  --output .dev-disk-cleanup-audit/cleanup-result.json
```

Only pass IDs the developer actually approved — directly, or through a
plain-language category request made against the fully-enumerated set from
step 4. The script itself:

- Refuses any `preserve`/`userdata`-risk ID outright, regardless of
  `--ids`.
- Refuses every `irreversible`-risk ID **unless** `--confirm-irreversible
  I_APPROVED_IRREVERSIBLE_DELETION` is also passed — pass it only when the
  developer gave that separate yes for exactly those IDs in this message
  (a single message can carry both the ordinary approval and the
  irreversible one as two distinct clauses; it does not need to be two
  separate messages).
- Refuses every `history` ID **unless** `--confirm-history
  I_APPROVED_DELETING_OLD_CHAT_HISTORY` is also passed. Pass it only when the
  developer said yes to those chats specifically. A session resumed since the
  audit stays and is listed under `left_in_place`.
- Re-validates each candidate's identity and checks for a blocking process
  immediately before touching it, and **isolates failures per item**: one
  candidate that changed, vanished, or hit a live process is reported as
  `skipped` with a reason, while every other approved candidate in the
  same call still proceeds. Never re-run the whole batch to "retry" — read
  the skipped reasons and decide what to do about just those.
- Leaves some paths inside a folder where they are, and lists them under
  `left_in_place` in that item's result: a file a service is allowed to
  keep open (`keep_if_open`, e.g. `CoreSimulator.log`), and a nested folder
  that has its own candidate (`exclude_paths`, e.g. `~/Library/Logs/CoreSimulator`
  inside `~/Library/Logs`). Tell the developer what stayed and why.
- Reports space reclaimed **per affected volume**, separately from the
  summed candidate bytes — never assume they match.

Never pass `--confirm`, `--confirm-irreversible` or `--confirm-history` unless that approval is
actually present in the conversation; those flags are the agent attesting
that it is, not something the developer types themselves.

### 6. Verify

1. Re-run the audit; a refreshed audit that shows the same IDs, identity,
   risk, and action for anything still pending is still approved — don't
   make the developer re-confirm unchanged items.
2. Compare `df` free space per volume before and after. Distinguish "moved
   to Trash" from actually reclaimed space, and offer — with a separate,
   explicit confirmation — to empty Trash, naming that it purges
   *everything* currently in Trash on that volume, not only what this run
   added.
3. Confirm every `preserve`/`userdata` candidate and every unapproved item
   is still exactly where it was.
4. Report successes, skips (with reasons), and anything the recognizer
   errors flagged as unscanned.

## Output quality checklist

- [ ] Audit completed without mutation, under the system Python
- [ ] Scan roots cover the developer's actual project locations (or
      version/NDK/wrapper candidates were preserved because they don't)
- [ ] Every item has an exact size, a stable ID, and its evidence line
- [ ] Candidate size and actually-reclaimed space reported separately, per volume
- [ ] `preserve` and `userdata` items were never offered for a sweep
- [ ] Any `history` item got its own, separately-stated approval
- [ ] Any `irreversible` item got its own, separately-stated approval
- [ ] A skipped item's reason was read and surfaced, not silently retried
- [ ] Post-cleanup audit confirms only approved items changed
