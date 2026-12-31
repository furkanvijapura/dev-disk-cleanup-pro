"""
Shared engine for dev-disk-cleanup-pro.

Design notes / bug fixes relative to the three predecessor skills
(android-disk-cleanup, flutter-clean, xcode-disk-cleanup) this plugin
replaces — kept here as comments because they are exactly the things a
future edit could silently reintroduce:

1. Trash collisions used to nest a folder inside another of the same
   name when two candidates shared a basename (two different projects'
   ".dart_tool", say). `unique_trash_destination()` below always
   computes a name that does not exist yet, using a counter, and never
   relies on shutil.move's "move into an existing directory" fallback.

2. One refused/changed candidate used to abort the whole apply call,
   losing every other already-valid item in the batch. `apply_cleanup`
   now isolates each candidate: a per-item problem is recorded as a
   skipped result and the rest proceed. Only a handful of *global*
   preconditions (bad confirm phrase, zero ids, missing irreversible
   confirmation when an irreversible id is present) abort before
   anything runs.

3. The process guard used to substring-match a command list that could
   contain the agent's own shell invocation (e.g. a `grep` for
   "GradleDaemon" matching the grep command itself, or the harness's
   shell-snapshot sourcing line). `blocking_processes()` excludes the
   current process and every one of its ancestors, matches on anchored
   word-boundary patterns against the executable's own command name
   first and only falls back to the full argv for cases that need it
   (e.g. a bare `java` running a *DaemonMain class), and explicitly
   drops any process whose argv contains this script's own path or
   "shell-snapshots" (the harness's own wrapper).

4. Free space was only ever measured on the user's home volume, so a
   cleanup on an external project drive reported "no change" even when
   it worked. `measure_volumes()` measures every distinct volume that
   the *selected* candidates actually touch.

5. Parsing a plist with Python's `plistlib` pulls in `pyexpat`, which
   can fail to load against an older system libexpat on a mismatched
   Python build (observed: Homebrew Python 3.14 vs macOS 26.2). Nothing
   here imports `plistlib` or the `xml` package; `read_plist()` shells
   out to `/usr/bin/plutil -convert json -o -`, which macOS always has
   and which never touches a Python XML binding.

6. "Newest" was compared by folder-name string, not by parsed version,
   so "27.0.1" sorted after "27.2.1" wrongly looked newer. `parse_version()`
   and `newest_per_group()` compare numeric tuples.

7. `plutil -convert json` refuses any plist holding a date or raw data,
   which every DerivedData `info.plist` (`LastAccessedDate`) and every
   `.xcarchive` `Info.plist` (`CreationDate`) does, so both scans silently
   saw nothing. `read_plist()` now falls back to plutil's XML output with
   those values turned into plain strings, and plutil still does all parsing.

8. A parent and child path (`~/Library/Logs` and `~/Library/Logs/CoreSimulator`)
   used to be listed with the child's bytes counted twice, and the parent's
   open-file check refused because of a file the child already handles.
   `carve_out_nested()` subtracts each child from its parent and records it
   in the parent's `exclude_paths`, which apply leaves in place.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

SCHEMA_VERSION = 2
CONFIRM_PHRASE = "I_APPROVED_THE_SELECTED_ITEMS"
CONFIRM_IRREVERSIBLE_PHRASE = "I_APPROVED_IRREVERSIBLE_DELETION"
CONFIRM_HISTORY_PHRASE = "I_APPROVED_DELETING_OLD_CHAT_HISTORY"
CONFIRM_USERDATA_PHRASE = "I_UNDERSTAND_THIS_IS_MY_OWN_DATA_NOT_A_CACHE"

# Userdata items are never part of the normal audit/apply flow (apply_cleanup
# refuses risk=="userdata" unconditionally). The *only* way to remove one is
# `remove_user_data_path()` below, which takes a literal path typed by the
# user (never an audit ID, so it can never be swept up by a category
# approval), and only accepts paths under one of these roots as a final
# defense even if a recognizer mis-tags something.
USERDATA_ALLOWED_ROOT_PATTERNS = [
    r"/\.claude(/|$)",
    r"/Library/Application Support/Claude(/|$)",
    r"/\.codex(/|$)",
    r"/\.gemini(/|$)",
    r"/\.cursor(/|$)",
    r"/Library/Application Support/Cursor(/|$)",
    r"/\.ollama/models(/|$)",
    r"/\.cache/huggingface(/|$)",
    r"/\.cache/torch(/|$)",
]

# Risk tiers. "preserve"/"userdata" candidates are always report-only and
# the apply path refuses to touch them no matter what IDs are passed.
REGENERABLE = "regenerable"
EXPENSIVE = "expensive"          # regenerable, but a real re-download/rebuild cost
DESTRUCTIVE = "destructive"      # local state lost, not just rebuild time
IRREVERSIBLE = "irreversible"    # a supported delete API with no undo (simctl runtime, etc.)
HISTORY = "history"              # old chat history: gone for good, needs its own yes
PRESERVE = "preserve"            # never a candidate for mutation
USERDATA = "userdata"            # looks like a cache, is actually the user's own data/work

NEVER_MUTATE_RISKS = {PRESERVE, USERDATA}

# Matched even against our own parent processes: the Claude desktop app can be
# the thing running this script, and its caches must not move under it.
CLAUDE_APP_BLOCKERS = [r"/Claude\.app/Contents/MacOS/Claude($| -)"]
CURSOR_BLOCKERS = [r"/Cursor\.app/Contents/MacOS/Cursor($| )"]
ANTIGRAVITY_BLOCKERS = [r"/Antigravity\.app/Contents/MacOS/"]
HOST_APP_BLOCKERS = CLAUDE_APP_BLOCKERS + CURSOR_BLOCKERS + ANTIGRAVITY_BLOCKERS

ACTION_TRASH = "trash-path"
ACTION_COMMAND = "run-command"          # a supported CLI clean command, not a raw delete
ACTION_SIMCTL_RUNTIME_DELETE = "simctl-runtime-delete"
ACTION_SIMCTL_DEVICE_DELETE = "simctl-device-delete"
ACTION_TRASH_SESSIONS = "trash-sessions"  # old chat sessions inside one project folder
ACTION_TRASH_OLD_BUILDS = "trash-old-builds"  # old per-build caches inside one Flutter project
ACTION_REPORT_ONLY = "report-only"


def run(cmd: list[str], *, timeout: int = 60, input_text: str | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=timeout,
        input=input_text,
    )


def gibibytes(n: int) -> float:
    return round(n / (1024 ** 3), 2)


def allocated_bytes(st: os.stat_result) -> int:
    # Blocks on disk, not logical length: a sparse file frees only what it has allocated.
    return st.st_blocks * 512


def directory_size(path: Path) -> int:
    if path.is_symlink():
        return 0
    if path.is_file():
        try:
            # Path.stat() only gained follow_symlinks in 3.10; Path.lstat()
            # already means "don't follow" on every version and is what we want.
            return allocated_bytes(path.lstat())
        except OSError:
            return 0
    total = 0
    try:
        with os.scandir(path) as it:
            for entry in it:
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        total += directory_size(Path(entry.path))
                    else:
                        total += allocated_bytes(entry.stat(follow_symlinks=False))
                except OSError:
                    continue
    except OSError:
        return 0
    return total


def path_fingerprint(path: Path) -> dict[str, int] | None:
    try:
        st = path.lstat()
    except OSError:
        return None
    return {"device": st.st_dev, "inode": st.st_ino}


def validate_fingerprint(path: Path, expected: dict[str, int] | None) -> None:
    if expected is None:
        return
    current = path_fingerprint(path)
    if current is None:
        raise CandidateGone(f"{path} no longer exists")
    if current != expected:
        raise CandidateChanged(f"{path} changed identity since the audit (moved, deleted and recreated)")


def newest_mtime(path: Path, *, skip_names: set[str] | None = None) -> float | None:
    """Newest mtime of any file under path, skipping directories named in skip_names
    (e.g. node_modules, .git, build artifacts) so a rebuild of the *artifact* doesn't
    count as "recent activity" on the *project*."""
    skip_names = skip_names or set()
    newest: float | None = None
    try:
        top = path.lstat().st_mtime
        newest = top
    except OSError:
        pass
    try:
        with os.scandir(path) as it:
            for entry in it:
                if entry.name in skip_names or entry.name == ".git":
                    continue
                try:
                    if entry.is_symlink():
                        continue
                    if entry.is_dir(follow_symlinks=False):
                        sub = newest_mtime(Path(entry.path), skip_names=skip_names)
                    else:
                        sub = entry.stat(follow_symlinks=False).st_mtime
                except OSError:
                    continue
                if sub is not None and (newest is None or sub > newest):
                    newest = sub
    except OSError:
        pass
    return newest


def days_since(ts: float | None) -> int | None:
    if ts is None:
        return None
    return int((dt.datetime.now().timestamp() - ts) / 86400)


_VERSION_RE = re.compile(r"\d+")


def parse_version(label: str) -> tuple[int, ...]:
    """Numeric tuple from the digit groups in a version-ish string, so "27.0.1"
    and "27.2.1" compare correctly regardless of folder-name string sort."""
    nums = [int(n) for n in _VERSION_RE.findall(label)]
    return tuple(nums) if nums else (0,)


def newest_per_group(items: list[Any], *, key: Callable[[Any], str], group: Callable[[Any], str]) -> dict[str, Any]:
    """Pick the item with the highest parsed version per group key."""
    best: dict[str, Any] = {}
    best_version: dict[str, tuple[int, ...]] = {}
    for item in items:
        g = group(item)
        v = parse_version(key(item))
        if g not in best or v > best_version[g]:
            best[g] = item
            best_version[g] = v
    return best


_PLIST_DATE_RE = re.compile(r"<date>([^<]*)</date>")
_PLIST_DATA_RE = re.compile(r"<data>([^<]*)</data>")


def read_plist(path: Path) -> dict[str, Any] | None:
    """Read a plist as JSON via `plutil`, never through Python's plistlib/pyexpat.

    JSON has no date or data type, so plutil refuses plists holding either.
    For those, plutil's XML output is passed back through plutil with each
    `<date>`/`<data>` value turned into a `<string>`: dates come back as ISO
    8601 text ("2026-11-30T19:21:00Z"), data as its base64 text."""
    try:
        result = run(["/usr/bin/plutil", "-convert", "json", "-o", "-", str(path)])
        if result.returncode != 0:
            xml = run(["/usr/bin/plutil", "-convert", "xml1", "-o", "-", str(path)])
            if xml.returncode != 0:
                return None
            text = _PLIST_DATE_RE.sub(r"<string>\1</string>", xml.stdout)
            text = _PLIST_DATA_RE.sub(lambda m: "<string>" + "".join(m.group(1).split()) + "</string>", text)
            result = run(["/usr/bin/plutil", "-convert", "json", "-o", "-", "-"], input_text=text)
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0 or not result.stdout.strip():
        return None
    try:
        data = json.loads(result.stdout)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def parse_iso_timestamp(value: str | None) -> float | None:
    """Epoch seconds from a plist date as `read_plist` returns it ("2026-11-30T19:21:00Z")."""
    if not isinstance(value, str) or not value:
        return None
    try:
        # Python 3.9 (the macOS system Python) doesn't accept a trailing "Z".
        return dt.datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _spawn_git(command: list[str], timeout: int = 600) -> subprocess.CompletedProcess:
    """git with no network, so a partial clone cannot fetch through a command of
    its own. A git that does not run is a failed result, never an exception."""
    env = dict(os.environ, GIT_ALLOW_PROTOCOL="none", GIT_NO_LAZY_FETCH="1")
    try:
        done = subprocess.run(command, capture_output=True, timeout=timeout, env=env)
    except (OSError, subprocess.SubprocessError) as exc:
        return subprocess.CompletedProcess(command, 128, "", f"git did not run: {exc}")
    return subprocess.CompletedProcess(command, done.returncode, os.fsdecode(done.stdout), os.fsdecode(done.stderr))


def run_git(root: Path, *args: str, hooks: bool = False, literal: bool = False,
            timeout: int = 600) -> subprocess.CompletedProcess:
    """Every git call goes through here, so git never runs a program named inside
    the repository. No filter runs, and hooks run only for a commit the developer
    approved. Other global settings still apply."""
    listed = _spawn_git(["git", "-C", str(root), "config", "--list", "--show-scope", "-z"], timeout)
    if listed.returncode != 0:
        return listed

    def refuse(setting: str) -> subprocess.CompletedProcess:
        return subprocess.CompletedProcess(listed.args, 128, "",
                                           f"the repository has a setting that cannot be switched off: {setting}")

    options = ["core.fsmonitor=false", "log.showSignature=false"]
    if not hooks:
        options.append("core.hooksPath=/dev/null")
    if args[:1] != ("gc",):  # no housekeeping of its own after another command
        options += ["maintenance.auto=false", "gc.auto=0"]
    parts = listed.stdout.split("\0")
    for scope, entry in zip(parts[::2], parts[1::2]):
        section, _, rest = entry.split("\n", 1)[0].partition(".")
        name, _, key = rest.rpartition(".")
        ours = scope in ("local", "worktree")  # the repository wrote it
        # filters and hooks go whoever installed them: one such as git-lfs reads the repository's settings
        off = section == "filter" or (section == "hook" and key == "command" and not hooks)
        if not (ours or off):
            continue
        if section == "includeif":  # it can apply somewhere else, such as a new worktree
            return refuse("includeIf")
        if "=" in name:
            return refuse(f"{section}.{name}")
        if section == "filter":  # an empty name is a filter too
            options += [f"filter.{name}.{k}=" for k in ("clean", "smudge", "process")]
            options.append(f"filter.{name}.required=false")
        elif section == "hook" and off:
            options.append(f"hook.{name}.command=true")
        elif section == "gpg" and key in ("program", "defaultkeycommand"):
            options.append("commit.gpgSign=false")
        elif section == "gc" and key == "recentobjectshook" and args[:1] == ("gc",):
            return refuse("gc.recentObjectsHook")
    settings = [x for option in options for x in ("-c", option)]
    pathspecs = ["--literal-pathspecs"] if literal else []
    return _spawn_git(["git", *settings, *pathspecs, "-C", str(root), *args], timeout)


def inside_repo(path: Path) -> bool:
    return any(os.path.lexists(p / ".git") for p in (path, *path.parents))


def git_root(path: Path) -> Path | None:
    result = run_git(path, "rev-parse", "--show-toplevel")
    if result.returncode != 0:
        return None
    return Path(result.stdout.strip())


def git_tracks_anything_under(path: Path) -> bool:
    """True if git tracks the path itself, or anything inside it (the
    classic trap: a committed Pods/ or vendor/ that looks like a cache)."""
    if not path.exists():
        return False
    root = git_root(path.parent if path.is_file() else path)
    if root is None:
        return inside_repo(path)  # git cannot answer: assume it keeps the files
    rel = os.path.relpath(path, root)
    if rel.startswith(".."):
        return False
    result = run_git(root, "ls-files", "--", rel)
    return result.returncode != 0 or bool(result.stdout.strip())


def git_check_ignore(path: Path) -> bool:
    """True only when git explicitly ignores this exact path. With no git repo
    there is nothing to prove it, so this is False (it used to be True, which
    let a hand-made build/ or vendor/ folder outside git count as generated)."""
    root = git_root(path.parent)
    if root is None:
        return False
    result = run_git(root, "check-ignore", "-q", str(path))
    return result.returncode == 0


CACHEDIR_TAG_SIGNATURE = b"Signature: 8a477f597d28d172789f06886806bc55"


def has_cachedir_tag(path: Path) -> bool:
    """True when the folder declares itself a cache with a CACHEDIR.TAG file
    (https://bford.info/cachedir/), as Cargo's target/, pytest, mypy and ruff do."""
    try:
        with open(path / "CACHEDIR.TAG", "rb") as fh:
            return fh.read(len(CACHEDIR_TAG_SIGNATURE)) == CACHEDIR_TAG_SIGNATURE
    except OSError:
        return False


SKIP_DESCEND_NAMES = {
    "node_modules", ".git", "Pods", "target", "build", ".dart_tool",
    "vendor", ".venv", "venv", ".build", "DerivedData", ".gradle",
    "site-packages", "__pycache__", "_build", "deps", "cdk.out",
}


def find_marker_projects(roots: list[Path], markers: set[str], *, max_depth: int = 6) -> list[Path]:
    """Directories containing one of `markers` (package.json, Cargo.toml, ...),
    without ever descending into an already-claimed artifact directory — so a
    nested copy of node_modules inside another node_modules, or a vendored
    package.json inside node_modules, is never matched as its own project."""
    found: list[Path] = []
    for root in roots:
        _walk_for_markers(root, markers, max_depth, found)
    return found


def _walk_for_markers(dir_path: Path, markers: set[str], depth_left: int, found: list[Path]) -> None:
    if depth_left < 0:
        return
    try:
        names = {e.name for e in os.scandir(dir_path)}
    except OSError:
        return
    if markers & names:
        found.append(dir_path)
    try:
        with os.scandir(dir_path) as it:
            for entry in it:
                if not entry.is_dir(follow_symlinks=False):
                    continue
                if entry.name in SKIP_DESCEND_NAMES or entry.name.startswith("."):
                    continue
                _walk_for_markers(Path(entry.path), markers, depth_left - 1, found)
    except OSError:
        return


@dataclasses.dataclass
class Candidate:
    id: str
    category: str              # human label, e.g. "Xcode DeviceSupport"
    ecosystem: str              # grouping key, e.g. "xcode", "js", "docker"
    label: str
    path: str | None            # filesystem path, or None for identifier-only actions
    identifier: str | None      # e.g. a simctl runtime UUID, when path doesn't apply
    risk: str
    action: str
    bytes: int
    reason: str
    evidence: list[str]
    regeneration_cost: str
    command: list[str] | None = None        # for ACTION_COMMAND
    sidecar_paths: list[str] | None = None
    blocking_patterns: list[str] | None = None   # ecosystem-scoped process guard regexes
    fingerprint: dict[str, int] | None = None
    keep_if_open: list[str] | None = None    # files inside path that may stay open; left in place if they are
    exclude_paths: list[str] | None = None   # inside path, owned by another candidate; never moved by this one
    unchanged_since: float | None = None     # history: a session changed after this time stays
    requires_path: str | None = None          # apply skips the item when this is gone
    requires_bytes: int | None = None         # or has become smaller than this

    def to_dict(self) -> dict[str, Any]:
        return dataclasses.asdict(self)


def make_candidate(
    *,
    id: str,
    category: str,
    ecosystem: str,
    label: str,
    path: Path | None,
    risk: str,
    action: str,
    reason: str,
    evidence: list[str],
    regeneration_cost: str,
    identifier: str | None = None,
    command: list[str] | None = None,
    sidecar_paths: list[Path] | None = None,
    blocking_patterns: list[str] | None = None,
    bytes_override: int | None = None,
    keep_if_open: list[Path] | None = None,
    unchanged_since: float | None = None,
    requires_path: Path | None = None,
    requires_bytes: int | None = None,
) -> Candidate:
    size = bytes_override if bytes_override is not None else (directory_size(path) if path else 0)
    fp = path_fingerprint(path) if path else None
    return Candidate(
        id=id,
        category=category,
        ecosystem=ecosystem,
        label=label,
        path=str(path) if path else None,
        identifier=identifier,
        risk=risk,
        action=action,
        bytes=size,
        reason=reason,
        evidence=evidence,
        regeneration_cost=regeneration_cost,
        command=command,
        sidecar_paths=[str(p) for p in sidecar_paths] if sidecar_paths else None,
        blocking_patterns=blocking_patterns,
        fingerprint=fp,
        keep_if_open=[str(p) for p in keep_if_open] if keep_if_open else None,
        unchanged_since=unchanged_since,
        requires_path=str(requires_path) if requires_path else None,
        requires_bytes=requires_bytes,
    )


class CandidateGone(Exception):
    pass


class CandidateChanged(Exception):
    pass


class CandidateBusy(Exception):
    pass


# ---------------------------------------------------------------------------
# Process guard
# ---------------------------------------------------------------------------

def _process_table() -> list[tuple[int, int, str, str]]:
    """[(pid, ppid, comm, args), ...] via one `ps` call."""
    result = run(["ps", "-axo", "pid=,ppid=,comm=,args="])
    rows: list[tuple[int, int, str, str]] = []
    for line in result.stdout.splitlines():
        parts = line.strip().split(None, 3)
        if len(parts) < 3:
            continue
        try:
            pid = int(parts[0])
            ppid = int(parts[1])
        except ValueError:
            continue
        comm = parts[2]
        args = parts[3] if len(parts) > 3 else comm
        rows.append((pid, ppid, comm, args))
    return rows


def _ancestor_pids(table: list[tuple[int, int, str, str]]) -> set[int]:
    by_pid = {pid: ppid for pid, ppid, _, _ in table}
    ancestors: set[int] = set()
    pid = os.getpid()
    seen = set()
    while pid and pid not in seen and pid > 0:
        seen.add(pid)
        ancestors.add(pid)
        pid = by_pid.get(pid, 0)
    return ancestors


_SELF_SIGNATURE_MARKERS = ("shell-snapshots", "_core.py", "dev_disk_cleanup.py")


def blocking_processes(patterns: Iterable[str]) -> list[str]:
    """Processes whose comm or full argv matches one of `patterns` (already
    anchored regexes), excluding this process, every one of its ancestors,
    and anything that looks like the harness's own invocation of us."""
    compiled = [re.compile(p) for p in patterns]
    if not compiled:
        return []
    table = _process_table()
    ancestors = _ancestor_pids(table)
    hits: list[str] = []
    for pid, _ppid, comm, args in table:
        if pid in ancestors and not any(p.pattern in HOST_APP_BLOCKERS and p.search(args) for p in compiled):
            continue
        if any(marker in args for marker in _SELF_SIGNATURE_MARKERS):
            continue
        target = comm if any(p.search(comm) for p in compiled) else args
        if any(p.search(target) for p in compiled):
            hits.append(f"{pid}  {args[:160]}")
    return hits


def open_paths_under(path: Path, *, strict: bool = False) -> list[str]:
    """Every path under `path` that some process has open, per `lsof +D`.

    With `strict`, a check that could not run raises instead of saying "nothing open".

    The exit code is ignored on purpose: lsof exits 1 whenever it hits any
    error while walking, even when it did find open files and printed them."""
    target = ["+D", str(path)] if path.is_dir() else [str(path)]
    try:
        result = run(["lsof", "-Fn", *target], timeout=20)
    except (OSError, subprocess.SubprocessError) as exc:
        if strict:
            raise CandidateBusy(f"could not check whether {path} is open: {exc}")
        return []
    return sorted({line[1:] for line in result.stdout.splitlines() if line.startswith("n") and len(line) > 1})


def process_uses_path(path: Path) -> bool:
    return bool(open_paths_under(path))


def canonical_path(path: Path) -> Path:
    """The path with every parent folder resolved but the last part kept as is,
    so a symlink candidate still names the link, and paths compare the same
    way lsof prints them (/private/var, not /var)."""
    return Path(os.path.realpath(path.parent)) / path.name


def is_within(path: Path, folder: Path) -> bool:
    return path == folder or folder in path.parents


def paths_to_leave(path: Path, cand: dict[str, Any]) -> list[Path]:
    """What apply must leave in place inside `path`: the candidate's
    exclude_paths (other candidates own them), plus any keep_if_open file a
    process has open right now. Raises CandidateBusy if anything else is open."""
    excluded = [canonical_path(Path(x)) for x in cand.get("exclude_paths") or []]
    excluded = [e for e in excluded if os.path.lexists(e)]
    keep = {canonical_path(Path(x)) for x in cand.get("keep_if_open") or []}
    open_now = [canonical_path(Path(x)) for x in open_paths_under(path)]
    open_now = [o for o in open_now if not any(is_within(o, e) for e in excluded)]
    blockers = [o for o in open_now if o not in keep]
    if blockers:
        more = f" (and {len(blockers) - 1} more)" if len(blockers) > 1 else ""
        raise CandidateBusy(f"a running process has {blockers[0]} open{more}")
    return excluded + sorted(o for o in open_now if o in keep)


# ---------------------------------------------------------------------------
# Chat sessions
# ---------------------------------------------------------------------------

_SESSION_NAME_RE = re.compile(r"^([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})(\.jsonl)?$")


def claude_projects_dir(home: Path) -> Path:
    return home / ".claude/projects"


def session_groups(project: Path) -> dict[str, list[Path]]:
    """{session id: [<id>.jsonl, <id>/]} for one project folder. Anything not
    named like a session (memory/, notes, symlinks) is never included."""
    groups: dict[str, list[Path]] = {}
    for entry in sorted(project.iterdir()):
        match = _SESSION_NAME_RE.match(entry.name)
        if not match or entry.is_symlink() or entry.is_dir() == bool(match.group(2)):
            continue
        groups.setdefault(match.group(1), []).append(entry)
    return groups


def session_mtime(paths: list[Path]) -> float:
    """When anything in the session last changed. Unknown counts as just now."""
    times = [newest_mtime(p) for p in paths]
    if any(t is None for t in times):
        return dt.datetime.now().timestamp()
    return max(times)


def running_session_ids(home: Path) -> set[str]:
    """Sessions whose Claude process is still alive, from ~/.claude/sessions/<pid>.json.
    Only the process id and session id are used."""
    running: set[str] = set()
    for record in (home / ".claude/sessions").glob("*.json"):
        try:
            data = json.loads(record.read_text())
            os.kill(int(data["pid"]), 0)
        except PermissionError:
            pass
        except (OSError, OverflowError, ValueError, KeyError, TypeError):
            continue
        running.add(str(data.get("sessionId")))
    return running


def trash_sessions(cand: dict[str, Any], home: Path) -> tuple[list[str], list[str]]:
    """Move the listed sessions that are still old and closed. The audit file is
    not trusted: only sessions of a known chat folder can move."""
    import _sessions  # imported here: _sessions imports this module

    project = Path(cand.get("path") or "")
    # An edited audit cannot make a chat used in the last day look old.
    cutoff = min(cand.get("unchanged_since") or 0, dt.datetime.now().timestamp() - 86400)
    kind = next((k for k, folder in _sessions.chat_folders(home) if folder == project), None)
    if kind is None or not cand.get("unchanged_since"):
        raise RuntimeError(f"{project} is not a known chat folder; refusing")
    groups = _sessions.groups(kind, project)
    listed = {Path(p) for p in cand.get("sidecar_paths") or []}
    moved: list[str] = []
    handled: set[Path] = set()
    running = running_session_ids(home) if kind == "claude" else set()
    for session_id, paths in groups.items():
        wanted = [p for p in paths if p in listed]
        if not wanted or session_id in running:
            continue
        try:
            if session_mtime(paths) >= cutoff or any(open_paths_under(p, strict=True) for p in paths):
                continue
            for p in wanted:
                moved.append(str(trash(p, home)))
                handled.add(p)
        except (CandidateBusy, OSError):
            continue  # this session stays; the others, and what already moved, are still reported
    return moved, sorted(str(p) for p in listed - handled)


# ---------------------------------------------------------------------------
# Old build caches
# ---------------------------------------------------------------------------

def build_caches(folder: Path) -> list[Path]:
    """The real folders directly inside a flutter_build folder, one per build setup."""
    try:
        return sorted(e for e in folder.iterdir() if e.is_dir() and not e.is_symlink())
    except OSError:
        return []


def trash_old_builds(cand: dict[str, Any], home: Path) -> tuple[list[str], list[str]]:
    """Move the listed build caches that are still old and closed. The audit file is
    not trusted: only folders found inside a Flutter project's cache can move."""
    folder = Path(cand.get("path") or "")
    if ((folder.parent.name, folder.name) != (".dart_tool", "flutter_build")
            or folder.is_symlink() or folder.parent.is_symlink()
            or not (folder.parent.parent / "pubspec.yaml").is_file()
            or not cand.get("unchanged_since") or git_tracks_anything_under(folder)):
        raise RuntimeError(f"{folder} is not a Flutter build cache folder; refusing")
    # An edited audit cannot make a cache used in the last day look old.
    cutoff = min(cand["unchanged_since"], dt.datetime.now().timestamp() - 86400)
    in_use = [canonical_path(Path(p)) for p in open_paths_under(folder, strict=True)]
    listed = {Path(p) for p in cand.get("sidecar_paths") or []}
    moved: list[str] = []
    handled: set[Path] = set()
    for cache in build_caches(folder):
        if cache not in listed or session_mtime([cache]) >= cutoff or any(is_within(p, canonical_path(cache)) for p in in_use):
            continue
        try:
            moved.append(str(trash(cache, home)))
            handled.add(cache)
        except (CandidateBusy, OSError):
            continue  # this one stays; the others are still reported
    return moved, sorted(str(p) for p in listed - handled)


# ---------------------------------------------------------------------------
# Trash
# ---------------------------------------------------------------------------

def volume_trash_root(path: Path, home: Path) -> Path:
    path_dev = path.lstat().st_dev
    if path_dev == home.lstat().st_dev:
        return home / ".Trash"
    mount = path
    while mount.parent != mount and mount.parent.lstat().st_dev == path_dev:
        mount = mount.parent
    return mount / ".Trashes" / str(os.getuid())


def mount_point(path: Path) -> Path:
    dev = path.lstat().st_dev
    cur = path if path.is_dir() else path.parent
    while cur.parent != cur and cur.parent.lstat().st_dev == dev:
        cur = cur.parent
    return cur


def unique_trash_destination(trash_root: Path, name: str) -> Path:
    """A destination path under trash_root that does not currently exist.
    Never returns a name that collides with something already there, so a
    later shutil.move can never silently nest one item inside another."""
    candidate = trash_root / name
    if not candidate.exists():
        return candidate
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    i = 1
    while True:
        candidate = trash_root / f"{name}-{stamp}-{i}"
        if not candidate.exists():
            return candidate
        i += 1


def trash(path: Path, home: Path, *, leave: Iterable[Path] = ()) -> Path:
    """Move path into the Trash of its own volume with a plain rename.

    Never uses shutil.move: when a rename fails it falls back to copy + rmtree,
    which on a folder macOS protects (e.g. ~/Library/Logs) deletes the contents
    and then crashes trying to remove the folder itself. Instead, a folder that
    cannot be moved has its contents moved one by one into a new Trash folder,
    and the folder itself is left in place, empty.

    `leave` names paths inside the folder that must stay where they are (a log
    a service still has open, another candidate's folder). Everything else
    moves into a new Trash folder with the same layout, and the folder and the
    left paths stay in place."""
    keep = {canonical_path(Path(k)) for k in leave}
    if keep and (path.is_symlink() or not path.is_dir()):
        raise OSError(f"{path} is not a folder, so nothing inside it can be left in place")
    trash_root = volume_trash_root(path, home)
    trash_root.mkdir(parents=True, exist_ok=True)
    destination = unique_trash_destination(trash_root, path.name)
    if not keep:
        try:
            os.rename(path, destination)
            return destination
        except PermissionError:
            if path.is_symlink() or not path.is_dir():
                raise
    destination.mkdir()
    _move_contents(canonical_path(path), destination, keep)
    return destination


def _move_contents(src: Path, dst: Path, keep: set[Path]) -> None:
    for child in sorted(src.iterdir()):
        if child in keep:
            continue
        holds_kept = any(child in k.parents for k in keep)
        if holds_kept and child.is_dir() and not child.is_symlink():
            (dst / child.name).mkdir()
            _move_contents(child, dst / child.name, keep)
        else:
            os.rename(child, dst / child.name)


# ---------------------------------------------------------------------------
# Apply
# ---------------------------------------------------------------------------

def apply_cleanup(audit_path: Path, ids: list[str], *, confirm: str, confirm_irreversible: str | None,
                  confirm_history: str | None = None) -> dict[str, Any]:
    if confirm != CONFIRM_PHRASE:
        raise RuntimeError("Explicit confirmation is required: the agent must show the itemized audit first.")
    requested = list(dict.fromkeys(ids))
    if not requested:
        raise RuntimeError("At least one exact candidate ID is required.")

    payload = json.loads(audit_path.read_text())
    by_id = {c["id"]: c for c in payload.get("candidates", [])}

    unknown = [i for i in requested if i not in by_id]
    selected = [by_id[i] for i in requested if i in by_id]

    irreversible_ids = [c["id"] for c in selected if c["risk"] == IRREVERSIBLE]
    if irreversible_ids and confirm_irreversible != CONFIRM_IRREVERSIBLE_PHRASE:
        raise RuntimeError(
            "Irreversible candidates were included (" + ", ".join(irreversible_ids) + ") "
            "without separate irreversible-deletion confirmation. Drop them from this call "
            "or pass --confirm-irreversible with explicit approval for exactly those IDs."
        )

    history_ids = [c["id"] for c in selected
                   if c["risk"] == HISTORY or c["action"] == ACTION_TRASH_SESSIONS]
    if history_ids and confirm_history != CONFIRM_HISTORY_PHRASE:
        raise RuntimeError(
            "Chat history was included (" + ", ".join(history_ids) + ") without its own "
            "confirmation. Drop it from this call or pass --confirm-history with explicit "
            "approval for exactly those IDs."
        )

    home = Path.home()
    volumes: set[Path] = set()
    for c in selected:
        if c.get("path"):
            p = Path(c["path"])
            if p.exists():
                volumes.add(mount_point(p))
    if not volumes:
        volumes.add(home)
    before = {str(v): shutil.disk_usage(v).free for v in volumes}

    results: list[dict[str, Any]] = []
    for item_id in unknown:
        results.append({"id": item_id, "result": "skipped", "reason": "unknown candidate id"})

    all_patterns = {p for c in selected for p in (c.get("blocking_patterns") or [])}
    busy = blocking_processes(all_patterns) if all_patterns else []

    for c in selected:
        try:
            if c["risk"] in NEVER_MUTATE_RISKS:
                raise CandidateBusy(f"risk '{c['risk']}' is never mutated by this tool")
            if c["action"] == ACTION_REPORT_ONLY:
                raise CandidateBusy("report-only candidates cannot be applied")
            item_patterns = set(c.get("blocking_patterns") or [])
            if item_patterns and busy and item_patterns & {p for p in all_patterns}:
                relevant_busy = blocking_processes(item_patterns)
                if relevant_busy:
                    raise CandidateBusy("blocking process(es): " + "; ".join(relevant_busy[:5]))

            required = c.get("requires_path")
            if required and (not Path(required).is_file()
                             or Path(required).stat().st_size < (c.get("requires_bytes") or 0)):
                raise CandidateBusy(f"{required} is gone or much smaller, so this has to stay")

            leave: list[Path] = []
            if c.get("path") and c["action"] not in (ACTION_TRASH_SESSIONS, ACTION_TRASH_OLD_BUILDS):
                p = Path(c["path"])
                validate_fingerprint(p, c.get("fingerprint"))
                leave = paths_to_leave(p, c)
                if leave and c["action"] != ACTION_TRASH:
                    raise CandidateBusy(f"{leave[0]} must stay in place, and this action can't skip it")

            if c["action"] == ACTION_TRASH:
                p = Path(c["path"])
                moved = [str(trash(p, home, leave=leave))]
                for sidecar in c.get("sidecar_paths") or []:
                    sp = Path(sidecar)
                    if sp.exists() and not sp.is_symlink():
                        moved.append(str(trash(sp, home)))
                result = {"id": c["id"], "result": "moved-to-trash", "paths": moved}
                if leave:
                    result["left_in_place"] = [str(x) for x in leave]
                results.append(result)

            elif c["action"] == ACTION_TRASH_SESSIONS:
                moved, left = trash_sessions(c, home)
                if not moved:
                    raise CandidateBusy("no listed session is still old, closed and inside its project folder")
                result = {"id": c["id"], "result": "moved-to-trash", "paths": moved}
                if left:
                    result["left_in_place"] = left
                results.append(result)

            elif c["action"] == ACTION_TRASH_OLD_BUILDS:
                moved, left = trash_old_builds(c, home)
                if not moved:
                    raise CandidateBusy("no listed build cache is still old, closed and inside its project")
                result = {"id": c["id"], "result": "moved-to-trash", "paths": moved}
                if left:
                    result["left_in_place"] = left
                results.append(result)

            elif c["action"] == ACTION_COMMAND:
                cmd = c.get("command")
                if not cmd:
                    raise RuntimeError("no command recorded for this candidate")
                proc = run_git(Path(cmd[2]), *cmd[3:]) if cmd[:2] == ["git", "-C"] else run(cmd, timeout=600)
                if proc.returncode != 0:
                    raise RuntimeError(f"command exited {proc.returncode}: {proc.stderr.strip()[:300]}")
                results.append({"id": c["id"], "result": "command-run", "command": cmd, "stdout_tail": proc.stdout.strip()[-500:]})

            elif c["action"] == ACTION_SIMCTL_RUNTIME_DELETE:
                proc = run(["xcrun", "simctl", "runtime", "delete", c["identifier"]], timeout=180)
                if proc.returncode != 0:
                    raise RuntimeError(f"simctl runtime delete failed: {proc.stderr.strip()[:300]}")
                results.append({"id": c["id"], "result": "runtime-deleted-by-simctl"})

            elif c["action"] == ACTION_SIMCTL_DEVICE_DELETE:
                proc = run(["xcrun", "simctl", "delete", c["identifier"]], timeout=180)
                if proc.returncode != 0:
                    raise RuntimeError(f"simctl delete failed: {proc.stderr.strip()[:300]}")
                results.append({"id": c["id"], "result": "device-deleted-by-simctl"})

            else:
                raise RuntimeError(f"unsupported action: {c['action']}")

        except (CandidateGone, CandidateChanged, CandidateBusy, RuntimeError, OSError) as exc:
            results.append({"id": c["id"], "result": "skipped", "reason": str(exc)})

    after = {str(v): shutil.disk_usage(v).free for v in volumes}
    by_volume = [
        {
            "volume": v,
            "free_bytes_before": before[v],
            "free_bytes_after": after[v],
            "immediate_reclaimed_bytes": max(0, after[v] - before[v]),
        }
        for v in before
    ]

    return {
        "schema_version": SCHEMA_VERSION,
        "applied_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "results": results,
        "by_volume": by_volume,
        "note": (
            "Items moved to Trash do not reclaim blocks until Trash is emptied; "
            "external-volume items sit in that volume's own .Trashes. A command-based "
            "clean (run-command) may already have reclaimed space by the time this ran. "
            "Sizes are not additive on APFS: compare the free-space delta, not the sum "
            "of candidate bytes."
        ),
    }


def remove_user_data_path(audit_path: Path, literal_path: str, *, confirm: str) -> dict[str, Any]:
    """The one and only way this tool ever touches a userdata candidate: a
    literal path the human typed, matched exactly against the audit's own
    userdata listing, confirmed with a distinct phrase, moved to Trash (not
    permanently deleted). Never reachable from the normal --ids apply flow."""
    if confirm != CONFIRM_USERDATA_PHRASE:
        raise RuntimeError("This needs the distinct userdata confirmation phrase, not the ordinary one.")
    target = Path(literal_path)
    allowed = any(re.search(pat, str(target)) for pat in USERDATA_ALLOWED_ROOT_PATTERNS)
    if not allowed:
        raise RuntimeError(f"{target} is not under a recognized user-data root; refusing as a precaution.")

    payload = json.loads(audit_path.read_text())
    matches = [c for c in payload.get("candidates", []) if c.get("risk") == USERDATA and c.get("path") == str(target)]
    if not matches:
        raise RuntimeError(f"{target} was not listed as a user-data item in this audit; re-run the audit first.")

    validate_fingerprint(target, matches[0].get("fingerprint"))
    if process_uses_path(target):
        raise RuntimeError(f"a running process has {target} open")
    destination = trash(target, Path.home())
    return {
        "removed": str(target),
        "moved_to": str(destination),
        "note": "Moved to Trash, not permanently deleted. This is the user's own data: "
                "think once more before emptying Trash.",
    }


# ---------------------------------------------------------------------------
# Reporting
# ---------------------------------------------------------------------------

def human_size(n: int) -> str:
    """"10.4 GiB", "512 MiB" or "8 KiB": the unit that keeps the number readable."""
    for unit, power in (("GiB", 3), ("MiB", 2), ("KiB", 1)):
        if n >= 1024 ** power:
            return f"{n / 1024 ** power:.1f} {unit}"
    return f"{n} B"


EASY_RISKS = {REGENERABLE, EXPENSIVE}           # rebuilt or re-downloaded on demand
CAREFUL_RISKS = {DESTRUCTIVE, IRREVERSIBLE}     # local state lost, or no undo


def summary_lines(payload: dict[str, Any], *, top: int = 5) -> list[str]:
    """A short headline for the audit: how much could be freed, split by how
    safe it is, and the biggest items that are actually offered."""
    offered = [c for c in payload["candidates"]
               if c["risk"] not in NEVER_MUTATE_RISKS | {HISTORY} and c["action"] != ACTION_REPORT_ONLY]
    easy = [c for c in offered if c["risk"] in EASY_RISKS]
    careful = [c for c in offered if c["risk"] in CAREFUL_RISKS]
    history = [c for c in payload["candidates"] if c["risk"] == HISTORY]
    kept = [c for c in payload["candidates"] if c not in offered and c not in history]

    def total(items: list[dict[str, Any]]) -> str:
        return human_size(sum(c["bytes"] for c in items))

    def count(items: list[dict[str, Any]]) -> str:
        return f"{len(items)} item" + ("" if len(items) == 1 else "s")

    lines = [
        "## Summary",
        "",
        f"- **Safe to rebuild: {total(easy)}** in {count(easy)} (rebuilt or downloaded again when needed)",
        f"- **Needs a closer look: {total(careful)}** in {count(careful)} (local state is lost, or there is no undo)",
        *([f"- **Old chat history: {total(history)}** in {count(history)} (needs its own yes)"] if history else []),
        f"- Listed but never cleaned: {total(kept)} in {count(kept)}",
        "",
        "Sizes can overlap on APFS, so treat the totals as estimates.",
    ]
    biggest = sorted(offered, key=lambda c: -c["bytes"])[:top]
    if biggest:
        lines += ["", f"Biggest {len(biggest)}:", ""]
        lines += [f"{i}. {human_size(c['bytes'])}: {c['label']} ({c['risk']}, `{c['id']}`)"
                  for i, c in enumerate(biggest, 1)]
    return lines


def markdown_report(payload: dict[str, Any]) -> str:
    lines = [
        "# Dev disk cleanup audit",
        "",
        f"Created: {payload['created_at']}",
        "",
        "No cleanup has been performed. Candidate sizes are not additive on APFS "
        "(clones and snapshots mean `du` can overstate real savings).",
        "",
        *summary_lines(payload),
        "",
        "## All items",
        "",
        "| ID | Ecosystem | Category | Risk | Recoverable | Candidate | Action |",
        "|---|---|---|---:|---:|---|---|",
    ]
    candidates = sorted(payload["candidates"], key=lambda c: -c["bytes"])
    for c in candidates:
        target = c["path"] or c["identifier"] or ""
        lines.append(
            f"| `{c['id']}` | {c['ecosystem']} | {c['category']} | {c['risk']} | "
            f"{gibibytes(c['bytes'])} GiB | {target} | {c['action']} |"
        )
    actionable = sum(c["bytes"] for c in candidates if c["risk"] not in NEVER_MUTATE_RISKS | {HISTORY})
    preserve = sum(c["bytes"] for c in candidates if c["risk"] in NEVER_MUTATE_RISKS)
    lines += [
        "",
        f"Actionable candidate size: **{gibibytes(actionable)} GiB**",
        f"Preserve/user-data size (never offered for mutation): **{gibibytes(preserve)} GiB**",
        "",
        "Review each item's evidence and regeneration cost before approving exact IDs.",
    ]
    return "\n".join(lines)


def dedupe_by_path(candidates: list[Candidate]) -> list[Candidate]:
    """Two recognizers can legitimately find the same physical path (a
    Flutter project's android/.gradle also looks like a plain Gradle
    project to the JVM recognizer). Keep the first candidate for that path
    and fold the others' ecosystem names into its evidence instead of
    listing the same bytes twice."""
    by_path: dict[str, Candidate] = {}
    passthrough: list[Candidate] = []
    order: list[str] = []
    for cand in candidates:
        if not cand.path:
            passthrough.append(cand)
            continue
        key = str(Path(cand.path).resolve()) if Path(cand.path).exists() else cand.path
        if key not in by_path:
            by_path[key] = cand
            order.append(key)
        else:
            kept = by_path[key]
            kept.evidence.append(f"Also matched by the {cand.ecosystem} recognizer ({cand.id}).")
    return carve_out_nested([by_path[k] for k in order]) + passthrough


def carve_out_nested(candidates: list[Candidate]) -> list[Candidate]:
    """A candidate inside another candidate's folder (~/Library/Logs/CoreSimulator
    inside ~/Library/Logs) keeps its own rules and bytes. The parent drops the
    child's bytes, lists it in exclude_paths so apply leaves it alone, and says
    so in its evidence. Only the nearest parent carves a child out."""
    keyed = [(cand, canonical_path(Path(cand.path))) for cand in candidates if cand.path]
    original = {id(cand): cand.bytes for cand, _ in keyed}
    for parent, pkey in keyed:
        inner = [(cand, key) for cand, key in keyed if cand is not parent and pkey in key.parents]
        direct = [
            (cand, key) for cand, key in inner
            if not any(other is not cand and okey in key.parents for other, okey in inner)
        ]
        if not direct:
            continue
        parent.exclude_paths = sorted(set(parent.exclude_paths or []) | {cand.path for cand, _ in direct})
        parent.bytes = max(0, parent.bytes - sum(original[id(cand)] for cand, _ in direct))
        for cand, _ in direct:
            note = (f"{cand.path} is counted separately as {cand.id}; removing this whole folder removes it too."
                    if parent.risk == USERDATA else
                    f"Leaves {cand.path} in place: it is listed separately as {cand.id}.")
            parent.evidence.append(note)
    return candidates


def build_audit_payload(candidates: list[Candidate], *, host_notes: dict[str, Any]) -> dict[str, Any]:
    candidates = dedupe_by_path(candidates)
    cand_dicts = [c.to_dict() for c in candidates]
    return {
        "schema_version": SCHEMA_VERSION,
        "created_at": dt.datetime.now(dt.timezone.utc).isoformat(),
        "host": host_notes,
        "candidate_bytes": sum(c["bytes"] for c in cand_dicts),
        "actionable_bytes": sum(c["bytes"] for c in cand_dicts if c["risk"] not in NEVER_MUTATE_RISKS | {HISTORY}),
        "bytes_by_risk": {
            risk: sum(c["bytes"] for c in cand_dicts if c["risk"] == risk)
            for risk in {c["risk"] for c in cand_dicts}
        },
        "candidates": cand_dicts,
    }
