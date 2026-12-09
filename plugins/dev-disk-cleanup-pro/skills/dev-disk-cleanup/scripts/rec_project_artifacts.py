"""Generic "project artifact" recognizer, shared by every ecosystem whose
cleanup shape is: find a marker file, look at a fixed list of artifact
subdirectories next to it, and never touch one that git tracks.

This is the single implementation of the staleness/safety rules the
frontend and mobile research both converged on independently:
  1. A marker file identifies a project; artifacts are only ever looked at
     relative to that marker, and the walk never descends into an artifact
     directory it already matched (so nothing inside node_modules, Pods,
     target, etc. is ever treated as its own project).
  2. git tracking anything under a candidate path is a hard stop, no matter
     how confident the heuristic is otherwise.
  3. A generic name (build, dist, out, vendor, bin, obj, target) additionally
     needs proof that a tool made it: git ignores it, or it carries a
     CACHEDIR.TAG. Outside git, with no tag, it is never offered.
  4. "Stale" means the newest mtime anywhere under the project, excluding
     its own artifact dirs and .git, is older than a per-ecosystem
     threshold, AND the project has no uncommitted/unpushed git state.
  5. An artifact inside another artifact of the same project
     (node_modules/.cache inside node_modules) is not listed separately:
     cleaning the outer one takes it along.
"""

from __future__ import annotations

import fnmatch
import hashlib
import os
from pathlib import Path

import _core as c

GENERIC_NAMES = {"build", "dist", "out", "vendor", "bin", "obj", "target"}

STALE_DAYS_DEFAULT = 14

# (ecosystem, marker filenames/globs, artifact subdirs relative to the marker's
#  directory, regeneration cost, stale-days override)
ECOSYSTEM_RULES: list[tuple[str, set[str], list[str], str, int]] = [
    ("node", {"package.json"}, [
        "node_modules", ".next", ".nuxt", ".output", ".svelte-kit", ".astro",
        ".turbo", ".parcel-cache", ".vite", "node_modules/.cache",
        ".angular/cache", ".nx/cache", ".swc", ".eslintcache", "coverage",
        "storybook-static", "test-results", "playwright-report", "blob-report",
        "cypress/videos", "cypress/screenshots", ".expo", ".wrangler",
        "dist", "build", "out",
    ], "Package manager install, then one cold build.", STALE_DAYS_DEFAULT),
    ("flutter-dart", {"pubspec.yaml"}, [
        ".dart_tool", "build", "ios/Pods", "ios/.symlinks", "ios/Flutter/ephemeral",
        "macos/Pods", "macos/Flutter/ephemeral", "android/build", "android/.gradle",
        ".flutter-plugins", ".flutter-plugins-dependencies",
        "windows/flutter/ephemeral", "linux/flutter/ephemeral",
    ], "`flutter pub get`, then one full rebuild.", STALE_DAYS_DEFAULT),
    ("react-native", {"package.json"}, [
        "android/build", "android/app/build", "android/.gradle", "android/app/.cxx",
        "ios/build", "ios/Pods", "ios/DerivedData", ".expo", ".metro",
    ], "`pod install` / Gradle sync, then one full native build.", STALE_DAYS_DEFAULT),
    ("rust", {"Cargo.toml"}, ["target"], "`cargo build` (a full rebuild).", STALE_DAYS_DEFAULT),
    ("swift-spm", {"Package.swift"}, [".build", ".swiftpm"], "`swift package resolve`, then rebuild.", STALE_DAYS_DEFAULT),
    ("jvm-gradle", {"build.gradle", "build.gradle.kts"}, ["build", ".gradle", ".kotlin"], "`./gradlew build`.", STALE_DAYS_DEFAULT),
    ("jvm-maven", {"pom.xml"}, ["target"], "`mvn package`.", STALE_DAYS_DEFAULT),
    ("dotnet", {"*.csproj", "*.fsproj", "*.sln"}, ["bin", "obj"], "`dotnet build`.", STALE_DAYS_DEFAULT),
    ("composer", {"composer.json"}, ["vendor"], "`composer install` (some teams commit vendor/ on purpose — the git check below is what actually protects that).", STALE_DAYS_DEFAULT),
    ("terraform", {"*.tf"}, [".terraform"], "`terraform init`.", STALE_DAYS_DEFAULT),
    ("unity", {"ProjectSettings"}, ["Library", "Temp", "Obj", "Logs", "MemoryCaptures"], "Unity reimports everything on next open (slow).", 30),
    ("unreal", {"*.uproject"}, ["Intermediate", "DerivedDataCache", "Binaries", "Saved/Logs"], "Unreal regenerates on next build.", 30),
    ("godot", {"project.godot"}, [".godot"], "Godot reimports on next open.", STALE_DAYS_DEFAULT),
]


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    if not scan_roots:
        return out
    # One combined tree walk for every ecosystem's markers, rather than one
    # full walk per ecosystem — this is the difference between scanning a
    # large projects drive once versus a dozen times.
    hits: dict[str, list[Path]] = {eco: [] for eco, *_ in ECOSYSTEM_RULES}
    for root in scan_roots:
        _walk(root, ECOSYSTEM_RULES, 7, hits)
    for eco, markers, artifacts, regen, stale_days in ECOSYSTEM_RULES:
        for project in hits[eco]:
            out += _project_candidates(project, eco, artifacts, regen, stale_days)
    return out


def _is_marker(name: str, markers: set[str]) -> bool:
    for m in markers:
        if "*" in m:
            if fnmatch.fnmatch(name, m):
                return True
        elif name == m:
            return True
    return False


def _walk(dir_path: Path, rules: list[tuple], depth_left: int, hits: dict[str, list[Path]]) -> None:
    if depth_left < 0:
        return
    try:
        entries = list(os.scandir(dir_path))
    except OSError:
        return
    names = {e.name for e in entries}
    for eco, markers, *_ in rules:
        if any(_is_marker(n, markers) for n in names):
            hits[eco].append(dir_path)
    for entry in entries:
        try:
            if not entry.is_dir(follow_symlinks=False):
                continue
        except OSError:
            continue
        if entry.name in c.SKIP_DESCEND_NAMES:
            continue
        if entry.name.startswith(".") and entry.name not in {".github"}:
            continue
        _walk(Path(entry.path), rules, depth_left - 1, hits)


def _git_is_active(project: Path) -> bool:
    root = c.git_root(project)
    if root is None:
        return False
    status = c.run(["git", "-C", str(root), "status", "--porcelain"])
    if status.stdout.strip():
        return True
    unpushed = c.run(["git", "-C", str(root), "log", "@{u}..", "--oneline"])
    return bool(unpushed.stdout.strip())


def _project_candidates(project: Path, eco: str, artifacts: list[str], regen: str, stale_days: int) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    skip_names = {Path(art).name for art in artifacts}
    activity = c.newest_mtime(project, skip_names=skip_names)
    age = c.days_since(activity)
    git_active = _git_is_active(project)
    offered: list[Path] = []
    for art in sorted(artifacts, key=lambda a: a.count("/")):  # outer folders first
        path = project / art
        if not path.exists():
            continue
        if any(o in path.parents for o in offered):
            continue
        if c.git_tracks_anything_under(path):
            continue
        if path.name in GENERIC_NAMES and not (c.git_check_ignore(path) or c.has_cachedir_tag(path)):
            continue
        if age is not None and age < stale_days:
            continue
        if git_active:
            continue
        offered.append(path)
        rel_id = art.replace("/", "-")
        # project.name alone collides across projects that share a basename
        # (every Flutter/RN project has an "android" folder, say) — a short
        # hash of the full path keeps ids both readable and unique.
        path_hash = hashlib.sha1(str(project).encode()).hexdigest()[:8]
        out.append(c.make_candidate(
            id=f"project:{eco}:{project.name}-{path_hash}:{rel_id}",
            category=f"{eco} project artifacts", ecosystem=eco,
            label=f"{project.name}/{art}", path=path, risk=c.REGENERABLE,
            action=c.ACTION_TRASH,
            reason=f"Unchanged for {age} day(s)" if age is not None else "Age could not be determined",
            evidence=[f"Project: {project}", f"Last activity in the project: {age} day(s) ago" if age is not None else "Activity unknown"],
            regeneration_cost=regen,
        ))
    return out
