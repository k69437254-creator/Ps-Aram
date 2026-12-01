#!/usr/bin/env python3
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def source(path):
    return (ROOT / path).read_text(encoding="utf-8")

class LiveCaptionPipelineTests(unittest.TestCase):
    def test_text_identity_is_independent_of_ocr_box_geometry(self):
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt")
        self.assertIn("private suspend fun resolveCaptionLines(", translator)
        self.assertIn("state.stability.offer(key, now)", translator)
        self.assertEqual(translator.count("resolveCaptionLines(detected)"), 2)
        self.assertIn("private fun publishCaptionGeometry", translator)
        self.assertIn("lastGeometrySignature", translator)

    def test_scope_is_persistable_and_full_frame_is_supported(self):
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt")
        self.assertIn("enum class CaptionScope { DIALOGUE_ONLY, ALL_ON_SCREEN }", translator)
        self.assertIn("fun setCaptionScope(value: String)", translator)
        self.assertIn("CaptionScope.ALL_ON_SCREEN) frame.width", translator)
        self.assertIn("MAX_ALL_TEXT_LINES = 8", translator)
        self.assertIn("private const val SAMPLE_INTERVAL_MS = 250L", translator)
        self.assertIn("0.008f else 0.025f", translator)
        self.assertIn("4 else 6", translator)

    def test_phone_replaces_source_glyphs_using_rtl_geometry(self):
        view = source("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        self.assertIn("PSLINK_SPATIAL_PHONE_CAPTION_V1", view)
        self.assertIn("TextDirectionHeuristics.RTL", view)
        self.assertIn("line.left * surfaceWidth", view)
        self.assertIn("setMaxLines(2)", view)

    def test_receiver_pipeline_accepts_eight_positioned_lines(self):
        client = source("mobile/src/main/java/com/pslink/mobile/TvSubtitleClient.kt")
        phone = source("mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt")
        self.assertIn("lines.take(8)", client)
        self.assertIn("lines.take(8)", phone)
        for folder, package in [("tv", "com/pslink/tv"), ("tv-google", "com/pslink/tvgoogle"), ("tv-fire", "com/pslink/tvfire")]:
            base = folder + "/app/src/main/java/" + package.replace(".", "/")
            server = source(base + "/TvSubtitleServer.kt")
            view = source(base + "/TvCaptionOverlayView.kt")
            self.assertIn("minOf(array.length(), 8)", server)
            self.assertIn("take(8)", view)
            self.assertIn("TextDirectionHeuristics.RTL", view)

    def test_vidaa_browser_expands_caption_boxes_without_leaving_video(self):
        spatial = source("receivers/shared/pslink-spatial-captions.js")
        self.assertIn("PSLINK_SPATIAL_CAPTION_FIT_V1", spatial)
        self.assertIn("fitCaptionBox", spatial)
        vidaa = source("receivers/platform-tests/vidaa.test.js")
        self.assertIn("PSLINK_VIDAA_SPATIAL_CAPTION_FIT_V1", vidaa)

    def test_scope_picker_survives_chiaki_bootstrap(self):
        upstream = source("scripts/prepare_pslink_upstream.py")
        helper = source("scripts/prepare_pslink_live_captions.py")
        self.assertIn("PSLINK_LIVE_CAPTIONS_AUTORUN_V1", upstream)
        self.assertIn("--from-bootstrap", upstream)
        self.assertIn("--from-bootstrap", helper)
        self.assertIn("PSLINK_CAPTION_SCOPE_PICKER_V1", helper)
        self.assertIn("نطاق الترجمة", helper)

    def test_vidaa_is_not_promoted_without_hardware_validation(self):
        targets = json.loads(source("platforms/targets.json"))
        target = next(item for item in targets["targets"] if item["id"] == "hisense-vidaa")
        self.assertEqual(target["state"], "compatibility-pending")

if __name__ == "__main__":
    unittest.main(verbosity=2)
