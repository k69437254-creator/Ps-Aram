#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class AudioCaptionUiRepairTests(unittest.TestCase):
    def test_home_translation_mode_uses_the_same_preferences_as_chiaki(self):
        hub = read("mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt")
        start = hub.index("private fun showTranslationModeSettings()")
        end = hub.find("\n    private fun ", start + 10)
        method = hub[start:end if end >= 0 else len(hub)]
        self.assertIn('getSharedPreferences("pslink_live", MODE_PRIVATE)', method)
        self.assertIn('putString("translation_mode", mode)', method)
        self.assertIn("PSLINK_TRANSLATION_MODE_SHARED_PREFS_FIX_V1", method)
        self.assertIn("اختيار طريقة الترجمة", hub)

    def test_audio_subtitles_coalesce_sentences_and_translate_live_partials(self):
        # PSLINK_AUDIO_CAPTION_TEST_CONTRACT_V4: the V3 engine translates both
        # evolving ASR hypotheses and coalesced completed phrases asynchronously.
        translator = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        loop_start = translator.index("while (isWorkerActive(workerId))")
        loop_end = translator.index("// PSLINK_AUDIO_STOP_RACE_FIX_V1", loop_start)
        loop = translator[loop_start:loop_end]
        self.assertIn("PSLINK_AUDIO_SENTENCE_COALESCER_V3", translator)
        self.assertIn("PSLINK_AUDIO_TRANSLATION_SESSION_V2", translator)
        self.assertIn("pendingUtterance", loop)
        self.assertIn("SENTENCE_QUIET_WINDOW_MS", loop)
        self.assertIn("val segment = recognizedSegments.poll() ?: break", loop)
        self.assertIn("pendingUtterance = mergeSpeechSegments(pendingUtterance, segment.text)", loop)
        self.assertIn("nowElapsedMs - pendingUtteranceAtMs >= SENTENCE_QUIET_WINDOW_MS", loop)
        self.assertIn("translationSession?.offerFinal(sentence, currentGeneration)", loop)
        self.assertIn("translationSession?.offerPartial(pendingPartialText, currentGeneration)", loop)
        self.assertIn("PARTIAL_TRANSLATION_INTERVAL_MS", loop)
        self.assertIn("recognizedSegments.isEmpty()", loop)
        self.assertNotIn("translateAndPublish(sentence", loop)
        self.assertNotIn("recognizer.partialResult", loop)

    def test_audio_engine_reports_real_pcm_arrival_and_no_pcm_wait_state(self):
        translator = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("firstPcmReported", translator)
        self.assertIn("تم استقبال صوت اللعبة من Chiaki", translator)
        self.assertIn("بانتظار صوت اللعبة المفكوك من Chiaki", translator)
        audio_overlay = read("scripts/prepare_pslink_audio_dialogue.py")
        self.assertIn("psLinkAudioDialogueTranslator?.offerPcm(data, sampleRate, channels, ptsNs)", audio_overlay)
        self.assertIn("PSLINK_AUDIO_STATUS_VISIBILITY_FIX_V1", audio_overlay)
        self.assertIn("binding.psLinkCaptionText.isGone = true", audio_overlay)
        self.assertIn("binding.psLinkCaptionText.isGone = false", audio_overlay)

    def test_gameplay_toolbar_is_scrollable_visible_and_has_mode_selector(self):
        upstream = read("scripts/prepare_pslink_upstream.py")
        mode = read("scripts/prepare_pslink_translation_mode_session.py")
        self.assertIn("PSLINK_SCROLLABLE_GAMEPLAY_TOOLBAR_V1", upstream)
        self.assertIn("<HorizontalScrollView", upstream)
        self.assertIn('android:id="@+id/psLinkToolsScroll"', upstream)
        self.assertNotIn("binding.psLinkToolsBar.isGone = true", upstream)
        self.assertIn("PSLINK_GAMEPLAY_TOOLBAR_VISIBILITY_FIX_V1", mode)
        self.assertIn("binding.psLinkToolsScroll.visibility = android.view.View.VISIBLE", mode)
        self.assertIn("binding.psLinkToolsScroll.bringToFront()", mode)
        self.assertIn("binding.psLinkToolsBar.visibility = android.view.View.VISIBLE", mode)
        self.assertIn("binding.psLinkTranslationModeButton.setOnClickListener", mode)

    def test_static_source_gate_runs_this_contract(self):
        gate = read("scripts/check-source.sh")
        self.assertIn("tests/test_pslink_audio_caption_repair.py", gate)
        feature_gate = read("scripts/check-pslink-features.sh")
        self.assertIn("PSLINK_AUDIO_SENTENCE_COALESCER_V2", feature_gate)
        self.assertIn("firstPcmReported", feature_gate)
        self.assertIn("PSLINK_AUDIO_STATUS_VISIBILITY_FIX_V1", feature_gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
