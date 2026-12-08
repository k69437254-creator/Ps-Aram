#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


class GoogleAudioDialogueContracts(unittest.TestCase):
    def read(self, path):
        return (ROOT / path).read_text(encoding="utf-8")

    def test_google_genai_is_the_only_speech_recognition_engine(self):
        gradle = self.read("mobile/build.gradle.kts")
        self.assertIn('implementation("com.google.mlkit:genai-speech-recognition:1.0.0-alpha2")', gradle)
        self.assertNotIn("ai.moonshine", gradle)
        main_sources = "\\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "mobile/src/main").rglob("*.kt"))
        self.assertIn("GoogleMlKitStreamingAsr", main_sources)
        self.assertNotIn("MoonshineMediumStreamingAsr", main_sources)
        self.assertNotIn("VoiceCaptionController", main_sources)
        self.assertNotIn("android.speech.SpeechRecognizer", main_sources)
        self.assertNotIn("RecognizerIntent", main_sources)

    def test_google_speech_uses_chiaki_pcm_stream_and_no_microphone(self):
        engine = self.read("mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt")
        pipeline = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        for token in ("SpeechRecognition.getClient(", "SpeechRecognizerOptions.Mode.MODE_BASIC",
                      "AudioSource.fromPfd", "AudioSource.Mode.STREAMING",
                      "SpeechRecognizerResponse.PartialTextResponse",
                      "SpeechRecognizerResponse.FinalTextResponse", "client.download()",
                      "client.warmup()", "PSLINK_GOOGLE_PFD_REALTIME_PACER_V1"):
            self.assertIn(token, engine)
        self.assertIn("asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)", pipeline)
        self.assertIn("TARGET_SAMPLE_RATE = 16_000", pipeline)
        self.assertNotIn("AudioRecord", engine)
        self.assertNotIn("android.speech", engine + pipeline)

    def test_live_recognition_waits_for_google_model_if_preload_is_incomplete(self):
        engine = self.read("mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt")
        start = engine.index("fun loadAndStart()")
        end = engine.index("/** Called by the dialogue worker", start)
        runtime_start = engine[start:end]
        self.assertIn("PSLINK_GOOGLE_SPEECH_MODEL_RUNTIME_ENSURE_V1", runtime_start)
        self.assertIn("ensureModelDownloaded(", runtime_start)
        self.assertIn("warmup = false", runtime_start)
        self.assertIn("status = runBlocking { recognizer.checkStatus() }", runtime_start)
        self.assertIn("runBlocking { recognizer.warmup() }", runtime_start)
        self.assertIn("warmup: Boolean = true", engine)

    def test_google_engine_does_not_request_microphone_permission(self):
        manifest = self.read("mobile/src/main/AndroidManifest.xml")
        self.assertNotIn("android.permission.RECORD_AUDIO", manifest)
        self.assertNotIn("android.speech.RecognitionService", manifest)

    def test_context_dictionary_is_connected_before_mlkit_text_translation(self):
        pipeline = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        lexicon = self.read("mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt")
        self.assertIn("GameDialogueLexicon.contextualOverride", pipeline)
        self.assertIn("previousDialogue", pipeline)
        self.assertIn("translator.translate(request.text)", pipeline)
        self.assertIn('"you got beef with me"', lexicon)
        self.assertIn('"five-oh"', lexicon)
        self.assertIn('"lay low"', lexicon)
        self.assertNotIn("recognitionBiasingStrings", lexicon)

    def test_local_corpus_context_is_used_before_google_translation(self):
        pipeline = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        store = self.read("mobile/src/main/java/com/pslink/mobile/LocalDialogueCorpusStore.kt")
        self.assertIn("dialogueCorpusStore.lookupContext", pipeline)
        self.assertIn("SQLiteOpenHelper", store)
        self.assertIn("CREATE VIRTUAL TABLE", store)
        self.assertLess(
            pipeline.index("dialogueCorpusStore.lookupContext"),
            pipeline.index("translator.translate(request.text)")
        )

    def test_unmatched_phrases_fall_through_to_google_translation(self):
        lexicon = self.read("mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt")
        self.assertIn("return null", lexicon)
        # The production lexicon normalizes dictionary keys once, then performs
        # exact lookup against that normalized index. Unmatched phrases return
        # null so the caller forwards the recognized English text to Google ML Kit.
        self.assertIn("normalizedPhraseTranslations[normalized]?.let { return it }", lexicon)
        self.assertIn("private val normalizedPhraseTranslations = phraseTranslations.entries.associate", lexicon)

    def test_bootstrap_restores_pinned_chiaki_tree_before_overlay_generation(self):
        bootstrap = self.read("scripts/bootstrap.sh")
        reset_marker = "PSLINK_BOOTSTRAP_RESTORE_PINNED_SOURCE_V1"
        self.assertIn(reset_marker, bootstrap)
        self.assertIn('git diff --binary "$PIN" > "$BACKUP_PATCH"', bootstrap)
        reset_pos = bootstrap.index('git reset --hard "$PIN"')
        prepare_pos = bootstrap.index('python3 scripts/prepare_upstream.py')
        self.assertLess(reset_pos, prepare_pos)
        self.assertIn('git rev-parse HEAD', bootstrap[reset_pos:prepare_pos])

    def test_bootstrap_does_not_restore_retired_asr(self):
        bootstrap = self.read("scripts/prepare_upstream.py")
        installer = self.read("scripts/prepare_pslink_audio_dialogue.py")
        self.assertNotIn("apply_live_audio_patch.py", bootstrap)
        self.assertNotIn("prepare_pslink_voice_engine_coordinator.py", bootstrap)
        self.assertIn("GOOGLE_SPEECH_DEP", installer)
        self.assertNotIn("MOONSHINE_DEP", installer)

    def test_translated_captions_reach_all_receivers(self):
        pipeline = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("tvClient?.sendCaptions(lines, timestampNs)", pipeline)
        self.assertIn("PhoneReceiverServer.publishCaptionsToReceivers(lines, timestampNs)", pipeline)
        self.assertIn("onCaption(lines)", pipeline)


    def test_native_pcm_bridge_repairs_partial_overlay_and_accepts_surround_formats(self):
        overlay = self.read("scripts/prepare_pslink_live_tv_streaming.py")
        self.assertIn("PSLINK_AUDIO_DISPATCH_REPAIR_V2", overlay)
        self.assertIn("pslink_live_dispatch_audio_sample(session, samples, samples_count);", overlay)
        self.assertIn("if(channels < 1 || channels > 8)", overlay)
        self.assertIn("if(rate < 8000 || rate > 96000)", overlay)

    def test_audio_installer_reapplies_native_overlay_even_when_hls_hook_exists(self):
        installer = self.read("scripts/prepare_pslink_audio_dialogue.py")
        start = installer.index("def install_hls_stream_wiring() -> None:")
        end = installer.index("# PSLINK_GOOGLE_RETIRED_ASR_CLEANUP_V1", start)
        function = installer[start:end]
        self.assertIn("PSLINK_AUDIO_ALWAYS_REPAIR_NATIVE_BRIDGE_V2", function)
        self.assertIn("subprocess.run([sys.executable, str(overlay)], cwd=ROOT, check=True)", function)
        self.assertIn('if "decodedAudioSampleCallback" not in source:', function)
        self.assertNotIn("psLinkAudioDialogueTranslator?.offerPcm", function)

        patch_start = installer.index("def patch_stream_activity() -> None:")
        patch_end = installer.index("def patch_layout()", patch_start)
        stream_patch = installer[patch_start:patch_end]
        self.assertIn("if AUDIO_OFFER not in source:", stream_patch)
        self.assertIn("Google PCM offer was not installed exactly once before TV/HLS forwarding", stream_patch)

    def test_google_pcm_writer_is_nonblocking_and_reports_pipe_failures(self):
        engine = self.read("mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt")
        self.assertIn("pcmQueue.offer(copy)", engine)
        self.assertNotIn("pcmQueue.put(pcm.copyOf())", engine)
        self.assertIn("تعذر إرسال PCM إلى Google ML Kit عبر مجرى الصوت", engine)
        self.assertIn("recognition stream ended unexpectedly", engine)
        self.assertIn("STATUS_POLL_LIMIT = 600", engine)

    def test_pcm_format_validation_is_visible_and_supports_multichannel_downmix(self):
        pipeline = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("channels !in 1..8", pipeline)
        self.assertIn("invalidPcmReported", pipeline)
        self.assertIn("MAX_SUPPORTED_PCM_CHANNELS = 8", pipeline)
        self.assertIn("sampleRate !in 8_000..96_000", pipeline)
        self.assertIn("sum.toDouble() / channels", pipeline)

    def test_google_stream_errors_end_the_stuck_running_worker(self):
        pipeline = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("recognizerFailure.compareAndSet(null, error)", pipeline)
        self.assertIn("recognizerFailure.getAndSet(null)", pipeline)
        self.assertIn("تعطل مجرى Google الصوتي", pipeline)

    def test_google_pcm_queue_gap_resets_recognition_context(self):
        pipeline = self.read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        engine = self.read("mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt")
        self.assertIn("if (!asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE))", pipeline)
        self.assertIn("audioDiscontinuity.set(true)", pipeline)
        self.assertIn("Returns false when a queue gap occurred", engine)


    def test_shared_game_pack_is_used_by_audio_after_dialogue_context(self):
        pipeline = self.read(
            "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt"
        )
        manager = self.read(
            "mobile/src/main/java/com/pslink/mobile/gamepacks/GameTranslationPackManager.kt"
        )
        installer = self.read("scripts/prepare_pslink_audio_dialogue.py")

        self.assertIn("GameTranslationPackManager.get(appContext)", pipeline)
        self.assertIn("lookupArabic(request.text)", pipeline)
        self.assertIn("refreshActiveGameIfDue", pipeline)
        self.assertIn("setConsoleTarget(consoleHost, isPs5)", pipeline)

        self.assertLess(
            pipeline.index("GameDialogueLexicon.contextualOverride"),
            pipeline.index("lookupArabic(request.text)")
        )
        self.assertLess(
            pipeline.index("lookupArabic(request.text)"),
            pipeline.index("translator.translate(request.text)")
        )

        self.assertIn("@Synchronized", manager)
        self.assertIn("consoleHost = viewModel.session.connectInfo.host", installer)
        self.assertIn("isPs5 = viewModel.session.connectInfo.ps5", installer)

        # This is post-ASR matching, not custom Google speech-recognition biasing.
        self.assertNotIn("recognitionBiasingStrings", pipeline)




    def test_audio_toggle_handler_is_unique_and_generator_is_idempotent(self):
        stream = self.read(
            "third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
        )
        installer = self.read("scripts/prepare_pslink_audio_dialogue.py")

        signature = "private fun togglePsLinkAudioDialogueTranslation()"
        self.assertEqual(stream.count(signature), 1)

        patch_start = installer.index("def patch_stream_activity() -> None:")
        patch_end = installer.index("def patch_layout()", patch_start)
        stream_patch = installer[patch_start:patch_end]

        self.assertIn("method_count = source.count(method_signature)", stream_patch)
        self.assertIn("source.count(toggle_method)", stream_patch)
        self.assertIn('source.replace(toggle_method, "", method_count - 1)', stream_patch)
        self.assertIn("if method_count == 0:", stream_patch)
        self.assertIn("if method_count != 1:", stream_patch)
        self.assertNotIn("legacy_toggle_method", stream_patch)


if __name__ == "__main__":
    unittest.main(verbosity=2)
