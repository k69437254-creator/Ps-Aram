#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class AudioDialogueRestartAndModelLockTests(unittest.TestCase):
    def test_old_worker_cannot_disable_new_session_pcm_acceptance(self):
        source = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        worker = source.split("private fun runRecognition(workerId: Long)", 1)[1].split(
            "private fun ensureTranslationModel", 1
        )[0]
        self.assertIn("PSLINK_AUDIO_WORKER_OWNED_CLEANUP_V1", worker)
        self.assertIn(
            "if (activeWorkerId.get() == workerId) {\n                accepting.set(false)\n                running.set(false)",
            worker,
        )
        self.assertNotIn("} finally {\n            accepting.set(false)", worker)

    def test_worker_start_recovers_from_executor_rejection(self):
        source = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        start = source.split("fun start()", 1)[1].split("/** Called directly from Chiaki", 1)[0]
        self.assertIn("PSLINK_AUDIO_WORKER_START_GUARD_V1", start)
        self.assertIn("RejectedExecutionException", start)
        self.assertIn("accepting.set(false)", start)
        self.assertIn("running.set(false)", start)

    def test_moonshine_cache_download_and_validation_are_serialized(self):
        source = read("mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt")
        self.assertIn("PSLINK_MOONSHINE_MODEL_DOWNLOAD_SERIALIZATION_V1", source)
        self.assertIn("private val MODEL_DOWNLOAD_LOCK = Any()", source)
        self.assertIn(
            "fun ensureModelDownloaded(context: Context, reportStatus: (String) -> Unit = {}): File = synchronized(MODEL_DOWNLOAD_LOCK) {",
            source,
        )
        body = source.split("fun ensureModelDownloaded", 1)[1]
        self.assertIn("downloader.ensureModelPresent(", body)
        self.assertIn("downloader.isModelPresent(modelDirectory, spec)", body)

    def test_regression_is_wired_into_source_and_feature_gates(self):
        source_gate = read("scripts/check-source.sh")
        feature_gate = read("scripts/check-pslink-features.sh")
        self.assertIn("tests/test_pslink_audio_dialogue_restart_and_model_lock.py", source_gate)
        self.assertIn("PSLINK_AUDIO_WORKER_OWNED_CLEANUP_V1", feature_gate)
        self.assertIn("synchronized(MODEL_DOWNLOAD_LOCK)", feature_gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
