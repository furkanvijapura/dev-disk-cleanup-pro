"""Docker/OrbStack/Colima and Homebrew. Volumes are never a candidate: they
are the one thing in this whole skill that can hold a database with no
backup, so they are always report-only, however large."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import _core as c


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    out += _docker(home)
    out += _homebrew(home)
    return out


def _docker(home: Path) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    docker_raw = home / "Library/Containers/com.docker.docker/Data/vms/0/data/Docker.raw"
    if docker_raw.exists():
        out.append(c.make_candidate(
            id="docker:vm-disk", category="Docker Desktop VM disk", ecosystem="containers",
            label="Docker.raw (the VM's virtual disk)", path=docker_raw, risk=c.PRESERVE,
            action=c.ACTION_REPORT_ONLY,
            reason="This file is sparse, so the size shown is what it really uses on disk; it should never be deleted or moved directly.",
            evidence=["Reclaim space by pruning images/containers inside Docker, not by touching this file."],
            regeneration_cost="n/a — never touched directly",
            bytes_override=c.allocated_bytes(docker_raw.stat()) if docker_raw.exists() else 0,
        ))
    if not shutil.which("docker"):
        return out
    df = c.run(["docker", "system", "df", "--format", "{{json .}}"], timeout=30)
    if df.returncode != 0:
        return out  # daemon not running; nothing more we can safely report
    out.append(c.make_candidate(
        id="docker:prune-safe", category="Docker reclaimable", ecosystem="containers",
        label="Dangling images, stopped containers, unused networks, build cache", path=None,
        risk=c.REGENERABLE, action=c.ACTION_COMMAND,
        reason="`docker system prune` only removes resources already unreferenced by anything running.",
        evidence=[df.stdout.strip()[:800]],
        regeneration_cost="Pull or rebuild on next use.",
        command=["docker", "system", "prune", "-f"],
    ))
    out.append(c.make_candidate(
        id="docker:prune-all-images", category="Docker reclaimable", ecosystem="containers",
        label="Every image not backing a running container", path=None,
        risk=c.EXPENSIVE, action=c.ACTION_COMMAND,
        reason="Wider than the safe prune: removes any image without a container, even one you plan to reuse.",
        evidence=[], regeneration_cost="Re-pull or rebuild each image again.",
        command=["docker", "image", "prune", "-a", "-f"],
    ))
    volumes = c.run(["docker", "volume", "ls", "--format", "{{json .}}"], timeout=20)
    vol_lines = [l for l in volumes.stdout.splitlines() if l.strip()]
    if vol_lines:
        out.append(c.make_candidate(
            id="docker:volumes", category="Docker volumes", ecosystem="containers",
            label=f"{len(vol_lines)} Docker volume(s)", path=None, risk=c.PRESERVE,
            action=c.ACTION_REPORT_ONLY,
            reason="Volumes can hold database state with no other backup. Never swept; review and remove by name yourself if truly unused.",
            evidence=[l[:200] for l in vol_lines[:20]], regeneration_cost="n/a — potential data loss",
            bytes_override=0,
        ))
    return out


def _homebrew(home: Path) -> list[c.Candidate]:
    if not shutil.which("brew"):
        return []
    return [c.make_candidate(
        id="homebrew:cleanup-prune-all", category="Homebrew", ecosystem="system",
        label="Old Cellar versions, all cached downloads, old logs", path=None,
        risk=c.REGENERABLE, action=c.ACTION_COMMAND,
        reason="`brew cleanup --prune=all -s` removes every superseded version and cached download, not just the 120-day default.",
        evidence=["No rollback to the previous formula version after this runs"],
        regeneration_cost="Re-download/reinstall if an old version is needed again.",
        command=["brew", "cleanup", "--prune=all", "-s"],
    )]
