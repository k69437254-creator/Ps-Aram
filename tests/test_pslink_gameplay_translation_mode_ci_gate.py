#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class GameplayTranslationModeCiGate(unittest.TestCase):
    def test_feature_gate_checks_v7_saved_mode_dispatcher(self):
        gate = (ROOT / "scripts/check-pslink-features.sh").read_text(encoding="utf-8")
        self.assertIn("grep -Fq 'PSLINK_TRANSLATION_MODE_SESSION_HELPER_V1'", gate)
        self.assertIn("grep -Fq 'applyPsLinkTranslationMode(psLinkSavedTranslationMode)'", gate)
        self.assertNotIn("grep -Fq 'PSLINK_AUTO_TRANSLATION_PER_SESSION_V1' \"$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt\"", gate)

    def test_runtime_helper_defines_the_expected_dispatcher(self):
        helper = (ROOT / "scripts/prepare_pslink_translation_mode_session.py").read_text(encoding="utf-8")
        self.assertIn('MARKER = "PSLINK_TRANSLATION_MODE_SESSION_HELPER_V1"', helper)
        self.assertIn("applyPsLinkTranslationMode(psLinkSavedTranslationMode)", helper)


if __name__ == "__main__":
    unittest.main(verbosity=2)
