"""Where each AI tool keeps its chats. Only the folders listed here can ever
have sessions moved out of them. Chat content is never read."""

from __future__ import annotations

import os
from pathlib import Path

import _core as c

# kind -> glob (from home) of the folders that hold that tool's sessions
FOLDERS = {
    "claude": (".claude/projects/*",),
    "codex": (".codex/sessions", ".codex/archived_sessions"),
    "gemini": (".gemini/tmp/*/chats",),
    "cursor": (".cursor/projects/*/agent-transcripts",),
    "antigravity": (".gemini/antigravity/conversations", ".gemini/antigravity-cli/conversations"),
}


def _plain(path: Path, home: Path) -> bool:
    """True when nothing between home and path is a symlink."""
    return os.path.realpath(path) == os.path.join(os.path.realpath(home), os.path.relpath(path, home))


def chat_folders(home: Path) -> list[tuple[str, Path]]:
    return [(kind, folder)
            for kind, patterns in FOLDERS.items()
            for pattern in patterns
            for folder in sorted(home.glob(pattern))
            if folder.is_dir() and _plain(folder, home)]


def _entries(folder: Path) -> list[Path]:
    if folder.is_symlink() or not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if not p.is_symlink())


def groups(kind: str, folder: Path) -> dict[str, list[Path]]:
    """{session key: every path that belongs to that session}."""
    if kind == "claude":
        return c.session_groups(folder)
    if kind == "codex":
        found = sorted(Path(base) / name for base, _, names in os.walk(folder)
                       for name in names if name.startswith("rollout-"))
        return {p.relative_to(folder).as_posix(): [p] for p in found if not p.is_symlink()}
    if kind == "gemini":
        return {p.name: [p] for p in _entries(folder) if p.is_file()}
    if kind == "cursor":
        return {p.name: [p] for p in _entries(folder) if p.is_dir()}
    return _antigravity(folder)


def _antigravity(folder: Path) -> dict[str, list[Path]]:
    out: dict[str, list[Path]] = {}
    files = {p.name: p for p in _entries(folder) if p.is_file()}
    annotations = {p.name: p for p in _entries(folder.parent / "annotations")}
    brains = {p.name: p for p in _entries(folder.parent / "brain") if p.is_dir()}
    for name, path in files.items():
        if not name.endswith(".db"):
            continue
        key = name[:-3]
        parts = [path] + [files[name + tail] for tail in ("-wal", "-shm") if name + tail in files]
        parts += [p for p in (annotations.get(f"{key}.pbtxt"), brains.get(key)) if p]
        out[key] = parts
    return out
