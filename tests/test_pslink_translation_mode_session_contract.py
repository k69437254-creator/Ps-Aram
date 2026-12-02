#!/usr/bin/env python3
from pathlib import Path
import sys
import unittest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from prepare_pslink_translation_mode_session import patch_stream_activity, patch_layout

STREAM_FIXTURE = r'''package com.metallic.chiaki.stream
// PSLINK_AUDIO_DIALOGUE_STREAM_WIRING_V1
class StreamActivity {
    private var psLinkTranslator: LiveGameTranslator? = null
    private var psLinkAudioDialogueTranslator: LiveAudioDialogueTranslator? = null
    private fun setupPsLinkFeatures()
    {
        val livePrefs = getSharedPreferences("pslink_live", MODE_PRIVATE)
        psLinkAudioDialogueTranslator = LiveAudioDialogueTranslator(this, psLinkTvClient, {}, {})
        binding.psLinkAudioTranslateButton.setOnClickListener { togglePsLinkAudioDialogueTranslation() }
        binding.psLinkLiveOcrButton.setOnClickListener {
            if(psLinkAudioDialogueTranslator?.isRunning == true) psLinkAudioDialogueTranslator?.stop()
        }
        binding.psLinkLiveOcrButton.setOnLongClickListener {
            livePrefs.edit().putString("language", languages[index].code).putBoolean("enabled", true).apply()
            startPsLinkLiveTranslation(languages[index].code)
            true
        }
        // PSLINK_AUTO_TRANSLATION_PER_SESSION_V1: start automatically for every new gameplay session.
        val psLinkSourceLanguage = livePrefs.getString("language", com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH).orEmpty()
        startPsLinkLiveTranslation(psLinkSourceLanguage)
    }
    private fun togglePsLinkAudioDialogueTranslation()
    {
        val engine = psLinkAudioDialogueTranslator ?: return
        engine.start()
    }
    private fun startPsLinkLiveTranslation(language: String) {}
}
'''

STREAM_FIXTURE_NO_OLD_BOOTSTRAP = r'''package com.metallic.chiaki.stream
// PSLINK_AUDIO_DIALOGUE_STREAM_WIRING_V1
class StreamActivity {
    private var psLinkTranslator: LiveGameTranslator? = null
    private var psLinkAudioDialogueTranslator: LiveAudioDialogueTranslator? = null
    private fun setupPsLinkFeatures()
    {
        val livePrefs = getSharedPreferences("pslink_live", MODE_PRIVATE)
        psLinkAudioDialogueTranslator = LiveAudioDialogueTranslator(this, psLinkTvClient, {}, {})
        binding.psLinkAudioTranslateButton.setOnClickListener { togglePsLinkAudioDialogueTranslation() }
        binding.psLinkLiveOcrButton.setOnClickListener {
            startPsLinkLiveTranslation("en")
        }
        binding.psLinkLiveOcrButton.setOnLongClickListener {
            livePrefs.edit().putString("language", languages[index].code).putBoolean("enabled", true).apply()
            startPsLinkLiveTranslation(languages[index].code)
            true
        }
    }
    private fun togglePsLinkAudioDialogueTranslation()
    {
        psLinkAudioDialogueTranslator?.start()
    }
    private fun startPsLinkLiveTranslation(language: String) {}
}
'''

STREAM_FIXTURE_MODE_BRANCH = r'''package com.metallic.chiaki.stream
// PSLINK_AUDIO_DIALOGUE_STREAM_WIRING_V1
class StreamActivity {
    private var psLinkTranslator: LiveGameTranslator? = null
    private var psLinkAudioDialogueTranslator: LiveAudioDialogueTranslator? = null
    private fun setupPsLinkFeatures()
    {
        val livePrefs = getSharedPreferences("pslink_live", MODE_PRIVATE)
        psLinkAudioDialogueTranslator = LiveAudioDialogueTranslator(this, psLinkTvClient, {}, {})
        binding.psLinkAudioTranslateButton.setOnClickListener { togglePsLinkAudioDialogueTranslation() }
        binding.psLinkLiveOcrButton.setOnClickListener {
            startPsLinkLiveTranslation("en")
        }
        binding.psLinkLiveOcrButton.setOnLongClickListener {
            livePrefs.edit().putString("language", languages[index].code).putBoolean("enabled", true).apply()
            startPsLinkLiveTranslation(languages[index].code)
            true
        }
        // PSLINK_AUTO_TRANSLATION_PER_SESSION_V1 + PSLINK_TRANSLATION_MODE_DEFAULT_V1
        val psLinkSourceLanguage = livePrefs.getString("language", com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH).orEmpty()
        val psLinkPreferredMode = getSharedPreferences("pslink_ui_preferences", MODE_PRIVATE)
            .getString("translation_mode", "ocr").orEmpty()
        if (psLinkPreferredMode == "audio") {
            psLinkAudioDialogueTranslator?.start()
            binding.psLinkAudioTranslateButton.text = "إيقاف الصوت"
        } else {
            startPsLinkLiveTranslation(psLinkSourceLanguage)
        }
    }
    private fun togglePsLinkAudioDialogueTranslation()
    {
        psLinkAudioDialogueTranslator?.start()
    }
    private fun startPsLinkLiveTranslation(language: String) {}
}
'''

LAYOUT_FIXTURE = '''<LinearLayout xmlns:android="http://schemas.android.com/apk/res/android" xmlns:app="http://schemas.android.com/apk/res-auto">
<com.google.android.material.button.MaterialButton android:id="@+id/psLinkAudioTranslateButton" android:layout_width="wrap_content" android:layout_height="42dp" app:cornerRadius="10dp" />
</LinearLayout>'''

class TranslationModeSessionContracts(unittest.TestCase):
    def test_bootstrap_replaces_unconditional_ocr_with_saved_mode_dispatch(self):
        result = patch_stream_activity(STREAM_FIXTURE)
        self.assertIn('getString("translation_mode", "ocr")', result)
        self.assertIn('applyPsLinkTranslationMode(psLinkSavedTranslationMode)', result)
        self.assertIn('private fun applyPsLinkTranslationMode(requestedMode: String)', result)
        self.assertNotIn("PSLINK_AUTO_TRANSLATION_PER_SESSION_V1", result)


    def test_removes_exact_existing_preferred_mode_autostart_branch(self):
        result = patch_stream_activity(STREAM_FIXTURE_MODE_BRANCH)
        self.assertNotIn("PSLINK_AUTO_TRANSLATION_PER_SESSION_V1", result)
        self.assertNotIn("psLinkPreferredMode", result)
        self.assertNotIn("psLinkSourceLanguage", result)
        self.assertIn('applyPsLinkTranslationMode(psLinkSavedTranslationMode)', result)
        self.assertIn('private fun applyPsLinkTranslationMode(requestedMode: String)', result)

    def test_bootstrap_without_legacy_startup_uses_saved_mode(self):
        result = patch_stream_activity(STREAM_FIXTURE_NO_OLD_BOOTSTRAP)
        self.assertIn('applyPsLinkTranslationMode(psLinkSavedTranslationMode)', result)
        self.assertIn('getString("translation_mode", "ocr")', result)
        self.assertNotIn("PSLINK_AUTO_TRANSLATION_PER_SESSION_V1", result)

    def test_mode_selector_offers_both_modes_and_persists_choice(self):
        result = patch_stream_activity(STREAM_FIXTURE)
        self.assertIn('"ترجمة النصوص من الشاشة (OCR)", "ترجمة صوت اللعبة"', result)
        self.assertIn('putString("translation_mode", mode)', result)
        self.assertIn("PSLINK_OCR_GUARD_FOR_AUDIO_MODE_V1", result)
        self.assertIn('binding.psLinkTranslationModeButton.setOnClickListener', result)

    def test_audio_and_ocr_are_mutually_exclusive(self):
        result = patch_stream_activity(STREAM_FIXTURE)
        self.assertIn('psLinkTranslator?.stop()', result)
        self.assertIn('psLinkAudioDialogueTranslator?.stop()', result)
        self.assertIn('audioEngine.start()', result)
        self.assertIn('startPsLinkLiveTranslation(language)', result)

    def test_ocr_controls_update_saved_mode(self):
        result = patch_stream_activity(STREAM_FIXTURE)
        self.assertIn('putString("translation_mode", "ocr")', result)
        self.assertIn('putString("translation_mode", "ocr").putBoolean("enabled", true)', result)

    def test_layout_adds_real_view_binding_id(self):
        result = patch_layout(LAYOUT_FIXTURE)
        self.assertIn('android:id="@+id/psLinkTranslationModeButton"', result)
        self.assertEqual(result.count('psLinkTranslationModeButton'), 1)

    def test_patch_is_idempotent(self):
        once = patch_stream_activity(STREAM_FIXTURE)
        self.assertEqual(patch_stream_activity(once), once)

if __name__ == "__main__":
    unittest.main(verbosity=2)
