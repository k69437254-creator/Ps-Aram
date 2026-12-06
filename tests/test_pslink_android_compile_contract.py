#!/usr/bin/env python3
"""Regression contracts for PS-Link Android compilation and Google-only game-audio ASR."""
from __future__ import annotations

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AndroidKotlinCompileContractTests(unittest.TestCase):
    def read(self, relative: str) -> str:
        path = ROOT / relative
        self.assertTrue(path.is_file(), f"Required source file is missing: {relative}")
        return path.read_text(encoding="utf-8")

    def test_google_genai_is_the_only_speech_recognition_engine(self) -> None:
        gradle = self.read("mobile/build.gradle.kts")
        self.assertIn(
            'implementation("com.google.mlkit:genai-speech-recognition:1.0.0-alpha2")',
            gradle,
        )
        self.assertNotIn("ai.moonshine", gradle)

        main_root = ROOT / "mobile/src/main"
        kotlin_sources = "\n".join(
            path.read_text(encoding="utf-8")
            for path in main_root.rglob("*.kt")
        )
        self.assertIn("GoogleMlKitStreamingAsr", kotlin_sources)
        self.assertNotIn("MoonshineMediumStreamingAsr", kotlin_sources)
        self.assertNotIn("VoiceCaptionController", kotlin_sources)
        self.assertNotIn("android.speech.SpeechRecognizer", kotlin_sources)
        self.assertNotIn("RecognizerIntent", kotlin_sources)

    def test_google_asr_consumes_decoded_chiaki_pcm_without_microphone(self) -> None:
        engine = self.read(
            "mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt"
        )
        pipeline = self.read(
            "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt"
        )
        for token in (
            "SpeechRecognition.getClient(",
            "SpeechRecognizerOptions.Mode.MODE_BASIC",
            "AudioSource.fromPfd",
            "AudioSource.Mode.STREAMING",
            "SpeechRecognizerResponse.PartialTextResponse",
            "SpeechRecognizerResponse.FinalTextResponse",
        ):
            self.assertIn(token, engine)
        self.assertIn("asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)", pipeline)
        self.assertIn("TARGET_SAMPLE_RATE = 16_000", pipeline)
        self.assertNotIn("AudioRecord", engine)
        self.assertNotIn("android.speech", engine + pipeline)

        manifest = self.read("mobile/src/main/AndroidManifest.xml")
        self.assertNotIn("android.permission.RECORD_AUDIO", manifest)
        self.assertNotIn("android.speech.RecognitionService", manifest)

    def test_google_context_dictionary_runs_before_google_text_translation(self) -> None:
        pipeline = self.read(
            "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt"
        )
        lexicon = self.read(
            "mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt"
        )
        self.assertIn("GameDialogueLexicon.contextualOverride", pipeline)
        self.assertIn("translator.translate(request.text)", pipeline)
        self.assertIn('"you got beef with me"', lexicon)
        self.assertIn('"five-oh"', lexicon)
        self.assertIn('"lay low"', lexicon)
        self.assertIn("return null", lexicon)

    def test_bootstrap_and_persistent_installer_do_not_restore_legacy_asr(self) -> None:
        bootstrap = self.read("scripts/prepare_upstream.py")
        installer = self.read("scripts/prepare_pslink_audio_dialogue.py")
        self.assertNotIn("apply_live_audio_patch.py", bootstrap)
        self.assertNotIn("prepare_pslink_voice_engine_coordinator.py", bootstrap)
        self.assertIn("GOOGLE_SPEECH_DEP", installer)
        self.assertNotIn("MOONSHINE_DEP", installer)

    def test_stream_overlay_keeps_android_activity_result_imports(self) -> None:
        overlay = self.read("scripts/prepare_pslink_upstream.py")
        self.assertIn(
            "androidx.activity.result.contract.ActivityResultContracts", overlay
        )
        self.assertIn("registerForActivityResult(ActivityResultContracts.RequestPermission())", overlay)
        self.assertIn("registerForActivityResult(ActivityResultContracts.StartActivityForResult())", overlay)

    def test_android_activity_ktx_dependency_is_declared(self) -> None:
        gradle = self.read("mobile/build.gradle.kts")
        versions = self.read("gradle/libs.versions.toml")
        self.assertIn("implementation(libs.activity.ktx)", gradle)
        self.assertRegex(versions, r"(?m)^activity-ktx\s*=")

    def test_source_gate_compiles_and_runs_this_contract(self) -> None:
        gate = self.read("scripts/check-source.sh")
        self.assertIn(
            "python3 -m py_compile tests/test_pslink_android_compile_contract.py",
            gate,
        )
        self.assertIn("python3 tests/test_pslink_android_compile_contract.py", gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
