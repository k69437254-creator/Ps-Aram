#!/usr/bin/env bash
set -Eeuo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

ANDROID_HOME="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
export ANDROID_HOME
export ANDROID_SDK_ROOT="$ANDROID_HOME"
[[ -n "$ANDROID_HOME" && -d "$ANDROID_HOME" ]] || {
  echo "ERROR: ANDROID_HOME/ANDROID_SDK_ROOT is not configured." >&2
  exit 1
}

ADB="$ANDROID_HOME/platform-tools/adb"
EMULATOR="$ANDROID_HOME/emulator/emulator"
AVDMANAGER="$(command -v avdmanager || true)"
[[ -x "$ADB" ]] || { echo "ERROR: adb was not found: $ADB" >&2; exit 1; }
[[ -x "$EMULATOR" ]] || { echo "ERROR: Android emulator was not found: $EMULATOR" >&2; exit 1; }
if [[ -z "$AVDMANAGER" ]]; then
  for candidate in \
    "$ANDROID_HOME/cmdline-tools/latest/bin/avdmanager" \
    "$ANDROID_HOME/cmdline-tools/bin/avdmanager"; do
    if [[ -x "$candidate" ]]; then AVDMANAGER="$candidate"; break; fi
  done
fi
[[ -n "$AVDMANAGER" && -x "$AVDMANAGER" ]] || {
  echo "ERROR: avdmanager was not found in the Android SDK." >&2
  exit 1
}

APK="mobile/build/outputs/apk/debug/mobile-debug.apk"
[[ -f "$APK" ]] || { echo "ERROR: Mobile APK was not found: $APK" >&2; exit 1; }

API_LEVEL="35"
SYSTEM_IMAGE="system-images;android-${API_LEVEL};google_apis;x86_64"
AVD_NAME="pslink-mobile-smoke-api${API_LEVEL}"
EMULATOR_PORT="${EMULATOR_PORT:-5554}"
SERIAL="emulator-${EMULATOR_PORT}"
BOOT_TIMEOUT_SECONDS="${PSLINK_EMULATOR_BOOT_TIMEOUT_SECONDS:-1200}"
SERVICE_TIMEOUT_SECONDS="${PSLINK_EMULATOR_SERVICE_TIMEOUT_SECONDS:-300}"
AVD_HOME="${ANDROID_AVD_HOME:-$HOME/.android/avd}"
export ANDROID_AVD_HOME="$AVD_HOME"
export ANDROID_SERIAL="$SERIAL"
mkdir -p "$AVD_HOME"

LOG_DIR="${RUNNER_TEMP:-${TMPDIR:-/tmp}}"
mkdir -p "$LOG_DIR"
EMULATOR_LOG="$LOG_DIR/pslink-mobile-emulator.log"
: > "$EMULATOR_LOG"
EMULATOR_PID=""

cleanup() {
  local status=$?
  trap - EXIT
  set +e
  if [[ -n "$EMULATOR_PID" ]]; then
    "$ADB" -s "$SERIAL" emu kill >/dev/null 2>&1
    for _ in $(seq 1 15); do
      kill -0 "$EMULATOR_PID" 2>/dev/null || break
      sleep 1
    done
    kill "$EMULATOR_PID" 2>/dev/null
    wait "$EMULATOR_PID" 2>/dev/null
  fi
  if [[ "$status" -ne 0 ]]; then
    echo "===== Android emulator log (last 250 lines) =====" >&2
    tail -n 250 "$EMULATOR_LOG" >&2 || true
  fi
  exit "$status"
}
trap cleanup EXIT

# AVD is provisioned explicitly so startup readiness can be controlled here,
# rather than relying on the runner action's premature InputManager call.
printf 'no\n' | "$AVDMANAGER" create avd \
  --force \
  --name "$AVD_NAME" \
  --package "$SYSTEM_IMAGE" \
  --device pixel_5

AVD_CONFIG="$AVD_HOME/$AVD_NAME.avd/config.ini"
[[ -f "$AVD_CONFIG" ]] || { echo "ERROR: AVD config was not created: $AVD_CONFIG" >&2; exit 1; }
set_avd_config() {
  local key="$1" value="$2"
  if grep -q "^${key}=" "$AVD_CONFIG"; then
    sed -i "s|^${key}=.*|${key}=${value}|" "$AVD_CONFIG"
  else
    printf '%s=%s\n' "$key" "$value" >> "$AVD_CONFIG"
  fi
}
set_avd_config hw.cpu.ncore 2
set_avd_config hw.ramSize 3072

ACCEL_ARGS=()
if [[ -e /dev/kvm && -r /dev/kvm && -w /dev/kvm ]]; then
  echo "KVM is available; launching the emulator with hardware acceleration."
else
  echo "WARNING: /dev/kvm is unavailable to this runner; using software emulation."
  ACCEL_ARGS=(-accel off)
fi

"$ADB" start-server
"$EMULATOR" \
  -port "$EMULATOR_PORT" \
  -avd "$AVD_NAME" \
  -no-snapshot-load \
  -no-snapshot-save \
  -no-window \
  -gpu swiftshader_indirect \
  -noaudio \
  -no-boot-anim \
  -camera-back none \
  -camera-front none \
  "${ACCEL_ARGS[@]}" \
  > "$EMULATOR_LOG" 2>&1 &
EMULATOR_PID=$!

echo "Waiting for $SERIAL to become ADB-online and finish booting (timeout: ${BOOT_TIMEOUT_SECONDS}s)."
BOOT_DEADLINE=$((SECONDS + BOOT_TIMEOUT_SECONDS))
BOOT_COMPLETED=0
while (( SECONDS < BOOT_DEADLINE )); do
  if ! kill -0 "$EMULATOR_PID" 2>/dev/null; then
    echo "ERROR: Android emulator process exited before boot completed." >&2
    exit 1
  fi
  DEVICE_STATE="$("$ADB" -s "$SERIAL" get-state 2>/dev/null || true)"
  if [[ "$DEVICE_STATE" == "device" ]]; then
    BOOT_STATE="$("$ADB" -s "$SERIAL" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r' || true)"
    if [[ "$BOOT_STATE" == "1" ]]; then
      BOOT_COMPLETED=1
      break
    fi
  fi
  sleep 3
done
if [[ "$BOOT_COMPLETED" != "1" ]]; then
  echo "ERROR: Android emulator did not finish booting within ${BOOT_TIMEOUT_SECONDS}s." >&2
  "$ADB" devices -l >&2 || true
  exit 1
fi
echo "Android boot property is complete. Waiting for framework services."

# sys.boot_completed=1 does not guarantee that InputManager/SystemUI and the
# Settings provider have registered. Wait for them before issuing input/settings
# commands; this avoids the known android-emulator-runner input-service race.
SERVICE_DEADLINE=$((SECONDS + SERVICE_TIMEOUT_SECONDS))
FRAMEWORK_READY=0
while (( SECONDS < SERVICE_DEADLINE )); do
  INPUT_SERVICE="$("$ADB" -s "$SERIAL" shell service check input 2>/dev/null | tr -d '\r' || true)"
  ACTIVITY_SERVICE="$("$ADB" -s "$SERIAL" shell service check activity 2>/dev/null | tr -d '\r' || true)"
  PACKAGE_SERVICE="$("$ADB" -s "$SERIAL" shell service check package 2>/dev/null | tr -d '\r' || true)"
  SETTINGS_VALUE="$("$ADB" -s "$SERIAL" shell settings get global window_animation_scale 2>/dev/null | tr -d '\r' || true)"
  if [[ "$INPUT_SERVICE" == *found* && "$ACTIVITY_SERVICE" == *found* && \
        "$PACKAGE_SERVICE" == *found* && "$SETTINGS_VALUE" =~ ^[0-9]+([.][0-9]+)?$ ]]; then
    FRAMEWORK_READY=1
    break
  fi
  sleep 2
done
if [[ "$FRAMEWORK_READY" != "1" ]]; then
  echo "ERROR: Android framework services did not become ready within ${SERVICE_TIMEOUT_SECONDS}s." >&2
  echo "Input service: ${INPUT_SERVICE:-unavailable}" >&2
  echo "Activity service: ${ACTIVITY_SERVICE:-unavailable}" >&2
  echo "Package service: ${PACKAGE_SERVICE:-unavailable}" >&2
  echo "Settings probe: ${SETTINGS_VALUE:-unavailable}" >&2
  exit 1
fi

echo "InputManager, ActivityManager, PackageManager, and Settings provider are ready."
"$ADB" -s "$SERIAL" shell input keyevent 82
"$ADB" -s "$SERIAL" shell settings put global window_animation_scale 0.0
"$ADB" -s "$SERIAL" shell settings put global transition_animation_scale 0.0
"$ADB" -s "$SERIAL" shell settings put global animator_duration_scale 0.0

"$ADB" -s "$SERIAL" get-state | grep -Fxq device
bash .github/scripts/smoke-test-mobile.sh

echo "PASS: PS Link Mobile launcher smoke test completed on $SERIAL."
