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
     Only pure output (`Art.always`, e.g. a Rails development.log) skips
     this, and then only above a size floor.
  5. An artifact inside another artifact of the same project
     (node_modules/.cache inside node_modules) is not listed separately:
     cleaning the outer one takes it along.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
import fnmatch
import hashlib
import os
import time
from pathlib import Path

import _core as c

GENERIC_NAMES = {"build", "dist", "out", "vendor", "bin", "obj", "target"}

STALE_DAYS_DEFAULT = 14

CACHE_DAYS_DEFAULT = 30

LOG_FLOOR = 50 * 1024 * 1024


@dataclasses.dataclass(frozen=True)
class Art:
    """One artifact next to a project marker. A plain string in a rule means
    Art(that_string): a regenerable folder or file needing no extra proof."""
    path: str                    # relative to the project; the last part may hold a "*" glob
    risk: str = c.REGENERABLE
    proof: str | None = None     # a file that must exist inside it, e.g. "pyvenv.cfg"
    generic: bool = False        # needs git-ignore or CACHEDIR.TAG proof, like GENERIC_NAMES
    note: str | None = None      # replaces the ecosystem's regeneration cost
    always: bool = False         # pure output (logs): offered even while the project is in use
    min_bytes: int = 0           # skip anything smaller than this


VENV_NOTE = ("Recreate it with the project's own tool (`uv sync`, `poetry install`, "
             "`pip install -r requirements.txt`). Packages installed by hand and never "
             "written down in the project are lost.")


def _venv(name: str) -> Art:
    return Art(name, c.EXPENSIVE, proof="pyvenv.cfg", note=VENV_NOTE)


def _log(path: str, note: str) -> Art:
    return Art(path, always=True, min_bytes=LOG_FLOOR, note=note)


# (ecosystem, marker filenames/globs, artifacts relative to the marker's
#  directory, regeneration cost, stale-days override)
ECOSYSTEM_RULES: list[tuple[str, set[str], list[str | Art], str, int]] = [
    ("node", {"package.json"}, [
        "node_modules", ".next", ".nuxt", ".output", ".svelte-kit", ".astro",
        ".turbo", ".parcel-cache", ".vite", "node_modules/.cache",
        ".angular/cache", ".nx/cache", ".swc", ".eslintcache", "coverage",
        "storybook-static", "test-results", "playwright-report", "blob-report",
        "cypress/videos", "cypress/screenshots", ".expo", ".wrangler",
        ".docusaurus", ".vercel/output", ".vuepress/.temp", ".vuepress/.cache",
        "docs/.vuepress/.temp", "docs/.vuepress/.cache", "docs/.vuepress/dist",
        "dist", "build", "out",
    ], "Package manager install, then one cold build.", STALE_DAYS_DEFAULT),
    ("gatsby", {"gatsby-config.js", "gatsby-config.ts", "gatsby-config.mjs"}, [
        ".cache", Art("public", generic=True),
    ], "`gatsby build` (slow on large sites).", STALE_DAYS_DEFAULT),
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
    ("python", {"pyproject.toml", "setup.py", "setup.cfg", "requirements.txt", "Pipfile", "environment.yml"}, [
        _venv(".venv"), _venv("venv"), _venv("env"),
        ".tox", ".nox", ".pytest_cache", ".mypy_cache", ".ruff_cache", ".pytype", "htmlcov",
        Art("*.egg-info", c.EXPENSIVE,
            note="Rebuilt by the next install; an editable install (`pip install -e .`) that points at it breaks until you reinstall."),
        Art(".ipynb_checkpoints", c.DESTRUCTIVE,
            note="Jupyter's saved checkpoints; \"Revert to checkpoint\" has nothing to go back to afterwards. The notebooks themselves are untouched."),
        "build", "dist",
    ], "Rebuilt or re-run on next use.", STALE_DAYS_DEFAULT),
    ("ruby", {"Gemfile"}, [
        Art("vendor/bundle", note="`bundle install`."),
        "tmp/cache", "coverage", "public/packs", "public/packs-test",
        _log("log/development.log", "Recreated on the next request."),
        _log("log/test.log", "Recreated on the next test run."),
    ], "`bundle install`, then assets rebuild on next run.", STALE_DAYS_DEFAULT),
    ("elixir", {"mix.exs"}, ["_build", "deps", ".elixir_ls", "cover"],
     "`mix deps.get`, then a full compile.", STALE_DAYS_DEFAULT),
    ("scala-sbt", {"build.sbt"}, ["target", "project/target", "project/project", ".bsp", ".bloop", ".metals"],
     "`sbt compile`, and the editor re-imports the build.", STALE_DAYS_DEFAULT),
    ("rust", {"Cargo.toml"}, ["target"], "`cargo build` (a full rebuild).", STALE_DAYS_DEFAULT),
    ("swift-spm", {"Package.swift"}, [".build", ".swiftpm"], "`swift package resolve`, then rebuild.", STALE_DAYS_DEFAULT),
    ("jvm-gradle", {"build.gradle", "build.gradle.kts"}, ["build", ".gradle", ".kotlin"], "`./gradlew build`.", STALE_DAYS_DEFAULT),
    ("jvm-maven", {"pom.xml"}, ["target"], "`mvn package`.", STALE_DAYS_DEFAULT),
    ("dotnet", {"*.csproj", "*.fsproj", "*.sln"}, ["bin", "obj"], "`dotnet build`.", STALE_DAYS_DEFAULT),
    ("composer", {"composer.json"}, [
        "vendor",
        _log("storage/logs/laravel.log", "Recreated on the next log write."),
    ], "`composer install` (some teams commit vendor/ on purpose — the git check below is what actually protects that).", STALE_DAYS_DEFAULT),
    ("cmake", {"CMakeLists.txt"}, ["cmake-build-*", "build", "out"],
     "Re-run CMake configure, then a full build.", STALE_DAYS_DEFAULT),
    ("terraform", {"*.tf"}, [".terraform"], "`terraform init`.", STALE_DAYS_DEFAULT),
    ("terragrunt", {"terragrunt.hcl"}, [".terragrunt-cache"],
     "`terragrunt init` re-downloads modules and providers.", STALE_DAYS_DEFAULT),
    ("aws-cdk", {"cdk.json"}, ["cdk.out"], "`cdk synth` rebuilds it.", STALE_DAYS_DEFAULT),
    ("serverless", {"serverless.yml", "serverless.yaml", "serverless.ts", "serverless.js"}, [".serverless"],
     "`serverless package` rebuilds it.", STALE_DAYS_DEFAULT),
    ("aws-sam", {"samconfig.toml", "template.yaml", "template.yml"}, [".aws-sam"],
     "`sam build` rebuilds it.", STALE_DAYS_DEFAULT),
    ("unity", {"ProjectSettings"}, ["Library", "Temp", "Obj", "Logs", "MemoryCaptures"], "Unity reimports everything on next open (slow).", 30),
    ("unreal", {"*.uproject"}, ["Intermediate", "DerivedDataCache", "Binaries", "Saved/Logs"], "Unreal regenerates on next build.", 30),
    ("godot", {"project.godot"}, [".godot"], "Godot reimports on next open.", STALE_DAYS_DEFAULT),
]


def inspect(home: Path, scan_roots: list[Path], cache_days: int = CACHE_DAYS_DEFAULT) -> list[c.Candidate]:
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
            found = _project_candidates(project, eco, artifacts, regen, stale_days)
            out += found
            # a project in use keeps its tool folder, but its old build caches can still go
            if eco == "flutter-dart" and str(project / ".dart_tool") not in {x.path for x in found}:
                out += _old_build_caches(project, cache_days)
    return out


def _old_build_caches(project: Path, days: int) -> list[c.Candidate]:
    folder = project / ".dart_tool" / "flutter_build"
    if folder.is_symlink() or folder.parent.is_symlink() or not folder.is_dir() or c.git_tracks_anything_under(folder):
        return []
    cutoff = time.time() - days * 86400
    caches = {path: c.session_mtime([path]) for path in c.build_caches(folder)}
    old = [path for path, changed in caches.items() if changed < cutoff]
    if not old:
        return []
    first, last = (dt.date.fromtimestamp(t).isoformat() for t in (min(caches[p] for p in old),
                                                                   max(caches[p] for p in old)))
    path_hash = hashlib.sha1(str(project).encode()).hexdigest()[:8]
    return [c.make_candidate(
        id=f"project:flutter-dart:{project.name}-{path_hash}:old-builds",
        category="old Flutter build caches", ecosystem="flutter-dart",
        label=f"{project.name}/.dart_tool/flutter_build ({len(old)} old builds)", path=folder,
        risk=c.REGENERABLE, action=c.ACTION_TRASH_OLD_BUILDS,
        reason=f"Nothing in these has changed for over {days} days.",
        evidence=[f"Project: {project}",
                  f"{len(old)} of {len(caches)} build caches, last changed between {first} and {last}. "
                  "Newer ones stay."],
        regeneration_cost="Flutter rebuilds one the next time that build is run, so that build is slower once.",
        sidecar_paths=old, unchanged_since=cutoff,
        bytes_override=sum(c.directory_size(p) for p in old),
    )]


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
        return c.inside_repo(project)
    if _git_is_dirty(root):
        return True
    unpushed = c.run_git(root, "log", "@{u}..", "--oneline")
    return bool(unpushed.stdout.strip())


def _git_is_dirty(root: Path) -> bool:
    """Uncommitted work, or no answer. Each submodule is asked on its own, so its
    settings are checked before git reads its files."""
    status = c.run_git(root, "status", "--porcelain", "--ignore-submodules=dirty")
    listed = c.run_git(root, "ls-files", "--stage", "-z")
    if status.returncode != 0 or listed.returncode != 0 or status.stdout.strip():
        return True
    submodules = [root / x.split("\t", 1)[1] for x in listed.stdout.split("\0") if x.startswith("160000 ")]
    return any(os.path.lexists(sub / ".git") and _git_is_dirty(sub) for sub in submodules)


def _expand(project: Path, art: Art) -> list[tuple[str, Path]]:
    """(relative path, absolute path) for each existing match of an artifact."""
    if "*" not in art.path:
        path = project / art.path
        return [(art.path, path)] if path.exists() else []
    parent_rel, _, pattern = art.path.rpartition("/")
    parent = project / parent_rel if parent_rel else project
    try:
        names = sorted(e.name for e in os.scandir(parent))
    except OSError:
        return []
    return [(f"{parent_rel}/{n}" if parent_rel else n, parent / n) for n in names if fnmatch.fnmatch(n, pattern)]


def _proof(path: Path, art: Art) -> str | None:
    """Why this path is safe to call generated, or None when it isn't proven."""
    if art.proof and not (path / art.proof).is_file():
        return None
    if art.generic or path.name in GENERIC_NAMES:
        if c.git_check_ignore(path):
            return "git ignores it"
        if c.has_cachedir_tag(path):
            return "it carries a CACHEDIR.TAG (the tool that made it marked it as a cache)"
        return None
    if art.proof:
        return f"it holds {art.proof}"
    return "its name and place match what this ecosystem's tools create"


def _project_candidates(project: Path, eco: str, artifacts: list[str | Art], regen: str, stale_days: int) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    arts = [a if isinstance(a, Art) else Art(a) for a in artifacts]
    found = [(art, rel, path) for art in arts for rel, path in _expand(project, art)]
    found.sort(key=lambda f: f[1].count("/"))  # outer folders first, so nested ones can be dropped
    skip_names = {path.name for _, _, path in found}
    activity = c.newest_mtime(project, skip_names=skip_names)
    age = c.days_since(activity)
    git_active = _git_is_active(project)
    path_hash = hashlib.sha1(str(project).encode()).hexdigest()[:8]
    offered: list[Path] = []
    for art, rel, path in found:
        if any(o in path.parents for o in offered):
            continue
        if c.git_tracks_anything_under(path):
            continue
        proof = _proof(path, art)
        if proof is None:
            continue
        if not art.always:
            if age is not None and age < stale_days:
                continue
            if git_active:
                continue
        size = c.directory_size(path)
        if size < art.min_bytes:
            continue
        offered.append(path)
        if art.always:
            reason = f"Pure output ({c.gibibytes(size)} GiB); offered even while the project is in use"
        else:
            reason = f"Unchanged for {age} day(s)" if age is not None else "Age could not be determined"
        rel_id = rel.replace("/", "-")
        # project.name alone collides across projects that share a basename
        # (every Flutter/RN project has an "android" folder, say) — a short
        # hash of the full path keeps ids both readable and unique.
        out.append(c.make_candidate(
            id=f"project:{eco}:{project.name}-{path_hash}:{rel_id}",
            category=f"{eco} project artifacts", ecosystem=eco,
            label=f"{project.name}/{rel}", path=path, risk=art.risk,
            action=c.ACTION_TRASH,
            reason=reason,
            evidence=[
                f"Project: {project}",
                f"Last activity in the project: {age} day(s) ago" if age is not None else "Activity unknown",
                f"Safe to call generated because {proof}",
            ],
            regeneration_cost=art.note or regen,
            bytes_override=size,
        ))
    return out
