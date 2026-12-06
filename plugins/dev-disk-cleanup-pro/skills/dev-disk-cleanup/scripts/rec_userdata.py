"""Things that look like caches but are the developer's own work or a
deliberate download: AI coding tool conversation history/memory, and local
ML model weights. These are ALWAYS risk=USERDATA, which `apply_cleanup`
refuses unconditionally — they exist in the audit only so their size is
visible. The only way to remove one is the CLI's `remove-user-data` command,
which takes the literal path (never an audit ID) and its own confirmation
phrase. See _core.remove_user_data_path and SKILL.md."""

from __future__ import annotations

from pathlib import Path

import _core as c


def inspect(home: Path, scan_roots: list[Path]) -> list[c.Candidate]:
    out: list[c.Candidate] = []
    for path, label in (
        (home / ".claude", "Claude Code sessions, memory and project history"),
        (home / "Library/Application Support/Claude", "Claude desktop app data"),
        (home / ".codex", "Codex CLI sessions/config"),
        (home / ".gemini", "Gemini CLI sessions/config"),
        (home / ".cursor", "Cursor CLI/agent state"),
        (home / "Library/Application Support/Cursor", "Cursor app data (may include chat history)"),
    ):
        if path.is_dir():
            out.append(_userdata_candidate(path, label, "ai-tools"))

    for path, label in (
        (home / ".ollama/models", "Downloaded Ollama model weights"),
        (home / ".cache/huggingface/hub", "Downloaded Hugging Face models/datasets"),
        (home / ".cache/torch/hub", "Downloaded PyTorch Hub models"),
    ):
        if path.is_dir():
            out.append(_userdata_candidate(path, label, "ml-models"))
    return out


def _userdata_candidate(path: Path, label: str, ecosystem: str) -> c.Candidate:
    return c.make_candidate(
        id=f"userdata:{ecosystem}:{path.name}", category="User data (never swept)", ecosystem=ecosystem,
        label=label, path=path, risk=c.USERDATA, action=c.ACTION_REPORT_ONLY,
        reason="This is the user's own work or a deliberate download, not a disposable cache.",
        evidence=[
            "Shown here only so its size is visible; it is never offered as part of a cleanup.",
            "Removable only by its exact path via the skill's separate, distinctly-confirmed user-data command.",
        ],
        regeneration_cost="A model re-download costs bandwidth; a tool's own history/memory cannot be regenerated at all.",
    )
