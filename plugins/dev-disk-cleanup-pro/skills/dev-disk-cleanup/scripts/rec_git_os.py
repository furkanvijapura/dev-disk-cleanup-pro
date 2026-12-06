"""Git maintenance and OS-level junk. Branches, stashes and worktrees carry
real decisions a human should look at individually (which is exactly what
this session's own cleanup did by hand) — they're reported, sized where
possible, but never offered as a sweep-able candidate here."""

from __future__ import annotations

import hashlib
import shutil
from pathlib import Path

import _core as c


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    out += _git(scan_roots)
    out += _os_junk(home)
    return out


def _git(scan_roots: list[Path]) -> list[c.Candidate]:
    out = []
    seen_repos: set[Path] = set()
    for root in scan_roots:
        for git_dir in root.rglob(".git"):
            if not git_dir.is_dir():
                continue
            repo = git_dir.parent
            if repo in seen_repos:
                continue
            seen_repos.add(repo)
            size = c.directory_size(git_dir)
            if size > 200 * 1024 * 1024:
                out.append(c.make_candidate(
                    id=f"git:gc:{repo.name}:{hashlib.sha1(str(repo).encode()).hexdigest()[:8]}", category="Git maintenance",
                    ecosystem="git", label=f"{repo.name} .git ({c.gibibytes(size)} GiB)", path=git_dir,
                    risk=c.REGENERABLE, action=c.ACTION_COMMAND,
                    reason="`git gc` repacks loose objects; safe, and git keeps a grace period before pruning.",
                    evidence=[f"Repo: {repo}"], regeneration_cost="None — history is preserved, just repacked.",
                    command=["git", "-C", str(repo), "gc"],
                ))
            prune = c.run(["git", "-C", str(repo), "worktree", "prune", "-n", "-v"])
            if prune.stdout.strip():
                out.append(c.make_candidate(
                    id=f"git:worktree-prune:{repo.name}:{hashlib.sha1(str(repo).encode()).hexdigest()[:8]}", category="Git maintenance",
                    ecosystem="git", label=f"{repo.name}: stale worktree admin entries", path=None,
                    risk=c.REGENERABLE, action=c.ACTION_COMMAND,
                    reason="Administrative records for worktrees whose directory is already gone.",
                    evidence=[prune.stdout.strip()[:400]], regeneration_cost="None.",
                    command=["git", "-C", str(repo), "worktree", "prune"],
                ))
    return out


def _os_junk(home: Path) -> list[c.Candidate]:
    out = []
    logs = home / "Library/Logs"
    if logs.is_dir():
        out.append(c.make_candidate(
            id="os:library-logs", category="OS logs", ecosystem="os", label="~/Library/Logs",
            path=logs, risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason="Grows without bound and regrows automatically.",
            evidence=[], regeneration_cost="None.",
        ))
    crash = home / "Library/Logs/DiagnosticReports"
    if crash.is_dir():
        out.append(c.make_candidate(
            id="os:diagnostic-reports", category="Crash reports", ecosystem="os",
            label="Crash/diagnostic reports", path=crash, risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason="Historical crash logs; useful only while actively investigating one.",
            evidence=[], regeneration_cost="None.",
        ))
    cores = Path("/cores")
    if cores.is_dir() and any(cores.iterdir()):
        out.append(c.make_candidate(
            id="os:core-dumps", category="Core dumps", ecosystem="os", label="/cores",
            path=cores, risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason="Core dumps can be several GB each and are only useful right after a crash.",
            evidence=[], regeneration_cost="None.",
        ))
    if shutil.which("tmutil"):
        snaps = c.run(["tmutil", "listlocalsnapshots", "/"])
        lines = [l for l in snaps.stdout.splitlines() if l.strip() and "com.apple.TimeMachine" in l or "snapshot" in l.lower()]
        if lines:
            out.append(c.make_candidate(
                id="os:tm-local-snapshots", category="Time Machine local snapshots", ecosystem="os",
                label=f"{len(lines)} local snapshot(s)", path=None, risk=c.PRESERVE,
                action=c.ACTION_REPORT_ONLY,
                reason="These are why free space can stay low right after deleting files — the blocks are held by a snapshot, not a bug.",
                evidence=lines[:10] + ["`tmutil thinlocalsnapshots / <bytes> <1-4>` reclaims them if truly needed; "
                                        "macOS normally manages this on its own."],
                regeneration_cost="n/a — informational", bytes_override=0,
            ))
    return out
