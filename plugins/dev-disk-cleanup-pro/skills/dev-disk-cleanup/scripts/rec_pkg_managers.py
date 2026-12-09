"""Package-manager and toolchain global caches: JS/web, Python and Conda,
Ruby/PHP/Scala, Rust, Go, JVM, infra tools (Terraform, Minikube), and
browser-automation binaries. Project-level
artifacts live in rec_project_artifacts; this module is everything that is
shared across every project rather than sitting inside one."""

from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

import _core as c

NODE_BLOCKERS = [r"\bnode\b.*(metro|next|vite|webpack|tsserver)", r"\bnpm\b", r"\byarn\b", r"\bpnpm\b"]


class Simple:
    """A declarative global-cache entry processed by `_simple_caches()`."""

    def __init__(self, id_, category, ecosystem, label, path, risk, reason, regen, *,
                 command=None, blockers=None):
        self.id, self.category, self.ecosystem, self.label = id_, category, ecosystem, label
        self.path, self.risk, self.reason, self.regen = path, risk, reason, regen
        self.command, self.blockers = command, blockers


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    out += _simple_caches(home)
    out += _node_version_managers(home, scan_roots)
    out += _pnpm_store(home)
    out += _yarn_berry_projects(scan_roots)
    out += _browser_automation(home)
    out += _rust(home, scan_roots)
    out += _go(home)
    out += _jvm(home)
    out += _conda(home)
    return out


def _entry(spec: Simple) -> c.Candidate | None:
    if not spec.path.exists():
        return None
    return c.make_candidate(
        id=spec.id, category=spec.category, ecosystem=spec.ecosystem, label=spec.label,
        path=spec.path, risk=spec.risk,
        action=c.ACTION_COMMAND if spec.command else c.ACTION_TRASH,
        reason=spec.reason, evidence=[], regeneration_cost=spec.regen,
        command=spec.command, blocking_patterns=spec.blockers,
    )


def _simple_caches(home: Path) -> list[c.Candidate]:
    caches = home / "Library/Caches"
    specs = [
        Simple("npm:cacache", "npm cache", "node", "npm content-addressable cache", home / ".npm/_cacache",
               c.EXPENSIVE, "Self-healing; every package re-fetches on demand.", "Network on next install.", blockers=NODE_BLOCKERS),
        Simple("npm:npx", "npm npx cache", "node", "npx install cache", home / ".npm/_npx",
               c.REGENERABLE, "Re-downloaded the next time that package is npx'd.", "One re-download per tool.", blockers=NODE_BLOCKERS),
        Simple("npm:logs", "npm logs", "node", "npm logs", home / ".npm/_logs",
               c.REGENERABLE, "Pure log noise.", "Regrows.", blockers=NODE_BLOCKERS),
        Simple("yarn:classic-cache", "Yarn classic cache", "node", "Yarn classic global cache", caches / "Yarn",
               c.EXPENSIVE, "Re-downloaded on next install.", "Network on next install.", blockers=NODE_BLOCKERS),
        Simple("bun:install-cache", "Bun cache", "node", "Bun global install cache", home / ".bun/install/cache",
               c.EXPENSIVE, "Re-downloaded on next install.", "Network on next install.", blockers=NODE_BLOCKERS),
        Simple("deno:cache", "Deno cache", "node", "Deno module cache", caches / "deno",
               c.EXPENSIVE, "Re-downloaded on next run.", "Network on next run.", blockers=NODE_BLOCKERS),
        Simple("corepack:cache", "Corepack cache", "node", "Corepack package-manager binaries", home / ".cache/node/corepack",
               c.EXPENSIVE, "Re-downloaded on next use; breaks offline packageManager pins until then.", "Network on next use."),
        Simple("node-gyp:cache", "node-gyp cache", "node", "node-gyp headers cache", caches / "node-gyp",
               c.REGENERABLE, "Re-downloaded on next native build.", "Network on next native module build."),

        Simple("playwright:cache", "Browser automation", "browser-automation", "Playwright browser binaries", caches / "ms-playwright",
               c.EXPENSIVE, "Re-downloaded by the next `npx playwright install`.", "Hundreds of MB per browser."),
        Simple("puppeteer:cache", "Browser automation", "browser-automation", "Puppeteer / Chrome for Testing cache", home / ".cache/puppeteer",
               c.EXPENSIVE, "Re-downloaded on next launch.", "~150-300 MB per build."),
        Simple("cypress:cache", "Browser automation", "browser-automation", "Cypress binaries", caches / "Cypress",
               c.EXPENSIVE, "Re-downloaded on next run.", "~500 MB+ per version.", blockers=[r"\bcypress\b"]),
        Simple("selenium:cache", "Browser automation", "browser-automation", "Selenium Manager drivers/browsers", home / ".cache/selenium",
               c.EXPENSIVE, "Re-downloaded on next run.", "Drivers + Chrome for Testing."),
        Simple("electron:cache", "Browser automation", "browser-automation", "Electron zip cache", caches / "electron",
               c.EXPENSIVE, "Re-downloaded by the next Electron install.", "~100 MB per version."),
        Simple("electron-builder:cache", "Browser automation", "browser-automation", "electron-builder tool cache", caches / "electron-builder",
               c.EXPENSIVE, "Re-downloaded by the next packaging run.", "Varies."),

        Simple("pip:cache", "Python cache", "python", "pip HTTP/wheel cache", caches / "pip",
               c.EXPENSIVE, "Re-downloaded and wheels rebuilt on next install.", "Network + wheel rebuild time."),
        Simple("uv:cache", "Python cache", "python", "uv cache", home / ".cache/uv",
               c.EXPENSIVE, "Docs: never safe to touch by hand; prefer `uv cache prune` first.", "Network on next install.",
               command=["uv", "cache", "prune"] if shutil.which("uv") else None),
        Simple("poetry:cache", "Python cache", "python", "Poetry cache (and default virtualenvs)", caches / "pypoetry",
               c.EXPENSIVE, "Also holds the default virtualenv location; deleting recreates envs on next use.", "Re-download plus env recreation."),
        Simple("pipenv:cache", "Python cache", "python", "Pipenv download cache", caches / "pipenv",
               c.EXPENSIVE, "Re-downloaded on the next `pipenv install`.", "Network on next install."),
        Simple("pdm:cache", "Python cache", "python", "PDM package cache", caches / "pdm",
               c.EXPENSIVE, "Re-downloaded on the next `pdm install`.", "Network on next install."),
        Simple("pre-commit:cache", "Python cache", "python", "pre-commit hook environments", home / ".cache/pre-commit",
               c.EXPENSIVE, "Each hook's environment is rebuilt the first time it runs again.", "Slow first commit in each repo afterwards."),

        Simple("composer:cache", "PHP cache", "php", "Composer download cache", caches / "composer",
               c.EXPENSIVE, "Re-downloaded on the next `composer install`.", "Network on next install."),
        Simple("composer:legacy-cache", "PHP cache", "php", "Composer download cache (old location)", home / ".composer/cache",
               c.EXPENSIVE, "Only the cache folder; auth.json and global packages next to it stay.", "Network on next install."),
        Simple("coursier:cache", "JVM build cache", "jvm", "Coursier cache (sbt, Metals, Scala CLI)", caches / "Coursier",
               c.EXPENSIVE, "Re-downloaded on the next build or editor import.", "Network on next build."),

        Simple("typescript:cache", "TypeScript cache", "node", "TypeScript editor type downloads", caches / "typescript",
               c.REGENERABLE, "Type definitions the editor fetched for plain JS files; fetched again on demand.", "A few seconds when the editor next opens a JS file."),
        Simple("pnpm:metadata-cache", "pnpm cache", "node", "pnpm package metadata cache", caches / "pnpm",
               c.REGENERABLE, "Package metadata only; the pnpm store itself is a separate item.", "Slightly slower next install."),
        Simple("prisma:engines", "Prisma engines", "node", "Prisma query and schema engines", home / ".cache/prisma",
               c.EXPENSIVE, "Downloaded again by the next `prisma generate`.", "Network on next generate."),

        Simple("terraform:plugin-cache", "Terraform cache", "infra", "Terraform provider plugin cache",
               Path(os.environ.get("TF_PLUGIN_CACHE_DIR", str(home / ".terraform.d/plugin-cache"))).expanduser(),
               c.EXPENSIVE, "Providers are downloaded again by the next `terraform init`.", "Network on next init; providers can be hundreds of MB each.",
               blockers=[r"\bterraform\b", r"\bterragrunt\b"]),
        Simple("minikube:cache", "Minikube cache", "infra", "Minikube downloads (ISO, preloaded images)", home / ".minikube/cache",
               c.EXPENSIVE, "Only the download cache; clusters in ~/.minikube/machines are not touched.", "Large re-download on the next `minikube start`.",
               blockers=[r"\bminikube\b"]),

        Simple("homebrew:cache", "Homebrew", "system", "Homebrew download cache", caches / "Homebrew",
               c.EXPENSIVE, "`brew cleanup` already trims this on its own schedule.", "Re-download on next install/upgrade.",
               command=["brew", "cleanup", "-s"] if shutil.which("brew") else None),
    ]
    out = []
    for spec in specs:
        cand = _entry(spec)
        if cand:
            out.append(cand)
    return out


def _node_version_managers(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    nvm_dir = home / ".nvm/versions/node"
    if not nvm_dir.is_dir():
        return []
    referenced: set[str] = set()
    for root in scan_roots:
        for fname in (".nvmrc", ".node-version", ".tool-versions"):
            for f in root.rglob(fname):
                try:
                    referenced.add(f.read_text(errors="ignore").strip().lstrip("v").split()[0])
                except OSError:
                    continue
    out = []
    have_roots = bool(scan_roots)
    for entry in nvm_dir.iterdir():
        if not entry.is_dir():
            continue
        version = entry.name.lstrip("v")
        used = any(version.startswith(r) or r.startswith(version) for r in referenced)
        if used or not have_roots:
            continue
        out.append(c.make_candidate(
            id=f"node-version:{entry.name}", category="Node version (nvm)", ecosystem="node",
            label=f"Node {entry.name}", path=entry, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
            reason="No scanned project's .nvmrc/.node-version/.tool-versions references this version.",
            evidence=[f"Scanned {len(scan_roots)} root(s) for version pins"],
            regeneration_cost="Reinstall the Node version plus any globally installed packages.",
            blocking_patterns=NODE_BLOCKERS,
        ))
    return out


def _pnpm_store(home: Path) -> list[c.Candidate]:
    store = home / "Library/pnpm/store"
    if not store.is_dir():
        return []
    return [c.make_candidate(
        id="pnpm:store-prune", category="pnpm store", ecosystem="node", label="pnpm content-addressable store",
        path=store, risk=c.EXPENSIVE, action=c.ACTION_COMMAND,
        reason="pnpm's own docs say pruning the store is not harmful; it only removes packages no project references.",
        evidence=["Never rm -rf this directly: plain hardlinks mean every linked node_modules shares the same files."],
        regeneration_cost="Packages pruned here are re-fetched the next time a project needs them.",
        command=["pnpm", "store", "prune"] if shutil.which("pnpm") else None,
    )] if shutil.which("pnpm") else []


def _yarn_berry_projects(scan_roots: list[Path]) -> list[c.Candidate]:
    """Yarn Berry zero-install repos commit .yarn/cache; never propose it if so."""
    out = []
    for root in scan_roots:
        for yarnrc in root.rglob(".yarnrc.yml"):
            project = yarnrc.parent
            cache = project / ".yarn/cache"
            if cache.is_dir() and not c.git_tracks_anything_under(cache):
                age = c.days_since(c.newest_mtime(project, skip_names={"node_modules", ".yarn"}))
                if age is not None and age < 14:
                    continue
                out.append(c.make_candidate(
                    id=f"yarn-berry:{project.name}", category="Yarn Berry cache", ecosystem="node",
                    label=f"{project.name}/.yarn/cache", path=cache, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
                    reason="Not a zero-install repo (git does not track this cache).",
                    evidence=[f"Project: {project}"], regeneration_cost="`yarn install` re-fetches.",
                ))
    return out


def _browser_automation(home: Path) -> list[c.Candidate]:
    return []  # covered by the Simple table above; kept as an extension point


def _rust(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out = []
    for name, label, regen in (
        ("registry/src", "Cargo extracted sources", "Re-extracted from the archive cache."),
        ("registry/cache", "Cargo downloaded crate archives", "Re-downloaded over the network."),
        ("git/checkouts", "Cargo git-dependency checkouts", "Re-cloned from the git/db bare repos."),
    ):
        p = home / ".cargo" / name
        if p.is_dir():
            out.append(c.make_candidate(
                id=f"cargo:{name.replace('/', '-')}", category="Cargo cache", ecosystem="rust", label=label,
                path=p, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
                reason="Regenerable, re-extracted or re-downloaded as needed.",
                evidence=["Cargo 1.88+ also auto-cleans entries unused for 3 months (network) / 1 month (local)"],
                regeneration_cost=regen,
            ))
    return out


def _go(home: Path) -> list[c.Candidate]:
    out = []
    gobuild = home / "Library/Caches/go-build"
    if gobuild.is_dir():
        out.append(c.make_candidate(
            id="go:build-cache", category="Go build cache", ecosystem="go", label="Go build cache",
            path=gobuild, risk=c.REGENERABLE, action=c.ACTION_COMMAND,
            reason="`go clean -cache` is the supported way; Go already self-trims this.",
            evidence=[], regeneration_cost="Rebuild cost on next compile.",
            command=["go", "clean", "-cache"] if shutil.which("go") else None,
        ))
    gopath = os.environ.get("GOPATH", str(home / "go"))
    modcache = Path(gopath) / "pkg/mod"
    if modcache.is_dir():
        out.append(c.make_candidate(
            id="go:mod-cache", category="Go module cache", ecosystem="go", label="Go module cache",
            path=modcache, risk=c.EXPENSIVE, action=c.ACTION_COMMAND,
            reason="Modules are read-only; use `go clean -modcache`, never a raw delete.",
            evidence=[], regeneration_cost="Full re-download of every module used by every Go project.",
            command=["go", "clean", "-modcache"] if shutil.which("go") else None,
        ))
    return out


def _jvm(home: Path) -> list[c.Candidate]:
    out = []
    m2_repo = home / ".m2/repository"
    if m2_repo.is_dir():
        out.append(c.make_candidate(
            id="jvm:m2-repository", category="Maven local repository", ecosystem="jvm", label="~/.m2/repository",
            path=m2_repo, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
            reason="Re-downloaded from remote repositories on next build.",
            evidence=["~/.m2/settings.xml (credentials) sits next to this and is never touched"],
            regeneration_cost="Network on next `mvn`/Gradle build. Anything only `mvn install`ed locally is lost.",
        ))
    # Only the cache folders: ~/.ivy2/.credentials, ~/.ivy2/local and ~/.sbt settings sit next to them.
    for rel, label in ((".ivy2/cache", "Ivy dependency cache"), (".sbt/boot", "sbt launcher downloads")):
        p = home / rel
        if p.is_dir():
            out.append(c.make_candidate(
                id=f"jvm:{rel.lstrip('.').replace('/', '-')}", category="JVM build cache", ecosystem="jvm",
                label=f"~/{rel}", path=p, risk=c.EXPENSIVE, action=c.ACTION_TRASH,
                reason="Re-downloaded on next build.",
                evidence=[f"Only ~/{rel}; credentials and settings in ~/{rel.split('/')[0]} are never touched"],
                regeneration_cost="Network on next build.",
            ))
    return out


CONDA_ROOTS = ("miniconda3", "anaconda3", "miniforge3", "mambaforge", "opt/miniconda3", "opt/anaconda3", "opt/miniforge3")


def _conda(home: Path) -> list[c.Candidate]:
    """Conda's package cache, cleaned only through `conda clean`, never a raw delete:
    environments hard-link into pkgs/, and conda knows which packages are still in use."""
    roots = [home / r for r in CONDA_ROOTS]
    if os.environ.get("CONDA_EXE"):
        roots.append(Path(os.environ["CONDA_EXE"]).parent.parent)
    out, seen = [], set()
    for root in roots:
        key = os.path.realpath(root)
        pkgs = root / "pkgs"
        if key in seen or not pkgs.is_dir():
            continue
        seen.add(key)
        exe = next((x for x in (root / "bin/conda", root / "condabin/conda") if x.exists()), None)
        if exe is None:
            continue
        try:
            name = str(root.relative_to(home)).replace("/", "-")
        except ValueError:
            name = root.name
        out.append(c.make_candidate(
            id=f"conda:clean:{name}", category="Conda package cache", ecosystem="python",
            label=f"{root}/pkgs", path=pkgs, risk=c.EXPENSIVE, action=c.ACTION_COMMAND,
            reason="`conda clean --all` removes downloaded archives, index caches and packages no environment uses.",
            evidence=[
                "The size shown is the whole pkgs folder; packages your environments still use stay, so the real saving is smaller.",
                "Your environments (envs/) are never touched.",
            ],
            regeneration_cost="Re-download the next time an environment needs a removed package.",
            command=[str(exe), "clean", "--all", "--yes"],
            blocking_patterns=[r"\bconda\b", r"\bmamba\b"],
        ))
    return out
