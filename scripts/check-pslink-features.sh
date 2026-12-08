#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
need() {
  local file="$1" marker="$2"
  [[ -f "$ROOT/$file" ]] || { echo "Missing feature file: $file" >&2; exit 1; }
  grep -Fq -- "$marker" "$ROOT/$file" || { echo "Feature marker missing in $file: $marker" >&2; exit 1; }
}
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'PixelCopy.request(surface, bitmap'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt 'TextDirectionHeuristics.RTL'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'private suspend fun resolveCaptionLines('
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'val captions = resolveCaptionLines(detected) { original ->'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'translator.translate(original).awaitResult().trim()'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'activeTranslator = if (arabicOcr) null else Translation.getClient('
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'assets.open("tessdata/ara.traineddata")'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'activity.cacheDir.absolutePath + File.separator'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'TessBaseAPI.OEM_DEFAULT'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'StableTextGate(requiredMatches = 2)'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'state.stability.offer(key, now)'
need mobile/src/main/java/com/pslink/mobile/PsLinkScreenshot.kt 'MediaStore.Images.Media.RELATIVE_PATH'
need mobile/src/main/java/com/pslink/mobile/capture/ScreenRecordingService.kt 'MediaProjectionManager'
need mobile/src/main/java/com/pslink/mobile/capture/ScreenRecordingService.kt 'MediaRecorder.VideoEncoder.H264'
need scripts/prepare_pslink_upstream.py 'psLinkNotificationPermissionLauncher'
need mobile/src/main/java/com/pslink/mobile/capture/VideoEditorActivity.kt 'MediaMuxer'
need mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt 'mappedDpadMask'
need mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt 'ACTION_MOVE'
need mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt 'R.id.crossButtonView'
need mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt 'R.id.pyramidButtonView'
need scripts/prepare_pslink_upstream.py 'setupPsLinkFeatures()'
need scripts/prepare_pslink_audio_recording.py 'PSLINK_NATIVE_AUDIO_RECORDER_JNI_V1'
need scripts/prepare_pslink_audio_recording.py 'pslink_annexb_to_length_prefixed'
need scripts/prepare_pslink_upstream.py 'setControlCustomizationMode'
need scripts/prepare_pslink_upstream.py 'binding.psLinkToolsBar.isGone = false'
need core/shared/src/main/java/com/pslink/core/PsLinkProtocol.kt 'const val KIND_ACK = "ack"'
need tv/app/src/main/java/com/pslink/tv/TvReceiverActivity.kt 'registerDiscovery()'
need tv/app/src/main/java/com/pslink/tv/TvReceiverActivity.kt 'pair_code'
need tv/app/src/main/java/com/pslink/tv/TvMediaPlayer.kt 'MediaCodec.createDecoderByType'
need tv/app/src/main/java/com/pslink/tv/TvCaptionOverlayView.kt 'TextDirectionHeuristics.RTL'
need mobile/src/main/java/com/pslink/mobile/TvSubtitleClient.kt 'sendVideoSample'
need mobile/src/main/java/com/pslink/mobile/TranslationActivity.kt 'discoverServices("_pslink._tcp."'
need mobile/src/main/java/com/pslink/mobile/TvSubtitleClient.kt 'pendingMessageIds'
need mobile/src/main/AndroidManifest.xml 'android:foregroundServiceType="mediaProjection"'
need mobile/src/main/res/layout/activity_pslink_video_editor.xml '@+id/saveEditedVideoButton'
need scripts/verify-apk.sh 'APK_VALIDATION_OK'

bash -n "$ROOT/scripts/verify-apk.sh"
if [[ -f "$ROOT/scripts/diagnose-apk-termux.sh" ]]; then bash -n "$ROOT/scripts/diagnose-apk-termux.sh"; fi
python3 - "$ROOT" <<'PY'
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
root = Path(sys.argv[1])
files = [
    "mobile/src/main/AndroidManifest.xml",
    "tv/app/src/main/AndroidManifest.xml",
    "tv/app/src/main/res/layout/activity_tv_receiver.xml",
    "mobile/src/main/res/layout/activity_translation.xml",
    "mobile/src/main/res/layout/activity_pslink_video_editor.xml",
]
for rel in files:
    ET.parse(root / rel)
print("Android XML parsing passed for manifests and edited layouts.")
PY
if [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt" ]]; then
  grep -Fq 'PixelCopy' "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt" && {
    echo "Unexpected direct PixelCopy use in Activity; helper owns frame sampling."
    exit 1
  } || true
  grep -Fq 'psLinkLiveOcrButton' "$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/activity_stream.xml"
  grep -Fq 'mappedButtonStateChanged' "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/touchcontrols/TouchControlsFragment.kt"
  grep -Fq 'setControlCustomizationMode' "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/touchcontrols/TouchControlsFragment.kt"
  echo "Pinned Chiaki stream UI and touch-control overlays passed source wiring checks."
else
  echo "Chiaki overlay checks deferred; run scripts/bootstrap.sh first."
fi

need tv/app/src/main/java/com/pslink/tv/TvSubtitleServer.kt 'Frame.Binary'
need tv/app/src/main/java/com/pslink/tv/TvMediaPlayer.kt 'AudioTrack.Builder'
need mobile/src/main/java/com/pslink/mobile/TvSubtitleClient.kt 'MEDIA_AUDIO_PCM16'
need scripts/prepare_pslink_live_tv_streaming.py 'PSLINK_LIVE_TV_STREAMING_V1'
need tv/app/src/main/java/com/pslink/tv/TvMediaPlayer.kt 'captionGeneration'
need tv/app/src/main/java/com/pslink/tv/TvMediaPlayer.kt 'VIDEO_QUEUE_CAPACITY = 96'
need tv/app/src/main/java/com/pslink/tv/TvMediaPlayer.kt 'AudioTrack.Builder'
need mobile/src/main/res/layout/pslink_main_layout.xml 'app:layout_behavior="com.metallic.chiaki.main.FloatingActionButtonBackgroundBehavior"'
need mobile/src/main/res/layout/pslink_main_layout.xml 'app:layout_behavior="com.metallic.chiaki.main.FloatingActionButtonSpeedDialBehavior"'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'fun offerPcm'
need mobile/build.gradle.kts 'com.google.mlkit:genai-speech-recognition:1.0.0-alpha2'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'GoogleMlKitStreamingAsr'
need mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt 'AudioSource.Mode.STREAMING'
need mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt 'SpeechRecognizerOptions.Mode.MODE_BASIC'
need mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt 'PSLINK_GOOGLE_PFD_REALTIME_PACER_V1'
need mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt 'contextualOverride'
need mobile/src/main/java/com/pslink/mobile/gamepacks/GameTranslationPackManager.kt 'PSLINK_GAME_TRANSLATOR_V1850_ARABIC_MANAGER_V1'
need mobile/src/main/java/com/pslink/mobile/gamepacks/PackStore.kt 'DEFAULT_URL = "https://gametranslator-packs.gametranslator-pool.workers.dev"'
need mobile/src/main/java/com/pslink/mobile/gamepacks/PackStore.kt 'it.lang.lowercase() == language.lowercase()'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'PSLINK_GAME_TRANSLATOR_ARABIC_PACK_LOOKUP_V1'
need mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt 'PSLINK_GAMETRANSLATOR_AUTO_PACK_LIBRARY_V1'
need mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt 'PSLINK_GAMETRANSLATOR_HDMI_SSE_BRIDGE_V1'
need mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt 'fun acquireOcr('
need mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt 'fun acquireHls('
need mobile/src/main/java/com/pslink/mobile/capture/TvScreenStreamService.kt 'PhoneReceiverServer.release("hls")'
# PSLINK_GAME_TRANSLATOR_V1850_INTEGRATION_V1
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'PSLINK_AUDIO_SENTENCE_COALESCER_V4'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'firstPcmReported'
need mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt 'PSLINK_TRANSLATION_MODE_SHARED_PREFS_FIX_V1'
need scripts/prepare_pslink_translation_mode_session.py 'PSLINK_GAMEPLAY_TOOLBAR_VISIBILITY_FIX_V1'
need scripts/prepare_pslink_upstream.py 'PSLINK_SCROLLABLE_GAMEPLAY_TOOLBAR_V1'
need scripts/prepare_pslink_audio_dialogue.py 'PSLINK_AUDIO_STATUS_DIAGNOSTICS_VISIBILITY_V3'
need mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt 'PSLINK_GOOGLE_SPEECH_MODEL_RUNTIME_ENSURE_V1'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'PSLINK_AUDIO_PIPELINE_WATCHDOG_V1'
# PSLINK_AUDIO_DIALOGUE_RUNTIME_REPAIR_V1
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'PSLINK_AUDIO_QUEUE_DROP_OLDEST_V2'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt 'PSLINK_AUDIO_CAPTION_RENDER_DISPATCH_V1'
need scripts/prepare_pslink_translation_mode_session.py 'PSLINK_OCR_GUARD_FOR_AUDIO_MODE_V1'
need mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt 'PSLINK_AUDIO_PRELOAD_VISIBLE_ON_PLAYSTATION_PAGE_V1'
# PSLINK_AUDIO_CAPTION_AND_UI_REPAIR_V1
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'SENTENCE_QUIET_WINDOW_MS'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'PSLINK_NO_PROFANITY_REDACTION_V1'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt 'PSLINK_CINEMATIC_SUBTITLE_FADE_V2'
need tv/app/src/main/java/com/pslink/tv/TvCaptionOverlayView.kt 'PSLINK_CINEMATIC_SUBTITLE_FADE_V2'
need tv-google/app/src/main/java/com/pslink/tvgoogle/TvCaptionOverlayView.kt 'PSLINK_CINEMATIC_SUBTITLE_FADE_V2'
need tv-fire/app/src/main/java/com/pslink/tvfire/TvCaptionOverlayView.kt 'PSLINK_CINEMATIC_SUBTITLE_FADE_V2'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'fun prepareAssets'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'RemoteModelManager'
need mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt 'startAudioModelPreparation()'
need mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt 'ProgressBar'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'publishCaptionsToReceivers'
need scripts/prepare_pslink_audio_dialogue.py 'PSLINK_AUDIO_DIALOGUE_AUTORUN_V1'
need scripts/prepare_pslink_translation_mode_session.py 'PSLINK_TRANSLATION_MODE_SESSION_HELPER_V1'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'PSLINK_AUDIO_WORKER_OWNED_CLEANUP_V1'
echo "PS Link feature static checks passed. Gradle compilation and live PS5/TV hardware tests are still required."

# PSLINK_COMPLETE_RUNTIME_FIX_V1 — regressions that previously escaped the static checks.
if [[ ! -d "$ROOT/third_party/chiaki-ng" ]]; then
  echo "Chiaki complete-fix checks deferred; run scripts/bootstrap.sh first."
else
  CHI_STREAM="$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
  CHI_CONTROLS="$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/touchcontrols/TouchControlsFragment.kt"
  CHI_STATE="$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/lib/Chiaki.kt"
  CHI_DECODER="$ROOT/third_party/chiaki-ng/android/app/src/main/cpp/video-decoder.c"
  [[ -f "$CHI_STREAM" && -f "$CHI_CONTROLS" && -f "$CHI_STATE" && -f "$CHI_DECODER" ]] || {
    echo "PS Link complete-fix source files are missing after bootstrap." >&2
    exit 1
  }
  grep -Fq 'controlsSources' "$CHI_STREAM"
  grep -Fq 'mergeControllerStates(controlsSources.toList())' "$CHI_STREAM"
  grep -Fq 'import com.metallic.chiaki.touchcontrols.mergeControllerStates' "$CHI_STREAM"
  grep -Fq 'fun mergeControllerStates(sources: List<Flow<ControllerState>>)' "$CHI_CONTROLS"
  grep -Fq 'touches = touches.map { it.copy() }.toTypedArray()' "$CHI_STATE"
  grep -Fq 'psLinkMenuButton' "$CHI_STREAM"
  grep -Fq 'PSLINK_CLEAN_STREAM_OVERLAY_V1' "$CHI_STREAM"
  grep -Fq 'private var psLinkRecordingActive' "$CHI_STREAM"
  grep -Fq 'psLinkStartGameRecording()' "$CHI_STREAM"
  grep -Fq 'startVideoRecording(openedDescriptor.fd)' "$CHI_STREAM"
  grep -Fq 'stopVideoRecording()' "$CHI_STREAM"
  grep -Fq 'PSLINK_NATIVE_STREAM_RECORDER_V1' "$CHI_DECODER"
  grep -Fq 'PSLINK_NATIVE_AUDIO_RECORDER_JNI_V1' "$ROOT/third_party/chiaki-ng/android/app/src/main/cpp/chiaki-jni.c"
  grep -Fq 'PSLINK_NATIVE_AUDIO_CALLBACK_BOUNDS_V1' "$ROOT/scripts/prepare_pslink_live_tv_streaming.py"
  grep -Fq 'ChiakiPcmHlsBridge.publish(data, sampleRate, channels, ptsNs)' "$CHI_STREAM"
  if grep -Eq 'MediaProjectionManager|ScreenRecordingService' "$CHI_STREAM"; then
    echo "Active stream screen still references the phone-display recorder; expected native Chiaki game-stream recording." >&2
    exit 1
  fi
fi
grep -Fq 'تعديل الشفافية' "$ROOT/mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt"
grep -Fq 'consecutiveCaptureFailures' "$ROOT/mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt"
grep -Fq 'val sourceTracks = (0 until extractor.trackCount)' "$ROOT/mobile/src/main/java/com/pslink/mobile/capture/VideoEditorActivity.kt"
grep -Fq 'class ControllerStateMergeTest' "$ROOT/mobile/src/test/java/com/metallic/chiaki/touchcontrols/ControllerStateMergeTest.kt"
echo "PS Link translation, game-stream recording, audio-preserving trim and controller regression checks passed."

# PSLINK_PROFESSIONAL_UPGRADE_GUARDS_V1
LIVE_TRANSLATOR="$ROOT/mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt"
TRANSLATION_ACTIVITY="$ROOT/mobile/src/main/java/com/pslink/mobile/TranslationActivity.kt"
SCREENSHOT="$ROOT/mobile/src/main/java/com/pslink/mobile/PsLinkScreenshot.kt"
# Validate all three live caption-clear paths through the shared implementation.
CLEAR_FRAME_CALLS="$(grep -Fc 'clearCaptionOutput(samplePtsNs)' "$LIVE_TRANSLATOR" || true)"
[[ "$CLEAR_FRAME_CALLS" -eq 3 ]] || {
  echo "Expected exactly three sample-frame caption-clear paths (Arabic OCR failure, empty Arabic OCR and empty translated OCR); found $CLEAR_FRAME_CALLS." >&2
  exit 1
}

grep -Fq 'private fun clearCaptionOutput(timestampNs: Long)' "$LIVE_TRANSLATOR"
grep -Fq 'onCaption(emptyList())' "$LIVE_TRANSLATOR"
grep -Fq 'tvClient?.sendCaptions(emptyList(), timestampNs, sessionId)' "$LIVE_TRANSLATOR"
grep -Fq 'PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), timestampNs)' "$LIVE_TRANSLATOR"
grep -Fq 'resetCaptionCache()' "$LIVE_TRANSLATOR"

grep -Fq 'requestGeneration != translatorGeneration' "$TRANSLATION_ACTIVITY"
grep -Fq 'requestGeneration != ocrGeneration' "$TRANSLATION_ACTIVITY"
grep -Fq 'surface.isAttachedToWindow' "$SCREENSHOT"
grep -Fq 'surface.holder.surface.isValid' "$SCREENSHOT"
grep -Fq 'activity.isDestroyed' "$SCREENSHOT"
grep -Fq 'overridePendingTransition(android.R.anim.fade_in, android.R.anim.fade_out)' "$TRANSLATION_ACTIVITY"
grep -Fq 'PhoneReceiverServer.publishCaptionsToReceivers(' "$LIVE_TRANSLATOR"
echo "PS Link stale-callback, screenshot lifecycle, navigation transition and caption-clear regression guards passed."

# PSLINK_GAMEPLAY_EXPERIENCE_CHECKS_V1
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'PSLINK_DIALOGUE_CROP_V1'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'InputImage.fromBitmap(dialogueBitmap, 0)'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'ocrArabic(tessAPI, dialogueBitmap)'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt 'PSLINK_CINEMATIC_CAPTION_V1'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt '.setMaxLines(2)'
need mobile/src/main/AndroidManifest.xml 'android:screenOrientation="landscape"'
need scripts/prepare_pslink_gameplay_experience.py 'PSLINK_GAMEPLAY_EXPERIENCE_HELPER_V1'
if [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/fragment_controls.xml" ]]; then
  grep -Fq 'PSLINK_LANDSCAPE_CONTROLS_V1' "$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/fragment_controls.xml"
  CHI_STREAM="$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
  grep -Fq 'PSLINK_TRANSLATION_MODE_SESSION_HELPER_V1' "$CHI_STREAM"
  grep -Fq 'applyPsLinkTranslationMode(psLinkSavedTranslationMode)' "$CHI_STREAM"
  if grep -Fq 'PSLINK_AUTO_TRANSLATION_PER_SESSION_V1' "$CHI_STREAM"; then
    echo "Obsolete gameplay auto-translation marker survived saved-mode wiring." >&2
    exit 1
  fi
  grep -Fq 'PSLINK_STICK_BOUNDS_V1' "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/touchcontrols/AnalogStickView.kt"
fi
echo "PS Link landscape gameplay and dialogue-caption checks passed."

# PSLINK_LIVE_CAPTION_PIPELINE_CHECKS_V1
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'PSLINK_LIVE_CAPTION_SCOPE_V1'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'private const val SAMPLE_INTERVAL_MS = 250L'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt 'PSLINK_SPATIAL_PHONE_CAPTION_V1'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'private fun publishCaptionGeometry'
need receivers/shared/pslink-spatial-captions.js 'PSLINK_SPATIAL_CAPTION_FIT_V1'
need scripts/prepare_pslink_live_captions.py 'PSLINK_LIVE_CAPTIONS_AUTORUN_V1'
if [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt" ]]; then
  grep -Fq 'PSLINK_CAPTION_SCOPE_PICKER_V1' "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
fi
echo "PS Link live Arabic caption pipeline source checks passed."

# PSLINK_PREMIUM_TOUCH_CONTROLS_CHECKS_V1
grep -Fq 'PSLINK_TOUCH_LAYOUT_PRESET_MIGRATION_V2' "$ROOT/mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt"
grep -Fq 'PSLINK_PREMIUM_TOUCH_CONTROLS_V1' "$ROOT/scripts/prepare_pslink_gameplay_experience.py"
python3 "$ROOT/tests/test_pslink_touch_controls_design.py"
if [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/fragment_controls.xml" ]]; then
  CHI_CONTROLS="$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/fragment_controls.xml"
  CHI_BUTTONS="$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/touchcontrols/ButtonView.kt"
  grep -Fq '@drawable/pslink_analog_base' "$CHI_CONTROLS"
  grep -Fq '@drawable/pslink_face_cross_idle' "$CHI_CONTROLS"
  grep -Fq '@drawable/pslink_control_chip' "$CHI_CONTROLS"
  grep -Fq 'PSLINK_BUTTON_VIEW_PRESS_STATE_V1' "$CHI_BUTTONS"
  for drawable in pslink_analog_base pslink_analog_handle pslink_dpad_surface pslink_touchpad_surface pslink_control_chip pslink_face_cross_idle pslink_face_cross_pressed pslink_face_circle_idle pslink_face_circle_pressed pslink_face_square_idle pslink_face_square_pressed pslink_face_triangle_idle pslink_face_triangle_pressed; do
    [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/res/drawable/$drawable.xml" ]] || {
      echo "Missing premium touch-control drawable: $drawable" >&2
      exit 1
    }
  done
fi
echo "PS Link premium DualSense-style touch controls and layout migration checks passed."
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'PSLINK_AUDIO_TRANSLATION_SESSION_V3'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'PSLINK_AUDIO_FINAL_UTTERANCE_LOOP_V1'
need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'PSLINK_AUDIO_QUEUE_DISCONTINUITY_RESET_V1'
need scripts/prepare_pslink_audio_dialogue.py 'PSLINK_AUDIO_FIRST_CALLBACK_V2'
need scripts/prepare_pslink_live_tv_streaming.py 'PSLINK_NATIVE_AUDIO_ASR_FIRST_V2'
