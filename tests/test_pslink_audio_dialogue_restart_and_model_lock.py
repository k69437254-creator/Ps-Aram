#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
def read(path): return (ROOT / path).read_text(encoding="utf-8")

class GoogleSpeechLifecycleContracts(unittest.TestCase):
    def test_worker_start_rejection_does_not_leave_phantom_running_state(self):
        source = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        start = source.split("fun start()", 1)[1].split("/** Called directly from Chiaki", 1)[0]
        self.assertIn("RejectedExecutionException", start)
        self.assertIn("accepting.set(false)", start)
        self.assertIn("running.set(false)", start)

    def test_google_pfd_writer_and_recognizer_are_closed_together(self):
        engine = read("mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt")
        self.assertIn("recognizer.stopRecognition()", engine)
        self.assertIn("audioSource?.close()", engine)
        self.assertIn("writerJob?.cancelAndJoin()", engine)
        self.assertIn("recognitionJob?.cancelAndJoin()", engine)
        self.assertIn("pcmQueue.clear()", engine)

    def test_pcm_queue_remains_bounded_and_overflow_marks_discontinuity(self):
        pipeline = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("ArrayBlockingQueue<PcmChunk>(96)", pipeline)
        self.assertIn("PSLINK_AUDIO_QUEUE_DROP_OLDEST_V2", pipeline)
        self.assertIn("audioDiscontinuity.set(true)", pipeline)
        self.assertIn("asr.resetStream()", pipeline)

    def test_feature_gates_track_google_engine(self):
        gate = read("scripts/check-pslink-features.sh")
        self.assertIn("GoogleMlKitStreamingAsr", gate)
        self.assertNotIn("MoonshineMediumStreamingAsr", gate)

if __name__ == "__main__": unittest.main(verbosity=2)
