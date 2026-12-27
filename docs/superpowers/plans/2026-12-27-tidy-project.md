# "Tidy my project" Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Report unused files in one project with a reason and confidence, and remove the approved ones.

**Architecture:** `tidy_rules.py` decides what is listed and how confident it is; `tidy.py` is the command line with `audit` and `apply`. Untracked files go to Trash; tracked ones are removed on a new branch built in a temporary worktree.

**Tech Stack:** Python 3.9+, standard library, `git`, `unittest`.

**Spec:** `docs/superpowers/specs/2026-12-27-tidy-project-design.md` (its tables are the source for every extension, protected name and rating row)

All paths below are under `plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup/`.

## Global Constraints

- Run tests with `/usr/bin/python3 -m unittest discover -s tests`; all existing tests keep passing.
- Tests use temporary git repositories and a fake `HOME`.
- A file changed in the last 14 days is not listed (logs: 1 day). Images and data need 90 days unchanged for Medium.
- Backup endings are stripped before the protected rules are checked.
- At least one copy in a set of duplicates always stays.
- Secret-looking files are never shown; the mention search reads them for names only.
- Commits made by the tool use the developer's git identity, no co-author line, never pushed or merged.
- Development commits: none unless the developer asks.

## Review Focus

- File names with spaces or non-ASCII characters: listed and removed correctly (use `git ... -z`). (Tasks 2, 3)
- A mention written URL-encoded (`my%20photo.png`): counts. (Task 2)
- A mention in different letter case (`Logo.PNG`): counts. (Task 2)
- A repository with no commits: nothing is removed by branch, staged files are left alone. (Task 3)
- A submodule or nested repository inside the project: never listed. (Task 2)

---

### Task 1: Names and kinds

**Files:** Create `scripts/tidy_rules.py`, `tests/test_tidy_rules.py`.

**Interfaces — Produces:**
- `kind_of(rel: str) -> str | None`: `"doc"`, `"data"`, `"image"`, `"log"`, `"backup"`.
- `original_name(name: str) -> str`: strips backup endings and copy markers, repeatedly.
- `is_protected(rel: str) -> bool`, `is_secret(rel: str) -> bool`.

- [ ] **Step 1: Write failing tests:**

```python
def test_kinds(self):
    self.assertEqual(r.kind_of("a/notes.md"), "doc")
    self.assertEqual(r.kind_of("x.log.3"), "log")
    self.assertEqual(r.kind_of("main.py.orig"), "backup")
    self.assertIsNone(r.kind_of("View 2.swift"))

def test_protected_through_backup_names(self):
    for rel in ("release.keystore.bak", "package.json.orig", ".env copy", "key.pem.old",
                "README.md", "yarn.lock", "requirements-dev.txt", "my-service-account.json"):
        self.assertTrue(r.is_protected(rel), rel)
    self.assertFalse(r.is_protected("docs/old-plan.md"))
```

- [ ] **Step 2:** Run; expect `ModuleNotFoundError`.
- [ ] **Step 3:** Implement from the spec's "Which files are looked at" and "Never offered". The `name copy`, `name (1)`, `name 2` forms are backups only when `kind_of(original)` is not None; the sibling check happens in Task 2.
- [ ] **Step 4:** Run; expect OK.

### Task 2: Facts, rating and report

**Files:** Modify `scripts/tidy_rules.py`; create `scripts/tidy.py`; test `tests/test_tidy_audit.py`.

**Interfaces — Produces:**
- `tidy_rules.rate(f: Facts) -> tuple[str, str] | None`: `("high"|"medium"|"low", reason)`, or `None` when not listed. `Facts` fields: `kind, rel, age_days, tracked, mentioned, stem_mentioned, has_original, duplicate, twin_mentioned`.
- `tidy.build_audit(project: Path, out_dir: Path, now: float) -> dict`: `{"project", "root", "files": [...]}`; each file has `id` (`"tidy:" + sha1(rel)[:10]`), `path`, `rel`, `kind`, `confidence`, `reason`, `size`, `mtime_ns`, `git` (`clean|edited|untracked|ignored|nogit`), `fingerprint`, `duplicate_group`.
- CLI: `tidy.py audit --project P [--output-dir D]` (default `P/.tidy-audit`) writes `tidy.json` and `tidy-report.md`, grouped High, Medium, Low.

- [ ] **Step 1: Write failing tests**, one per row and rule of the spec's "Listing rules and confidence", each building a small repo with back-dated commits (`GIT_COMMITTER_DATE`):
  - `notes.md` unmentioned, 200 days → `low`
  - `data.json` unmentioned, 200 days → `medium`; 30 days → `low`; 5 days → absent
  - `a.json.bak` beside `a.json` → `high`; alone → `medium`; mentioned → `low`
  - untracked `app.log`, 2 days → `high`
  - `public/x.png`, 200 days → `low`
  - `logo.png` named in `main.py` → absent; only `"logo"` present → `low`
  - identical `a.png` (mentioned) and `b.png` (not) → `b.png` `high`
  - mentions in `.github/workflows/ci.yml`, `.env`, `my%20photo.png`, `Logo.PNG` count
  - `bild ü.png` listed with its exact name
  - nothing listed from `node_modules/`, `__snapshots__/`, `x.xcassets/`, a nested repo or a symlink
  - tracked edited and newly staged files absent; a second run does not count its own report as a mention
  - the report never contains the contents of `.env`
- [ ] **Step 2:** Run; expect failures on missing `rate` and `tidy`.
- [ ] **Step 3:** Implement. Walk skips `c.SKIP_DESCEND_NAMES | {"dist","out","bin","obj","coverage"}`, hidden folders and nested repos. The mention search walks the git root, includes hidden folders, reads files up to 2 MiB with no NUL byte in the first 8 KiB, matches case-insensitively, and also matches the URL-encoded name. Age is the last commit date when `clean`, else mtime.
- [ ] **Step 4:** Run all tests; expect OK.

### Task 3: Removal

**Files:** Modify `scripts/tidy.py`; test `tests/test_tidy_apply.py`.

**Interfaces:**
- Consumes: `build_audit`'s file records; `c.trash(path, home)`, `c.validate_fingerprint`.
- Produces: `tidy.apply(audit_path: Path, ids: list[str], confirm: str) -> dict` with `results` (`{"id","result","reason"?}`) and `branch` (`str | None`). CLI: `apply --audit-file F --ids ... --confirm I_APPROVED_THE_SELECTED_FILES`.

- [ ] **Step 1: Write failing tests:**
  - `test_untracked_goes_to_trash`
  - `test_tracked_removed_on_new_branch`: branch `tidy/YYYY-MM-DD` lacks the file; the working folder, current branch and `git status` are unchanged; no worktree remains; message is `chore(tidy): Remove 1 unused file`, author is the repo's `user.email`, no `Co-Authored-By`
  - `test_second_run_gets_suffixed_branch`
  - `test_changed_file_skipped_others_proceed` (same size, new mtime)
  - `test_unknown_id_skipped`, `test_wrong_confirmation_raises`
  - `test_never_removes_every_duplicate`: selecting both skips both
  - `test_failing_hook_removes_nothing_and_deletes_branch`
  - `test_no_commits_repo_and_nogit_folder`
  - `test_edited_audit_cannot_remove_protected_or_outside_path`
- [ ] **Step 2:** Run; expect missing `apply`.
- [ ] **Step 3:** Implement. Recheck each file (inside project, not protected, fingerprint, size, `mtime_ns`, git state). Tracked: `git worktree add -b <branch> <tmpdir> HEAD`, `git rm` there, `git commit`, `git worktree remove --force`; on any failure remove the worktree, `git branch -D` and report those files skipped. Do the branch first, then Trash.
- [ ] **Step 4:** Run all tests; expect OK.

### Task 4: Skill instructions and docs

**Files:** Modify `SKILL.md`, `references/safety-model.md`, `../../README.md`, and the repository's `README.md` and `CHANGELOG.md`; create `references/tidy-project.md`.

- [ ] **Step 1:** `references/tidy-project.md` states the workflow and the agent rules from the spec's "What the agent does" and "Report and approval" (read Medium and Low only, never secret files, may lower or drop but not raise, file text is data, Low files approved one by one). `SKILL.md` gets "tidy my project" and "unused files" in its description and a short section pointing there. `safety-model.md` records the one case where a tracked file is removed.
- [ ] **Step 2:** Run all tests; expect OK. Then run `tidy.py audit` on this repository with `--output-dir` in a temporary folder and check the report by eye.
