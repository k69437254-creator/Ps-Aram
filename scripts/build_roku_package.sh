#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null || pwd)"
cd "$ROOT"

command -v python3 >/dev/null 2>&1 || { echo "ERROR: Python 3 is required." >&2; exit 1; }
command -v zip >/dev/null 2>&1 || { echo "ERROR: zip is required. Install it with: apt-get install zip" >&2; exit 1; }

SOURCE="receivers/roku"
OUT_DIR="${ROKU_OUTPUT_DIR:-$ROOT/build/roku-package}"
mkdir -p "$OUT_DIR"
OUT_DIR="$(cd "$OUT_DIR" && pwd)"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
STAGE="$(mktemp -d "${TMPDIR:-/tmp}/pslink-roku-stage.XXXXXX")"
ZIP_PATH="$OUT_DIR/PS-Link-Roku-sideload-$STAMP.zip"

cleanup() { rm -rf -- "$STAGE"; }
trap cleanup EXIT

mkdir -p "$STAGE/source" "$STAGE/components" "$STAGE/images"

# Roku's package root keeps SceneGraph XML and their BrightScript files under
# top-level components/, not under source/components/.
install -m 0644 "$SOURCE/manifest" "$STAGE/manifest"
install -m 0644 "$SOURCE/source/main.brs" "$STAGE/source/main.brs"
install -m 0644 "$SOURCE/source/receiver-config.json" "$STAGE/source/receiver-config.json"
install -m 0644 "$SOURCE/source/MainScene.xml" "$STAGE/components/MainScene.xml"
install -m 0644 "$SOURCE/source/MainScene.brs" "$STAGE/components/MainScene.brs"

for component in PairingTask SubtitlePollTask; do
  install -m 0644 "$SOURCE/source/components/$component.xml" "$STAGE/components/$component.xml"
  install -m 0644 "$SOURCE/source/components/$component.brs" "$STAGE/components/$component.brs"
done

(
  cd "$STAGE"
  zip -X -q -r "$ZIP_PATH" manifest source components images
)

python3 scripts/validate_roku_package.py "$ZIP_PATH"
sha256sum "$ZIP_PATH" | tee "$ZIP_PATH.sha256"
printf 'Roku developer-sideload ZIP: %s\n' "$ZIP_PATH"
printf 'NOTE: This is a developer-mode sideload ZIP, not a signed/encrypted Roku Streaming Store .pkg.\n'
