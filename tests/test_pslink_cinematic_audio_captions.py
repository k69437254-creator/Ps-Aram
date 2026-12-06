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
        self.assertIn("PSLINK_AUDIO_SENTENCE_COALESCER_V4", translator)
        self.assertIn("queue.poll(120, TimeUnit.MILLISECONDS)", loop)
        self.assertIn("pendingUtterance", loop)
        self.assertIn("SENTENCE_QUIET_WINDOW_MS", loop)
        self.assertIn("val segment = recognizedSegments.poll() ?: break", loop)
        self.assertIn("pendingUtterance = mergeSpeechSegments(pendingUtterance, segment.text)", loop)
        # PSLINK_AUDIO_FINAL_UTTERANCE_HELPER_TEST_V2: offerFinal belongs to the helper; the loop invokes that helper.
        submit_start = translator.index("            fun submitPendingUtterance()")
        submit_end = translator.index("            // PSLINK_AUDIO_FINAL_UTTERANCE_LOOP_V1", submit_start)
        submitter = translator[submit_start:submit_end]
        self.assertIn("translationSession?.offerFinal(sentence, currentGeneration)", submitter)
        self.assertIn("submitPendingUtterance()", loop)
        self.assertIn("PSLINK_AUDIO_FINAL_UTTERANCE_LOOP_V1", translator)
        self.assertIn("private fun isSentenceTerminated(text: String)", translator)
        self.assertIn("audioDiscontinuity.getAndSet(false)", translator)
        self.assertNotIn("translationSession?.offerPartial(", translator)
        self.assertNotIn("PARTIAL_TRANSLATION_INTERVAL_MS", translator)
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
        # PSLINK_AUDIO_CAPTION_NO_CENSOR_TEST_V6: test the active TranslationSession API, not removed V1 markers.
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("PSLINK_AUDIO_TRANSLATION_SESSION_V3", translator)
        self.assertIn("TranslationRequest(clean, generation, previousDialogue)", translator)
        self.assertIn("translator.translate(request.text)", translator)
        self.assertNotIn('replace(Regex("(?i).*\\\\*', translator)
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

    def test_bootstrap_templates_keep_cinematic_subtitles(self):
        import importlib.util

        helper_path = ROOT / "scripts/prepare_pslink_live_captions.py"
        spec = importlib.util.spec_from_file_location("pslink_live_caption_bootstrap", helper_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)

        phone = helper.add_phone_audio_caption(helper.phone_caption_view_source())
        phone_start = phone.index("fun setCaptions(")
        phone_end = phone.index("override fun onDraw", phone_start)
        phone_animation = phone[phone_start:phone_end]
        self.assertIn("PSLINK_CINEMATIC_SUBTITLE_FADE_V2", phone_animation)
        self.assertIn("captionUpdateGeneration", phone)
        self.assertIn("nextIsAudio && currentIsAudio", phone_animation)
        self.assertIn("withEndAction", phone_animation)
        self.assertIn("animate().alpha(0f)", phone_animation)
        self.assertIn("animate().alpha(1f)", phone_animation)
        self.assertNotIn("translationY", phone_animation)
        phone_on_draw_start = phone.index("override fun onDraw(canvas: Canvas)")
        phone_on_draw_end = phone.index("// PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1", phone_on_draw_start)
        phone_on_draw = phone[phone_on_draw_start:phone_on_draw_end]
        self.assertIn("PSLINK_AUDIO_CAPTION_RENDER_DISPATCH_V1", phone_on_draw)
        self.assertIn("drawAudioCaption(canvas)", phone_on_draw)
        self.assertIn("CaptionSource.AUDIO", phone_on_draw)

        phone_drawing = phone[phone.index("private fun drawAudioCaption"):]
        self.assertIn("while (fill.lineCount > 3", phone_drawing)
        self.assertNotIn(".setMaxLines", phone_drawing)
        self.assertNotIn("setEllipsize", phone_drawing)
        self.assertNotIn(".take(220)", phone_drawing)

        for package in ("com.pslink.tv", "com.pslink.tvgoogle", "com.pslink.tvfire"):
            with self.subTest(package=package):
                tv = helper.add_tv_audio_caption(helper.tv_caption_view_source(package))
                tv_start = tv.index("fun setCaptions(")
                tv_end = tv.index("override fun onDraw", tv_start)
                tv_animation = tv[tv_start:tv_end]
                self.assertIn("PSLINK_CINEMATIC_SUBTITLE_FADE_V2", tv_animation)
                self.assertIn("captionUpdateGeneration", tv)
                self.assertIn("withEndAction", tv_animation)
                self.assertIn("nextIsAudio && currentIsAudio", tv_animation)
                self.assertNotIn("translationY", tv_animation)
                self.assertIn('Typeface.create("sans-serif", Typeface.BOLD)', tv)
                tv_drawing = tv[tv.index("private fun drawAudioCaption"):]
                self.assertIn("while (fill.lineCount > 3", tv_drawing)
                self.assertNotIn(".setMaxLines", tv_drawing)
                self.assertNotIn("setEllipsize", tv_drawing)
                self.assertNotIn(".take(240)", tv_drawing)

    def test_on_draw_dispatches_audio_lines_to_text_only_renderer(self):
        view = source("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        start = view.index("override fun onDraw(canvas: Canvas)")
        end = view.index("// PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1", start)
        drawing = view[start:end]
        self.assertIn("PSLINK_AUDIO_CAPTION_RENDER_DISPATCH_V1", drawing)
        self.assertIn("drawAudioCaption(canvas)", drawing)
        self.assertIn("CaptionSource.AUDIO", drawing)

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
        self.assertIn("PSLINK_AUDIO_SENTENCE_COALESCER_V4", feature_gate)
        self.assertIn("PSLINK_CINEMATIC_SUBTITLE_FADE_V2", feature_gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
