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
SIGNING_MODE="${TIZEN_SIGNING_MODE:-development}"
SAMSUNG_PROFILE="${TIZEN_SAMSUNG_PROFILE_NAME:-PSLinkSamsungTV}"
SAMSUNG_PRIVILEGE="${TIZEN_SAMSUNG_PRIVILEGE:-Public}"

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

if [ "$SIGNING_MODE" = "samsung" ]; then
  say "Preparing an official Samsung Certificate Profile for signed TV packaging"
  [ -n "${TIZEN_SAMSUNG_AUTHOR_P12_B64:-}" ] || fail "Missing Actions secret TIZEN_SAMSUNG_AUTHOR_P12_B64"
  [ -n "${TIZEN_SAMSUNG_DISTRIBUTOR_P12_B64:-}" ] || fail "Missing Actions secret TIZEN_SAMSUNG_DISTRIBUTOR_P12_B64"
  [ -n "${TIZEN_SAMSUNG_AUTHOR_PASSWORD:-}" ] || fail "Missing Actions secret TIZEN_SAMSUNG_AUTHOR_PASSWORD"
  [ -n "${TIZEN_SAMSUNG_DISTRIBUTOR_PASSWORD:-}" ] || fail "Missing Actions secret TIZEN_SAMSUNG_DISTRIBUTOR_PASSWORD"
  [[ "$SAMSUNG_PROFILE" =~ ^[A-Za-z0-9._-]+$ ]] || fail "Invalid Samsung profile name"
  [[ "$SAMSUNG_PRIVILEGE" = "Public" || "$SAMSUNG_PRIVILEGE" = "Partner" ]] || fail "TIZEN_SAMSUNG_PRIVILEGE must be Public or Partner"
  command -v npm >/dev/null 2>&1 || fail "npm is required for the Samsung-maintained tizen-sdk CLI"
  command -v openssl >/dev/null 2>&1 || fail "openssl is required to validate the Samsung PKCS#12 certificates"
  command -v base64 >/dev/null 2>&1 || fail "base64 is required"

  SAMSUNG_SRC="$WORK/samsung-agent-skills-src"
  SAMSUNG_ARCHIVE="$WORK/samsung-agent-skills.tar.gz"
  say "Fetching Samsung-maintained Tizen CLI at pinned commit $UPSTREAM_REF"
  curl -fsSL --retry 3 "https://codeload.github.com/Samsung/tizen-agent-skills/tar.gz/$UPSTREAM_REF" -o "$SAMSUNG_ARCHIVE"
  mkdir -p "$SAMSUNG_SRC"
  tar -xzf "$SAMSUNG_ARCHIVE" -C "$SAMSUNG_SRC" --strip-components=1
  CLI_DIR="$SAMSUNG_SRC/tizen-sdk-skills/tizen-cli"
  [ -f "$CLI_DIR/package.json" ] || fail "Pinned Samsung source archive does not contain tizen-cli/package.json"
  [ -s "$CLI_DIR/pnpm-lock.yaml" ] || fail "Pinned Samsung CLI pnpm-lock.yaml is missing"
  say "Installing the pinned pnpm version and the exact Samsung CLI dependency lock"
  npm install --global --no-audit --no-fund pnpm@9.15.5
  PNPM_VERSION="$(pnpm --version)"
  [ "$PNPM_VERSION" = "9.15.5" ] || fail "Expected pnpm 9.15.5, found $PNPM_VERSION"
  (cd "$CLI_DIR" && pnpm install --frozen-lockfile && pnpm run build)
  TIZEN_CLI="$CLI_DIR/bin/tizen-sdk.js"
  [ -s "$TIZEN_CLI" ] || fail "Samsung tizen-sdk CLI launcher is missing: $TIZEN_CLI"
  [ -s "$CLI_DIR/dist/tizen-sdk.js" ] || fail "Samsung tizen-sdk CLI build did not produce dist/tizen-sdk.js"

  say "Binding the Samsung CLI to the SDK installed by this workflow"
  node "$TIZEN_CLI" sdk-init --sdk-path "$SDK_PATH" > "$WORK/sdk-init.json"
  node "$TIZEN_CLI" certificate-manager --action get-sdk-data-path > "$WORK/sdk-data-path.json"
  SDK_DATA_PATH="$(python3 - "$WORK/sdk-data-path.json" <<'PYDATA'
import json, sys
obj = json.load(open(sys.argv[1], encoding="utf-8"))
if obj.get("status") != "success":
    raise SystemExit("Samsung CLI could not resolve TIZEN_SDK_DATA_PATH: " + json.dumps(obj))
value = (obj.get("result") or {}).get("sdk_data_path")
if not value:
    raise SystemExit("Samsung CLI did not return result.sdk_data_path")
print(value)
PYDATA
)"
  [ -d "$SDK_DATA_PATH" ] || fail "Resolved Tizen SDK data directory does not exist: $SDK_DATA_PATH"

  CERT_DIR="$SDK_DATA_PATH/keystore/samsung/$SAMSUNG_PROFILE"
  [ ! -e "$CERT_DIR" ] || fail "Samsung certificate directory already exists; refusing to overwrite it: $CERT_DIR"
  install -d -m 0700 "$CERT_DIR"
  cleanup_samsung_signing_secrets() {
    [ -z "${AUTHOR_PASSWORD_FILE:-}" ] || rm -f "$AUTHOR_PASSWORD_FILE"
    [ -z "${DISTRIBUTOR_PASSWORD_FILE:-}" ] || rm -f "$DISTRIBUTOR_PASSWORD_FILE"
    if [ -n "${CERT_DIR:-}" ] && [ -d "$CERT_DIR" ]; then
      rm -f "$CERT_DIR/author.p12" "$CERT_DIR/distributor.p12" "$CERT_DIR/author.pwd" "$CERT_DIR/distributor.pwd"
      rmdir "$CERT_DIR" 2>/dev/null || true
    fi
    unset TIZEN_SAMSUNG_AUTHOR_PASSWORD TIZEN_SAMSUNG_DISTRIBUTOR_PASSWORD
    unset TIZEN_SAMSUNG_AUTHOR_VERIFY_PASSWORD TIZEN_SAMSUNG_DISTRIBUTOR_VERIFY_PASSWORD
    unset TIZEN_SAMSUNG_AUTHOR_P12_B64 TIZEN_SAMSUNG_DISTRIBUTOR_P12_B64
  }
  trap cleanup_samsung_signing_secrets EXIT
  umask 077
  printf '%s' "$TIZEN_SAMSUNG_AUTHOR_P12_B64" | base64 -d > "$CERT_DIR/author.p12" || fail "Could not decode Samsung author PKCS#12 secret"
  printf '%s' "$TIZEN_SAMSUNG_DISTRIBUTOR_P12_B64" | base64 -d > "$CERT_DIR/distributor.p12" || fail "Could not decode Samsung distributor PKCS#12 secret"
  [ -s "$CERT_DIR/author.p12" ] || fail "Decoded author.p12 is empty"
  [ -s "$CERT_DIR/distributor.p12" ] || fail "Decoded distributor.p12 is empty"
  chmod 0600 "$CERT_DIR/author.p12" "$CERT_DIR/distributor.p12"

  # OpenSSL reads passwords from the process environment; passwords are never
  # added to this script's command line or printed to the Actions log.
  export TIZEN_SAMSUNG_AUTHOR_VERIFY_PASSWORD="$TIZEN_SAMSUNG_AUTHOR_PASSWORD"
  export TIZEN_SAMSUNG_DISTRIBUTOR_VERIFY_PASSWORD="$TIZEN_SAMSUNG_DISTRIBUTOR_PASSWORD"
  openssl pkcs12 -in "$CERT_DIR/author.p12" -clcerts -nokeys \
    -passin env:TIZEN_SAMSUNG_AUTHOR_VERIFY_PASSWORD \
    -out "$WORK/author-leaf.pem" 2>/dev/null \
    || fail "Samsung author PKCS#12 cannot be opened with the supplied password"
  openssl pkcs12 -in "$CERT_DIR/distributor.p12" -clcerts -nokeys \
    -passin env:TIZEN_SAMSUNG_DISTRIBUTOR_VERIFY_PASSWORD \
    -out "$WORK/distributor-leaf.pem" 2>/dev/null \
    || fail "Samsung distributor PKCS#12 cannot be opened with the supplied password"
  openssl x509 -in "$WORK/author-leaf.pem" -noout -issuer -subject > "$WORK/author-certificate.txt"
  openssl x509 -in "$WORK/distributor-leaf.pem" -noout -issuer -subject -ext subjectAltName > "$WORK/distributor-certificate.txt"

  # These CA files are shipped in Samsung's own pinned source tree. Verifying
  # against them prevents a self-asserted issuer string from passing this gate.
  SAMSUNG_CA_DIR="$SAMSUNG_SRC/tizen-sdk-skills/common/assets/samsung-tv-ca"
  AUTHOR_CA="$SAMSUNG_CA_DIR/vd_tizen_dev_author_ca.cer"
  if [ "$SAMSUNG_PRIVILEGE" = "Partner" ]; then
    DISTRIBUTOR_CA="$SAMSUNG_CA_DIR/vd_tizen_dev_partner2.crt"
  else
    DISTRIBUTOR_CA="$SAMSUNG_CA_DIR/vd_tizen_dev_public2.crt"
  fi
  [ -s "$AUTHOR_CA" ] || fail "Pinned Samsung author CA asset is missing: $AUTHOR_CA"
  [ -s "$DISTRIBUTOR_CA" ] || fail "Pinned Samsung distributor CA asset is missing: $DISTRIBUTOR_CA"
  openssl verify -partial_chain -CAfile "$AUTHOR_CA" "$WORK/author-leaf.pem" > "$WORK/author-ca-verification.txt" \
    || fail "Author certificate does not verify against Samsung's pinned author CA"
  openssl verify -partial_chain -CAfile "$DISTRIBUTOR_CA" "$WORK/distributor-leaf.pem" > "$WORK/distributor-ca-verification.txt" \
    || fail "Distributor certificate does not verify against the pinned Samsung $SAMSUNG_PRIVILEGE CA"
  python3 - "$WORK/author-certificate.txt" "$WORK/distributor-certificate.txt" <<'PYCERT'
from pathlib import Path
import sys

author = Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace")
distributor = Path(sys.argv[2]).read_text(encoding="utf-8", errors="replace")
if "issuer=" not in author:
    raise SystemExit("Author certificate has no readable issuer field")
if "issuer=" not in distributor:
    raise SystemExit("Distributor certificate has no readable issuer field")
if "deviceid" not in distributor.lower():
    raise SystemExit("Distributor certificate has no deviceid subjectAltName. It must be generated with the target Samsung TV or TV-emulator DUID.")
print("Both certificate chains verified against Samsung's pinned CA assets; distributor deviceid extension detected.")
PYCERT

  AUTHOR_PASSWORD_FILE="$WORK/author-password.env"
  DISTRIBUTOR_PASSWORD_FILE="$WORK/distributor-password.env"
  printf 'TIZEN_AUTHOR_CERTIFICATE_PASSWORD=%s\n' "$TIZEN_SAMSUNG_AUTHOR_PASSWORD" > "$AUTHOR_PASSWORD_FILE"
  printf 'TIZEN_DISTRIBUTOR_CERTIFICATE_PASSWORD=%s\n' "$TIZEN_SAMSUNG_DISTRIBUTOR_PASSWORD" > "$DISTRIBUTOR_PASSWORD_FILE"
  chmod 0600 "$AUTHOR_PASSWORD_FILE" "$DISTRIBUTOR_PASSWORD_FILE"
  unset TIZEN_SAMSUNG_AUTHOR_PASSWORD TIZEN_SAMSUNG_DISTRIBUTOR_PASSWORD

  say "Creating the Samsung TV signing profile with Samsung's certificate-manager"
  node "$TIZEN_CLI" certificate-manager --action create-samsung-profile \
    --profile-name "$SAMSUNG_PROFILE" --privilege "$SAMSUNG_PRIVILEGE" --active \
    --author-password-file "$AUTHOR_PASSWORD_FILE" \
    --distributor-password-file "$DISTRIBUTOR_PASSWORD_FILE" > "$WORK/samsung-profile-create.json"
  python3 - "$WORK/samsung-profile-create.json" "$SAMSUNG_PROFILE" <<'PYPROFILE'
import json, sys
obj = json.load(open(sys.argv[1], encoding="utf-8"))
if obj.get("status") != "success":
    raise SystemExit("Samsung signing profile creation failed: " + json.dumps(obj))
result = obj.get("result") or {}
if result.get("profile_name") != sys.argv[2]:
    raise SystemExit("Samsung CLI created a different signing profile: " + json.dumps(result))
print("Samsung signing profile created and activated.")
PYPROFILE

  say "Building the TV receiver with the explicit Samsung signing profile"
  node "$TIZEN_CLI" build-project --project "$PROJECT" --build-type Release \
    --sign-profile "$SAMSUNG_PROFILE" --clean > "$WORK/samsung-build-result.json"
  python3 - "$WORK/samsung-build-result.json" "$PROJECT" "$WORK/samsung-wgt-path.txt" <<'PYBUILD'
import json
import pathlib
import sys

result_file = pathlib.Path(sys.argv[1])
project = pathlib.Path(sys.argv[2]).resolve()
output_file = pathlib.Path(sys.argv[3])

obj = json.loads(result_file.read_text(encoding="utf-8"))
if obj.get("status") != "success":
    raise SystemExit("Samsung-signed Tizen build failed: " + json.dumps(obj))

result = obj.get("result") or {}
artifacts = result.get("artifacts")
if not isinstance(artifacts, list):
    raise SystemExit("Samsung CLI success response has no result.artifacts list")

matches = []
for artifact in artifacts:
    if not isinstance(artifact, dict):
        continue

    raw_path = artifact.get("path")
    fmt = str(artifact.get("format", "")).lower()

    if not raw_path:
        continue

    candidate = pathlib.Path(raw_path)
    if not candidate.is_absolute():
        candidate = project / candidate

    candidate = candidate.resolve()

    if fmt == "wgt" or candidate.suffix.lower() == ".wgt":
        try:
            candidate.relative_to(project)
        except ValueError:
            raise SystemExit(
                "Samsung CLI reported a WGT outside the generated project: "
                + str(candidate)
            )
        if candidate.is_file() and candidate.stat().st_size > 0:
            matches.append(candidate)

if len(matches) != 1:
    raise SystemExit(
        f"Expected exactly one existing WGT in Samsung CLI result.artifacts; "
        f"found {len(matches)}. Artifacts: {json.dumps(artifacts)}"
    )

output_file.write_text(str(matches[0]) + "\n", encoding="utf-8")
print("Samsung CLI reported exactly one existing WGT artifact.")
print("Selected artifact:", matches[0])
PYBUILD

  WGT="$(cat "$WORK/samsung-wgt-path.txt")"
  [ -s "$WGT" ] || fail "Samsung CLI artifact path is missing or empty"
  python3 scripts/validate_tizen_wgt.py --wgt "$WGT"
  FINAL_WGT="$OUTPUT/PS-Link-Tizen-TV-samsung-signed.wgt"
  install -m 0600 "$WGT" "$FINAL_WGT"
  python3 - "$FINAL_WGT" "$OUTPUT/manifest.json" "$SDK_VERSION" "$TV_VERSION" "$TV_PROFILE" "$TEMPLATE" "$SAMSUNG_PROFILE" "$WORK/author-certificate.txt" "$WORK/distributor-certificate.txt" <<'PYMANIFEST'
import hashlib, json, pathlib, sys
wgt = pathlib.Path(sys.argv[1])
def issuer(path):
  lines = pathlib.Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
  return next((line.strip() for line in lines if line.lower().startswith("issuer=")), "issuer not found")
manifest = {
  "artifact": wgt.name,
  "format": "WGT",
  "tizen_platform": sys.argv[3],
  "tv_platform_version": sys.argv[4],
  "tv_profile": sys.argv[5],
  "template": sys.argv[6],
  "size_bytes": wgt.stat().st_size,
  "sha256": hashlib.sha256(wgt.read_bytes()).hexdigest(),
  "signing": "Samsung-issued Certificate Profile",
  "signing_profile": sys.argv[7],
  "author_certificate_issuer": issuer(sys.argv[8]),
  "distributor_certificate_issuer": issuer(sys.argv[9]),
  "distributor_deviceid_extension_detected": True,
  "pinned_samsung_ca_chain_validation": "passed for author and distributor certificates",
  "device_installability": "candidate only; install acceptance depends on the target TV DUID being present in the distributor certificate and has not been device-tested",
  "physical_device_tested": False,
  "production_status": "Samsung-profile-signed candidate; not certified as store-ready or physically validated",
}
pathlib.Path(sys.argv[2]).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(json.dumps(manifest, indent=2))
PYMANIFEST
  cleanup_samsung_signing_secrets
  trap - EXIT
  unset TIZEN_SAMSUNG_AUTHOR_P12_B64 TIZEN_SAMSUNG_DISTRIBUTOR_P12_B64
  say "SUCCESS: Samsung-profile-signed WGT built; device installation remains to be tested"
  printf 'WGT: %s\nManifest: %s\n' "$FINAL_WGT" "$OUTPUT/manifest.json"
elif [ "$SIGNING_MODE" = "development" ]; then
  say "Building a development WGT with the SDK default developer certificates"
  "$TZ_TOOL" build -b Debug -w "$PROJECT"
  "$TZ_TOOL" pack -w "$PROJECT"
  WGT="$(find "$PROJECT/Debug" -type f -name '*.wgt' -print -quit 2>/dev/null)"
  [ -n "$WGT" ] || fail "tz build/pack returned but no WGT was found in $PROJECT/Debug"
  python3 scripts/validate_tizen_wgt.py --wgt "$WGT"
  FINAL_WGT="$OUTPUT/PS-Link-Tizen-TV-development-default-signed-not-device-deployable.wgt"
  install -m 0644 "$WGT" "$FINAL_WGT"
  python3 - "$FINAL_WGT" "$OUTPUT/manifest.json" "$SDK_VERSION" "$TV_VERSION" "$TV_PROFILE" "$TEMPLATE" <<'PYMANIFEST'
import hashlib, json, pathlib, sys
wgt = pathlib.Path(sys.argv[1])
manifest = {
  "artifact": wgt.name,
  "format": "WGT",
  "tizen_platform": sys.argv[3],
  "tv_platform_version": sys.argv[4],
  "tv_profile": sys.argv[5],
  "template": sys.argv[6],
  "size_bytes": wgt.stat().st_size,
  "sha256": hashlib.sha256(wgt.read_bytes()).hexdigest(),
  "signing": "Tizen SDK default developer certificates",
  "device_installability": "not claimed; this is not a Samsung-issued Certificate Profile and must not be treated as installable on a modern Samsung TV or TV emulator",
  "physical_device_tested": False,
  "production_status": "development-only; Samsung signing and device validation remain outstanding",
}
pathlib.Path(sys.argv[2]).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
print(json.dumps(manifest, indent=2))
PYMANIFEST
  say "SUCCESS: development WGT created; it is not a Samsung-device deployment package"
  printf 'WGT: %s\nManifest: %s\n' "$FINAL_WGT" "$OUTPUT/manifest.json"
else
  fail "Unknown TIZEN_SIGNING_MODE='$SIGNING_MODE'. Use development or samsung."
fi
