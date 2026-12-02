#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AudioModelPreloaderContracts(unittest.TestCase):
    def setUp(self):
        self.translator = (ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt").read_text(encoding="utf-8")
        self.hub = (ROOT / "mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt").read_text(encoding="utf-8")
        self.source_gate = (ROOT / "scripts/check-source.sh").read_text(encoding="utf-8")
        self.feature_gate = (ROOT / "scripts/check-pslink-features.sh").read_text(encoding="utf-8")

    def test_preload_checks_both_model_states_before_download(self):
        self.assertIn("RemoteModelManager.getInstance().isModelDownloaded(remoteModel)", self.translator)
        self.assertIn("TranslateLanguage.ARABIC", self.translator)
        self.assertIn("hasRequiredModelFiles(expectedDirectory)", self.translator)

    def test_model_download_is_not_locked_to_wifi(self):
        self.assertNotIn("requireWifi()", self.translator)
        self.assertNotIn("isWifiConnected", self.translator)
        self.assertNotIn("TRANSPORT_WIFI", self.translator)
        # A shared DownloadConditions instance/helper is valid; do not require
        # duplicate builder expressions for the preload and runtime paths.
        self.assertNotIn(".requireWifi()", self.translator)
        self.assertIn("DownloadConditions.Builder()", self.translator)
        self.assertIn("downloadModelIfNeeded(", self.translator)

    def test_entire_vosk_model_is_required_before_it_is_reused(self):
        required = (
            "am/final.mdl", "conf/mfcc.conf", "conf/model.conf",
            "graph/Gr.fst", "graph/HCLr.fst", "graph/disambig_tid.int",
            "graph/phones/word_boundary.int", "ivector/final.dubm",
            "ivector/final.ie", "ivector/final.mat",
            "ivector/global_cmvn.stats", "ivector/online_cmvn.conf",
            "ivector/splice.conf"
        )
        check = self.translator.split("private fun hasRequiredModelFiles", 1)[1].split("internal class StreamingMonoResampler", 1)[0]
        for path in required:
            with self.subTest(path=path):
                self.assertIn(path, check)
        self.assertIn("file.length() > 0L", check)

    def test_preloader_does_not_keep_a_second_vosk_model_in_memory(self):
        preload = self.translator.split("fun prepareAssets", 1)[1].split("fun start()", 1)[0]
        self.assertNotIn("model = Model(modelDirectory.absolutePath)", preload)
        self.assertIn("val validationModel = Model(modelDirectory.absolutePath)", preload)
        self.assertIn("validationModel.close()", preload)
        self.assertIn("hasRequiredModelFiles(expectedDirectory)", preload)

    def test_model_install_is_serialized_and_staged_before_replace(self):
        self.assertIn("MODEL_INSTALL_LOCK.withLock", self.translator)
        self.assertIn("MODEL_INSTALL_LOCK = ReentrantLock()", self.translator)
        self.assertIn("TRANSLATION_MODEL_LOCK.withLock", self.translator)
        self.assertIn("TRANSLATION_MODEL_LOCK = ReentrantLock()", self.translator)
        self.assertIn("$MODEL_DIRECTORY.installing", self.translator)
        self.assertIn("staging.renameTo(target)", self.translator)
        self.assertIn("finally", self.translator)

    def test_pcm_queue_overflow_resets_recognizer_generation(self):
        offer = self.translator.split("fun offerPcm", 1)[1].split("fun pause()", 1)[0]
        self.assertIn("PSLINK_AUDIO_QUEUE_OVERFLOW_RESYNC_V1", offer)
        self.assertIn("streamGeneration.incrementAndGet()", offer)
        self.assertIn("translationEpoch.incrementAndGet()", offer)
        self.assertIn("queue.clear()", offer)
        self.assertIn("chunk.copy(generation = streamGeneration.get())", offer)

    def test_resampler_low_pass_filters_before_downsampling(self):
        self.assertIn("PSLINK_AUDIO_ASR_BANDLIMITED_RESAMPLER_V1", self.translator)
        self.assertIn("configureLowPass(sampleRate)", self.translator)
        self.assertIn("applyLowPass(mono)", self.translator)
        self.assertIn("RESAMPLER_FILTER_TAPS = 63", self.translator)

    def test_new_session_resets_partial_and_final_text_state(self):
        start = self.translator.split("private fun runRecognition(workerId: Long)", 1)[1]
        start = start.split("while (isWorkerActive(workerId))", 1)[0]
        self.assertIn('lastPartialSubmittedText = ""', start)
        self.assertIn("lastPartialSubmittedAtMs = 0L", start)
        self.assertIn('lastFinalText = ""', start)
        self.assertIn("lastFinalAtMs = 0L", start)

    def test_vosk_download_reports_progress_and_verifies_hash(self):
        self.assertIn('emitStatus("تنزيل نموذج Vosk: $percent%")', self.translator)
        self.assertIn('MessageDigest.getInstance("SHA-256")', self.translator)
        self.assertIn("hash != MODEL_SHA256", self.translator)

    def test_mlkit_download_has_explicit_stage_and_completion(self):
        self.assertIn("جارٍ تنزيل نموذج ترجمة ML Kit", self.translator)
        self.assertIn("downloadModelIfNeeded", self.translator)
        self.assertIn("اكتمل تجهيز محركي الترجمة الصوتية", self.translator)

    def test_launcher_starts_preparation_and_home_displays_status(self):
        self.assertIn("startAudioModelPreparation()", self.hub)
        self.assertIn("addAudioModelPreparationCard(root)", self.hub)
        self.assertIn("audioModelStatusView", self.hub)
        self.assertIn("ProgressBar", self.hub)

    def test_retry_is_available_for_network_or_download_failure(self):
        self.assertIn("إعادة المحاولة", self.hub)
        self.assertIn("audioPreloadNeedsRetry", self.hub)
        self.assertIn('message.contains("تعذر")', self.hub)

    def test_source_and_feature_gates_include_preloader_contract(self):
        self.assertIn("test_pslink_audio_model_preloader_contract.py", self.source_gate)
        self.assertIn("fun prepareAssets", self.feature_gate)
        self.assertIn("startAudioModelPreparation()", self.feature_gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
