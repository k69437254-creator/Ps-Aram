#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def source(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class CinematicAudioCaptionContracts(unittest.TestCase):
    def test_asr_waits_for_completed_phrase_and_coalesces_segments(self):
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        start = translator.index("while (isWorkerActive(workerId))")
        end = translator.index("// PSLINK_AUDIO_STOP_RACE_FIX_V1", start)
        loop = translator[start:end]
        self.assertIn("PSLINK_AUDIO_SENTENCE_COALESCER_V2", translator)
        self.assertIn("queue.poll(120, TimeUnit.MILLISECONDS)", loop)
        self.assertIn("pendingUtterance", loop)
        self.assertIn("SENTENCE_QUIET_WINDOW_MS", loop)
        self.assertIn("val segment = recognizedSegments.poll() ?: break", loop)
        self.assertIn("pendingUtterance = mergeSpeechSegments(pendingUtterance, segment.text)", loop)
        self.assertIn("translateAndPublish(sentence", loop)
        self.assertNotIn("translatePartialAndPublish", translator)
        self.assertNotIn("parsePartialText", translator)
        self.assertNotIn("recognizer.partialResult", loop)

    def test_segment_merger_removes_overlapping_boundary_words(self):
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        start = translator.index("private fun mergeSpeechSegments")
        end = translator.index("// PSLINK_AUDIO_STOP_RACE_FIX_V1", start)
        method = translator[start:end]
        self.assertIn("takeLast(overlap)", method)
        self.assertIn("rightKeys.take(overlap)", method)
        self.assertIn("maxOverlap = minOf(10", method)
        self.assertIn("leftKeys == rightKeys", method)

    def test_caption_is_not_app_level_censored_and_source_is_sent_unchanged(self):
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("PSLINK_NO_PROFANITY_REDACTION_V1", translator)
        self.assertIn("translator.translate(text)", translator)
        self.assertNotIn("replace(Regex(\"(?i).*\\\\*", translator)
        self.assertNotIn("[censored]", translator.lower())

    def test_subtitle_hold_time_scales_with_reading_length(self):
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("captionVisibleDurationMs(translated)", translator)
        self.assertIn("wordCount * 330L", translator)
        self.assertIn("coerceIn(2_600L, 7_800L)", translator)

    def test_phone_subtitle_uses_fade_not_slide_and_wraps_full_text(self):
        view = source("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        start = view.index("fun setCaptions(")
        end = view.index("override fun onDraw", start)
        animation = view[start:end]
        self.assertIn("PSLINK_CINEMATIC_SUBTITLE_FADE_V2", animation)
        self.assertIn("captionUpdateGeneration", view)
        self.assertIn("animate().alpha(0f)", animation)
        self.assertIn("withEndAction", animation)
        self.assertIn("nextIsAudio && currentIsAudio", animation)
        self.assertIn("animate().alpha(1f)", animation)
        self.assertNotIn("translationY(", animation)
        self.assertNotIn("translationY = if", animation)
        start = view.index("private fun drawAudioCaption")
        drawing = view[start:]
        self.assertIn('Typeface.create("sans-serif", Typeface.BOLD)', view)
        self.assertIn(".setTextDirection(TextDirectionHeuristics.RTL)", drawing)
        self.assertIn("while (fill.lineCount > 3", drawing)
        self.assertNotIn(".setMaxLines", drawing)
        self.assertNotIn("setEllipsize", drawing)
        self.assertNotIn(".take(220)", drawing)

    def test_android_tv_subtitle_views_match_the_mobile_style(self):
        for path in (
            "tv/app/src/main/java/com/pslink/tv/TvCaptionOverlayView.kt",
            "tv-google/app/src/main/java/com/pslink/tvgoogle/TvCaptionOverlayView.kt",
            "tv-fire/app/src/main/java/com/pslink/tvfire/TvCaptionOverlayView.kt",
        ):
            view = source(path)
            self.assertIn("PSLINK_CINEMATIC_SUBTITLE_FADE_V2", view, path)
            self.assertIn("captionUpdateGeneration", view, path)
            self.assertIn("withEndAction", view, path)
            self.assertIn("nextIsAudio && currentIsAudio", view, path)
            self.assertIn('Typeface.create("sans-serif", Typeface.BOLD)', view, path)
            start = view.index("private fun drawAudioCaption")
            drawing = view[start:]
            self.assertNotIn(".setMaxLines", drawing, path)
            self.assertNotIn("setEllipsize", drawing, path)
            self.assertNotIn(".take(240)", drawing, path)
            self.assertIn("while (fill.lineCount > 3", drawing, path)

    def test_ocr_spatial_renderer_is_preserved(self):
        view = source("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        self.assertIn("drawRoundRect(box", view)
        self.assertIn("backgroundPaint", view)
        self.assertIn(".setMaxLines(2)", view)
        self.assertIn("PSLINK_SPATIAL_PHONE_CAPTION_V1", view)

    def test_toolbar_is_more_translucent_in_generated_and_bootstrap_sources(self):
        overlay = source("scripts/prepare_pslink_upstream.py")
        self.assertIn("PSLINK_GAMEPLAY_TOOLBAR_GLASS_V2", overlay)
        self.assertIn('android:background="#9908111F"', overlay)

    def test_source_gates_run_the_new_contracts(self):
        source_gate = source("scripts/check-source.sh")
        feature_gate = source("scripts/check-pslink-features.sh")
        self.assertIn("tests/test_pslink_cinematic_audio_captions.py", source_gate)
        self.assertIn("PSLINK_AUDIO_SENTENCE_COALESCER_V2", feature_gate)
        self.assertIn("PSLINK_CINEMATIC_SUBTITLE_FADE_V2", feature_gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
