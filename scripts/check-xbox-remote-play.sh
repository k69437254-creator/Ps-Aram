#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
BRIDGE="mobile/src/main/java/com/xstreaming/nano/NanoRustBridge.java"
AUTH="mobile/src/main/java/com/pslink/mobile/XboxAuthManager.kt"
ACTIVITY="mobile/src/main/java/com/pslink/mobile/XboxRemotePlayActivity.kt"
MANIFEST="mobile/src/main/AndroidManifest.xml"
HUB="mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt"
for f in "$BRIDGE" "$AUTH" "$ACTIVITY" "$MANIFEST" "$HUB"; do [[ -s "$f" ]] || { echo "Missing file: $f" >&2; exit 1; }; done
for symbol in nativeSetStreamInfo nativeSetSurface nativeStart nativeStop nativeSendGamepadState nativeReleaseSurface queueVideoFrame queueAudioFrame updateSessionStatus; do
  grep -q "$symbol" "$BRIDGE" || { echo "Missing native bridge method: $symbol" >&2; exit 1; }
done
for symbol in beginMicrosoftLogin completeMicrosoftLogin restoreOrRefresh discoverHomeConsoles device.auth.xboxlive.com sisu.xboxlive.com xsts.auth.xboxlive.com xhome.gssv-play-prod.xboxlive.com; do
  grep -q "$symbol" "$AUTH" || { echo "Missing XAL integration symbol: $symbol" >&2; exit 1; }
done
for symbol in "updateStreamInfo(" "bindSurface(" "sendGamepadState(" "surfaceCreated" "surfaceDestroyed" "getSessionStatusText" "getWebRtcFps"; do
  grep -q "$symbol" "$ACTIVITY" || { echo "Missing stream integration symbol: $symbol" >&2; exit 1; }
done
grep -q 'ms-xal-000000004c20a908' "$MANIFEST" || { echo "Missing Xbox OAuth callback scheme" >&2; exit 1; }
grep -q 'XboxRemotePlayActivity' "$MANIFEST" || { echo "Missing Xbox Remote Play activity registration" >&2; exit 1; }
grep -q 'XboxRemotePlayActivity' "$HUB" || { echo "Platform hub is not wired to Xbox Remote Play" >&2; exit 1; }
if grep -q 'com.xstreaming.recording.GameRecorder' "$BRIDGE"; then echo "Unexpected optional GameRecorder dependency remains" >&2; exit 1; fi
bash -n scripts/check-xbox-remote-play.sh
echo "Xbox Remote Play source contracts passed (static checks only; not a build or Xbox hardware test)."
