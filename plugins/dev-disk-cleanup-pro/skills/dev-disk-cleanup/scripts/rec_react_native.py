"""React Native / Expo tool-level state. Project-level build dirs (ios/build,
android/build, .expo, .metro) are handled by rec_project_artifacts."""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import _core as c

METRO_BLOCKERS = [r"\bmetro\b.*--?watch", r"node .*metro", r"\bwatchman\b"]


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    tmp = Path(tempfile.gettempdir())
    for pattern, label in (("metro-*", "Metro transform cache"), ("haste-map-*", "Metro haste file map")):
        for entry in tmp.glob(pattern):
            out.append(c.make_candidate(
                id=f"rn:metro-tmp:{entry.name}", category="Metro cache", ecosystem="react-native",
                label=label, path=entry, risk=c.REGENERABLE, action=c.ACTION_TRASH,
                reason="Metro rebuilds its transform/file-map cache on next bundle.",
                evidence=[], regeneration_cost="A slower first bundle.",
                blocking_patterns=METRO_BLOCKERS,
            ))
    expo_cache = home / ".expo"
    if expo_cache.is_dir():
        for name in ("android-apk-cache", "ios-simulator-app-cache", "native-modules-cache",
                     "schema-cache", "template-cache", "versions-cache"):
            p = expo_cache / name
            if p.is_dir():
                out.append(c.make_candidate(
                    id=f"rn:expo-{name}", category="Expo cache", ecosystem="react-native",
                    label=f"Expo {name}", path=p, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
                    reason="Re-downloaded on demand.", evidence=[], regeneration_cost="Minutes, needs network.",
                ))
    for run_dir in (home / "Library/Caches/watchman",):
        if run_dir.is_dir():
            out.append(c.make_candidate(
                id="rn:watchman-state", category="Watchman state", ecosystem="react-native",
                label="Watchman state cache", path=run_dir, risk=c.REGENERABLE, action=c.ACTION_TRASH,
                reason="Rebuilt by re-crawling watched directories.",
                evidence=[], regeneration_cost="A re-crawl of watched projects.",
                blocking_patterns=METRO_BLOCKERS,
            ))
    return out
