"""The rules of "tidy my project": what is looked at, what is never offered,
and how sure we are that a file is unused."""

from __future__ import annotations

import dataclasses
import fnmatch
import re

KINDS = {
    "doc": (".md", ".txt", ".rst", ".pdf", ".docx"),
    "data": (".json", ".csv"),
    "image": (".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg", ".heic", ".bmp", ".tiff"),
}
LOG_RE = re.compile(r"\.log(\.\d+)?$", re.I)
BACKUP_END_RE = re.compile(r"(\.bak|\.orig|\.old|\.rej|~)$", re.I)
COPY_RE = re.compile(r"^(.+?)(?: copy(?: \d+)?| \(\d+\)| [2-9])(\.[^. ]+)?$", re.I)

# matched against the lower-cased file name
SECRET_PATTERNS = ("*secret*", "*credential*", "*service-account*", "*serviceaccount*", "*service_account*",
                   ".env*", "*.env", "*.pem", "*.key", "*.p8", "*.p12", "*.pfx", "*.jks", "*.keystore",
                   "*.cer", "*.crt", "*.der", "*.mobileprovision",
                   "*adminsdk*", "*token*", "*password*", "*passwd*", "id_rsa*", "id_dsa*", "id_ecdsa*",
                   "id_ed25519*", "*kubeconfig*", "*.tfvars*", "*.tfstate*", "*recovery*code*", "*apikey*",
                   "*api-key*", "*api_key*", "*private*key*")
SECRET_DIRS = {"secrets", "secret", "credentials", "keys", "private_keys", ".ssh"}
PROTECTED_PATTERNS = (
    "package.json", "package-lock.json", "*.lock", "*.lock.json", "pnpm-lock.yaml", "go.sum",
    "package.resolved", "tsconfig*.json", "jsconfig.json", "*.config.json", "composer.json",
    "manifest.json", "app.json", "appsettings*.json", "launchsettings.json", "local.settings.json",
    "firebase.json", "google-services.json", "googleservice-info.plist", "angular.json", "turbo.json",
    "vercel.json", "nx.json", "lerna.json", "deno.json", "cmakelists.txt", "requirements*.txt",
    "robots.txt", "eas.json", "renovate.json", "wrangler.json*", "biome.json*", "global.json", "cdk.json",
    "components.json", "npm-shrinkwrap.json", "apple-touch-icon*", "apple-icon*", "favicon*",
    "android-chrome-*", "mstile-*", "opengraph-image*", "twitter-image*", "readme*", "license*", "changelog*", "contributing*", "security*",
    "code_of_conduct*", "agents.md", "claude.md", "gemini.md", "skill.md",
)
CONVENTION_DIRS = {"public", "static", "assets", "locales", "l10n", "i18n", "fixtures", "__fixtures__",
                   "_data", "testdata", "test-data", "mocks", "__mocks__"}
NUMBERED_RE = re.compile(r"[_-]\d{2,}\.[^.]+$")


def original_name(name: str) -> str:
    """The name with backup endings and copy markers taken off."""
    while True:
        shorter = BACKUP_END_RE.sub("", name)
        match = COPY_RE.match(shorter)
        if match:
            shorter = match.group(1) + (match.group(2) or "")
        if shorter == name or not shorter:
            return name
        name = shorter


def plain_kind(name: str) -> str | None:
    if LOG_RE.search(name):
        return "log"
    lower = name.lower()
    return next((kind for kind, endings in KINDS.items() if lower.endswith(endings)), None)


def is_copy_name(name: str) -> bool:
    """"name copy.ext" and friends: a backup only when name.ext is beside it."""
    return not BACKUP_END_RE.search(name) and bool(COPY_RE.match(name))


def kind_of(rel: str) -> str | None:
    name = rel.rsplit("/", 1)[-1]
    if BACKUP_END_RE.search(name):
        return "backup"
    if is_copy_name(name) and plain_kind(original_name(name)):
        return "backup"
    return plain_kind(name)


def _matches(rel: str, patterns: tuple[str, ...]) -> bool:
    name = rel.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(n.lower(), p) for n in {name, original_name(name)} for p in patterns)


def is_secret(rel: str) -> bool:
    return bool(SECRET_DIRS & set(rel.lower().split("/")[:-1])) or _matches(rel, SECRET_PATTERNS)


def is_protected(rel: str) -> bool:
    return is_secret(rel) or _matches(rel, PROTECTED_PATTERNS)


@dataclasses.dataclass(frozen=True)
class Facts:
    kind: str
    rel: str
    age_days: int
    tracked: bool
    mentioned: bool
    stem_mentioned: bool
    has_original: bool
    duplicate: bool
    twin_mentioned: bool
    looks_like: str | None = None  # the ordinary kind of a "name 2.ext" style copy
    folder_mentioned: bool = False


def rate(f: Facts) -> tuple[str, str] | None:
    """(confidence, reason), or None when the file is not worth listing."""
    if f.age_days < (1 if f.kind == "log" else 14):
        return None
    if f.mentioned and f.kind not in ("log", "backup") and not f.duplicate:
        return None
    what = ("Backup copy" if f.kind == "backup" else "Exact duplicate" if f.duplicate
            else "Log file" if f.kind == "log" else "Not mentioned anywhere")
    doubts = [text for hit, text in (
        (f.mentioned, "its name is mentioned in the project"),
        ("doc" in (f.kind, f.looks_like), "a doc can matter without being linked"),
        (bool(CONVENTION_DIRS & set(f.rel.lower().split("/")[:-1])), "this folder may be loaded by convention"),
        (f.stem_mentioned and not f.mentioned and (f.kind in ("doc", "data", "image") or bool(f.looks_like)),
         "its name without the ending appears, so code may build the path"),
        (f.folder_mentioned, "its folder is mentioned, so it may be loaded as a whole"),
        (bool(NUMBERED_RE.search(f.rel)), "it looks like one of a numbered set"),
        ((f.looks_like or f.kind) in ("image", "data") and f.age_days < 90, "changed in the last 90 days"),
    ) if hit]
    if doubts:
        return "low", f"{what}, but " + "; ".join(doubts) + "."
    if f.kind == "backup" and f.has_original:
        return "high", "Backup copy with its original beside it, and nothing mentions it."
    if f.duplicate and f.twin_mentioned:
        return "high", "Exact duplicate of a file that is mentioned; this copy is not."
    if f.kind == "log" and not f.tracked:
        return "high", "Log file that git does not keep."
    return "medium", f"{what}, unchanged for {f.age_days} days."
