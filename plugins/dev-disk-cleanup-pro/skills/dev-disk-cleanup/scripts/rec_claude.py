"""Claude's own files. Only what Claude rebuilds by itself is offered here, plus
chat history nothing has touched for a while, which needs its own yes.

The two whole Claude folders are still listed as user data by rec_userdata;
the candidates below are carved out of them. Chat content is never read."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import _core as c

CLAUDE_APP_BLOCKERS = c.CLAUDE_APP_BLOCKERS
MIN_BYTES = 1024 * 1024
APP_SUPPORT = "Library/Application Support/Claude"
PARTITION_CACHES = ("Cache.noindex", "Code Cache.noindex", "GPUCache", "Service Worker")


def inspect(home: Path, scan_roots: list[Path], history_days: int = 30) -> list[c.Candidate]:
    return _caches(home) + _history(home, history_days)


def _caches(home: Path) -> list[c.Candidate]:
    support = home / APP_SUPPORT
    # (id suffix, folder, label, owned by the desktop app)
    found = [("app-cache", support / "Cache.noindex", "Claude app web cache", True)]
    for part in sorted(support.glob("Partitions/*")):
        if part.is_symlink():
            continue
        for name in PARTITION_CACHES:
            slug = name.split(".")[0].lower().replace(" ", "-")
            found.append((f"partition:{part.name}:{slug}", part / name, f"Claude browser pane {name} ({part.name})", True))
    found += [
        ("simulator-builds", support / "simulator-builds", "Claude app iOS Simulator builds", True),
        ("logs", home / "Library/Logs/Claude", "Claude app logs", True),
        ("cli-cache", home / "Library/Caches/claude-cli-nodejs", "Claude Code CLI cache", False),
    ]

    out: list[c.Candidate] = []
    for suffix, path, label, app_owned in found:
        if path.is_symlink() or not path.is_dir():
            continue
        size = c.directory_size(path)
        if size < MIN_BYTES:
            continue
        evidence = ["Holds no chats, memory, sign-ins or settings."]
        if app_owned:
            evidence.append("Skipped while the Claude app is running: quit it and run the cleanup from Terminal.")
        out.append(c.make_candidate(
            id=f"claude:cache:{suffix}", category="Claude caches", ecosystem="claude",
            label=label, path=path, risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason="Claude rebuilds this by itself.", evidence=evidence,
            regeneration_cost="Rebuilt or downloaded again the next time it is needed.",
            blocking_patterns=CLAUDE_APP_BLOCKERS if app_owned else None,
            bytes_override=size,
        ))
    return out


def _history(home: Path, days: int) -> list[c.Candidate]:
    projects = c.claude_projects_dir(home)
    if not projects.is_dir() or projects.is_symlink():
        return []
    cutoff = dt.datetime.now().timestamp() - days * 86400
    running = c.running_session_ids(home)
    out: list[c.Candidate] = []
    for project in sorted(projects.iterdir()):
        if project.is_symlink() or not project.is_dir():
            continue
        old = [(paths, c.session_mtime(paths)) for sid, paths in c.session_groups(project).items()
               if sid not in running]
        old = [(paths, when) for paths, when in old if when < cutoff]
        if not old:
            continue
        paths = [p for group, _ in old for p in group]
        dates = sorted(dt.date.fromtimestamp(when).isoformat() for _, when in old)
        count = f"{len(old)} session" + ("" if len(old) == 1 else "s")
        out.append(c.make_candidate(
            id=f"claude:history:{project.name}", category="Claude chat history", ecosystem="claude",
            label=f"Old chats in {project.name}", path=project, risk=c.HISTORY,
            action=c.ACTION_TRASH_SESSIONS, reason=f"Nothing in these has changed for over {days} days.",
            evidence=[f"{count}, last used between {dates[0]} and {dates[-1]}.",
                      "Memory folders and recent sessions stay where they are."],
            regeneration_cost="Cannot be rebuilt: these chats are gone once the Trash is emptied.",
            sidecar_paths=paths, unchanged_since=cutoff,
            bytes_override=sum(c.directory_size(p) for p in paths),
        ))
    return out
