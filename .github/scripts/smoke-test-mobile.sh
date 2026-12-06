#!/usr/bin/env bash
set -Eeuo pipefail
APK="mobile/build/outputs/apk/debug/mobile-debug.apk"
PACKAGE="com.pslink.app"
LAUNCHER="com.pslink.mobile.PlatformHubActivity"
[[ -f "$APK" ]] || { echo "Mobile APK was not found: $APK" >&2; exit 1; }
ready=0
for _ in $(seq 1 120); do
  state="$(adb get-state 2>/dev/null || true)"
  if [[ "$state" == "device" ]]; then ready=1; break; fi
  adb reconnect offline >/dev/null 2>&1 || true
  sleep 2
done
[[ "$ready" == "1" ]] || {
  echo "Android emulator did not become ADB-online within 240 seconds." >&2
  adb devices -l >&2 || true
  exit 1
}
adb install -r "$APK"
adb shell am force-stop "$PACKAGE" || true
adb logcat -c
# Start the exact exported launcher component. The previous package-scoped
# implicit MAIN/LAUNCHER intent returned ActivityNotFound (-91) on the API 35
# emulator even though the packaged manifest contains this launcher filter.
# MainActivity remains deliberately non-exported and must never be started here.
launch_output="$(adb shell am start -W -n "$PACKAGE/$LAUNCHER" 2>&1)" || {
  echo "$launch_output" >&2
  echo "Exported PlatformHubActivity could not be started." >&2
  adb logcat -d -v time >&2 || true
  exit 1
}
if grep -Eq '^Error:' <<<"$launch_output" || ! grep -Fq "$LAUNCHER" <<<"$launch_output"; then
  echo "$launch_output" >&2
  echo "Android did not confirm the exported launcher component." >&2
  adb logcat -d -v time >&2 || true
  exit 1
fi
echo "$launch_output"
visible=0
last_activities=""
for _ in $(seq 1 30); do
  last_activities="$(adb shell dumpsys activity activities 2>/dev/null || true)"
  resumed_activities="$(grep -E 'mResumedActivity|topResumedActivity' <<<"$last_activities" || true)"
  if grep -Fq "$PACKAGE/$LAUNCHER" <<<"$resumed_activities"; then
    visible=1
    break
  fi
  sleep 2
done
if [[ "$visible" != "1" ]]; then
  echo "Launcher activity did not become the resumed activity." >&2
  echo "$last_activities" | grep -E 'mResumedActivity|topResumedActivity|Hist #' >&2 || true
  echo "Android logcat follows:" >&2
  adb logcat -d -v time >&2 || true
  exit 1
fi
echo "PASS: exported PlatformHubActivity launcher remained resumed."
