"""Android / Gradle / Kotlin toolchain recognizers: NDKs, system images,
AVDs, the emulator package, Gradle's own caches, Android Studio, Kotlin/Native."""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any

import _core as c

GRADLE_BLOCKERS = [r"GradleDaemon", r"KotlinCompileDaemon", r"gradle-launcher", r"\baapt2\b"]
STUDIO_BLOCKERS = [r"Android Studio\.app/Contents/MacOS/studio$"]
EMULATOR_BLOCKERS = [r"qemu-system-"]

NDK_PIN_PATTERN = re.compile(r"ndkVersion\s*[=\s(]*[\"'](\d+\.\d+\.\d+)[\"']")
NDK_VARIABLE_PATTERN = re.compile(r"ndkVersion\s+rootProject|ndkVersion\s*=?\s*\w+\.ndkVersion")
WRAPPER_VERSION_PATTERN = re.compile(r"gradle-([\d.]+)-(?:bin|all)\.zip")


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    sdk, sdk_evidence = _discover_sdk(home, scan_roots)
    pins = _collect_project_pins(scan_roots)
    have_scan_roots = bool(scan_roots)

    out: list[c.Candidate] = []
    if sdk:
        out += _inspect_ndks(sdk, pins, have_scan_roots)
    avds = _list_avds(home)
    out += _inspect_avds(avds)
    if sdk:
        out += _inspect_system_images(sdk, avds)
        out += _inspect_emulator(sdk, avds)
        out += _inspect_sdk_versioned_packages(sdk)
    out += _inspect_gradle(home, pins, have_scan_roots)
    out += _inspect_android_studio(home)
    out += _inspect_konan(home)
    android_home = home / ".android"
    for name, label in (("cache", "SDK manager cache"), ("build-cache", "Old AGP build cache")):
        p = android_home / name
        if p.is_dir():
            out.append(c.make_candidate(
                id=f"android:home-{name}", category="Android home cache", ecosystem="android",
                label=label, path=p, risk=c.REGENERABLE, action=c.ACTION_TRASH,
                reason="Scratch space for the SDK manager / old Android Gradle Plugin cache.",
                evidence=["Not referenced once cleared"],
                regeneration_cost="Recreated on demand.",
                blocking_patterns=GRADLE_BLOCKERS,
            ))
    return out


def _discover_sdk(home: Path, scan_roots: list[Path]) -> tuple[Path | None, list[str]]:
    for var in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
        value = os.environ.get(var)
        if value and Path(value).is_dir():
            return Path(value), [f"${var}"]
    default = home / "Library/Android/sdk"
    if default.is_dir():
        return default, ["default macOS location"]
    for root in scan_roots:
        for lp in root.rglob("local.properties"):
            try:
                for line in lp.read_text(errors="ignore").splitlines():
                    if line.startswith("sdk.dir="):
                        candidate = Path(line.split("=", 1)[1].strip())
                        if candidate.is_dir():
                            return candidate, [f"local.properties at {lp}"]
            except OSError:
                continue
    return None, []


def _iter_project_files(root: Path, names: set[str], max_depth: int = 6):
    def walk(d: Path, depth: int):
        if depth < 0:
            return
        try:
            entries = list(os.scandir(d))
        except OSError:
            return
        for e in entries:
            if e.name in names and e.is_file():
                yield Path(e.path)
            elif e.is_dir(follow_symlinks=False) and e.name not in c.SKIP_DESCEND_NAMES and not e.name.startswith("."):
                yield from walk(Path(e.path), depth - 1)
    yield from walk(root, max_depth)


def _collect_project_pins(scan_roots: list[Path]) -> dict[str, Any]:
    ndk_versions: set[str] = set()
    ndk_variable_seen = False
    wrapper_versions: set[str] = set()
    for root in scan_roots:
        for f in _iter_project_files(root, {"build.gradle", "build.gradle.kts"}):
            try:
                text = f.read_text(errors="ignore")
            except OSError:
                continue
            for m in NDK_PIN_PATTERN.finditer(text):
                ndk_versions.add(m.group(1))
            if NDK_VARIABLE_PATTERN.search(text):
                ndk_variable_seen = True
        for f in _iter_project_files(root, {"gradle-wrapper.properties"}):
            try:
                text = f.read_text(errors="ignore")
            except OSError:
                continue
            m = WRAPPER_VERSION_PATTERN.search(text)
            if m:
                wrapper_versions.add(m.group(1))
    return {"ndk_versions": ndk_versions, "ndk_variable_seen": ndk_variable_seen, "wrapper_versions": wrapper_versions}


def _inspect_ndks(sdk: Path, pins: dict[str, Any], have_scan_roots: bool) -> list[c.Candidate]:
    ndk_root = sdk / "ndk"
    if not ndk_root.is_dir():
        return []
    out = []
    for entry in ndk_root.iterdir():
        if not entry.is_dir():
            continue
        pinned_by = [f for f in pins["ndk_versions"] if f == entry.name]
        if pinned_by or pins["ndk_variable_seen"] or not have_scan_roots:
            reason = "Pinned by a scanned project." if pinned_by else (
                "A project pins ndkVersion via a variable (e.g. React Native's own default); "
                "protecting every installed NDK rather than guessing which one that resolves to."
                if pins["ndk_variable_seen"] else "No scan roots were given; preserving all NDKs conservatively.")
            out.append(c.make_candidate(
                id=f"ndk:{entry.name}", category="NDK", ecosystem="android", label=f"NDK {entry.name}",
                path=entry, risk=c.PRESERVE, action=c.ACTION_REPORT_ONLY, reason=reason,
                evidence=[reason], regeneration_cost="n/a — protected",
            ))
        else:
            out.append(c.make_candidate(
                id=f"ndk:{entry.name}", category="NDK", ecosystem="android", label=f"NDK {entry.name}",
                path=entry, risk=c.DESTRUCTIVE, action=c.ACTION_TRASH,
                reason="No scanned project pins this NDK version.",
                evidence=[f"Scanned {len(pins['ndk_versions'])} distinct pinned version(s) across all projects"],
                regeneration_cost="Several GB re-download via Android Studio SDK Manager or sdkmanager.",
            ))
    return out


def _list_avds(home: Path) -> list[dict[str, Any]]:
    avd_home = Path(os.environ.get("ANDROID_AVD_HOME", str(home / ".android/avd")))
    if not avd_home.is_dir():
        return []
    out = []
    for ini in avd_home.glob("*.ini"):
        name = ini.stem
        avd_dir = avd_home / f"{name}.avd"
        out.append({"name": name, "ini": ini, "dir": avd_dir if avd_dir.is_dir() else None})
    return out


def _inspect_avds(avds: list[dict[str, Any]]) -> list[c.Candidate]:
    out = []
    for avd in avds:
        if not avd["dir"]:
            continue
        age = c.days_since(c.newest_mtime(avd["dir"]))
        if age is not None and age < 90:
            continue
        out.append(c.make_candidate(
            id=f"avd:{avd['name']}", category="AVD", ecosystem="android", label=f"AVD {avd['name']}",
            path=avd["dir"], risk=c.DESTRUCTIVE, action=c.ACTION_TRASH,
            reason=f"Unchanged for {age} day(s)." if age is not None else "Age unknown.",
            evidence=["Removing this AVD deletes every app and all app data installed inside that emulator."],
            regeneration_cost="A fresh AVD of the same device/API can be created again, with none of its data.",
            sidecar_paths=[avd["ini"]],
            blocking_patterns=EMULATOR_BLOCKERS,
        ))
    return out


def _inspect_system_images(sdk: Path, avds: list[dict[str, Any]]) -> list[c.Candidate]:
    images_root = sdk / "system-images"
    if not images_root.is_dir():
        return []
    in_use: set[str] = set()
    for avd in avds:
        if not avd["dir"]:
            continue
        cfg = avd["dir"] / "config.ini"
        if cfg.exists():
            try:
                for line in cfg.read_text(errors="ignore").splitlines():
                    if line.startswith("image.sysdir.1="):
                        in_use.add(line.split("=", 1)[1].strip().rstrip("/"))
            except OSError:
                continue
    out = []
    for api_dir in images_root.iterdir():
        if not api_dir.is_dir():
            continue
        for tag_dir in api_dir.iterdir():
            for abi_dir in tag_dir.iterdir() if tag_dir.is_dir() else []:
                rel = f"system-images/{api_dir.name}/{tag_dir.name}/{abi_dir.name}"
                if rel in in_use or not abi_dir.is_dir():
                    continue
                out.append(c.make_candidate(
                    id=f"system-image:{rel}", category="System image", ecosystem="android",
                    label=rel, path=abi_dir, risk=c.DESTRUCTIVE, action=c.ACTION_TRASH,
                    reason="No installed AVD uses this system image.",
                    evidence=[f"Checked against {len(avds)} AVD(s)"],
                    regeneration_cost="Re-download via SDK Manager if a new AVD needs it.",
                ))
    return out


def _inspect_emulator(sdk: Path, avds: list[dict[str, Any]]) -> list[c.Candidate]:
    emulator_dir = sdk / "emulator"
    if emulator_dir.is_dir() and not avds:
        return [c.make_candidate(
            id="emulator-package", category="Emulator package", ecosystem="android", label="Android Emulator",
            path=emulator_dir, risk=c.DESTRUCTIVE, action=c.ACTION_TRASH,
            reason="No AVDs exist to run it on.", evidence=["Zero AVDs found"],
            regeneration_cost="Re-download via SDK Manager.",
        )]
    return []


def _inspect_sdk_versioned_packages(sdk: Path) -> list[c.Candidate]:
    out = []
    for kind in ("build-tools", "platforms"):
        d = sdk / kind
        if not d.is_dir():
            continue
        versions = sorted((p.name for p in d.iterdir() if p.is_dir()), key=c.parse_version)
        if len(versions) <= 1:
            continue
        out.append(c.make_candidate(
            id=f"sdk-older:{kind}", category="SDK packages", ecosystem="android",
            label=f"Older {kind} ({', '.join(versions[:-1])})", path=None, bytes_override=0,
            risk=c.PRESERVE, action=c.ACTION_REPORT_ONLY,
            reason="compileSdk / buildToolsVersion pins across many projects can't be proven from a scan.",
            evidence=[f"Newest kept: {versions[-1]}"], regeneration_cost="n/a — review only",
        ))
    return out


def _studio_cache_dirs(home: Path) -> dict[str, dict[str, Path]]:
    bases = {
        "caches": home / "Library/Caches/Google",
        "logs": home / "Library/Logs/Google",
        "support": home / "Library/Application Support/Google",
    }
    versions: dict[str, dict[str, Path]] = {}
    for kind, base in bases.items():
        if not base.is_dir():
            continue
        for entry in base.iterdir():
            if entry.name.startswith("AndroidStudio"):
                versions.setdefault(entry.name, {})[kind] = entry
    return versions


def _inspect_android_studio(home: Path) -> list[c.Candidate]:
    versions = _studio_cache_dirs(home)
    if not versions:
        return []
    newest = max(versions, key=c.parse_version)
    out = []
    for name, kinds in versions.items():
        if "caches" in kinds:
            out.append(c.make_candidate(
                id=f"studio-cache:{name}", category="Android Studio", ecosystem="android",
                label=f"Studio index cache {name}", path=kinds["caches"], risk=c.REGENERABLE,
                action=c.ACTION_TRASH,
                reason="Current version's cache re-indexes on next launch." if name == newest else "Cache left behind by an older Studio version.",
                evidence=["Current version — re-indexing takes a few minutes." if name == newest else f"Superseded by {newest}."],
                regeneration_cost="Automatic re-index on next launch.",
                blocking_patterns=STUDIO_BLOCKERS,
            ))
        if "logs" in kinds:
            out.append(c.make_candidate(
                id=f"studio-logs:{name}", category="Android Studio", ecosystem="android",
                label=f"Studio logs {name}", path=kinds["logs"], risk=c.REGENERABLE, action=c.ACTION_TRASH,
                reason="Safe, small, regrows.", evidence=[], regeneration_cost="Regenerated as the IDE runs.",
                blocking_patterns=STUDIO_BLOCKERS,
            ))
        if "support" in kinds and name != newest:
            out.append(c.make_candidate(
                id=f"studio-support:{name}", category="Android Studio", ecosystem="android",
                label=f"Old Studio settings {name}", path=kinds["support"], risk=c.DESTRUCTIVE, action=c.ACTION_TRASH,
                reason="Settings/plugins of a superseded Studio version.",
                evidence=[f"Superseded by {newest}.", "Old settings are gone once Trash is emptied."],
                regeneration_cost="Only needed to re-import settings into an old Studio.",
                blocking_patterns=STUDIO_BLOCKERS,
            ))
    return out


def _inspect_konan(home: Path) -> list[c.Candidate]:
    konan = Path(os.environ.get("KONAN_DATA_DIR", str(home / ".konan")))
    if not konan.is_dir():
        return []
    return [c.make_candidate(
        id="konan", category="Kotlin/Native", ecosystem="android", label="Kotlin/Native compiler & klib cache",
        path=konan, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
        reason="Used by Kotlin Multiplatform builds with native targets.",
        evidence=["No official 'safe to delete' statement found; treated as a re-downloadable cache"],
        regeneration_cost="Large re-download on the next KMP build with native targets.",
        blocking_patterns=GRADLE_BLOCKERS,
    )]


def _inspect_gradle(home: Path, pins: dict[str, Any], have_scan_roots: bool) -> list[c.Candidate]:
    gradle_home = Path(os.environ.get("GRADLE_USER_HOME", str(home / ".gradle")))
    out = []
    caches = gradle_home / "caches"
    if caches.is_dir():
        breakdown = []
        for sub in sorted(caches.iterdir()):
            if sub.is_dir():
                breakdown.append(f"{sub.name}: {c.gibibytes(c.directory_size(sub))} GiB")
        age = c.days_since(c.newest_mtime(caches))
        out.append(c.make_candidate(
            id="gradle:caches", category="Gradle", ecosystem="android", label="Gradle dependency cache",
            path=caches, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
            reason="Downloaded dependencies and transforms; every project re-fetches on demand.",
            evidence=breakdown + ([f"Last used {age} day(s) ago."] if age is not None else []),
            regeneration_cost="Next build of each project re-downloads its dependencies (network + minutes).",
            blocking_patterns=GRADLE_BLOCKERS,
        ))
    daemon = gradle_home / "daemon"
    if daemon.is_dir():
        out.append(c.make_candidate(
            id="gradle:daemon-logs", category="Gradle", ecosystem="android", label="Gradle daemon logs",
            path=daemon, risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason="Per-version daemon logs; pure noise.", evidence=[], regeneration_cost="Regrows.",
            blocking_patterns=GRADLE_BLOCKERS,
        ))
    dists = gradle_home / "wrapper/dists"
    if dists.is_dir():
        referenced = pins["wrapper_versions"]
        for dist_dir in dists.iterdir():
            if not dist_dir.is_dir():
                continue
            m = WRAPPER_VERSION_PATTERN.match(dist_dir.name + ".zip") or re.match(r"gradle-([\d.]+)-(?:bin|all)", dist_dir.name)
            version = m.group(1) if m else None
            if version and (not have_scan_roots or version in referenced):
                continue
            out.append(c.make_candidate(
                id=f"gradle:wrapper:{dist_dir.name}", category="Gradle", ecosystem="android",
                label=f"Gradle wrapper {dist_dir.name}", path=dist_dir,
                risk=c.PRESERVE if not have_scan_roots else c.REGENERABLE,
                action=c.ACTION_REPORT_ONLY if not have_scan_roots else c.ACTION_TRASH,
                reason="No scanned project references this wrapper version." if have_scan_roots else "No scan roots given; preserving all wrapper versions.",
                evidence=[f"Referenced versions: {sorted(referenced)}"] if have_scan_roots else [],
                regeneration_cost="gradlew re-downloads automatically on next use.",
                blocking_patterns=GRADLE_BLOCKERS,
            ))
    return out
