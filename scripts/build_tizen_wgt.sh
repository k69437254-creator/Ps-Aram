#!/usr/bin/env bash
# SPDX-License-Identifier: AGPL-3.0-only
# Build a Samsung Tizen TV WGT using the official Tizen SDK and Samsung TV extension.
# Default Tizen developer certificates are emulator-only; see manifest/report.

set -Euo pipefail

ROOT="$(git rev-parse --show-toplevel 2>/dev/null)"
cd "$ROOT"

SDK_VERSION="10.0"
UPSTREAM_REF="e0df053c4058de822c3c9d9c0dd957012b37852b"
SDK_PATH="${TIZEN_SDK_PATH:-${RUNNER_TEMP:-${TMPDIR:-/tmp}}/pslink-tizen-sdk}"
WORK="${RUNNER_TEMP:-${TMPDIR:-/tmp}}/pslink-tizen-wgt"
TOOLS="$WORK/upstream-tools"
UPSTREAM_SCRIPTS="$TOOLS/scripts"
PROJECTS="$WORK/projects"
OUTPUT="$WORK/output"
TZ_TOOL="$SDK_PATH/tools/tizen-core/tz"
UPSTREAM_RAW="https://raw.githubusercontent.com/Samsung/tizen-agent-skills/$UPSTREAM_REF/tizen-sdk-skills/common"

say() { printf '\n[PSLINK-TIZEN] %s\n' "$*"; }
fail() { printf '\n[PSLINK-TIZEN][ERROR] %s\n' "$*" >&2; exit 1; }
trap 'rc=$?; printf "\n[PSLINK-TIZEN][ERROR] command failed at line %s (exit %s)\n" "$LINENO" "$rc" >&2; exit "$rc"' ERR

command -v curl >/dev/null 2>&1 || fail "curl is required"
command -v unzip >/dev/null 2>&1 || fail "unzip is required"
command -v zip >/dev/null 2>&1 || fail "zip is required"
command -v python3 >/dev/null 2>&1 || fail "python3 is required"
command -v node >/dev/null 2>&1 || fail "node is required"

mkdir -p "$WORK" "$UPSTREAM_SCRIPTS/lib" "$UPSTREAM_SCRIPTS/tizen-sdk-install" "$UPSTREAM_SCRIPTS/tizen-tv-sdk-install" "$PROJECTS" "$OUTPUT"

say "Running existing PS-Link Tizen source checks"
for f in receivers/tizen/app.js receivers/tizen/media-player.js receivers/tizen/pslink-client.js receivers/tizen/shared/pslink-spatial-captions.js receivers/tizen/shared/tv-remote.js; do
  node --check "$f"
done
node receivers/tizen/tests/receiver.test.js
python3 scripts/validate_platform_resources.py
if [ -f scripts/validate_tizen_ci.py ]; then
  python3 scripts/validate_tizen_ci.py
else
  fail "scripts/validate_tizen_ci.py is missing; restore the Tizen CI validator before building"
fi
python3 scripts/validate_tizen_wgt.py --self-test

mkdir -p "$SDK_PATH"
export TIZEN_SDK_PATH="$SDK_PATH"

say "Fetching Samsung-maintained SDK installation helpers at pinned commit $UPSTREAM_REF"
curl -fsSL --retry 3 "$UPSTREAM_RAW/scripts/lib/common.sh" -o "$UPSTREAM_SCRIPTS/lib/common.sh"
curl -fsSL --retry 3 "$UPSTREAM_RAW/scripts/tizen-sdk-install/tizen-sdk-install.sh" -o "$UPSTREAM_SCRIPTS/tizen-sdk-install/tizen-sdk-install.sh"
curl -fsSL --retry 3 "$UPSTREAM_RAW/scripts/tizen-tv-sdk-install/tizen-tv-sdk-install.sh" -o "$UPSTREAM_SCRIPTS/tizen-tv-sdk-install/tizen-tv-sdk-install.sh"
chmod +x "$UPSTREAM_SCRIPTS/tizen-sdk-install/tizen-sdk-install.sh" "$UPSTREAM_SCRIPTS/tizen-tv-sdk-install/tizen-tv-sdk-install.sh"

say "Installing/verifying the complete Tizen ${SDK_VERSION} SDK from Samsung's official package repository"
if [ ! -f "$SDK_PATH/sdk.info" ] || [ ! -x "$TZ_TOOL" ] || [ ! -x "$SDK_PATH/tools/sdb" ]; then
  bash "$UPSTREAM_SCRIPTS/tizen-sdk-install/tizen-sdk-install.sh" --path "$SDK_PATH" --platform "$SDK_VERSION" --download-jobs 4
fi
[ -f "$SDK_PATH/sdk.info" ] || fail "Samsung SDK installer did not produce sdk.info"
[ -x "$TZ_TOOL" ] || fail "Samsung SDK installer completed but tz was not found at $TZ_TOOL"
[ -x "$SDK_PATH/tools/sdb" ] || fail "Samsung SDK installer completed but sdb was not found under $SDK_PATH/tools"

say "Installing the official TV-SAMSUNG-Public extension"
bash "$UPSTREAM_SCRIPTS/tizen-tv-sdk-install/tizen-tv-sdk-install.sh" --sdk-path "$SDK_PATH" --download-jobs 4
[ -f "$SDK_PATH/.tv-sdk-installed" ] || fail "TV extension installer did not create .tv-sdk-installed"
TV_PROFILE=""
TV_VERSION=""
while IFS= read -r candidate; do
  [ -n "$candidate" ] || continue
  candidate_version="${candidate#tv-samsung-}"
  if [ -d "$SDK_PATH/platforms/tizen-${candidate_version}/tv-samsung" ] || [ -d "$SDK_PATH/platforms/${candidate}" ]; then
    TV_PROFILE="$candidate"
    TV_VERSION="$candidate_version"
    break
  fi
done < <("$TZ_TOOL" list templates | awk '/^tv-samsung-[0-9]+\.[0-9]+:[[:space:]]*$/ { line=$0; sub(/:[[:space:]]*$/, "", line); print line }' | sort -rV)
[ -n "$TV_PROFILE" ] || fail "TV extension installer completed, but no installed tv-samsung profile with a matching extension directory was found"

say "Discovering an actual web_app template for $TV_PROFILE"
TEMPLATE="$("$TZ_TOOL" list templates | awk -v wanted="$TV_PROFILE" '
  /^[^[:space:]].+:[[:space:]]*$/ {
    section=$0; sub(/:[[:space:]]*$/, "", section); active=(section==wanted); next
  }
  active && /^[[:space:]]+[^[:space:]]/ && /\[web_app\]/ {
    name=$0; sub(/^[[:space:]]+/, "", name); sub(/[[:space:]]*\[web_app\][[:space:]]*$/, "", name); print name; exit
  }
')"
[ -n "$TEMPLATE" ] || fail "No web_app template was reported by tz list templates for ${TV_PROFILE}"

PROJECT="$PROJECTS/PSLinkTv01"
[ ! -e "$PROJECT" ] || rm -rf "$PROJECT"
mkdir -p "$PROJECTS"

say "Creating the TV app from the installed SDK template: $TEMPLATE"
"$TZ_TOOL" new -n PSLinkTv01 -t "$TEMPLATE" -T web -p "$TV_PROFILE" -w "$PROJECTS"
[ -d "$PROJECT" ] || fail "tz new returned without creating $PROJECT"

say "Copying only production receiver sources into the generated TV project"
for file in config.xml index.html app.css app.js media-player.js pslink-client.js; do
  install -m 0644 "receivers/tizen/$file" "$PROJECT/$file"
done
mkdir -p "$PROJECT/shared"
install -m 0644 receivers/tizen/shared/pslink-spatial-captions.js "$PROJECT/shared/pslink-spatial-captions.js"
install -m 0644 receivers/tizen/shared/tv-remote.js "$PROJECT/shared/tv-remote.js"
for file in icon.png largeicon.png; do
  if [ -f "receivers/tizen/$file" ]; then
    install -m 0644 "receivers/tizen/$file" "$PROJECT/$file"
  fi
done

say "Checking that this is a TV web project and the package identifier is valid"
python3 - "$PROJECT/config.xml" <<'PY'
import re, sys, xml.etree.ElementTree as ET
root = ET.parse(sys.argv[1]).getroot()
ns = {"tizen": "http://tizen.org/ns/widgets"}
profile = root.find("tizen:profile", ns)
app = root.find("tizen:application", ns)
if profile is None or profile.get("name") != "tv-samsung":
    raise SystemExit("config.xml does not declare the tv-samsung profile")
if app is None:
    raise SystemExit("config.xml has no tizen:application element")
pkg = app.get("package", "")
if not re.fullmatch(r"[A-Za-z0-9]{10}", pkg):
    raise SystemExit(f"Tizen package ID must be exactly 10 alphanumeric characters, got: {pkg!r}")
print(f"TV manifest validated: package={pkg}")
PY

say "Building and packaging the generated project with tz"
"$TZ_TOOL" build -b Debug -w "$PROJECT"
"$TZ_TOOL" pack -w "$PROJECT"

WGT="$(find "$PROJECT/Debug" -type f -name '*.wgt' -print -quit 2>/dev/null)"
[ -n "$WGT" ] || fail "tz build/pack returned but no WGT was found in $PROJECT/Debug"

say "Validating the actual WGT archive, production file set, and Tizen signatures"
python3 scripts/validate_tizen_wgt.py --wgt "$WGT"

FINAL_WGT="$OUTPUT/PS-Link-Tizen-TV-emulator-only.wgt"
install -m 0644 "$WGT" "$FINAL_WGT"
python3 - "$FINAL_WGT" "$OUTPUT/manifest.json" "$SDK_VERSION" "$TV_VERSION" "$TV_PROFILE" "$TEMPLATE" <<'PY'
import hashlib, json, pathlib, sys
wgt = pathlib.Path(sys.argv[1])
h = hashlib.sha256(wgt.read_bytes()).hexdigest()
manifest = {
  "artifact": wgt.name,
  "format": "WGT",
  "tizen_platform": sys.argv[3],
  "tv_platform_version": sys.argv[4],
  "tv_profile": sys.argv[5],
  "template": sys.argv[6],
  "size_bytes": wgt.stat().st_size,
  "sha256": h,
  "signing": "Tizen default developer certificates",
  "device_compatibility": "emulator-only; real Samsung TVs reject default developer certificates",
  "production_status": "not production-deployable without a Samsung-issued signing profile",
}
pathlib.Path(sys.argv[2]).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(json.dumps(manifest, indent=2))
PY

say "SUCCESS: a structurally validated, default-signed WGT was created"
printf 'WGT: %s\nManifest: %s\n' "$FINAL_WGT" "$OUTPUT/manifest.json"
printf 'Signing scope: emulator-only. A Samsung-issued certificate profile is required for physical TVs.\n'
