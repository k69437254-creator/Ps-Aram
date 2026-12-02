#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return (ROOT / path).read_text(encoding="utf-8")


class TranslationModeContracts(unittest.TestCase):
    def test_saved_choice_controls_one_default_engine(self):
        hub = read("mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt")
        helper = read("scripts/prepare_pslink_gameplay_experience.py")
        self.assertIn("PSLINK_TRANSLATION_MODE_SETTINGS_V1", hub)
        self.assertIn('putString("translation_mode", mode)', hub)
        self.assertIn('getString("translation_mode", "ocr")', helper)
        self.assertIn('if (psLinkPreferredMode == "audio")', helper)
        self.assertIn("psLinkAudioDialogueTranslator?.start()", helper)
        self.assertIn("startPsLinkLiveTranslation(psLinkSourceLanguage)", helper)

    def test_audio_asr_coalesces_completed_utterances_and_translates_live_partials(self):
        # PSLINK_TRANSLATION_MODE_LIVE_PARTIAL_ASR_CONTRACT_V7
        audio = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        engine = read("mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt")
        model = read("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt")

        # Moonshine final lines are coalesced; evolving hypotheses use a separate live path.
        self.assertIn("PSLINK_AUDIO_SENTENCE_COALESCER_V2", audio)
        self.assertIn("PSLINK_AUDIO_TRANSLATION_SESSION_V2", audio)
        self.assertIn("MoonshineMediumStreamingAsr(", audio)
        self.assertIn("asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)", audio)
        self.assertIn("is TranscriptEvent.LineCompleted", engine)
        self.assertIn("event.line.text?.trim().orEmpty()", engine)
        self.assertIn("is TranscriptEvent.LineTextChanged", engine)
        self.assertIn("onPartialText(partialText)", engine)
        self.assertIn("onFinalText = { recognizedText ->", audio)
        self.assertIn("onPartialText = { recognizedText ->", audio)
        self.assertIn("mergeSpeechSegments(pendingUtterance, segment.text)", audio)
        self.assertIn("SENTENCE_QUIET_WINDOW_MS", audio)
        self.assertIn("translationSession?.offerFinal(sentence, currentGeneration)", audio)
        self.assertIn("PARTIAL_TRANSLATION_INTERVAL_MS", audio)
        self.assertIn("translationSession?.offerPartial(pendingPartialText, currentGeneration)", audio)

        # Translation is asynchronous and receives the recognized text without app-level censorship.
        self.assertIn("translator.translate(request.text)", audio)
        self.assertIn("translationTask.addOnCompleteListener", audio)
        self.assertNotIn("Tasks.await(translator.translate", audio)
        self.assertNotIn(r'replace(Regex("(?i).*\*', audio)
        self.assertNotIn("[censored]", audio.lower())
        self.assertIn("CaptionSource.AUDIO", audio)
        self.assertIn("enum class CaptionSource { OCR, AUDIO }", model)
        self.assertNotIn("partialPublicationLock", audio)
        self.assertNotIn("lastPartialPublishedSequence", audio)

    def test_audio_caption_has_no_filled_background_and_is_bottom_aligned(self):
        phone = read("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        tv = read("tv/app/src/main/java/com/pslink/tv/TvCaptionOverlayView.kt")
        browser = read("receivers/shared/pslink-spatial-captions.js")
        self.assertIn("PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1", phone)
        self.assertIn("PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1", tv)
        self.assertIn("surfaceHeight - bottomInset - fill.height", phone)
        self.assertIn("val bottomInset = max(22f * density, height * 0.045f)", tv)
        self.assertIn("height - bottomInset - fill.height", tv)
        # Audio subtitles are drawn as text only; no opaque OCR-style rectangle follows this renderer.
        audio_draw = tv.split("private fun drawAudioCaption(canvas: Canvas)", 1)[1]
        self.assertNotIn("canvas.drawRoundRect", audio_draw)
        self.assertIn('audioCaption ? "transparent"', browser)
        self.assertIn('audioCaption ? "0"', browser)

    def test_caption_source_survives_receiver_protocol(self):
        client = read("mobile/src/main/java/com/pslink/mobile/TvSubtitleClient.kt")
        phone = read("mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt")
        server = read("tv/app/src/main/java/com/pslink/tv/TvSubtitleServer.kt")
        self.assertIn('"sourceType", if (line.sourceType', client)
        self.assertIn('"sourceType", if (line.sourceType', phone)
        self.assertIn('item.optString("sourceType") == "audio"', server)

    def test_ocr_appearance_is_not_replaced(self):
        phone = read("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        tv = read("tv/app/src/main/java/com/pslink/tv/TvCaptionOverlayView.kt")
        self.assertIn("canvas.drawRoundRect(box", phone)
        self.assertIn("canvas.drawRoundRect(box", tv)
        self.assertIn("CaptionSource.OCR", read("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
