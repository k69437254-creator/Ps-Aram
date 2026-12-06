#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

class GoogleAudioModelPreloaderContracts(unittest.TestCase):
    def setUp(self):
        self.pipeline = (ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt").read_text(encoding="utf-8")
        self.engine = (ROOT / "mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt").read_text(encoding="utf-8")
        self.hub = (ROOT / "mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt").read_text(encoding="utf-8")
        self.gate = (ROOT / "scripts/check-pslink-features.sh").read_text(encoding="utf-8")

    def test_preloader_checks_google_speech_and_mlkit_translation_models(self):
        self.assertIn("GoogleMlKitStreamingAsr.ensureModelDownloaded(appContext)", self.pipeline)
        self.assertIn("RemoteModelManager.getInstance().isModelDownloaded(remoteModel)", self.pipeline)
        self.assertIn("TranslateLanguage.ARABIC", self.pipeline)
        self.assertIn("ensureTranslationModel(translator)", self.pipeline)

    def test_speech_download_checks_feature_status_progress_and_warmup(self):
        for token in ("client.checkStatus()", "FeatureStatus.DOWNLOADABLE", "FeatureStatus.DOWNLOADING",
                      "client.download()", "DownloadStatus.DownloadProgress",
                      "DownloadStatus.DownloadCompleted", "DownloadStatus.DownloadFailed",
                      "client.warmup()", "status != FeatureStatus.AVAILABLE"):
            self.assertIn(token, self.engine)

    def test_preloader_is_not_tied_to_moonshine_or_wifi(self):
        self.assertNotIn("Moonshine", self.pipeline + self.engine)
        self.assertNotIn("requireWifi()", self.pipeline)
        self.assertNotIn("TRANSPORT_WIFI", self.pipeline)

    def test_launcher_starts_preparation_and_displays_status(self):
        self.assertIn("startAudioModelPreparation()", self.hub)
        self.assertIn("addAudioModelPreparationCard(root)", self.hub)
        self.assertIn("audioModelStatusView", self.hub)
        self.assertIn("ProgressBar", self.hub)
        self.assertIn("GoogleMlKitStreamingAsr", self.gate)

if __name__ == "__main__":
    unittest.main(verbosity=2)
