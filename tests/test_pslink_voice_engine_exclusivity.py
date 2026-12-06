#!/usr/bin/env python3
from pathlib import Path
import unittest
ROOT = Path(__file__).resolve().parents[1]
class GoogleVoiceExclusivityContracts(unittest.TestCase):
    def test_google_audio_dialogue_is_the_only_speech_engine(self):
        pipeline = (ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt").read_text(encoding="utf-8")
        engine = (ROOT / "mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt").read_text(encoding="utf-8")
        self.assertIn("GoogleMlKitStreamingAsr(", pipeline)
        self.assertNotIn("VoiceCaptionController", pipeline)
        self.assertNotIn("SpeechRecognizer.createOnDeviceSpeechRecognizer", pipeline)
        self.assertIn("SpeechRecognition.getClient", engine)
        self.assertIn("SpeechRecognizerOptions.Mode.MODE_BASIC", engine)
    def test_audio_ocr_exclusivity_and_existing_tv_client_remain(self):
        overlay = (ROOT / "scripts/prepare_pslink_audio_dialogue.py").read_text(encoding="utf-8")
        self.assertIn("keep OCR and audio ASR mutually exclusive", overlay)
        self.assertIn("psLinkAudioDialogueTranslator?.stop()", overlay)
        self.assertIn("psLinkTvClient", overlay)
        self.assertNotIn("voiceTvClient", overlay)
if __name__ == "__main__": unittest.main(verbosity=2)
