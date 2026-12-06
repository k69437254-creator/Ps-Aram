#!/usr/bin/env python3
"""Regression contracts for the PS Link Android Kotlin compile fixes."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
COORDINATOR_PATH = ROOT / "scripts/prepare_pslink_voice_engine_coordinator.py"
SPEC = importlib.util.spec_from_file_location("pslink_voice_coordinator", COORDINATOR_PATH)
if SPEC is None or SPEC.loader is None:
    raise RuntimeError("Cannot load the PS Link voice coordinator")
COORDINATOR = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(COORDINATOR)


class AndroidKotlinCompileContractTests(unittest.TestCase):
    def test_import_normalizer_deduplicates_and_adds_activity_result_contracts(self) -> None:
        source = (
            "package com.example\n"
            "\n"
            "import android.Manifest\n"
            "import android.Manifest\n"
            "import android.content.pm.PackageManager\n"
            "import androidx.core.content.ContextCompat\n"
            "import androidx.core.content.ContextCompat\n"
            "\n"
            "class Sample\n"
        )
        fixed = COORDINATOR.normalize_stream_imports(source)
        self.assertEqual(fixed.count("import android.Manifest\n"), 1)
        self.assertEqual(fixed.count("import androidx.core.content.ContextCompat\n"), 1)
        self.assertEqual(
            fixed.count("import androidx.activity.result.contract.ActivityResultContracts\n"),
            1,
        )
        self.assertEqual(COORDINATOR.normalize_stream_imports(fixed), fixed)

    def test_import_normalizer_rejects_conflicting_short_names(self) -> None:
        source = (
            "package com.example\n"
            "import android.Manifest\n"
            "import androidx.test.Manifest\n"
        )
        with self.assertRaises(SystemExit):
            COORDINATOR.normalize_stream_imports(source)

    def test_voice_caption_packet_uses_active_tv_session_id(self) -> None:
        source = (ROOT / "mobile/src/main/java/com/pslink/mobile/VoiceCaptionController.kt").read_text()
        packet = re.search(r"val packet = SubtitlePacket\((.*?)\n\s*\)", source, re.S)
        self.assertIsNotNone(packet, "SubtitlePacket construction was not found")
        self.assertIn("sessionId = tvClient.sessionId", packet.group(1))

    def test_android_activity_ktx_dependency_is_declared(self) -> None:
        gradle = (ROOT / "mobile/build.gradle.kts").read_text()
        versions = (ROOT / "gradle/libs.versions.toml").read_text()
        self.assertIn("implementation(libs.activity.ktx)", gradle)
        self.assertRegex(versions, r"(?m)^activity-ktx\s*=")

    def test_source_gate_compiles_and_runs_this_contract(self) -> None:
        gate = (ROOT / "scripts/check-source.sh").read_text()
        self.assertIn("python3 -m py_compile tests/test_pslink_android_compile_contract.py", gate)
        self.assertIn("python3 tests/test_pslink_android_compile_contract.py", gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
