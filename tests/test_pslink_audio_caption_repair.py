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

    def test_audio_partial_hypotheses_no_longer_cancel_earlier_translation_tasks(self):
        translator = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        start = translator.index("private fun translatePartialAndPublish")
        end = translator.index("\n    private fun parseRecognizedText", start)
        method = translator[start:end]
        self.assertIn("partialSubmissionSequence.incrementAndGet()", method)
        self.assertIn("lastPartialPublishedSequence", method)
        self.assertNotIn("translationEpoch.incrementAndGet()", method)
        self.assertIn("PSLINK_AUDIO_PARTIAL_CAPTION_PUBLICATION_FIX_V1", translator)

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
        self.assertIn("partialSubmissionSequence", feature_gate)
        self.assertIn("firstPcmReported", feature_gate)
        self.assertIn("PSLINK_AUDIO_STATUS_VISIBILITY_FIX_V1", feature_gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
