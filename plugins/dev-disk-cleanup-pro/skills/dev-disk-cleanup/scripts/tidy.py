#!/usr/bin/env python3
""""Tidy my project": report unused files in one project, then remove only the
approved ones. Untracked files go to the Trash; tracked ones are removed on a
new branch for review.

  audit --project P [--output-dir D]     read-only; writes tidy.json and tidy-report.md
  apply --project P --audit-file F --ids ... --confirm I_APPROVED_THE_SELECTED_FILES
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import urllib.parse
from pathlib import Path

import _core as c
import tidy_rules as r

OUTPUT_DIR = ".tidy-audit"
CONFIRM = "I_APPROVED_THE_SELECTED_FILES"
NOT_SEARCHED = c.SKIP_DESCEND_NAMES | {"dist", "out", "bin", "obj", "coverage", OUTPUT_DIR}
NOT_LISTED = NOT_SEARCHED | {"__snapshots__", "goldens"}
BUNDLES = (".xcassets", ".icon", ".bundle", ".framework", ".xcframework", ".docc", ".scnassets", ".playground")
NEVER_SEARCHED = {".git", "node_modules", OUTPUT_DIR}
MAX_SEARCH_BYTES = 32 * 1024 * 1024
ORDER = ("high", "medium", "low")


class GitError(RuntimeError):
    """git could not answer. That is never read as "git does not keep this"."""


def git(root: Path, *args: str) -> list[str]:
    """NUL-separated output of a git command. Raises GitError when it fails."""
    result = c.run_git(root, *args, literal=True)
    if result.returncode != 0:
        raise GitError(f"git {args[0]} failed: {result.stderr.strip()[:300]}")
    return [x for x in result.stdout.split("\0") if x]


def true_path(path: Path) -> Path:
    """The path spelled the way the disk has it, whatever letter case was typed."""
    path = path.resolve()
    out = Path(path.anchor)
    for part in path.parts[1:]:
        try:
            names = os.listdir(out)
        except OSError:
            names = []
        out = out / (part if part in names else next((n for n in names if _fold(n) == _fold(part)), part))
    return out


def repo_root(project: Path) -> Path | None:
    """The repository holding the project, or None only when there is no .git at all."""
    if not any(os.path.lexists(p / ".git") for p in (project, *project.parents)):
        return None
    lines = git(project, "rev-parse", "--show-prefix")
    depth = len(Path(lines[0].rstrip("\n")).parts) if lines and lines[0].strip() else 0
    return project.parents[depth - 1] if depth else project


def has_commit(root: Path) -> bool:
    return c.run_git(root, "rev-parse", "--verify", "-q", "HEAD").returncode == 0


def git_states(root: Path, rels: list[str]) -> dict[str, tuple[str, str]]:
    """{path from the root: (state, the name git uses)}. States: clean, edited,
    untracked, ignored or nogit."""
    if repo_root(root) is None:
        return {rel: ("nogit", rel) for rel in rels}
    tracked = set(git(root, "ls-files", "-z"))
    edited = set(git(root, "diff", "--name-only", "--no-renames", "--ignore-submodules=all", "-z", "HEAD")) if has_commit(root) else tracked
    ignored = {_fold(x) for x in git(root, "ls-files", "-z", "-o", "-i", "--exclude-standard")}
    alike: dict[str, list[str]] = {}
    for name in tracked:
        alike.setdefault(_fold(name), []).append(name)

    def known_as(rel: str) -> str | None:
        """git may spell the same file in another letter case or Unicode form."""
        if rel in tracked:
            return rel
        for name in alike.get(_fold(rel), []):
            try:
                if os.path.samefile(root / name, root / rel):
                    return name
            except OSError:
                pass
        return None

    states = {}
    for rel in rels:
        name = known_as(rel)
        if name is not None:
            states[rel] = ("edited" if name in edited else "clean", name)
        else:
            states[rel] = ("ignored" if _fold(rel) in ignored else "untracked", rel)
    return states


def _skip_listing(folder: Path, name: str) -> bool:
    path = folder / name
    parts = folder.parts
    android_res = name == "res" and ("android" in parts or parts[-2:-1] == ("src",))
    return (name in NOT_LISTED or name.startswith(".") or name.lower().endswith(BUNDLES)
            or android_res or (path / ".git").exists())


def list_files(project: Path, root: Path) -> list[Path]:
    """Every file of a kind we judge. Symlinks and protected places are never included."""
    found: list[Path] = []
    for base, dirs, names in os.walk(project):
        folder = Path(base)
        dirs[:] = sorted(d for d in dirs if not _skip_listing(folder, d))
        for name in sorted(names):
            path = folder / name
            if name.startswith(".") or path.is_symlink() or not path.is_file():
                continue
            if r.kind_of(name) and not r.is_protected(path.relative_to(root).as_posix()):
                found.append(path)
    return found


def digest(path: Path) -> str:
    h = hashlib.sha1()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def readable_digest(path: Path) -> str | None:
    try:
        return digest(path)
    except OSError:
        return None


def duplicate_groups(files: list[Path]) -> dict[Path, list[Path]]:
    """{path: every file with the same contents}, only for files that have a twin."""
    by_size: dict[int, list[Path]] = {}
    for path in files:
        try:
            by_size.setdefault(path.stat().st_size, []).append(path)
        except OSError:
            continue
    by_hash: dict[str, list[Path]] = {}
    for size, paths in by_size.items():
        if size and len(paths) > 1:
            for path in paths:
                found = readable_digest(path)
                if found:
                    by_hash.setdefault(found, []).append(path)
    return {path: paths for paths in by_hash.values() if len(paths) > 1 for path in paths}


def _fold(text: str) -> str:
    return unicodedata.normalize("NFC", text).lower()


def _needles(name: str) -> set[str]:
    plain = re.sub(r"@[23]x(?=\.)", "", name)
    return {_fold(n) for x in (name, plain) for n in (x, urllib.parse.quote(x))}


# a needle made only of these can be looked up among the words of a file
WORDY = re.compile(r"[\w.-]+")
RUN = re.compile(r"[\w-]+(?:\.+[\w-]+)*")


def _words(text: str, dots: int) -> set[str]:
    """Every name-like stretch of the text, cut at dots, with at most `dots` dots."""
    words: set[str] = set()
    for run in set(RUN.findall(text)):
        parts = run.split(".")
        for start in range(len(parts)):
            for end in range(start + 1, min(len(parts), start + dots + 1) + 1):
                words.add(".".join(parts[start:end]))
    return words


def folder_pattern(folder: str) -> re.Pattern:
    """The folder mentioned as a folder ("frames/", "tests/data/*"), not as part of one file's path."""
    bare = rf"|(?![\w./-]))" if "/" in folder else ")"
    return re.compile(rf"(?<![\w-]){re.escape(folder)}(?:/(?![\w.-]){bare}")


def _text(path: Path) -> str | None:
    data = path.read_bytes()
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", errors="replace")
    if b"\0" in data[:8192]:
        return None
    return data.decode("utf-8", errors="replace")


def find_mentions(root: Path, needles: set[str], folders: set[str], kept: set[str],
                  skip: set[Path]) -> tuple[dict[str, set[Path]], dict[str, set[Path]], list[str]]:
    """Which text files contain each needle and each folder, plus the files too
    big to search. Contents are only matched, never kept."""
    found: dict[str, set[Path]] = {n: set() for n in needles}
    in_folders: dict[str, set[Path]] = {f: set() for f in folders}
    wordy = {n for n in needles if WORDY.fullmatch(n) and RUN.fullmatch(n)}
    dots = max((n.count(".") for n in wordy), default=0)
    others = {n: re.compile(rf"(?<![\w-]){re.escape(n)}(?![\w-])") for n in needles - wordy}
    folder_patterns = {f: folder_pattern(f) for f in folders}
    unsearched: list[str] = []
    for base, dirs, names in os.walk(root):
        # build and dependency folders are searched only when git keeps files in them
        dirs[:] = [d for d in dirs if d not in NEVER_SEARCHED and (
            d not in NOT_SEARCHED or d == "bin" or _fold(Path(base, d).relative_to(root).as_posix()) in kept)]
        for name in names:
            path = Path(base, name)
            try:
                if path in skip or path.is_symlink() or not path.is_file():
                    continue
                if path.stat().st_size > MAX_SEARCH_BYTES:
                    unsearched.append(path.relative_to(root).as_posix())
                    continue
                raw = _text(path)
            except OSError:
                continue
            if raw is None:
                continue
            text = _fold(raw)
            if "%" in text:
                text += "\n" + _fold(urllib.parse.unquote(raw))
            for needle in wordy & _words(text, dots):
                found[needle].add(path)
            for needle, pattern in others.items():
                if needle in text and pattern.search(text):
                    found[needle].add(path)
            for folder, pattern in folder_patterns.items():
                if folder in text and pattern.search(text):
                    in_folders[folder].add(path)
    return found, in_folders, sorted(unsearched)


def commit_dates(root: Path) -> dict[str, float]:
    """{path: date of the last commit that touched it}, from one pass over the history."""
    if not has_commit(root):
        return {}
    out = "\0".join(git(root, "-c", "core.quotePath=false", "log", "--no-renames", "--format=%x00%ct", "--name-only"))
    dates: dict[str, float] = {}
    stamp = 0.0
    for line in out.replace("\0", "\n\0").split("\n"):
        if line.startswith("\0"):
            stamp = float(line[1:])
        elif line.isdigit() and not stamp:
            stamp = float(line)
        elif line:
            dates.setdefault(line, stamp)
    return dates


def project_folder(project: Path) -> Path:
    """The project as the disk spells it, never the home folder or anything above it."""
    project = true_path(project)
    home = true_path(Path.home())
    if project == home or project in home.parents:
        raise RuntimeError(f"{project} holds your whole home folder; name one project")
    return project


def file_id(rel: str) -> str:
    return "tidy:" + hashlib.sha1(os.fsencode(rel)).hexdigest()[:10]


def build_audit(project: Path, out_dir: Path, now: float) -> dict:
    project = project_folder(project)
    out_dir = true_path(out_dir)
    repo = repo_root(project)
    root = repo or project
    files = list_files(project, root)
    rels = {p: p.relative_to(root).as_posix() for p in files}
    states = git_states(root, list(rels.values()))
    dates = commit_dates(root) if repo else {}
    kept: set[str] = set()
    if repo:
        for name in git(root, "ls-files", "-z"):
            kept |= {_fold(parent.as_posix()) for parent in Path(name).parents}
    twins = duplicate_groups(files)
    stems = {p: _fold(os.path.splitext(p.name)[0]) for p in files}
    needles = {n for p in files for n in _needles(p.name)} | set(stems.values())
    parents = {p: [_fold(x) for x in dict.fromkeys(
        (p.parent.relative_to(root).as_posix(), p.parent.name)) if x != "."] if p.parent != root else []
        for p in files}
    mentions, in_folders, unsearched = find_mentions(
        root, needles, {f for found in parents.values() for f in found}, kept,
        {out_dir / "tidy.json", out_dir / "tidy-report.md"})

    def mentioned(path: Path) -> bool:
        return any(mentions[n] - {path} for n in _needles(path.name))

    out = []
    for path in files:
        rel = rels[path]
        state, name = states[rel]
        if state == "edited":
            continue
        kind = r.kind_of(path.name)
        original = path.with_name(r.original_name(path.name))
        has_original = original != path and original.is_file()
        looks_like = None
        if kind == "backup" and r.is_copy_name(path.name):
            if not has_original:
                kind = r.plain_kind(path.name)
            else:  # "Icon 2.png" may be a file of its own: trust only identical contents
                looks_like = r.plain_kind(original.name)
                has_original = readable_digest(path) is not None and readable_digest(path) == readable_digest(original)
        try:
            st = path.stat()
        except OSError:
            continue
        changed = dates.get(name, st.st_mtime) if state == "clean" else st.st_mtime
        group = twins.get(path, [])
        rating = r.rate(r.Facts(
            kind=kind, rel=rel, age_days=int((now - changed) // 86400), tracked=state == "clean",
            mentioned=mentioned(path), stem_mentioned=bool(mentions[stems[path]] - {path}),
            has_original=has_original, duplicate=bool(group),
            twin_mentioned=any(mentioned(p) for p in group if p != path), looks_like=looks_like,
            folder_mentioned=any(in_folders[f] - {path} for f in parents[path])))
        if rating is None:
            continue
        out.append({
            "id": file_id(rel), "path": str(path), "rel": rel,
            "kind": kind, "confidence": rating[0], "reason": rating[1], "size": st.st_size,
            "mtime_ns": st.st_mtime_ns, "git": state, "fingerprint": c.path_fingerprint(path),
        })
    out.sort(key=lambda f: (ORDER.index(f["confidence"]), f["rel"]))
    return {"project": str(project), "root": str(root), "files": out, "unsearched": unsearched}


def _recheck(record: dict, project: Path, root: Path) -> tuple[Path, str, str]:
    """The file, only if it is still what the audit saw. The audit file is not
    trusted: the listing rules are applied again."""
    path = Path(record["path"])
    if path.resolve() != path or project not in path.parents:
        raise RuntimeError("not a plain file inside the project")
    folders = [project]
    for part in path.relative_to(project).parts[:-1]:
        if _skip_listing(folders[-1], part):
            raise RuntimeError("inside a folder that is never touched")
        folders.append(folders[-1] / part)
    if path.name.startswith(".") or not r.kind_of(path.name) or r.is_protected(path.relative_to(root).as_posix()):
        raise RuntimeError("this file is never removed")
    if not record.get("fingerprint") or record["id"] != file_id(path.relative_to(root).as_posix()):
        raise RuntimeError("this record does not match the audit of that file")
    c.validate_fingerprint(path, record["fingerprint"])
    st = path.stat()
    if (st.st_size, st.st_mtime_ns) != (record["size"], record["mtime_ns"]):
        raise RuntimeError("changed since the audit")
    rel = path.relative_to(root).as_posix()
    state, name = git_states(root, [rel])[rel]
    if state != record["git"] or state == "edited":
        raise RuntimeError("its git state changed since the audit")
    return path, state, name


def _git_step(folder: Path, *args: str) -> None:
    result = c.run_git(folder, *args, hooks=args[0] == "commit", literal=True)
    if result.returncode != 0:
        said = result.stderr or result.stdout
        raise RuntimeError(f"git {args[0]} failed: {said.strip()[:300]}")


def remove_on_branch(root: Path, rels: list[str]) -> str:
    """Delete the files on a new branch, built in a temporary worktree so the
    developer's folder and branch stay as they are. Never pushed or merged."""
    base = name = f"tidy/{dt.date.today().isoformat()}"
    number = 1
    while c.run_git(root, "rev-parse", "--verify", "-q", f"refs/heads/{name}").returncode == 0:
        number += 1
        name = f"{base}-{number}"
    tmp = Path(tempfile.mkdtemp(prefix="tidy-"))
    work = tmp / "work"
    done = False
    try:
        _git_step(root, "worktree", "add", "-q", "-b", name, str(work), "HEAD")
        _git_step(work, "rm", "-q", "--", *rels)
        files = "file" if len(rels) == 1 else "files"
        _git_step(work, "commit", "-q", "-m", f"chore(tidy): Remove {len(rels)} unused {files}")
        done = True
    finally:
        c.run_git(root, "worktree", "remove", "--force", str(work))
        shutil.rmtree(tmp, ignore_errors=True)
        if not done:
            c.run_git(root, "branch", "-q", "-D", name)
    return name


def apply(audit_path: Path, ids: list[str], confirm: str, project: Path) -> dict:
    if confirm != CONFIRM:
        raise RuntimeError("Explicit confirmation is required: show the report and get approval first.")
    requested = list(dict.fromkeys(ids))
    if not requested:
        raise RuntimeError("At least one exact ID is required.")
    audit = json.loads(audit_path.read_text())
    project = project_folder(project)
    if true_path(Path(audit["project"])) != project:
        raise RuntimeError(f"this audit is not for {project}; run the audit again")
    root = repo_root(project) or project
    by_id = {f["id"]: f for f in audit["files"]}
    results: dict[str, dict] = {}
    ready: dict[str, tuple[Path, str, str]] = {}  # id -> (path, git state, git's name)

    def done(item_id: str, result: str, reason: str | None = None) -> None:
        results[item_id] = {"id": item_id, "result": result, **({"reason": reason} if reason else {})}

    for item_id in requested:
        try:
            if item_id not in by_id:
                raise RuntimeError("unknown id")
            ready[item_id] = _recheck(by_id[item_id], project, root)
        except (c.CandidateGone, c.CandidateChanged, RuntimeError, OSError) as exc:
            done(item_id, "skipped", str(exc))

    # at least one copy of any set of duplicates always stays
    twins = duplicate_groups(list_files(project, root))
    chosen = {path for path, _, _ in ready.values()}
    for item_id, (path, _, _) in list(ready.items()):
        if path in twins and set(twins[path]) <= chosen:
            done(item_id, "skipped", "this would remove every copy of the same file; leave one out")
            del ready[item_id]

    branch = None
    tracked = {i: name for i, (_, state, name) in ready.items() if state == "clean"}
    if tracked:
        try:
            branch = remove_on_branch(root, list(tracked.values()))
            for item_id in tracked:
                done(item_id, "removed-on-branch")
        except (RuntimeError, OSError, subprocess.SubprocessError) as exc:
            for item_id in tracked:
                done(item_id, "skipped", str(exc))

    for item_id, (path, state, _) in ready.items():
        if state == "clean":
            continue
        try:
            c.trash(path, Path.home())
            done(item_id, "moved-to-trash")
        except OSError as exc:
            done(item_id, "skipped", str(exc))

    return {"results": [results[i] for i in requested], "branch": branch}


def shown(name: str) -> str:
    """A name from disk as inline code on one line, so it cannot add lines or markup."""
    one_line = "".join(repr(ch)[1:-1] if unicodedata.category(ch)[0] == "C"
                       or unicodedata.category(ch) in ("Zl", "Zp") else ch for ch in name)
    return "`" + one_line.replace("`", "'").replace("|", "\\|") + "`"


def report(audit: dict) -> str:
    lines = [f"# Unused files in {shown(audit['project'])}", "",
             "Nothing has been changed. A file that nothing mentions is a clue, not proof."]
    for level in ORDER:
        found = [f for f in audit["files"] if f["confidence"] == level]
        if not found:
            continue
        lines += ["", f"## {level.title()} confidence ({len(found)})", "",
                  "| ID | File | Kind | Why | Size | Git |", "|---|---|---|---|---:|---|"]
        for f in found:
            lines.append(f"| `{f['id']}` | {shown(f['rel'])} | {f['kind']} | {f['reason']} | "
                         f"{c.human_size(f['size'])} | {f['git']} |")
    if not audit["files"]:
        lines += ["", "No unused files found."]
    if audit.get("unsearched"):
        lines += ["", "## Not searched", "",
                  "These files are too large to search, so a mention inside them would be missed:", ""]
        lines += [f"- {shown(name)}" for name in audit["unsearched"]]
    return "\n".join(lines) + "\n"


def write_plain(path: Path, text: str) -> None:
    """Replace path with a new file. A symlink planted there is replaced, never followed."""
    fd, tmp = tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", errors="backslashreplace") as fh:
            fh.write(text)
        os.replace(tmp, path)
    finally:
        if os.path.lexists(tmp):
            os.unlink(tmp)


def cmd_audit(args: argparse.Namespace) -> int:
    project = Path(args.project).expanduser()
    if not project.is_dir():
        print(f"error: {project} is not a folder", file=sys.stderr)
        return 1
    try:
        project_folder(project)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    out_dir = Path(args.output_dir).expanduser() if args.output_dir else project / OUTPUT_DIR
    if not args.output_dir and out_dir.is_symlink():
        print(f"error: {out_dir} is a symlink; refusing", file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    if not args.output_dir:
        write_plain(out_dir / ".gitignore", "*\n")
    try:
        audit = build_audit(project, out_dir, time.time())
    except (RuntimeError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    write_plain(out_dir / "tidy.json", json.dumps(audit, indent=2))
    write_plain(out_dir / "tidy-report.md", report(audit))
    print(out_dir / "tidy-report.md")
    print(", ".join(f"{sum(f['confidence'] == x for f in audit['files'])} {x}" for x in ORDER))
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    try:
        result = apply(Path(args.audit_file), args.ids, args.confirm, Path(args.project).expanduser())
    except (RuntimeError, OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    if result["branch"]:
        name = result["branch"]
        print(f"Review: git log -p {name} -1\nKeep: git merge {name}\nDiscard: git branch -D {name}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    audit = sub.add_parser("audit", help="List unused files. Changes nothing.")
    audit.add_argument("--project", required=True)
    audit.add_argument("--output-dir")
    audit.set_defaults(func=cmd_audit)

    apply_ = sub.add_parser("apply", help="Remove exactly the approved IDs.")
    apply_.add_argument("--project", required=True)
    apply_.add_argument("--audit-file", required=True)
    apply_.add_argument("--ids", nargs="+", required=True)
    apply_.add_argument("--confirm", default="")
    apply_.set_defaults(func=cmd_apply)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
