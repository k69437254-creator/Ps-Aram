#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

NANO="third_party/xstreaming-nano-rs"
BRIDGE="mobile/src/main/java/com/xstreaming/nano/NanoRustBridge.java"
ACTIVITY="mobile/src/main/java/com/pslink/mobile/XboxNanoEngineProbeActivity.kt"

for f in \
    "$NANO/Cargo.toml" \
    "$NANO/Cargo.lock" \
    "$NANO/build.rs" \
    "$NANO/src/lib.rs" \
    "$NANO/src/android.rs" \
    "$NANO/LICENSE" \
    "$BRIDGE" \
    "$ACTIVITY" \
    "docs/XBOX_NATIVE_ENGINE_POC.md"; do

    [[ -s "$f" ]] || {
        echo "ERROR: Required Xbox Nano POC file missing or empty: $f" >&2
        exit 2
    }
done

python3 - <<'PY'
from pathlib import Path
import xml.etree.ElementTree as ET

root = Path(".")
android = "{http://schemas.android.com/apk/res/android}"

gradle = (root / "mobile/build.gradle.kts").read_text()
bridge = (root / "mobile/src/main/java/com/xstreaming/nano/NanoRustBridge.java").read_text()
activity = (root / "mobile/src/main/java/com/pslink/mobile/XboxNanoEngineProbeActivity.kt").read_text()
workflow = (root / ".github/workflows/android.yml").read_text()
proguard = (root / "mobile/proguard-rules.pro").read_text()
platform = (root / "mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt").read_text()
native_source = (root / "third_party/xstreaming-nano-rs/src/android.rs").read_text()

manifest = ET.parse(root / "mobile/src/main/AndroidManifest.xml").getroot()
app = manifest.find("application")
assert app is not None, "Manifest application element missing"

probe = None
for node in app.findall("activity"):
    if node.attrib.get(android + "name") == "com.pslink.mobile.XboxNanoEngineProbeActivity":
        probe = node
        break

assert probe is not None, "Probe activity is not registered"
assert probe.attrib.get(android + "exported") == "false", "Probe must remain internal"

for token in (
    "buildXStreamingNanoRustArm64",
    "aarch64-linux-android",
    "libnano_rs.so",
    "jniLibs.srcDir(xstreamingNanoJniLibs)",
):
    assert token in gradle, f"Gradle integration missing: {token}"

for token in (
    'System.loadLibrary("nano_rs")',
    "nativeCreateBridge",
    "nativeDestroyBridge",
    "isNativeAvailable",
):
    assert token in bridge, f"JNI bridge missing: {token}"

for token in (
    "Java_com_xstreaming_nano_NanoRustBridge_nativeCreateBridge",
    "Java_com_xstreaming_nano_NanoRustBridge_nativeDestroyBridge",
):
    assert token in native_source, f"Upstream JNI export missing: {token}"

assert "NanoRustBridge" in activity
assert "isNativeAvailable()" in activity
assert "layoutDirection = View.LAYOUT_DIRECTION_RTL" in activity
assert "aarch64-linux-android" in workflow
assert "probe" in workflow.lower()
assert "com.xstreaming.nano.NanoRustBridge" in proguard

assert "Xbox Remote Play — تسجيل الدخول والاتصال" in platform
assert "XboxRemotePlayActivity::class.java" in platform
assert "فحص تحميل محرك Xbox الداخلي" not in platform

print("Xbox Nano POC source contracts passed.")
PY
