#!/usr/bin/env python3
"""Exercise the live-caption source generator before the Chiaki bootstrap runs."""
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER_PATH = ROOT / "scripts/prepare_pslink_live_captions.py"


def load_helper():
    spec = importlib.util.spec_from_file_location("pslink_live_caption_bootstrap", HELPER_PATH)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"Cannot load bootstrap helper: {HELPER_PATH}")
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    return helper


class LiveCaptionBootstrapGeneratorTests(unittest.TestCase):
    def test_build_changes_executes_against_repository_sources(self):
        """Catch unresolved generator calls and invalid source anchors before bootstrap."""
        helper = load_helper()
        changes = helper.build_changes(ROOT)
        self.assertIsInstance(changes, dict)
        self.assertTrue(all(isinstance(path, str) and isinstance(value, str)
                            for path, value in changes.items()))

    def test_builder_uses_the_concrete_phone_and_tv_transformers(self):
        source = HELPER_PATH.read_text(encoding="utf-8")
        self.assertIn(
            "write(root, rel, add_phone_audio_caption(phone_caption_view_source()), changes)",
            source,
        )
        self.assertIn(
            "write(root, view, add_tv_audio_caption(tv_caption_view_source(package)), changes)",
            source,
        )
        self.assertNotIn("add_audio_caption_view(", source)


    def test_audio_caption_font_reduction_survives_bootstrap_generation(self):
        helper = load_helper()
        phone = helper.add_phone_audio_caption(helper.phone_caption_view_source())
        self.assertIn("PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1", phone)
        self.assertIn("PSLINK_AUDIO_CAPTION_READABILITY_V2", phone)
        self.assertIn("textSize = 18f * scaledDensity", phone)
        self.assertIn(r'joinToString("\n")', phone)
        self.assertNotIn("alpha(0f).setDuration(120L)", phone)
        self.assertIn(
            "var fontSize = min(18f * scaledDensity, max(13f * scaledDensity, surfaceHeight * 0.034f))",
            phone,
        )
        self.assertIn("val minimumFontSize = 13f * scaledDensity", phone)

        for package in ("com.pslink.tv", "com.pslink.tvgoogle", "com.pslink.tvfire"):
            with self.subTest(package=package):
                tv = helper.add_tv_audio_caption(helper.tv_caption_view_source(package))
                self.assertIn("PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1", tv)
                self.assertIn(
                    "var fontSize = min(28f * density, max(18f * density, height * 0.032f))",
                    tv,
                )
                self.assertIn("val minimumFontSize = 14f * density", tv)

        browser_path = ROOT / "receivers/shared/pslink-spatial-captions.js"
        browser = helper.patch_audio_spatial_renderer(
            helper.patch_spatial_js(browser_path.read_text(encoding="utf-8"))
        )
        self.assertIn("PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1", browser)
        self.assertIn("fontSize: clamp(rect.height * 0.024, 15, 26)", browser)

if __name__ == "__main__":
    unittest.main(verbosity=2)
