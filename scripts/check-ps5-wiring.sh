#!/usr/bin/env bash
# Static integration guard for the pinned Chiaki-NG PS5 Remote Play path.
# This validates source wiring only; it does not replace a real PS5 test.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
UPSTREAM="$ROOT/third_party/chiaki-ng"
PIN="43728af2e639fecb8a7af1cd68c29820a40de973"

fail() { echo "PS5 WIRING ERROR: $*" >&2; exit 1; }
need_file() { [[ -f "$1" ]] || fail "Missing required file: ${1#"$ROOT"/}"; }
need_text() {
  local file="$1" text="$2" label="$3"
  grep -Fq -- "$text" "$file" || fail "$label (${file#"$ROOT"/})"
}

git -C "$UPSTREAM" rev-parse --is-inside-work-tree >/dev/null 2>&1 || fail "Chiaki-NG checkout missing. Run: bash scripts/bootstrap.sh"
ACTUAL_PIN="$(git -C "$UPSTREAM" rev-parse HEAD)"
[[ "$ACTUAL_PIN" == "$PIN" ]] || fail "Chiaki-NG commit mismatch: expected $PIN, got $ACTUAL_PIN"

FILES=(
  "$ROOT/mobile/build.gradle.kts"
  "$ROOT/mobile/src/main/AndroidManifest.xml"
  "$ROOT/mobile/src/main/java/com/pslink/mobile/TranslationActivity.kt"
  "$ROOT/mobile/src/main/java/com/pslink/mobile/PsnAccountIdClient.kt"
  "$ROOT/mobile/src/main/res/layout/pslink_main_layout.xml"
  "$ROOT/mobile/src/main/res/values-ar/strings.xml"
  "$ROOT/scripts/prepare_upstream.py"
  "$ROOT/scripts/prepare_pslink_voice_engine_coordinator.py"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/main/MainActivity.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/discovery/DiscoveryManager.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/regist/RegistActivity.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/regist/RegistExecuteViewModel.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/session/StreamSession.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/session/StreamInput.kt"
  "$ROOT/mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt"
  "$ROOT/mobile/src/main/java/com/pslink/mobile/VoiceCaptionController.kt"
  "$ROOT/scripts/apply_live_audio_patch.py"
  "$UPSTREAM/android/app/src/main/cpp/chiaki-jni.c"
  "$UPSTREAM/android/app/src/main/cpp/audio-decoder.c"
)
for f in "${FILES[@]}"; do need_file "$f"; done

python3 - "$ROOT" <<'PY'
from pathlib import Path
import sys

root = Path(sys.argv[1])
up = root / "third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki"

def require(path: Path, snippet: str, reason: str) -> None:
    text = path.read_text(encoding="utf-8")
    if snippet not in text:
        raise SystemExit(f"PS5 WIRING ERROR: {reason}: {path}")

# Native Android source, JNI/CMake and upstream app sources must be connected to :mobile.
gradle = root / "mobile/build.gradle.kts"
require(gradle, 'java.srcDir(chiakiAndroidApp.dir("src/main/java"))', "Upstream Kotlin sources are not included")
require(gradle, 'res.srcDir(chiakiAndroidApp.dir("src/main/res"))', "Upstream Android resources are not included")
require(gradle, 'path = file("../third_party/chiaki-ng/CMakeLists.txt")', "Chiaki native CMake project is not linked")
require(gradle, '"-DCHIAKI_ENABLE_ANDROID=ON"', "Chiaki Android native target is disabled")

# App launcher must retain all upstream Remote Play screens and the PS Link translation screen.
manifest = (root / "mobile/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
for name in (
    "com.metallic.chiaki.main.MainActivity",
    "com.metallic.chiaki.stream.StreamActivity",
    "com.metallic.chiaki.regist.RegistActivity",
    "com.metallic.chiaki.regist.RegistExecuteActivity",
    "com.metallic.chiaki.settings.SettingsActivity",
    "com.metallic.chiaki.manualconsole.EditManualConsoleActivity",
    "com.pslink.mobile.TranslationActivity",
):
    if name not in manifest:
        raise SystemExit(f"PS5 WIRING ERROR: Activity is absent from mobile manifest: {name}")
for permission in ("android.permission.INTERNET", "android.permission.ACCESS_NETWORK_STATE"):
    if permission not in manifest:
        raise SystemExit(f"PS5 WIRING ERROR: Missing permission {permission}")

# Home dashboard button must enter the PS Link translation module without replacing Chiaki's host list.
main = up / "main/MainActivity.kt"
require(main, "binding.translationDashboardButton.setOnClickListener", "Translation dashboard button is not wired")
require(main, "RegistActivity::class.java", "PS5 registration screen is not wired")
require(main, "StreamActivity::class.java", "Remote Play stream screen is not wired")
require(main, "ConnectInfo(host.isPS5", "Saved host credentials are not passed into the stream session")

# Discovery, PS5 registration and credential persistence.
discovery = up / "discovery/DiscoveryManager.kt"
require(discovery, 'InetSocketAddress("255.255.255.255", PORT)', "Local PlayStation discovery broadcast is missing")
require(discovery, "DiscoveryService.wakeup", "PS5 wake-up path is missing")
registration = up / "regist/RegistActivity.kt"
require(registration, "private const val PIN_LENGTH = 8", "PS5 8-digit Link Device code validation is missing")
require(registration, "ConsoleVersion.PS5", "PS5 registration option/default is missing")
require(registration, "Base64.decode(psnId, Base64.DEFAULT)", "PSN Account-ID decoding is missing")
require(registration, "RegistInfo.ACCOUNT_ID_SIZE", "PSN Account-ID size validation is missing")
require(registration, "Target.PS5_1", "PS5 registration target is missing")
registration_vm = up / "regist/RegistExecuteViewModel.kt"
require(registration_vm, "Regist(info, log.log, this::registEvent)", "Native Chiaki registration call is missing")
require(registration_vm, "RegisteredHost(host)", "Registration credentials are not persisted")

# Remote Play session and input path must reach Chiaki's native session API.
stream = up / "stream/StreamActivity.kt"
require(stream, "dispatchKeyEvent(event)", "Hardware keyboard/controller key events are not routed")
require(stream, "onGenericMotionEvent(event)", "Bluetooth gamepad analog events are not routed")
session = up / "session/StreamSession.kt"
require(session, "Session(connectInfo", "Native Chiaki session creation is missing")
require(session, "session.start()", "Native Chiaki session start is missing")
require(session, "session.setSurface(surface)", "Decoded stream surface is not attached")
require(session, "session?.setControllerState(it)", "Controller state is not passed to Chiaki")
inputs = up / "session/StreamInput.kt"
require(inputs, "KeyEvent.KEYCODE_BUTTON_A", "Gamepad button mapping is missing")
require(inputs, "MotionEvent.AXIS_X", "Analog stick mapping is missing")

# Build must use the corrected ML Kit type; this caught the last CI failure.
translation = (root / "mobile/src/main/java/com/pslink/mobile/TranslationActivity.kt").read_text(encoding="utf-8")
if "import com.google.mlkit.common.model.DownloadConditions" not in translation:
    raise SystemExit("PS5 WIRING ERROR: DownloadConditions import is not the ML Kit common.model type")
if "import com.google.mlkit.nl.translate.DownloadConditions" in translation:
    raise SystemExit("PS5 WIRING ERROR: obsolete DownloadConditions import remains")

# Prevent Android Auto Backup from copying registered Remote Play keys to a cloud backup.
if 'android:allowBackup="false"' not in manifest:
    raise SystemExit("PS5 WIRING ERROR: registered Remote Play credentials should not be included in Auto Backup")

print("PS5 Remote Play static wiring checks passed:")
print("- pinned Chiaki-NG native engine and Android sources")
print("- local discovery and wake-up path")
print("- PS5 8-digit registration and PSN Account-ID validation")
print("- persisted registration credentials and native stream session")
print("- gamepad input path and corrected ML Kit import")
print("NOTE: this is a source-level check, not a live PS5 connection test.")
PY


# PSN sign-in is wired into the Android registration screen after prepare_upstream.py.
python3 - "$ROOT" <<'PYPSN'
from pathlib import Path
import sys
root = Path(sys.argv[1])
up = root / "third_party/chiaki-ng/android/app/src/main"
activity = (up / "java/com/metallic/chiaki/regist/RegistActivity.kt").read_text(encoding="utf-8")
layout = (up / "res/layout/activity_regist.xml").read_text(encoding="utf-8")
for marker, reason in (("PsnAccountIdClient.accountIdFromRedirect", "PSN Account-ID lookup is not connected"), ("openPsnLogin()", "Sony browser sign-in action is missing"), ("psnExtractAccountButton", "Account-ID extraction button is missing")):
    if marker not in activity and marker not in layout:
        raise SystemExit(f"PS5 WIRING ERROR: {reason}")
for marker in ("psnLoginButton", "psnRedirectUrlEditText", "psnExtractAccountButton"):
    if f"@+id/{marker}" not in layout:
        raise SystemExit(f"PS5 WIRING ERROR: Registration UI is missing {marker}")
print("PSN browser sign-in and Account-ID extraction wiring checks passed.")
PYPSN


# PSLINK_LIVE_AUDIO_WIRING_V1
python3 - "$ROOT" "$UPSTREAM" <<'PYVOICE'
from pathlib import Path
import sys
root = Path(sys.argv[1])
upstream = Path(sys.argv[2])
voice = root / "mobile/src/main/java/com/pslink/mobile/VoiceCaptionController.kt"
lexicon = root / "mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt"
manifest = root / "mobile/src/main/AndroidManifest.xml"
for path in (voice, lexicon, manifest):
    if not path.is_file():
        raise SystemExit(f"PS5 WIRING ERROR: missing live-audio source: {path}")
voice_text = voice.read_text(encoding="utf-8")
lexicon_text = lexicon.read_text(encoding="utf-8")
manifest_text = manifest.read_text(encoding="utf-8")
for snippet, reason in (
    ("SpeechRecognizer.createOnDeviceSpeechRecognizer", "on-device speech recognizer is not selected"),
    ("RecognizerIntent.EXTRA_AUDIO_SOURCE", "decoded PCM is not supplied as the recognition source"),
    ("ArrayBlockingQueue<PcmBlock>(10)", "the PCM bridge is not bounded"),
    ("TranslateLanguage.ENGLISH", "English source translation is missing"),
    ("TranslateLanguage.ARABIC", "Arabic target translation is missing"),
    ("RecognizerIntent.EXTRA_BIASING_STRINGS", "dialogue recognition biasing is missing"),
):
    if snippet not in voice_text:
        raise SystemExit(f"PS5 WIRING ERROR: {reason}")
if "contextualOverride" not in lexicon_text:
    raise SystemExit("PS5 WIRING ERROR: American-dialogue context lexicon is missing")
if "AudioRecord(" in voice_text or "MediaRecorder(" in voice_text:
    raise SystemExit("PS5 WIRING ERROR: voice translation must not construct a microphone recorder")
if "android.permission.RECORD_AUDIO" not in manifest_text or "android.speech.RecognitionService" not in manifest_text:
    raise SystemExit("PS5 WIRING ERROR: speech permission or service-visibility query is missing")

native = upstream / "android/app/src/main/cpp/chiaki-jni.c"
decoder = upstream / "android/app/src/main/cpp/audio-decoder.c"
for path, snippets in (
    (native, ("pslink_audio_frame", "sessionSetAudioCaptureEnabled", "android_chiaki_audio_output_frame(buf, samples_count, session->audio_output)")),
    (decoder, ("PSLINK_LIVE_AUDIO_CAPTURE_V1", "AttachCurrentThread")),
):
    if not path.is_file():
        raise SystemExit(f"PS5 WIRING ERROR: missing native audio source: {path}")
    text = path.read_text(encoding="utf-8")
    for snippet in snippets:
        if snippet not in text:
            raise SystemExit(f"PS5 WIRING ERROR: native audio wiring missing '{snippet}' in {path}")

chiaki = upstream / "android/app/src/main/java/com/metallic/chiaki"
for rel, snippet, reason in (
    ("lib/Chiaki.kt", "eventAudioFrame", "JNI-to-Kotlin decoded audio callback is missing"),
    ("session/StreamSession.kt", "audioFrameCallback", "StreamSession audio callback is missing"),
    ("stream/StreamActivity.kt", "liveDialogueTranslationSwitch", "live dialogue translation UI is not wired"),
):
    path = chiaki / rel
    if not path.is_file() or snippet not in path.read_text(encoding="utf-8"):
        raise SystemExit(f"PS5 WIRING ERROR: {reason}: {path}")
stream_activity = upstream / "android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
if not stream_activity.is_file():
    raise SystemExit("PS5 WIRING ERROR: generated StreamActivity is missing")
stream_text = stream_activity.read_text(encoding="utf-8")
for snippet in ("PSLINK_VOICE_ENGINE_EXCLUSIVITY_V1", "stopPsLinkVoiceCaptionForLegacyMode()", "val tvClient = psLinkTvClient"):
    if snippet not in stream_text:
        raise SystemExit(f"PS5 WIRING ERROR: shared voice/TV session integration is missing: {snippet}")
if "voiceTvClient" in stream_text:
    raise SystemExit("PS5 WIRING ERROR: a second TV WebSocket client would replace the active paired session")
print("PS Link decoded-PCM speech translation and single-TV-session wiring checks passed.")
PYVOICE
