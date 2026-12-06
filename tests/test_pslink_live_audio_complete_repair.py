#!/usr/bin/env python3
from pathlib import Path
import re
import unittest
ROOT = Path(__file__).resolve().parents[1]
class LiveAudioCompleteRepairContracts(unittest.TestCase):
    def read(self, path): return (ROOT / path).read_text(encoding="utf-8")
    def test_google_streaming_pipe_is_paced_at_real_time_rate(self):
        source = self.read("mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt")
        self.assertIn("PSLINK_GOOGLE_PFD_REALTIME_PACER_V1", source)
        match = re.search(r"BYTES_PER_SECOND = ([0-9_]+)L", source)
        self.assertIsNotNone(match)
        self.assertEqual(int(match.group(1).replace("_", "")), 32000)
        self.assertIn("AudioSource.Mode.STREAMING", source)
    def test_partial_asr_text_only_tracks_activity_and_final_text_is_translated(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("lastPartialActivityAtMs.set(SystemClock.elapsedRealtime())", translator)
        self.assertIn("translationSession?.offerFinal(sentence, currentGeneration)", translator)
        self.assertIn("publishTranslatedCaption(request.text, translated, clearAfter = true)", translator)
    def test_final_captions_are_retained_and_partial_caption_is_separate(self):
        source = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("PSLINK_AUDIO_CAPTION_HISTORY_V2", source)
        self.assertIn("audioCaptionHistory.addLast", source)
        self.assertIn("partialAudioCaption = line", source)
        self.assertIn("MAX_AUDIO_CAPTION_HISTORY = 3", source)
    def test_normal_source_gate_runs_this_contract(self):
        source = self.read("scripts/check-source.sh")
        self.assertIn("python3 tests/test_pslink_live_audio_complete_repair.py", source)
if __name__ == "__main__": unittest.main(verbosity=2)
