#!/usr/bin/env python3
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LiveAudioCompleteRepairContracts(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_moonshine_uses_low_latency_stream_updates(self):
        source = self.read("mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt")
        self.assertIn("PSLINK_MOONSHINE_LOW_LATENCY_INTERVAL_V2", source)
        match = re.search(r"DEFAULT_UPDATE_INTERVAL_SECONDS = ([0-9.]+)", source)
        self.assertIsNotNone(match)
        self.assertLessEqual(float(match.group(1)), 0.25)

    def test_partial_asr_text_only_tracks_speech_activity(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        callback_start = translator.index("onPartialText = {")
        callback_end = translator.index("onStatus = {", callback_start)
        callback = translator[callback_start:callback_end]
        self.assertIn("lastPartialActivityAtMs.set(SystemClock.elapsedRealtime())", callback)
        self.assertNotIn("offerPartial(", translator)
        self.assertNotIn("PARTIAL_TRANSLATION_INTERVAL_MS", translator)
        self.assertIn("translationSession?.offerFinal(sentence, currentGeneration)", translator)
        self.assertIn("publishTranslatedCaption(request.text, translated, clearAfter = true)", translator)
        self.assertIn("val lastSpeechActivityAtMs = maxOf(", translator)
    def test_final_and_recognized_segments_are_not_drop_oldest_queues(self):
        source = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("LinkedBlockingDeque<TranslationRequest>()", source)
        self.assertIn("LinkedBlockingQueue<RecognizedSegment>()", source)
        self.assertNotIn("finals.poll()\n                finals.offer(request)", source)
        callback_start = source.index("onFinalText = {")
        callback_end = source.index("onPartialText = {", callback_start)
        final_callback = source[callback_start:callback_end]
        self.assertNotIn("recognizedSegments.poll()", final_callback)
        self.assertIn("val segment = recognizedSegments.poll() ?: break", source)

    def test_final_captions_are_retained_and_partial_caption_is_separate(self):
        source = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("PSLINK_AUDIO_CAPTION_HISTORY_V2", source)
        self.assertIn("audioCaptionHistory.addLast", source)
        self.assertIn("partialAudioCaption = line", source)
        self.assertIn("MAX_AUDIO_CAPTION_HISTORY = 3", source)

    def test_caption_font_and_line_separation_are_reduced(self):
        source = self.read("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        self.assertIn("PSLINK_AUDIO_CAPTION_READABILITY_V2", source)
        self.assertIn("textSize = 18f * scaledDensity", source)
        self.assertIn(r'joinToString("\n")', source)
        self.assertNotIn(r'joinToString("\\n")', source)
        self.assertNotIn("alpha(0f).setDuration(120L)", source)

    def test_settings_button_is_left_aligned_and_audio_action_exists(self):
        source = self.read("scripts/prepare_pslink_complete_fix.py")
        self.assertIn('android:layout_gravity="top|left"', source)
        self.assertIn("PSLINK_AUDIO_SETTINGS_LEFT_MENU_V2", source)
        self.assertIn("togglePsLinkAudioDialogueTranslation()", source)

    def test_normal_source_gate_runs_this_contract(self):
        source = self.read("scripts/check-source.sh")
        self.assertIn("python3 tests/test_pslink_live_audio_complete_repair.py", source)
        self.assertIn("tests/test_pslink_live_audio_complete_repair.py", source.split("python3 -m py_compile", 1)[1].splitlines()[0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
