"""Codex, Cursor, Gemini CLI and Antigravity: caches the apps rebuild, chats
nothing has touched for a while, and Cursor's spare database. Sign-ins,
settings, memory, skills and extensions are never offered."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import _core as c
import _sessions

MIN_BYTES = 1024 * 1024
APP_SUPPORT = "Library/Application Support"
NAMES = {"codex": "Codex", "gemini": "Gemini CLI", "cursor": "Cursor", "antigravity": "Antigravity"}
BLOCKERS = {"cursor": c.CURSOR_BLOCKERS, "antigravity": c.ANTIGRAVITY_BLOCKERS}
# Cursor's top-level Cache, CachedData, GPUCache and logs come from rec_editors.
CURSOR_TOP = ("DawnGraphiteCache", "DawnWebGPUCache")
PARTITION_CACHES = ("Cache", "Code Cache", "GPUCache", "DawnGraphiteCache", "DawnWebGPUCache")
ANTIGRAVITY_TOP = PARTITION_CACHES + ("CachedData",)


def inspect(home: Path, scan_roots: list[Path], history_days: int = 30) -> list[c.Candidate]:
    return _caches(home) + _history(home, history_days) + _cursor_backup(home)


def _cache_folders(home: Path) -> list[tuple[str, str, Path]]:
    found = [("codex", "logs", home / ".codex/log")]
    for kind, app, top in (("cursor", "Cursor", CURSOR_TOP), ("antigravity", "Antigravity", ANTIGRAVITY_TOP)):
        support = home / APP_SUPPORT / app
        found += [(kind, _slug(name), support / name) for name in top]
        for part in sorted(support.glob("Partitions/*")):
            if not part.is_symlink():
                found += [(kind, f"{part.name}:{_slug(n)}", part / n) for n in PARTITION_CACHES]
    return found


def _slug(name: str) -> str:
    return name.lower().replace(" ", "-")


def _caches(home: Path) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    for kind, slug, path in _cache_folders(home):
        if path.is_symlink() or not path.is_dir():
            continue
        size = c.directory_size(path)
        if size < MIN_BYTES:
            continue
        out.append(c.make_candidate(
            id=f"{kind}:cache:{slug}", category=f"{NAMES[kind]} caches", ecosystem=kind,
            label=f"{NAMES[kind]} {path.name}", path=path, risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason=f"{NAMES[kind]} rebuilds this by itself.",
            evidence=["Holds no chats, memory, sign-ins or settings."],
            regeneration_cost="Rebuilt the next time it is needed.",
            blocking_patterns=BLOCKERS.get(kind), bytes_override=size,
        ))
    return out


def _history(home: Path, days: int) -> list[c.Candidate]:
    cutoff = dt.datetime.now().timestamp() - days * 86400
    out: list[c.Candidate] = []
    for kind, folder in _sessions.chat_folders(home):
        if kind == "claude":  # rec_claude lists these
            continue
        old = [(paths, c.session_mtime(paths)) for paths in _sessions.groups(kind, folder).values()]
        old = [(paths, when) for paths, when in old if when < cutoff]
        if not old:
            continue
        paths = [p for group, _ in old for p in group]
        dates = sorted(dt.date.fromtimestamp(when).isoformat() for _, when in old)
        count = f"{len(old)} session" + ("" if len(old) == 1 else "s")
        name = folder.name if kind == "codex" else folder.parent.name
        out.append(c.make_candidate(
            id=f"{kind}:history:{name}", category=f"{NAMES[kind]} chat history", ecosystem=kind,
            label=f"Old {NAMES[kind]} chats in {name}", path=folder, risk=c.HISTORY,
            action=c.ACTION_TRASH_SESSIONS, reason=f"Nothing in these has changed for over {days} days.",
            evidence=[f"{count}, last used between {dates[0]} and {dates[-1]}.",
                      "Recent sessions, memory and settings stay where they are."],
            regeneration_cost="Cannot be rebuilt: these chats are gone once the Trash is emptied.",
            sidecar_paths=paths, unchanged_since=cutoff, blocking_patterns=BLOCKERS.get(kind),
            bytes_override=sum(c.directory_size(p) for p in paths),
        ))
    return out


def _cursor_backup(home: Path) -> list[c.Candidate]:
    database = home / APP_SUPPORT / "Cursor/User/globalStorage/state.vscdb"
    backup = database.with_name("state.vscdb.backup")
    if backup.is_symlink() or not backup.is_file() or not database.is_file():
        return []
    # an empty or much smaller live database may mean the spare is the only good copy
    needed = max(1, backup.stat().st_size // 2)
    if database.stat().st_size < needed:
        return []
    return [c.make_candidate(
        id="cursor:history:database-backup", category="Cursor chat history", ecosystem="cursor",
        label="Cursor's spare chat and settings database", path=backup, risk=c.HISTORY, action=c.ACTION_TRASH,
        reason="A second copy of Cursor's database.",
        evidence=["Spare copy of the database that holds your Cursor chats and settings. The live database stays."],
        regeneration_cost="The spare copy is gone once the Trash is emptied.",
        blocking_patterns=c.CURSOR_BLOCKERS, requires_path=database, requires_bytes=needed,
        bytes_override=backup.stat().st_size,
    )]
