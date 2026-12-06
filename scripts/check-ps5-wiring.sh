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
  "$ROOT/mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt"
  "$ROOT/mobile/src/main/java/com/pslink/mobile/VoiceCaptionController.kt"
  "$ROOT/scripts/apply_live_audio_patch.py"
  "$ROOT/mobile/src/main/res/layout/pslink_main_layout.xml"
  "$ROOT/mobile/src/main/res/values-ar/strings.xml"
  "$ROOT/scripts/prepare_upstream.py"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/main/MainActivity.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/discovery/DiscoveryManager.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/regist/RegistActivity.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/regist/RegistExecuteViewModel.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/session/StreamSession.kt"
  "$UPSTREAM/android/app/src/main/java/com/metallic/chiaki/session/StreamInput.kt"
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

# CoordinatorLayout resolves behavior names from the installed application package;
# the Chiaki classes live in com.metallic.chiaki.main, so require fully qualified names.
layout = root / "mobile/src/main/res/layout/pslink_main_layout.xml"
for behavior in (
    "FloatingActionButtonBackgroundBehavior",
    "FloatingActionButtonSpeedDialBehavior",
):
    qualified = f"com.metallic.chiaki.main.{behavior}"
    require(layout, f'app:layout_behavior="{qualified}"', f"CoordinatorLayout behavior must use its actual package: {qualified}")
    behavior_source = up / "main" / f"{behavior}.kt"
    require(behavior_source, f"class {behavior}", f"CoordinatorLayout behavior class is missing: {behavior}")

# Home dashboard button must enter the PS Link translation module without replacing Chiaki's host list.
main = up / "main/MainActivity.kt"
require(main, "binding.translationDashboardButton.setOnClickListener", "Translation dashboard button is not wired")
require(main, "RegistActivity::class.java", "PS5 registration screen is not wired")
require(main, "StreamActivity::class.java", "Remote Play stream screen is not wired")
require(main, "ConnectInfo(host.isPS5", "Saved host credentials are not passed into the stream session")
main_view_model = up / "main/MainViewModel.kt"
require(main_view_model, "PSLINK_LAUNCH_DISCOVERY_OPT_IN", "Native discovery must remain opt-in at launcher startup")
if "it.active = preferences.discoveryEnabled" in main_view_model.read_text(encoding="utf-8"):
    raise SystemExit("PS5 WIRING ERROR: launcher still starts native network discovery automatically")

# Discovery, PS5 registration and credential persistence.
discovery = up / "discovery/DiscoveryManager.kt"
require(discovery, 'InetSocketAddress("255.255.255.255", PORT)', "Local PlayStation discovery broadcast is missing")
require(discovery, "DiscoveryService.wakeup", "PS5 wake-up path is missing")
require(discovery, "PSLINK_DISCOVERY_FAILURE_FALLBACK", "Discovery initialization failure must not crash the launcher")
require(discovery, "Native discovery library unavailable", "Missing native discovery library is not handled safely")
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

# Live dialogue translation must start from Chiaki-decoded PCM, not screenshots or OCR.
voice = (root / "mobile/src/main/java/com/pslink/mobile/VoiceCaptionController.kt").read_text(encoding="utf-8")
lexicon = (root / "mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt").read_text(encoding="utf-8")
for snippet, reason in (
    ("SpeechRecognizer.createOnDeviceSpeechRecognizer", "On-device speech recognizer is not selected"),
    ("RecognizerIntent.EXTRA_AUDIO_SOURCE", "Custom decoded-PCM source is not connected"),
    ("ArrayBlockingQueue<PcmBlock>(10)", "Audio bridge queue is not bounded"),
    ("TranslateLanguage.ENGLISH", "Google ML Kit English source translation is missing"),
    ("TranslateLanguage.ARABIC", "Google ML Kit Arabic target translation is missing"),
):
    if snippet not in voice:
        raise SystemExit(f"PS5 WIRING ERROR: {reason}")
if "contextualOverride" not in lexicon:
    raise SystemExit("PS5 WIRING ERROR: American dialogue context lexicon is missing")
if "AudioRecord(" in voice or "MediaRecorder(" in voice:
    raise SystemExit("Live voice pipeline must not create a microphone recorder")
if "RecognizerIntent.EXTRA_BIASING_STRINGS" not in voice:
    raise SystemExit("American-dialogue recognition biasing strings are missing")
manifest = (root / "mobile/src/main/AndroidManifest.xml").read_text(encoding="utf-8")
if "android.permission.RECORD_AUDIO" not in manifest or "android.speech.RecognitionService" not in manifest:
    raise SystemExit("Live speech recognition permission or package-visibility query is missing")

# The generated upstream checkout must tap the decoded Chiaki PCM callback and retain Oboe playback.
up_native = root / "third_party/chiaki-ng/android/app/src/main/cpp/chiaki-jni.c"
up_decoder = root / "third_party/chiaki-ng/android/app/src/main/cpp/audio-decoder.c"
up_kotlin = root / "third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/lib/Chiaki.kt"
up_session = root / "third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/session/StreamSession.kt"
up_stream = root / "third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
require(up_native, "pslink_audio_frame", "Native decoded audio frame tap is missing")
require(up_native, "sessionSetAudioCaptureEnabled", "Native audio capture gate is missing")
require(up_native, "android_chiaki_audio_output_frame(buf, samples_count, session->audio_output)", "Original game audio playback path is not preserved")
require(up_decoder, "PSLINK_LIVE_AUDIO_CAPTURE_V1", "JNI audio decoder thread attachment is missing")
require(up_decoder, "AttachCurrentThread", "Native audio callback thread is not attached to JNI")
require(up_kotlin, "eventAudioFrame", "JNI-to-Kotlin decoded audio bridge is missing")
require(up_session, "audioFrameCallback", "StreamSession audio frame callback is missing")
require(up_stream, "liveDialogueTranslationSwitch", "Live dialogue translation switch is not wired in Remote Play")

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
