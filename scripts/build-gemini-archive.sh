#!/usr/bin/env bash
# Build the Gemini CLI extension archive that is attached to each GitHub release.
#
#   scripts/build-gemini-archive.sh [output-dir]     default output-dir: dist
#
# Gemini CLI reads skills from a skills/ folder beside gemini-extension.json.
# In this repo the skill lives inside the Claude plugin folder, so the archive
# puts the manifest and the skill side by side, the way Gemini expects.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-dist}"
NAME="dev-disk-cleanup-pro"
SKILL="plugins/dev-disk-cleanup-pro/skills/dev-disk-cleanup"

cd "$ROOT"

version_of() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$1"; }
GEMINI_VERSION="$(version_of gemini-extension.json)"
PLUGIN_VERSION="$(version_of plugins/dev-disk-cleanup-pro/.claude-plugin/plugin.json)"
if [ "$GEMINI_VERSION" != "$PLUGIN_VERSION" ]; then
  echo "Version mismatch: gemini-extension.json is $GEMINI_VERSION, the plugin is $PLUGIN_VERSION." >&2
  exit 1
fi
# A release tag such as v1.4.1 must match the manifest, or Gemini shows the wrong version.
if [ -n "${RELEASE_TAG:-}" ] && [ "${RELEASE_TAG#v}" != "$GEMINI_VERSION" ]; then
  echo "Version mismatch: the release tag is $RELEASE_TAG, the manifest says $GEMINI_VERSION." >&2
  exit 1
fi

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
mkdir -p "$STAGE/skills"
cp gemini-extension.json LICENSE "$STAGE/"
cp -R "$SKILL" "$STAGE/skills/"
rm -rf "$STAGE/skills/dev-disk-cleanup/tests"
find "$STAGE" \( -name __pycache__ -o -name '*.pyc' -o -name .DS_Store \) -prune -exec rm -rf {} +

mkdir -p "$OUT"
ARCHIVE="$OUT/$NAME.tar.gz"
tar -czf "$ARCHIVE" -C "$STAGE" .
echo "$ARCHIVE"
