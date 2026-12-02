#!/usr/bin/env python3
from pathlib import Path
import importlib.util
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class AudioDialogueContracts(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_download_conditions_uses_mlkit_common_model_package(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("import com.google.mlkit.common.model.DownloadConditions", translator)
        self.assertNotIn("import com.google.mlkit.nl.translate.DownloadConditions", translator)

    def test_moonshine_is_pinned_and_vosk_runtime_is_removed(self):
        gradle = self.read("mobile/build.gradle.kts")
        self.assertIn('implementation("ai.moonshine:moonshine-voice:0.1.6")', gradle)
        self.assertNotIn("vosk-android", gradle.lower())
        self.assertNotIn("net.java.dev.jna", gradle.lower())

        main_sources = "\n".join(
            path.read_text(encoding="utf-8")
            for path in (ROOT / "mobile/src/main").rglob("*.kt")
        )
        self.assertNotIn("org.vosk", main_sources)
        self.assertNotIn("com.sun.jna", main_sources)
        self.assertIn("MoonshineMediumStreamingAsr", main_sources)

    def test_audio_input_is_chiaki_pcm_not_microphone(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        engine = self.read("mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt")
        self.assertIn("fun offerPcm(data: ByteArray, sampleRate: Int, channels: Int, ptsNs: Long)", translator)
        self.assertIn("ArrayBlockingQueue<PcmChunk>(96)", translator)
        self.assertIn("MoonshineMediumStreamingAsr(", translator)
        self.assertIn("onFinalText = { recognizedText ->", translator)
        self.assertIn("onPartialText = { recognizedText ->", translator)
        self.assertIn("TranslationSession(activeTranslator, workerId)", translator)
        self.assertIn("translationTask.addOnCompleteListener", translator)
        self.assertNotIn("Tasks.await(translator.translate(text))", translator)
        self.assertIn("TranscriptEvent.LineTextChanged", engine)
        self.assertIn("asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)", translator)
        self.assertIn("transcriber?.addAudioToStream(streamHandle, samples, sampleRate)", engine)
        self.assertIn("catch (error: LinkageError)", translator)
        self.assertNotIn("AudioRecord", translator + engine)
        self.assertNotIn("MediaRecorder.AudioSource", translator + engine)
        self.assertNotIn("acceptWaveForm(", translator + engine)

    def test_pcm_is_downmixed_and_resampled_to_moonshine_rate(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        engine = self.read("mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt")
        self.assertIn("class StreamingMonoResampler", translator)
        self.assertIn("TARGET_SAMPLE_RATE = 16_000", translator)
        self.assertIn("var sum = 0", translator)
        self.assertIn("private const val MAX_PCM_CHUNK_BYTES = 256 * 1024", translator)
        self.assertIn("FloatArray(pcm.size / 2)", engine)
        self.assertIn("signedSample / 32768.0f", engine)
        self.assertIn("applyLowPass(mono)", translator)

    def test_moonshine_model_download_uses_official_asset_cache(self):
        engine = self.read("mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt")
        self.assertIn('ModelSpec.stt("en", JNI.MOONSHINE_MODEL_ARCH_MEDIUM_STREAMING, false)', engine)
        self.assertIn("ModelCache.directoryFor(appContext, spec, null)", engine)
        self.assertIn("val downloader = AssetDownloader()", engine)
        self.assertIn("downloader.ensureModelPresent(", engine)
        self.assertIn("downloader.isModelPresent(modelDirectory, spec)", engine)
        self.assertIn("modelDirectory.walkTopDown()", engine)
        self.assertIn("it.isFile && it.length() <= 0L", engine)
        self.assertNotIn("requireWifi()", engine)

    def test_translated_captions_reach_phone_tv_and_browser_receivers(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("tvClient?.sendCaptions(lines, timestampNs)", translator)
        self.assertIn("PhoneReceiverServer.publishCaptionsToReceivers(lines, timestampNs)", translator)
        self.assertIn("onCaption(lines)", translator)

    def test_hardened_moonshine_stream_and_resampler_contracts_are_present(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        engine = self.read("mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt")
        self.assertIn("PSLINK_AUDIO_ASR_HARDENING_V2", translator)
        self.assertIn("PSLINK_AUDIO_QUEUE_DROP_OLDEST_V2", translator)
        self.assertIn("PSLINK_AUDIO_QUEUE_DISCONTINUITY_RESET_V1", translator)
        self.assertIn("audioDiscontinuity.set(true)", translator)
        self.assertIn("audioDiscontinuity.getAndSet(false)", translator)
        self.assertIn("droppedPcmChunks", translator)
        self.assertIn("translationEpoch.incrementAndGet()", translator)
        self.assertIn("asr.resetStream()", translator)
        self.assertIn("suppressFinalEvents", engine)
        self.assertIn("engine.stopStream(streamHandle)", engine)
        self.assertIn("engine.freeStream(handle)", engine)
        self.assertIn("engine.close()", engine)
        self.assertIn("applyLowPass(mono)", translator)

    def test_bootstrap_overlay_installs_audio_pipeline_after_chiaki(self):
        overlay = self.read("scripts/prepare_pslink_audio_dialogue.py")
        bootstrap = self.read("scripts/prepare_pslink_upstream.py")
        self.assertIn("ChiakiPcmHlsBridge.publish(data, sampleRate, channels, ptsNs)", overlay)
        self.assertIn("PSLINK_AUDIO_DIALOGUE_AUTORUN_V1", bootstrap)
        self.assertIn("prepare_pslink_audio_dialogue.py", bootstrap)

    def test_hls_overlay_lifecycle_patch_handles_existing_recorder_stop(self):
        installer_path = ROOT / "scripts/prepare_pslink_audio_dialogue.py"
        spec = importlib.util.spec_from_file_location("pslink_audio_dialogue_installer", installer_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "scripts").mkdir()
            overlay_path = root / "scripts/prepare_pslink_live_tv_streaming.py"
            original = "\n".join([
                "import re",
                "def patch_stream_activity_wiring(src):",
                "    # Ensure callbacks do not retain the Activity after its destruction.",
                "    if \"viewModel.session.encodedVideoSampleCallback = null\" not in src:",
                "        src = replace_once(",
                "            src,",
                "            \"\t\tpsLinkTranslator?.close()\n\t\tpsLinkTvClient?.close()\",",
                "            \"\t\tpsLinkTranslator?.close()\n\t\tpsLinkTranslator?.stop()\n\t\tviewModel.session.encodedVideoSampleCallback = null\n\t\tviewModel.session.decodedAudioSampleCallback = null\n\t\tpsLinkTvClient?.close()\",",
                "            \"release TV media callback references\",",
                "        )",
                "    duplicated_close = (\n        \"close\"\n    )",
                "    return src",
            ]) + "\n"
            overlay_path.write_text(original, encoding="utf-8")
            module.ROOT = root
            module.harden_hls_overlay_lifecycle_anchor()
            patched = overlay_path.read_text(encoding="utf-8")
            namespace = {}
            exec(compile(patched, str(overlay_path), "exec"), namespace)
            stream = "\t\tpsLinkTranslator?.close()\n\t\tpsLinkTranslator?.stop()\n\t\tpsLinkTvClient?.close()\n"
            result = namespace["patch_stream_activity_wiring"](stream)
            self.assertIn("viewModel.session.encodedVideoSampleCallback = null", result)
            self.assertIn("viewModel.session.decodedAudioSampleCallback = null", result)
            self.assertIn("psLinkTvClient?.close()", result)

    def test_ocr_entry_points_stop_audio_asr(self):
        installer = self.read("scripts/prepare_pslink_audio_dialogue.py")
        self.assertIn("enforce OCR/ASR exclusivity", installer)
        self.assertIn("psLinkAudioDialogueTranslator?.stop()", installer)

    def test_source_gate_runs_audio_dialogue_contracts(self):
        gate = self.read("scripts/check-source.sh")
        self.assertIn("scripts/prepare_pslink_audio_dialogue.py", gate)
        self.assertIn("tests/test_pslink_audio_dialogue_contract.py", gate)
        compile_line = next(line for line in gate.splitlines() if line.startswith("python3 -m py_compile"))
        self.assertIn("scripts/prepare_pslink_audio_dialogue.py", compile_line)

    def test_stream_overlay_wires_pcm_callback_and_button(self):
        overlay = self.read("scripts/prepare_pslink_audio_dialogue.py")
        self.assertIn("decodedAudioSampleCallback", overlay)
        self.assertIn("psLinkAudioDialogueTranslator?.offerPcm(data, sampleRate, channels, ptsNs)", overlay)
        self.assertIn("psLinkAudioTranslateButton", overlay)


    def test_audio_installer_does_not_restore_legacy_asr_dependencies(self):
        installer_path = ROOT / "scripts/prepare_pslink_audio_dialogue.py"
        spec = importlib.util.spec_from_file_location("pslink_audio_installer", installer_path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            (root / "mobile").mkdir()
            (root / "scripts").mkdir()
            (root / "mobile/build.gradle.kts").write_text(
                'dependencies {\n'
                '    implementation("com.rmtheis:tess-two:9.1.0")\n'
                '    implementation("net.java.dev.jna:jna:5.18.1@aar")\n'
                '    implementation("com.alphacephei:vosk-android:0.3.75@aar")\n'
                '}\n', encoding="utf-8",
            )
            (root / "mobile/proguard-rules.pro").write_text(
                '# PSLINK_MOONSHINE_JNI_KEEP_RULES_V1\n'
                '-keep class ai.moonshine.voice.** { *; }\n'
                '# PSLINK_VOSK_JNA_KEEP_RULES_V1\n'
                '-keep class org.vosk.** { *; }\n'
                '-keep class com.sun.jna.** { *; }\n'
                '-dontwarn com.sun.jna.**\n', encoding="utf-8",
            )
            notices = root / "THIRD_PARTY_NOTICES.md"
            notices.write_text(
                '# Notices\n\n'
                '## Live English audio transcription — Vosk and JNA\n\n'
                'Old Vosk and JNA notice.\n', encoding="utf-8",
            )
            (root / "scripts/prepare_pslink_upstream.py").write_text(
                '# upstream preparation\n', encoding="utf-8"
            )
            (root / "scripts/check-source.sh").write_text(
                'scripts/prepare_pslink_audio_dialogue.py\n'
                'python3 tests/test_pslink_audio_dialogue_contract.py\n', encoding="utf-8",
            )
            (root / "scripts/check-pslink-features.sh").write_text(
                'echo "PS Link feature static checks passed. Gradle compilation and live PS5/TV hardware tests are still required."\n',
                encoding="utf-8",
            )

            previous_root = module.ROOT
            try:
                module.ROOT = root
                module.patch_project_files()
                module.patch_project_files()

                gradle = (root / "mobile/build.gradle.kts").read_text(encoding="utf-8")
                self.assertIn(module.MOONSHINE_DEP, gradle)
                self.assertEqual(gradle.count(module.MOONSHINE_DEP), 1)
                self.assertNotIn("vosk-android", gradle.lower())
                self.assertNotIn("net.java.dev.jna", gradle.lower())

                proguard = (root / "mobile/proguard-rules.pro").read_text(encoding="utf-8")
                self.assertIn("PSLINK_MOONSHINE_JNI_KEEP_RULES_V1", proguard)
                self.assertNotIn("org.vosk", proguard)
                self.assertNotIn("com.sun.jna", proguard)

                updated_notices = notices.read_text(encoding="utf-8")
                self.assertIn("Moonshine Voice", updated_notices)
                self.assertIn("MIT License", updated_notices)
                self.assertNotIn("Vosk and JNA", updated_notices)

                feature_gate = (root / "scripts/check-pslink-features.sh").read_text(encoding="utf-8")
                self.assertNotIn("vosk-android", feature_gate)
                self.assertIn("MoonshineMediumStreamingAsr", feature_gate)
            finally:
                module.ROOT = previous_root


if __name__ == "__main__":
    unittest.main(verbosity=2)
