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


if __name__ == "__main__":
    unittest.main(verbosity=2)
