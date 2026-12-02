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

    def test_vosk_and_jna_are_android_aars(self):
        gradle = self.read("mobile/build.gradle.kts")
        self.assertIn('implementation("com.alphacephei:vosk-android:0.3.75@aar")', gradle)
        self.assertIn('implementation("net.java.dev.jna:jna:5.18.1@aar")', gradle)

    def test_audio_input_is_chiaki_pcm_not_microphone(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("fun offerPcm(data: ByteArray, sampleRate: Int, channels: Int, ptsNs: Long)", translator)
        self.assertIn("ArrayBlockingQueue<PcmChunk>(40)", translator)
        self.assertIn("Recognizer(model, TARGET_SAMPLE_RATE.toFloat())", translator)
        self.assertIn("acceptWaveForm(mono16k, mono16k.size)", translator)
        self.assertIn("catch (error: LinkageError)", translator)
        self.assertNotIn("AudioRecord", translator)
        self.assertNotIn("MediaRecorder.AudioSource", translator)

    def test_pcm_is_downmixed_and_resampled_to_vosk_rate(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("class StreamingMonoResampler", translator)
        self.assertIn("TARGET_SAMPLE_RATE = 16_000", translator)
        self.assertIn("var sum = 0", translator)
        self.assertIn("private const val MAX_PCM_CHUNK_BYTES = 256 * 1024", translator)

    def test_download_is_hash_checked_and_zip_paths_are_bounded(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("MessageDigest.getInstance(\"SHA-256\")", translator)
        self.assertIn("MODEL_SHA256", translator)
        self.assertIn("canonical.path.startsWith(root.path + File.separator)", translator)
        self.assertIn("MAX_UNCOMPRESSED_BYTES", translator)

    def test_translated_captions_reach_phone_tv_and_browser_receivers(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("tvClient?.sendCaptions(lines, timestampNs)", translator)
        self.assertIn("PhoneReceiverServer.publishCaptionsToReceivers(lines, timestampNs)", translator)
        self.assertIn("onCaption(lines)", translator)

    def test_hardened_asr_model_and_resampler_contracts_are_present(self):
        translator = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("PSLINK_AUDIO_ASR_HARDENING_V2", translator)
        self.assertIn("MODEL_INSTALL_LOCK.withLock", translator)
        self.assertIn("graph/HCLr.fst", translator)
        self.assertIn("applyLowPass(mono)", translator)
        self.assertIn("PSLINK_AUDIO_QUEUE_OVERFLOW_RESYNC_V1", translator)
        self.assertIn("validationModel.close()", translator)
        self.assertNotIn("requireWifi()", translator)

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


if __name__ == "__main__":
    unittest.main(verbosity=2)
