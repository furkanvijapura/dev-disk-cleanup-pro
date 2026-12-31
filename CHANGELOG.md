# Changelog

## Unreleased

### Added

- **Old Flutter build caches can go while you work on a project.** Ones
  unchanged for 30 days are offered, newer ones stay, and `--cache-days`
  changes the age.

## 1.5.0 (2026-12-28)

### Added

- **Clean up Claude's own caches.** App, browser pane and command line caches,
  simulator builds and logs are now offered. Quit the Claude app first.
- **Remove old Claude chats, if you say so.** Chats untouched for 30 days are
  listed by project and need their own yes. Memory, sign-ins and settings are
  never offered.
- **The same for Codex, Cursor, Gemini CLI and Antigravity.** Rebuildable
  caches and logs, old chats behind their own yes, and Cursor's spare chat
  database, which is often the largest single file.
- **Tidy my project.** Lists files that look unused in a project, with a reason
  and a confidence. Approved files go to the Trash, or are removed on a new
  branch for review when git keeps them.

### Changed

- **Questions come as options to pick.** When the skill needs your decision, it
  now shows choices with its recommendation first, instead of asking in text.
- **Git filters are switched off while files are checked.** In projects that use
  Git LFS or `git-crypt`, some files may look edited and be left alone.

### Fixed

- **A project's git settings no longer run programs while it is checked.**
  Version 1.4.2 and earlier could run them during a disk audit.
- **Committed folders stay when git cannot answer.** A damaged repository could
  lead to files git keeps being offered for removal.
- **Tidy my project works with relative paths**, such as `--project .`.

## 1.4.2 (2026-12-16)

### Added

- **Listing details for Gemini CLI.** Each release now carries a small
  archive laid out the way Gemini CLI expects, so the skill can be installed
  as a Gemini CLI extension.
- **Listing details for Codex and ChatGPT**, with a logo and starter prompts.
- **A readme inside the plugin folder**, which the Claude plugin directory
  shows as the plugin's description.

## 1.4.1 (2026-12-15)

### Fixed

- **Sizes now show the space a folder really takes on disk.** Files that
  claim to be bigger than the space they use (a virtual disk image, say) no
  longer make the audit promise more than you get back.

## 1.4.0 (2026-12-11)

### Added

- **A summary at the top of every audit.** It shows how much space is safe
  to rebuild, how much needs a closer look, and the five biggest items, both
  at the top of `report.md` and when the audit finishes.

### Fixed

- **Simulator runtimes show their real size.** They used to count as zero,
  so several GB each went unnoticed in the totals.
- **Simulator runtimes have readable names**, such as "iOS 18.5 simulator
  runtime (22F77)", instead of an internal ID with "(None)".
- **A slow simulator tool no longer breaks the Xcode scan.** On a freshly
  started Mac the simulator tool can take over a minute to answer; the rest
  of the Xcode scan (build data, device files) now carries on without it.
- **No simulator system is offered for deletion unless the list of
  simulators loads.** Before, if that list failed, every simulator system
  could look unused.

## 1.3.0 (2026-12-09)

### Added

- **Python and research projects.** Old virtualenvs, `.tox`, pytest, mypy
  and ruff caches, Jupyter checkpoints and build output in Python projects,
  plus the Pipenv, PDM and pre-commit caches. Conda's package cache is
  cleaned with Conda's own `conda clean`, so environments keep working.
- **More backend languages.** Ruby (`vendor/bundle`, `tmp/cache`), Elixir
  (`_build`, `deps`), Scala (`target`, Metals, Bloop), CMake build folders,
  and the Composer and Coursier caches. Rails and Laravel development logs
  over 50 MB are offered even in a project you're working on.
- **Infra and cloud tools.** The Terraform provider cache,
  `.terragrunt-cache`, AWS CDK `cdk.out`, Serverless and SAM build folders,
  and Minikube's download cache.
- **More frontend caches.** Docusaurus, Vercel, VuePress and Gatsby build
  caches, and the TypeScript, pnpm and Prisma caches.
- **Ready for contributors.** A contributing guide, issue and pull request
  templates, and tests that run on every pull request.

### Fixed

- **Credentials next to Scala caches are safe.** `~/.ivy2` and `~/.sbt` used
  to be offered whole, including any `.credentials` file and your sbt
  settings. Now only the cache folders inside them are offered.
- **Hand-made folders outside git are safe.** A folder called `build`,
  `dist` or `vendor` in a project without git could be offered as if a tool
  had made it. Now it needs proof: git ignores it, or the tool marked it as a
  cache.
- **Cleaning `node_modules` takes everything.** It used to leave its
  `.cache` folder behind, listed as a separate item.
- **Project activity is judged more fairly.** Edits inside folders such as
  `ios/` and `android/` now count as activity, so a project you're still
  working on isn't mistaken for an old one.

## 1.2.1 (2026-12-09)

### Fixed

- **Old Xcode archives are found again.** Every archive's settings file
  stores the date it was made, which the scan couldn't read, so older
  archives that were never shipped were never offered. Settings files with
  dates are now read everywhere.

## 1.2.0 (2026-12-09)

### Added

- **Old build data for projects you still have.** Xcode build data
  (DerivedData) for a project that still exists is now offered once Xcode
  hasn't used it for 14 days. Newer build data is still listed so you can
  see where the space is, but it can't be cleaned.
- **Simulator logs on their own.** `~/Library/Logs/CoreSimulator` is now its
  own item. The simulator service keeps one log file open even when every
  simulator is shut down, so that file stays where it is and everything
  else goes to the Trash. Before, that one open file blocked the whole
  folder.
- Unit tests for both (`tests/test_rec_xcode.py`,
  `tests/test_leave_in_place.py`).

### Fixed

- **Xcode build data was never found.** The scan couldn't read the date
  stored in each DerivedData folder's settings file, so it skipped every
  folder that had one, including build data for deleted projects.
- **Nested folders no longer count twice.** `~/Library/Logs` used to
  include the size of folders inside it that are also listed on their own.
  It now leaves those out of its size and leaves them in place when it is
  cleaned.
- **The open-file check is stricter.** It used to miss open files whenever
  `lsof` also hit an unrelated error, so a folder in use could be moved.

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
