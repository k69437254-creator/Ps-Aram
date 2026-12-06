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
# Launch the exported MAIN/LAUNCHER entry point. MainActivity is deliberately non-exported.
launch_output="$(adb shell am start -W -a android.intent.action.MAIN -c android.intent.category.LAUNCHER -p "$PACKAGE" 2>&1)" || {
  echo "$launch_output" >&2
  echo "Launcher activity could not be started." >&2
  adb logcat -d -v time >&2 || true
  exit 1
}
echo "$launch_output"
visible=0
last_activities=""
for _ in $(seq 1 30); do
  last_activities="$(adb shell dumpsys activity activities 2>/dev/null || true)"
  if grep -Fq "$PACKAGE/$LAUNCHER" <<<"$last_activities" &&
     grep -Eq 'mResumedActivity|topResumedActivity' <<<"$last_activities"; then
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
