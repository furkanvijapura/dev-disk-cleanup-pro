"""Editor caches. Settings, keybindings, snippets, extensions and
workspaceStorage (which can hold an AI extension's chat history) are never
candidates here — only the parts every vendor documents as disposable."""

from __future__ import annotations

from pathlib import Path

import _core as c

CODE_LIKE = {
    "Code": "VS Code",
    "Cursor": "Cursor",
    "Windsurf": "Windsurf",
}


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    support = home / "Library/Application Support"
    for dir_name, product in CODE_LIKE.items():
        base = support / dir_name
        if not base.is_dir():
            continue
        for sub, label, risk, regen in (
            ("Cache", "cache", c.REGENERABLE, "Rebuilt as the app runs."),
            ("CachedData", "cached data", c.REGENERABLE, "Rebuilt as the app runs."),
            ("CachedExtensionVSIXs", "downloaded extension installers", c.REGENERABLE, "Re-downloaded only if an extension is reinstalled."),
            ("GPUCache", "GPU cache", c.REGENERABLE, "Rebuilt as the app runs."),
            ("logs", "logs", c.REGENERABLE, "Regrows."),
        ):
            p = base / sub
            if p.is_dir():
                out.append(c.make_candidate(
                    id=f"editor:{dir_name}-{sub}", category=f"{product} cache", ecosystem="editors",
                    label=f"{product} {label}", path=p, risk=risk, action=c.ACTION_TRASH,
                    reason=f"{product} rebuilds this on its own; quit the app first.",
                    evidence=[], regeneration_cost=regen,
                    blocking_patterns=[rf"{dir_name}\.app/Contents/MacOS/{dir_name}$", rf"Code Helper"],
                ))
        # workspaceStorage entries for workspaces that no longer exist on disk
        ws_storage = base / "User/workspaceStorage"
        if ws_storage.is_dir():
            for entry in ws_storage.iterdir():
                meta = entry / "workspace.json"
                if not meta.exists():
                    continue
                try:
                    import json
                    folder = json.loads(meta.read_text(errors="ignore")).get("folder", "")
                except (OSError, ValueError):
                    continue
                target = folder.replace("file://", "")
                if target and not Path(target).exists():
                    out.append(c.make_candidate(
                        id=f"editor:{dir_name}-workspacestorage-{entry.name}", category=f"{product} cache",
                        ecosystem="editors", label=f"{product} workspace state for a missing folder",
                        path=entry, risk=c.DESTRUCTIVE, action=c.ACTION_TRASH,
                        reason="The workspace folder this state belongs to no longer exists on disk.",
                        evidence=[f"Recorded folder: {target}",
                                  "This can include an AI extension's chat history for that workspace"],
                        regeneration_cost="Lost if the folder returns: per-workspace settings and any extension chat history for it.",
                    ))

    jetbrains_caches = home / "Library/Caches/JetBrains"
    jetbrains_logs = home / "Library/Logs/JetBrains"
    jetbrains_support = home / "Library/Application Support/JetBrains"
    versions: dict[str, dict[str, Path]] = {}
    for base, kind in ((jetbrains_caches, "caches"), (jetbrains_logs, "logs"), (jetbrains_support, "support")):
        if not base.is_dir():
            continue
        for entry in base.iterdir():
            versions.setdefault(entry.name, {})[kind] = entry
    if versions:
        newest = max(versions, key=c.parse_version)
        for name, kinds in versions.items():
            for kind, risk_label in (("caches", "cache/index"), ("logs", "logs")):
                if kind in kinds:
                    out.append(c.make_candidate(
                        id=f"jetbrains:{kind}:{name}", category="JetBrains", ecosystem="editors",
                        label=f"{name} {risk_label}", path=kinds[kind], risk=c.REGENERABLE,
                        action=c.ACTION_TRASH,
                        reason="Current version re-indexes on next launch." if name == newest else f"Superseded by {newest}.",
                        evidence=[], regeneration_cost="Re-index on next launch (minutes, IDE sluggish meanwhile).",
                    ))
            if "support" in kinds and name != newest:
                out.append(c.make_candidate(
                    id=f"jetbrains:support:{name}", category="JetBrains", ecosystem="editors",
                    label=f"Old {name} settings/plugins", path=kinds["support"], risk=c.DESTRUCTIVE,
                    action=c.ACTION_TRASH,
                    reason=f"Superseded by {newest}; JetBrains docs say old versions' config is never auto-removed.",
                    evidence=[], regeneration_cost="Only needed to go back to that old IDE version.",
                ))
    return out
