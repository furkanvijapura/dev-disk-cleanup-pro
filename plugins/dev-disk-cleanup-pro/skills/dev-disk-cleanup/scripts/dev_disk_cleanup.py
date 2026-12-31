#!/usr/bin/env python3
"""dev-disk-cleanup-pro: audit-first disk cleanup for software engineers.

Subcommands:
  audit             Read-only scan. Writes audit.json and report.md.
  apply             Mutate exactly the given candidate IDs from a prior audit.
  remove-user-data  The one path for removing a USERDATA item: by its literal
                     path, with its own confirmation phrase. Never via --ids.

Run with the system Python (`/usr/bin/python3` on macOS), not a Homebrew
build: this script deliberately avoids plistlib/xml so it doesn't depend on
either, but keeping to the system interpreter is still the safest default.
"""

from __future__ import annotations

import argparse
import json
import platform
import sys
from pathlib import Path

import _core as c
import rec_xcode
import rec_android
import rec_flutter_dart
import rec_react_native
import rec_project_artifacts
import rec_pkg_managers
import rec_containers
import rec_editors
import rec_git_os
import rec_userdata
import rec_claude
import rec_ai_tools

RECOGNIZERS = [
    rec_xcode, rec_android, rec_flutter_dart, rec_react_native,
    rec_project_artifacts, rec_pkg_managers, rec_containers,
    rec_editors, rec_git_os, rec_claude, rec_ai_tools, rec_userdata,
]


def cmd_audit(args: argparse.Namespace) -> int:
    home = Path(args.home).expanduser()
    scan_roots = [Path(r).expanduser() for r in (args.scan_root or [])]
    candidates: list[c.Candidate] = []
    errors: list[str] = []
    for module in RECOGNIZERS:
        try:
            extra = {"history_days": args.history_days} if module in (rec_claude, rec_ai_tools) else {}
            if module is rec_project_artifacts:
                extra = {"cache_days": args.cache_days}
            candidates += module.inspect(home, scan_roots, **extra)
        except Exception as exc:  # a single misbehaving recognizer must not blank the audit
            errors.append(f"{module.__name__}: {exc}")

    host_notes = {
        "platform": platform.system(),
        "python": sys.version.split()[0],
        "scan_roots": [str(r) for r in scan_roots],
        "recognizer_errors": errors,
    }
    payload = c.build_audit_payload(candidates, host_notes=host_notes)

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "audit.json").write_text(json.dumps(payload, indent=2))
    (out_dir / "report.md").write_text(c.markdown_report(payload))
    print(str(out_dir / "report.md"))
    print()
    print("\n".join(line.replace("**", "") for line in c.summary_lines(payload)))
    if errors:
        print("warnings:", "; ".join(errors), file=sys.stderr)
    return 0


def cmd_apply(args: argparse.Namespace) -> int:
    try:
        result = c.apply_cleanup(
            Path(args.audit_file), args.ids,
            confirm=args.confirm, confirm_irreversible=args.confirm_irreversible,
            confirm_history=args.confirm_history,
        )
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    text = json.dumps(result, indent=2)
    if args.output:
        Path(args.output).write_text(text)
    print(text)
    return 0


def cmd_remove_user_data(args: argparse.Namespace) -> int:
    try:
        result = c.remove_user_data_path(Path(args.audit_file), args.path, confirm=args.confirm)
    except RuntimeError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


def positive_days(text: str) -> int:
    value = int(text)
    if value < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    audit = sub.add_parser("audit", help="Run a read-only storage audit.")
    audit.add_argument("--home", default=str(Path.home()))
    audit.add_argument("--scan-root", action="append", help="A project root to scan; repeatable.")
    audit.add_argument("--output-dir", required=True)
    audit.add_argument("--history-days", type=positive_days, default=30,
                       help="Offer AI tool chat sessions untouched for this many days.")
    audit.add_argument("--cache-days", type=positive_days, default=30,
                       help="Offer old Flutter build caches unchanged for this many days.")
    audit.set_defaults(func=cmd_audit)

    apply_ = sub.add_parser("apply", help="Apply exactly the given candidate IDs.")
    apply_.add_argument("--audit-file", required=True)
    apply_.add_argument("--ids", nargs="+", required=True)
    apply_.add_argument("--confirm", default="")
    apply_.add_argument("--confirm-irreversible", default=None)
    apply_.add_argument("--confirm-history", default=None)
    apply_.add_argument("--output")
    apply_.set_defaults(func=cmd_apply)

    rud = sub.add_parser("remove-user-data", help="Remove exactly one USERDATA item by literal path.")
    rud.add_argument("--audit-file", required=True)
    rud.add_argument("--path", required=True)
    rud.add_argument("--confirm", default="")
    rud.set_defaults(func=cmd_remove_user_data)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    # Python puts this script's own directory on sys.path[0] automatically
    # when it's run directly (`python3 dev_disk_cleanup.py ...`), which is
    # how the sibling `_core`/`rec_*` imports above already resolved.
    raise SystemExit(main())
