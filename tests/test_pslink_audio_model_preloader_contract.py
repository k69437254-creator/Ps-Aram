#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AudioModelPreloaderContracts(unittest.TestCase):
    def setUp(self):
        self.translator = (ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt").read_text(encoding="utf-8")
        self.engine = (ROOT / "mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt").read_text(encoding="utf-8")
        self.hub = (ROOT / "mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt").read_text(encoding="utf-8")
        self.source_gate = (ROOT / "scripts/check-source.sh").read_text(encoding="utf-8")
        self.feature_gate = (ROOT / "scripts/check-pslink-features.sh").read_text(encoding="utf-8")

    def test_preload_checks_moonshine_and_mlkit_model_states(self):
        self.assertIn("MoonshineMediumStreamingAsr.ensureModelDownloaded(appContext)", self.translator)
        self.assertIn("RemoteModelManager.getInstance().isModelDownloaded(remoteModel)", self.translator)
        self.assertIn("TranslateLanguage.ARABIC", self.translator)
        self.assertIn("ensureTranslationModel(translator)", self.translator)

    def test_translation_model_download_is_not_locked_to_wifi(self):
        self.assertNotIn("requireWifi()", self.translator)
        self.assertNotIn("isWifiConnected", self.translator)
        self.assertNotIn("TRANSPORT_WIFI", self.translator)
        self.assertNotIn(".requireWifi()", self.translator)
        self.assertIn("DownloadConditions.Builder()", self.translator)
        self.assertIn("downloadModelIfNeeded(", self.translator)

    def test_moonshine_model_cache_is_verified_before_engine_start(self):
        self.assertIn('ModelSpec.stt("en", JNI.MOONSHINE_MODEL_ARCH_MEDIUM_STREAMING, false)', self.engine)
        self.assertIn("ModelCache.directoryFor(appContext, spec, null)", self.engine)
        self.assertIn("downloader.ensureModelPresent(", self.engine)
        self.assertIn("downloader.isModelPresent(modelDirectory, spec)", self.engine)
        self.assertIn("modelDirectory.walkTopDown()", self.engine)
        self.assertIn("it.isFile && it.length() <= 0L", self.engine)

    def test_preloader_downloads_assets_without_loading_a_second_asr_engine(self):
        preload = self.translator.split("fun prepareAssets", 1)[1].split("fun start()", 1)[0]
        self.assertIn("MoonshineMediumStreamingAsr.ensureModelDownloaded(appContext)", preload)
        self.assertNotIn("Transcriber(", preload)
        self.assertNotIn("Recognizer(", preload)
        self.assertIn("RemoteModelManager.getInstance().isModelDownloaded(remoteModel)", preload)

    def test_translation_download_is_serialized_and_moonshine_uses_asset_cache(self):
        self.assertIn("TRANSLATION_MODEL_LOCK.withLock", self.translator)
        self.assertIn("TRANSLATION_MODEL_LOCK = ReentrantLock()", self.translator)
        self.assertIn("AssetDownloader()", self.engine)
        self.assertIn("ModelCache.directoryFor(appContext, spec, null)", self.engine)
        self.assertIn("ensureModelPresent(", self.engine)

    def test_pcm_queue_overflow_drops_oldest_without_resetting_moonshine(self):
        offer = self.translator.split("fun offerPcm", 1)[1].split("fun pause()", 1)[0]
        self.assertIn("PSLINK_AUDIO_QUEUE_DROP_OLDEST_V2", offer)
        self.assertIn("queue.poll()", offer)
        self.assertIn("droppedPcmChunks.incrementAndGet()", offer)
        self.assertNotIn("queue.clear()", offer)
        self.assertNotIn("streamGeneration.incrementAndGet()", offer)
        self.assertNotIn("translationEpoch.incrementAndGet()", offer)
        self.assertIn("ArrayBlockingQueue<PcmChunk>(96)", self.translator)

    def test_resampler_low_pass_filters_before_downsampling(self):
        self.assertIn("PSLINK_AUDIO_ASR_BANDLIMITED_RESAMPLER_V1", self.translator)
        self.assertIn("configureLowPass(sampleRate)", self.translator)
        self.assertIn("applyLowPass(mono)", self.translator)
        self.assertIn("RESAMPLER_FILTER_TAPS = 63", self.translator)

    def test_new_session_resets_final_text_and_discards_old_pcm_generation(self):
        self.assertIn('lastFinalText = ""', self.translator)
        self.assertIn("lastFinalAtMs = 0L", self.translator)
        generation_reset = self.translator.split(
            "if (chunk != null && chunk.generation != currentGeneration)", 1
        )[1].split("if (chunk != null) {", 1)[0]
        self.assertIn("recognizedSegments.clear()", generation_reset)
        self.assertIn("resampler.reset()", generation_reset)
        self.assertIn('pendingUtterance = ""', generation_reset)
        self.assertIn('lastFinalText = ""', generation_reset)
        self.assertIn("lastFinalAtMs = 0L", generation_reset)
        self.assertIn("asr.resetStream()", generation_reset)

    def test_moonshine_download_reports_progress_and_rejects_invalid_cache(self):
        self.assertIn('reportStatus("تنزيل Moonshine Medium:', self.engine)
        self.assertIn("downloader.isModelPresent(modelDirectory, spec)", self.engine)
        self.assertIn("if (emptyFile != null)", self.engine)
        self.assertIn("ملفات نموذج Moonshine Medium غير مكتملة", self.engine)
        self.assertIn("ملف نموذج Moonshine فارغ", self.engine)

    def test_mlkit_download_has_explicit_stage_and_completion(self):
        self.assertIn("جارٍ تنزيل نموذج الترجمة العربية", self.translator)
        self.assertIn("downloadModelIfNeeded", self.translator)
        self.assertIn("اكتمل تجهيز Moonshine Medium والترجمة العربية", self.translator)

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
        self.assertIn("MoonshineMediumStreamingAsr", self.feature_gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
