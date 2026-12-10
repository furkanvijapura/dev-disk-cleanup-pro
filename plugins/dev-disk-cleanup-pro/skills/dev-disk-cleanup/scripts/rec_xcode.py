"""Xcode / iOS toolchain recognizers: DerivedData, DeviceSupport, simulator
runtimes and devices, XCTestDevices, SwiftPM/CocoaPods/Carthage caches,
CoreSimulator caches and logs, orphaned archives."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import _core as c

XCODEBUILD_BLOCKERS = [r"\bxcodebuild\b", r"Xcode\.app/Contents/MacOS/Xcode$", r"Simulator\.app/Contents/MacOS/Simulator$", r"\bxctest\b"]

SIMULATOR_BLOCKERS = [r"Simulator\.app/Contents/MacOS/Simulator$"]

SKIP_DD = {"ModuleCache.noindex", "SDKStatCaches.noindex", "SymbolCache.noindex", "CompilationCache.noindex"}

# DerivedData for a project that still exists is offered once Xcode hasn't used it for this long.
STALE_DERIVED_DAYS = 14


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    dd = home / "Library/Developer/Xcode/DerivedData"
    if dd.is_dir():
        out += _derived_data(dd)
    for platform in ("iOS", "watchOS", "tvOS", "visionOS", "xrOS"):
        folder = home / f"Library/Developer/Xcode/{platform} DeviceSupport"
        if folder.is_dir():
            out += _device_support(folder, platform)
    out += _simulator_runtimes()
    out += _simulator_devices()
    xctd = home / "Library/Developer/XCTestDevices"
    if xctd.is_dir():
        out += _xctest_devices(xctd)
    swiftpm = home / "Library/Caches/org.swift.swiftpm"
    if swiftpm.is_dir():
        out.append(c.make_candidate(
            id="xcode:swiftpm-cache", category="SwiftPM cache", ecosystem="xcode",
            label="Swift Package Manager download cache", path=swiftpm, risk=c.EXPENSIVE,
            action=c.ACTION_TRASH, reason="Clones and binary artifacts SwiftPM re-fetches on demand.",
            evidence=["swift package resolve re-downloads what each project needs"],
            regeneration_cost="Network time on the next `swift package resolve` / Xcode package resolution.",
            blocking_patterns=XCODEBUILD_BLOCKERS,
        ))
    carthage = home / "Library/Caches/org.carthage.CarthageKit"
    if carthage.is_dir():
        out.append(c.make_candidate(
            id="xcode:carthage-cache", category="Carthage cache", ecosystem="xcode",
            label="Carthage bare repos and prebuilt binaries", path=carthage, risk=c.EXPENSIVE,
            action=c.ACTION_TRASH, reason="Carthage's own docs say this folder can be safely deleted.",
            evidence=["carthage bootstrap re-fetches and rebuilds"],
            regeneration_cost="Full `carthage bootstrap` re-run.",
        ))
    cocoapods = home / "Library/Caches/CocoaPods"
    if cocoapods.is_dir():
        out.append(c.make_candidate(
            id="xcode:cocoapods-cache", category="CocoaPods download cache", ecosystem="xcode",
            label="CocoaPods pod download cache", path=cocoapods, risk=c.EXPENSIVE,
            action=c.ACTION_TRASH, reason="Pods are re-downloaded on the next `pod install`.",
            evidence=["`pod cache clean --all` is the supported equivalent"],
            regeneration_cost="Re-download on next `pod install` across every project.",
        ))
    coresim_cache = home / "Library/Developer/CoreSimulator/Caches"
    if coresim_cache.is_dir():
        out.append(c.make_candidate(
            id="xcode:coresimulator-caches", category="CoreSimulator caches", ecosystem="xcode",
            label="Per-runtime dyld shared caches", path=coresim_cache, risk=c.REGENERABLE,
            action=c.ACTION_TRASH, reason="Rebuilt automatically the next time a simulator boots.",
            evidence=["Caches whose runtime build no longer matches an installed one are pure leftovers"],
            regeneration_cost="Slower first boot of each simulator afterward.",
            blocking_patterns=XCODEBUILD_BLOCKERS,
        ))
    coresim_logs = home / "Library/Logs/CoreSimulator"
    if coresim_logs.is_dir():
        service_log = coresim_logs / "CoreSimulator.log"
        out.append(c.make_candidate(
            id="xcode:coresimulator-logs", category="CoreSimulator logs", ecosystem="xcode",
            label="Simulator service and per-device logs", path=coresim_logs, risk=c.REGENERABLE,
            action=c.ACTION_TRASH, reason="Past logs from the simulator service and each simulator device; new ones are written as simulators run.",
            evidence=[
                "CoreSimulatorService keeps CoreSimulator.log open even with every simulator shut down. "
                "When that is the only open file, it stays in place and everything else moves.",
            ],
            regeneration_cost="None. Only old simulator logs are lost.",
            keep_if_open=[service_log],
            blocking_patterns=SIMULATOR_BLOCKERS,
        ))
    out += _archives(home)
    return out


def _derived_data(dd: Path) -> list[c.Candidate]:
    out = []
    for entry in sorted(dd.iterdir()):
        if not entry.is_dir() or entry.name in SKIP_DD:
            continue
        info = entry / "info.plist"
        plist = c.read_plist(info) if info.exists() else None
        workspace = (plist or {}).get("WorkspacePath")
        if workspace and Path(workspace).exists():
            out.append(_derived_stale(entry, plist, workspace))
            continue
        age = c.days_since(c.newest_mtime(entry))
        if workspace:
            out.append(c.make_candidate(
                id=f"xcode:derived-missing:{entry.name}", category="Orphaned DerivedData", ecosystem="xcode",
                label=f"DerivedData for missing workspace", path=entry, risk=c.REGENERABLE,
                action=c.ACTION_TRASH, reason="The recorded workspace no longer exists on disk.",
                evidence=[f"Recorded workspace: {workspace}", f"Unchanged for {age} days" if age is not None else "Age unknown"],
                regeneration_cost="Rebuild and package resolution if the project returns.",
                blocking_patterns=XCODEBUILD_BLOCKERS,
            ))
        elif not info.exists():
            out.append(c.make_candidate(
                id=f"xcode:derived-nometa:{entry.name}", category="Orphaned DerivedData", ecosystem="xcode",
                label="DerivedData with no workspace metadata", path=entry, risk=c.REGENERABLE,
                action=c.ACTION_TRASH, reason="No info.plist; likely a package-only cache from a dropped project.",
                evidence=[f"Unchanged for {age} days" if age is not None else "Age unknown"],
                regeneration_cost="Dependencies resolved or downloaded again.",
                blocking_patterns=XCODEBUILD_BLOCKERS,
            ))
    return out


def _derived_stale(entry: Path, plist: dict[str, Any], workspace: str) -> c.Candidate:
    """DerivedData for a workspace that still exists: offered once Xcode hasn't
    used it for STALE_DERIVED_DAYS, otherwise shown as report-only."""
    last_accessed = plist.get("LastAccessedDate")
    accessed_ts = c.parse_iso_timestamp(last_accessed)
    if accessed_ts is not None:
        age = c.days_since(accessed_ts)
        age_source = f"Xcode last used it: {last_accessed} (LastAccessedDate in info.plist)"
    else:
        age = c.days_since(c.newest_mtime(entry))
        age_source = "No LastAccessedDate in info.plist; age comes from the newest file in the folder"
    evidence = [f"Recorded workspace: {workspace}", age_source]
    common = dict(
        id=f"xcode:derived-stale:{entry.name}", ecosystem="xcode",
        label=f"DerivedData for {Path(workspace).name} in {Path(workspace).parent}", path=entry,
        regeneration_cost="One full rebuild, plus indexing and package resolution, the next time the project is opened.",
    )
    if age is not None and age >= STALE_DERIVED_DAYS:
        return c.make_candidate(
            **common, category="Stale DerivedData", risk=c.REGENERABLE, action=c.ACTION_TRASH,
            reason=f"Workspace still exists but its build data is unchanged for {age} days.",
            evidence=evidence, blocking_patterns=XCODEBUILD_BLOCKERS,
        )
    when = f"{age} days ago" if age is not None else "at an unknown time"
    return c.make_candidate(
        **common, category="Recent DerivedData", risk=c.PRESERVE, action=c.ACTION_REPORT_ONLY,
        reason=f"Workspace still exists and Xcode used this build data {when}; "
               f"offered only after {STALE_DERIVED_DAYS} days unused.",
        evidence=evidence,
    )


_MODEL_PREFIX_RE = re.compile(r"^(\S+)\s+(.+)$")


def _device_support(folder: Path, platform: str) -> list[c.Candidate]:
    entries = []
    for d in folder.iterdir():
        if not d.is_dir():
            continue
        m = _MODEL_PREFIX_RE.match(d.name)
        if not m:
            continue
        entries.append((d, m.group(1), m.group(2)))  # path, model, "version (build)"
    if not entries:
        return []
    newest = c.newest_per_group(entries, key=lambda e: e[2], group=lambda e: e[1])
    out = []
    for d, model, version in entries:
        if newest.get(model) == (d, model, version):
            continue
        keep = newest[model][2] if model in newest else "?"
        out.append(c.make_candidate(
            id=f"device-support:{platform}:{d.name}", category=f"{platform} DeviceSupport", ecosystem="xcode",
            label=f"{platform} symbols: {d.name}", path=d, risk=c.DESTRUCTIVE,
            action=c.ACTION_TRASH,
            reason=f"Older than the newest {model} symbol set ({keep}).",
            evidence=[f"Newest sibling for {model}: {keep}", "Symbols for retired OS builds may be unrecoverable once removed."],
            regeneration_cost="Reconnecting a device on this exact OS build regenerates it; retired builds may not be downloadable again.",
            blocking_patterns=XCODEBUILD_BLOCKERS,
        ))
    return out


def _simctl_json(args: list[str]) -> Any:
    """Parsed JSON from `xcrun simctl <args>`, or None when xcrun is missing, simctl
    fails or times out (CoreSimulatorService can take over a minute to start on a
    cold machine), or the output isn't JSON. Never raises, so a slow simctl can't
    knock out the rest of the Xcode scan."""
    try:
        proc = c.run(["xcrun", "simctl", *args])
    except (OSError, subprocess.SubprocessError):
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None


def _simulator_runtimes() -> list[c.Candidate]:
    runtimes = _simctl_json(["runtime", "list", "-j"])
    device_list = _simctl_json(["list", "devices", "-j"])
    if not runtimes or not isinstance(device_list, dict):
        return []  # without the device list we can't tell which runtimes are in use, so offer none
    runtime_has_devices = {key for key, devs in device_list.get("devices", {}).items() if devs}

    items = runtimes if isinstance(runtimes, list) else list(runtimes.values())
    by_platform: dict[str, list[dict]] = {}
    for rt in items:
        platform = rt.get("platformIdentifier", rt.get("platform", "unknown"))
        by_platform.setdefault(platform, []).append(rt)

    out = []
    for platform, rts in by_platform.items():
        newest = c.newest_per_group(rts, key=lambda r: r.get("version", "0"), group=lambda r: platform)
        best = newest.get(platform)
        for rt in rts:
            if rt is best or not rt.get("deletable"):
                continue
            build = rt.get("build") or rt.get("buildversion")  # current simctl says "build"
            runtime_id = rt.get("runtimeIdentifier") or rt.get("identifier") or build
            key_for_devices = next((k for k in runtime_has_devices if runtime_id and runtime_id in k), None)
            if key_for_devices:
                continue  # devices exist on this runtime: never a candidate
            out.append(c.make_candidate(
                id=f"runtime-stale:{runtime_id}", category="Stale simulator runtime", ecosystem="xcode",
                label=f"{_platform_name(platform)} {rt.get('version')} simulator runtime ({build})", path=None,
                identifier=runtime_id, risk=c.IRREVERSIBLE, action=c.ACTION_SIMCTL_RUNTIME_DELETE,
                reason="No simulators use it and a newer runtime is installed on this platform.",
                evidence=[
                    f"Version: {rt.get('version')} ({build})",
                    f"Superseded by {best.get('version') if best else '?'}",
                    "No devices found on this runtime.",
                ],
                regeneration_cost="Several GB re-download the next time this exact OS version is needed.",
                blocking_patterns=XCODEBUILD_BLOCKERS,
                bytes_override=_runtime_size(rt),  # no folder to measure; simctl reports the image size
            ))
    return out


PLATFORM_NAMES = {
    "com.apple.platform.iphonesimulator": "iOS",
    "com.apple.platform.appletvsimulator": "tvOS",
    "com.apple.platform.watchsimulator": "watchOS",
    "com.apple.platform.xrsimulator": "visionOS",
}


def _platform_name(platform: str) -> str:
    return PLATFORM_NAMES.get(platform, platform)


def _runtime_size(rt: dict[str, Any]) -> int:
    try:
        return max(0, int(rt.get("sizeBytes") or 0))
    except (TypeError, ValueError):
        return 0


def _simulator_devices() -> list[c.Candidate]:
    device_list = _simctl_json(["list", "devices", "-j"])
    if not isinstance(device_list, dict):
        return []
    devices = device_list.get("devices", {})
    out = []
    for runtime_key, devs in devices.items():
        for dev in devs:
            if dev.get("isAvailable", True):
                continue
            udid = dev.get("udid")
            out.append(c.make_candidate(
                id=f"device-unavailable:{udid}", category="Unavailable simulator device", ecosystem="xcode",
                label=f"{dev.get('name')} ({runtime_key})", path=None, identifier=udid,
                risk=c.DESTRUCTIVE, action=c.ACTION_SIMCTL_DEVICE_DELETE,
                reason="Its runtime is uninstalled or incompatible; it can never boot.",
                evidence=[dev.get("availabilityError", "not available")],
                regeneration_cost="A fresh device of this kind can be created again, but its installed apps and app data are gone.",
            ))
    return out


def _xctest_devices(folder: Path) -> list[c.Candidate]:
    out = []
    for entry in folder.iterdir():
        if entry.is_dir():
            out.append(c.make_candidate(
                id=f"xctest-device:{entry.name}", category="XCTest device clone", ecosystem="xcode",
                label=f"Cloned simulator from a test run: {entry.name}", path=entry, risk=c.REGENERABLE,
                action=c.ACTION_TRASH, reason="XCTest clones a simulator per parallelized test run; these are leftovers.",
                evidence=["Recreated automatically on the next test run"],
                regeneration_cost="Re-cloned on the next test run.",
                blocking_patterns=XCODEBUILD_BLOCKERS,
            ))
    return out


def _archives(home: Path) -> list[c.Candidate]:
    archives_root = home / "Library/Developer/Xcode/Archives"
    if not archives_root.is_dir():
        return []
    entries: list[tuple[Path, dict]] = []
    for day_dir in archives_root.iterdir():
        if not day_dir.is_dir():
            continue
        for arc in day_dir.iterdir():
            if arc.suffix != ".xcarchive":
                continue
            plist = c.read_plist(arc / "Info.plist")
            if plist:
                entries.append((arc, plist))
    out = []
    by_app: dict[str, list[tuple[Path, dict]]] = {}
    for arc, plist in entries:
        props = plist.get("ApplicationProperties", {})
        app_id = props.get("CFBundleIdentifier", arc.name)
        by_app.setdefault(app_id, []).append((arc, plist))
    for app_id, group in by_app.items():
        group_sorted = sorted(group, key=lambda ap: c.parse_version(ap[1].get("ApplicationProperties", {}).get("CFBundleVersion", "0")))
        newest = group_sorted[-1][0] if group_sorted else None
        for arc, plist in group:
            distributions = plist.get("Distributions")
            if distributions:
                continue  # distributed: always preserve, report-only
            if arc == newest:
                continue  # may be pending distribution
            out.append(c.make_candidate(
                id=f"archive-orphan:{arc.parent.name}:{arc.name}", category="Orphan archive", ecosystem="xcode",
                label=f"{app_id} archive never distributed", path=arc, risk=c.DESTRUCTIVE,
                action=c.ACTION_TRASH, reason="Never uploaded or exported, and a newer archive of the same app exists.",
                evidence=["No Distributions record in Info.plist", f"Newer archive exists for {app_id}"],
                regeneration_cost="Not rebuildable: this exact build's dSYMs are gone, but nothing was ever shipped from it.",
            ))
    return out
