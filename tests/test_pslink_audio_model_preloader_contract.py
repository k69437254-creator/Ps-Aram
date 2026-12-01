import os
#!/usr/bin/env python3
from pathlib import Path
import unittest
ROOT = Path(os.environ.get("PS_LINK_ROOT", Path(__file__).resolve().parents[1])).resolve()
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
    def test_wifi_is_required_only_when_a_model_is_missing(self):
        self.assertIn("if (!voskReady || !translationReady)", self.translator)
        self.assertIn("if (!isWifiConnected())", self.translator)
        self.assertIn("TRANSPORT_WIFI", self.translator)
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
    def test_retry_is_available_for_wifi_or_download_failure(self):
        self.assertIn("إعادة المحاولة", self.hub)
        self.assertIn("audioPreloadNeedsRetry", self.hub)
    def test_source_and_feature_gates_include_preloader_contract(self):
        self.assertIn("test_pslink_audio_model_preloader_contract.py", self.source_gate)
        self.assertIn("fun prepareAssets", self.feature_gate)
        self.assertIn("startAudioModelPreparation()", self.feature_gate)
if __name__ == "__main__": unittest.main(verbosity=2)
