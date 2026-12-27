# Contributing

Thanks for helping. dev-disk-cleanup-pro is free and open source (MIT), and pull requests are welcome, whether you're fixing a typo or adding a whole new ecosystem.

The quickest way to help is to tell us about a cache or build folder the audit missed on your machine. [Open a "New cleanup area" issue](https://github.com/furkanvijapura/dev-disk-cleanup-pro/issues/new/choose) with the path, the tool that creates it, and how it gets rebuilt.

## The one rule: never surprise anyone

This tool moves files on other people's machines, so every change has to keep these promises:

- **Audit first.** Recognizers only *find* things. Nothing is moved outside `apply`, and `apply` only touches the exact IDs the person approved.
- **Trash, not delete.** Paths go to the Trash. Where a tool has its own clean command (`go clean -cache`, `conda clean`, `brew cleanup`), prefer that.
- **Prove it's generated.** Never offer anything git tracks. A generic folder name (`build`, `dist`, `out`, `vendor`, `bin`, `obj`, `target`) also needs proof a tool made it: git ignores it, or it carries a `CACHEDIR.TAG`.
- **Leave neighbours alone.** If credentials or settings live next to a cache (`~/.ivy2/.credentials`, `~/.composer/auth.json`), offer only the cache folder, never its parent.
- **Say what it costs.** Every candidate gets an honest risk tier (`regenerable`, `expensive`, `destructive`, `irreversible`, `history`, `preserve`, `userdata`) and a plain-English regeneration cost.
- **Users' own data is never swept.** Things that look like caches but hold someone's work (AI tool history, downloaded models) are `userdata`: listed, never offered.

The full reasoning is in [`safety-model.md`](plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/references/safety-model.md). If a change would weaken one of these rules, open an issue to discuss it first.

## Adding a cleanup area

Everything lives in `plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/`.

**A folder inside projects** (like `node_modules` or `.venv`): add it to `ECOSYSTEM_RULES` in `scripts/rec_project_artifacts.py`. A rule is a marker file plus the artifacts next to it:

```python
("elixir", {"mix.exs"}, ["_build", "deps", ".elixir_ls", "cover"],
 "`mix deps.get`, then a full compile.", STALE_DAYS_DEFAULT),
```

Use `Art(...)` when an artifact needs more than the defaults: a proof file (`Art(".venv", c.EXPENSIVE, proof="pyvenv.cfg")`), a different risk tier, a glob (`"cmake-build-*"`), or pure output that may be offered in an active project above a size floor (`Art("log/development.log", always=True, min_bytes=...)`). The engine already handles git tracking, staleness, generic names and nesting for you.

**A shared cache in your home folder** (like `~/Library/Caches/pip`): add a `Simple(...)` line to `_simple_caches()` in `scripts/rec_pkg_managers.py`:

```python
Simple("pdm:cache", "Python cache", "python", "PDM package cache", caches / "pdm",
       c.EXPENSIVE, "Re-downloaded on the next `pdm install`.", "Network on next install."),
```

Pass `command=[...]` to clean it with the tool's own command instead of the Trash, and `blockers=[...]` with regexes for processes that must not be running.

**Something bigger** (a new tool with its own logic): add a `scripts/rec_<area>.py` module with an `inspect(home, scan_roots)` function that returns `c.make_candidate(...)` results, and register it in `RECOGNIZERS` in `scripts/dev_disk_cleanup.py`.

Then:

1. Document it in the matching file under `references/` (ID, path, risk, and anything surprising).
2. Add a test under `tests/` (see below).
3. Add a line to `CHANGELOG.md` under an "Unreleased" heading.

### Candidate IDs

IDs must be stable across runs, because an approval refers to an ID. Build them from names and paths, never from Python's `hash()` (it changes every run). For project folders, the engine already adds a short hash of the project path.

## Code style

- Standard library only, no third-party packages.
- It must run on the macOS system Python (`/usr/bin/python3`, currently 3.9). Start new files with `from __future__ import annotations`.
- Never import `plistlib` or anything from `xml`: some Python builds can't load them. Use `c.read_plist()`, which goes through `plutil`.
- Follow the style of the file you're editing.

## Tests

Run the whole suite with the system Python from the repo root:

```bash
/usr/bin/python3 -m unittest discover -s plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/tests -v
```

Tests build their own fake projects and home folders in a temporary directory. Never point a test at your real home folder, and never call `apply` on real paths.

To see your change on your own machine, run a read-only audit (it never changes anything):

```bash
/usr/bin/python3 plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/scripts/dev_disk_cleanup.py audit \
  --output-dir /tmp/ddc-audit --scan-root ~/Projects
```

Then read `/tmp/ddc-audit/report.md`. The same tests run on every pull request.

## Pull requests

- One topic per pull request.
- Say what it finds, where, and why it's safe. An excerpt from a read-only audit helps a lot.
- Commit messages read best as `type(scope): Plain description` (for example `feat(python): Clean old pytest caches`), with short bullet points underneath.

By contributing, you agree that your contributions are licensed under the [MIT License](LICENSE).
