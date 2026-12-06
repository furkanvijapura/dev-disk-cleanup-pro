#!/usr/bin/env bash
# Install the dev-disk-cleanup skill for AI coding agents that read SKILL.md skills.
#
#   ./install.sh                     install for every agent found on this machine
#   ./install.sh --tool codex,cursor install for the named agents only
#   ./install.sh --all               install for every supported agent
#   ./install.sh --link              symlink instead of copy (for development)
#   ./install.sh --uninstall         remove what this script installed
#   ./install.sh --dry-run           show what would happen, change nothing
#   ./install.sh --list              list supported agents and their folders
#
# It only ever writes one folder per agent, named dev-disk-cleanup, and it
# refuses to replace a folder of that name that it did not install itself.

set -euo pipefail

SKILL_NAME="dev-disk-cleanup"
MARKER=".installed-by-dev-disk-cleanup-pro"
REPO_URL="https://github.com/furkanvijapura/dev-disk-cleanup-pro.git"
ALL_TOOLS="claude codex cursor gemini antigravity copilot"

skills_dir() {
  case "$1" in
    claude)      echo "$HOME/.claude/skills" ;;
    codex)       echo "$HOME/.agents/skills" ;;        # Codex user skills
    gemini)      echo "$HOME/.agents/skills" ;;        # Gemini CLI reads ~/.agents/skills too
    cursor)      echo "$HOME/.cursor/skills" ;;
    antigravity) echo "$HOME/.gemini/config/skills" ;; # shared by the Antigravity app and CLI
    copilot)     echo "$HOME/.copilot/skills" ;;
    *) return 1 ;;
  esac
}

label() {
  case "$1" in
    claude) echo "Claude Code" ;; codex) echo "OpenAI Codex" ;; cursor) echo "Cursor" ;;
    gemini) echo "Gemini CLI" ;; antigravity) echo "Google Antigravity" ;;
    copilot) echo "GitHub Copilot" ;;
  esac
}

detected() {
  case "$1" in
    claude)      command -v claude >/dev/null || [ -d "$HOME/.claude" ] ;;
    codex)       command -v codex >/dev/null || [ -d "$HOME/.codex" ] ;;
    cursor)      command -v cursor >/dev/null || [ -d "$HOME/.cursor" ] || [ -d "/Applications/Cursor.app" ] ;;
    gemini)      command -v gemini >/dev/null || [ -f "$HOME/.gemini/settings.json" ] ;;
    antigravity) command -v agy >/dev/null || [ -d "$HOME/.gemini/antigravity" ] || [ -d "/Applications/Antigravity.app" ] ;;
    copilot)     command -v copilot >/dev/null || [ -d "$HOME/.copilot" ] ;;
    *) return 1 ;;
  esac
}

usage() { sed -n '2,13p' "$0" | sed 's/^# \{0,1\}//'; }

TOOLS="" MODE="install" LINK=0 DRY=0 PICK="detect"
while [ $# -gt 0 ]; do
  case "$1" in
    --tool|-t)  shift; TOOLS="$TOOLS ${1//,/ }"; PICK="named" ;;
    --tool=*)   v="${1#*=}"; TOOLS="$TOOLS ${v//,/ }"; PICK="named" ;;
    --all)      PICK="all" ;;
    --link)     LINK=1 ;;
    --uninstall) MODE="uninstall" ;;
    --dry-run)  DRY=1 ;;
    --list)     MODE="list" ;;
    -h|--help)  usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
  esac
  shift
done

if [ "$MODE" = "list" ]; then
  for t in $ALL_TOOLS; do
    mark="  "; detected "$t" && mark="✓ "
    printf "%s%-12s %-20s %s/%s\n" "$mark" "$t" "$(label "$t")" "$(skills_dir "$t")" "$SKILL_NAME"
  done
  echo; echo "✓ = found on this machine"
  exit 0
fi

case "$PICK" in
  all) TOOLS="$ALL_TOOLS" ;;
  detect) for t in $ALL_TOOLS; do detected "$t" && TOOLS="$TOOLS $t"; done ;;
esac
for t in $TOOLS; do
  skills_dir "$t" >/dev/null || { echo "Unknown tool: $t (supported: $ALL_TOOLS)" >&2; exit 2; }
done
[ -n "${TOOLS// /}" ] || { echo "No supported agents found. Use --tool <name> or --all." >&2; exit 1; }

# Locate the skill source: next to this script, or a fresh shallow clone
# when the script is run on its own (e.g. piped from curl).
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || pwd)"
SRC="$SCRIPT_DIR/plugins/dev-disk-cleanup-pro/skills/$SKILL_NAME"
if [ "$MODE" = "install" ] && [ ! -f "$SRC/SKILL.md" ]; then
  [ "$LINK" = 1 ] && { echo "--link needs a cloned repo." >&2; exit 2; }
  TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT
  echo "Downloading $REPO_URL ..."
  git clone --quiet --depth 1 "$REPO_URL" "$TMP/repo"
  SRC="$TMP/repo/plugins/dev-disk-cleanup-pro/skills/$SKILL_NAME"
fi

run() { if [ "$DRY" = 1 ]; then echo "  would run: $*"; else "$@"; fi; }

ours() {  # is $1 a dev-disk-cleanup folder this script installed?
  [ -L "$1" ] && [ -f "$1/SKILL.md" ] && grep -q "^name: $SKILL_NAME\$" "$1/SKILL.md" && return 0
  [ -f "$1/$MARKER" ]
}

DONE_DIRS=" "
for t in $TOOLS; do
  dir="$(skills_dir "$t")"; dest="$dir/$SKILL_NAME"
  if [[ "$DONE_DIRS" == *" $dir "* ]]; then
    echo "• $(label "$t"): shares $dest (already handled)"; continue
  fi
  DONE_DIRS="$DONE_DIRS$dir "

  if [ "$MODE" = "uninstall" ]; then
    if [ ! -e "$dest" ] && [ ! -L "$dest" ]; then
      echo "• $(label "$t"): nothing installed at $dest"
    elif ours "$dest"; then
      run rm -rf "$dest"; echo "✓ $(label "$t"): removed $dest"
    else
      echo "! $(label "$t"): $dest was not installed by this script, left alone" >&2
    fi
    continue
  fi

  if [ -e "$dest" ] || [ -L "$dest" ]; then
    if ours "$dest"; then
      run rm -rf "$dest"
    else
      echo "! $(label "$t"): $dest already exists and was not installed by this script, skipped" >&2
      continue
    fi
  fi
  run mkdir -p "$dir"
  if [ "$LINK" = 1 ]; then
    run ln -s "$SRC" "$dest"
  else
    run cp -R "$SRC" "$dest"
    run rm -rf "$dest/tests"
    [ "$DRY" = 1 ] || date -u +"%Y-%m-%dT%H:%M:%SZ" > "$dest/$MARKER"
  fi
  echo "✓ $(label "$t"): $dest"
done

if [ "$MODE" = "install" ] && [ "$DRY" = 0 ]; then
  echo
  echo "Restart your agent (or start a new session), then ask it to clean up your disk."
  if [[ " $TOOLS " == *" claude "* ]]; then
    echo "Claude Code users can also install it as a plugin: /plugin marketplace add furkanvijapura/dev-disk-cleanup-pro"
  fi
fi
