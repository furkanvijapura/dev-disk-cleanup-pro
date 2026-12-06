"""Flutter/Dart tool-level state (project artifacts are in rec_project_artifacts)."""

from __future__ import annotations

import os
from pathlib import Path

import _core as c

DART_BLOCKERS = [r"dart-sdk/bin/dart(vm)?\b", r"dart language-server"]


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    dart_server = home / ".dartServer"
    if dart_server.is_dir():
        out.append(c.make_candidate(
            id="flutter:dartserver", category="Tool state", ecosystem="flutter-dart",
            label="Dart analysis server cache", path=dart_server, risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason="The analyzer re-indexes each project on next open.",
            evidence=[], regeneration_cost="A minute or two per project the next time it's opened.",
            blocking_patterns=DART_BLOCKERS,
        ))
    pub_cache = Path(os.environ.get("PUB_CACHE", str(home / ".pub-cache")))
    if pub_cache.is_dir():
        out.append(c.make_candidate(
            id="flutter:pub-cache", category="Package cache", ecosystem="flutter-dart",
            label="pub package cache", path=pub_cache, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
            reason="Every project re-downloads its packages; offline work breaks until refilled.",
            evidence=[], regeneration_cost="Full re-download for every project on this machine.",
            blocking_patterns=DART_BLOCKERS,
        ))
    flutter_sdk = _find_flutter_sdk()
    if flutter_sdk:
        bin_cache = flutter_sdk / "bin/cache"
        if bin_cache.is_dir():
            out.append(c.make_candidate(
                id="flutter:engine-cache", category="Engine artifacts", ecosystem="flutter-dart",
                label=f"Flutter engine cache ({flutter_sdk})", path=bin_cache, risk=c.EXPENSIVE,
                action=c.ACTION_TRASH, reason="Re-downloaded by `flutter precache`.",
                evidence=[], regeneration_cost="5-15 minutes of download.",
                blocking_patterns=DART_BLOCKERS,
            ))
    for name, label in (
        (".dart-tool", "Legacy Dart tool state"),
        (".flutter-devtools", "DevTools state"),
        (".dart", "Legacy Dart home"),
    ):
        p = home / name
        if p.is_dir():
            out.append(c.make_candidate(
                id=f"flutter:home-{name}", category="Tool state", ecosystem="flutter-dart", label=label,
                path=p, risk=c.REGENERABLE, action=c.ACTION_TRASH, reason="Regenerated as needed.",
                evidence=[], regeneration_cost="Recreated on use.",
            ))
    support_dart = home / "Library/Application Support/dart"
    if support_dart.is_dir():
        out.append(c.make_candidate(
            id="flutter:appsupport-dart", category="Tool state", ecosystem="flutter-dart",
            label="Dart tool support files", path=support_dart, risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason="Regenerated on use.", evidence=[], regeneration_cost="Recreated on use.",
        ))
    return out


def _find_flutter_sdk() -> Path | None:
    import shutil as sh
    flutter_bin = sh.which("flutter")
    if not flutter_bin:
        return None
    resolved = Path(flutter_bin).resolve()
    # .../flutter/bin/flutter -> .../flutter
    for parent in resolved.parents:
        if parent.name == "flutter" and (parent / "bin/cache").parent.is_dir():
            return parent
    if resolved.parent.name == "bin":
        return resolved.parent.parent
    return None
