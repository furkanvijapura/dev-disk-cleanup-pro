#!/usr/bin/env bash
# Build the plugin ZIP that is uploaded to the Codex and ChatGPT plugin directory.
#
#   scripts/build-codex-zip.sh [output-dir]     default output-dir: dist
#
# The directory wants plugin.json at the top of the ZIP, with skills/ and
# assets/ beside it. The ZIP is uploaded by hand at platform.openai.com/plugins.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="${1:-dist}"
NAME="dev-disk-cleanup-pro"
PLUGIN="plugins/dev-disk-cleanup-pro"

cd "$ROOT"

version_of() { python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["version"])' "$1"; }
VERSION="$(version_of "$PLUGIN/plugin.json")"
CLAUDE_VERSION="$(version_of "$PLUGIN/.claude-plugin/plugin.json")"
if [ "$VERSION" != "$CLAUDE_VERSION" ]; then
  echo "Version mismatch: the Codex listing is $VERSION, the Claude plugin is $CLAUDE_VERSION." >&2
  exit 1
fi

STAGE="$(mktemp -d)"
trap 'rm -rf "$STAGE"' EXIT
# The plugin readme is written for Claude, so it stays out of this ZIP.
cp "$PLUGIN/plugin.json" LICENSE "$STAGE/"
cp -R "$PLUGIN/assets" "$PLUGIN/skills" "$STAGE/"
rm -rf "$STAGE/skills/dev-disk-cleanup/tests"
find "$STAGE" \( -name __pycache__ -o -name '*.pyc' -o -name .DS_Store \) -prune -exec rm -rf {} +

mkdir -p "$OUT"
ARCHIVE="$(cd "$OUT" && pwd)/$NAME-$VERSION-codex.zip"
rm -f "$ARCHIVE"
(cd "$STAGE" && zip -qr -X "$ARCHIVE" .)
echo "$ARCHIVE"
