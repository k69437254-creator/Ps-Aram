#!/usr/bin/env bash
set -Eeuo pipefail

APK="mobile/build/outputs/apk/debug/mobile-debug.apk"
if [[ ! -f "$APK" ]]; then
  echo "Mobile APK was not found: $APK" >&2
  exit 1
fi

adb install -r "$APK"
adb logcat -c
adb shell am start -W -n com.pslink.app/com.metallic.chiaki.main.MainActivity
sleep 15

if ! adb shell dumpsys activity activities | grep -Fq 'com.pslink.app/com.metallic.chiaki.main.MainActivity'; then
  echo 'MainActivity did not remain visible after launch; current activities:' >&2
  adb shell dumpsys activity activities | grep -E 'mResumedActivity|topResumedActivity|Hist #' >&2 || true
  echo 'Android logcat follows:' >&2
  adb logcat -d -v time >&2
  exit 1
fi

echo 'MainActivity remained active after launch.'
