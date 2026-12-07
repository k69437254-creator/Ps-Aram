#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class AudioDialogueRuntimeRepairTests(unittest.TestCase):
    def test_direct_playstation_entry_runs_model_preloader(self):
        hub = read("mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt")
        self.assertIn("PLAYSTATION -> {\n                startAudioModelPreparation()", hub)
        self.assertIn("intent.getStringExtra(EXTRA_PLATFORM) == XBOX", hub)
        self.assertIn("PSLINK_AUDIO_PRELOAD_VISIBLE_ON_PLAYSTATION_PAGE_V1", hub)

    def test_medium_asr_overflow_keeps_stream_context(self):
        engine = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        offer = engine.split("fun offerPcm", 1)[1].split("fun pause()", 1)[0]
        self.assertIn("PSLINK_AUDIO_QUEUE_DROP_OLDEST_V2", offer)
        self.assertIn("queue.poll()", offer)
        self.assertNotIn("queue.clear()", offer)
        self.assertNotIn("streamGeneration.incrementAndGet()", offer)
        self.assertIn("droppedPcmChunks", offer)

    def test_completed_asr_and_translated_output_have_visible_diagnostics(self):
        engine = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("تعرّف Google ML Kit على جملة حوار إنجليزية", engine)
        self.assertIn("أُرسلت الترجمة العربية إلى شاشة اللعبة", engine)

    def test_audio_pipeline_reports_pcm_and_google_result_timeouts(self):
        engine = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("PSLINK_AUDIO_PIPELINE_WATCHDOG_V1", engine)
        self.assertIn("PCM_ARRIVAL_TIMEOUT_MS = 5_000L", engine)
        self.assertIn("SPEECH_RESULT_TIMEOUT_MS = 12_000L", engine)
        self.assertIn("محرك Google يعمل، لكنه لم يستقبل صوت PCM من Chiaki", engine)
        self.assertIn("وصل صوت PCM من Chiaki، لكن Google ML Kit لم يُخرج نصًا إنجليزيًا بعد", engine)
        self.assertIn("audioGenerationStartedAtMs", engine)

    def test_audio_captions_use_the_dedicated_text_only_renderer(self):
        view = read("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        on_draw = view.split("override fun onDraw(canvas: Canvas)", 1)[1].split(
            "// PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1", 1
        )[0]
        self.assertIn("CaptionSource.AUDIO", on_draw)
        self.assertIn("drawAudioCaption(canvas)", on_draw)

    def test_saved_audio_mode_blocks_all_ocr_start_entry_points(self):
        mode = read("scripts/prepare_pslink_translation_mode_session.py")
        self.assertIn("PSLINK_OCR_GUARD_FOR_AUDIO_MODE_V1", mode)
        self.assertIn("ensure_ocr_mode_guard(source)", mode)
        self.assertIn('if (psLinkSavedMode == "audio")', mode)
        self.assertIn("psLinkTranslator?.stop()", mode)

    def test_source_and_feature_gates_run_this_contract(self):
        source_gate = read("scripts/check-source.sh")
        feature_gate = read("scripts/check-pslink-features.sh")
        self.assertIn("test_pslink_audio_dialogue_runtime_repair.py", source_gate)
        self.assertIn("PSLINK_AUDIO_QUEUE_DROP_OLDEST_V2", feature_gate)
        self.assertIn("PSLINK_AUDIO_PIPELINE_WATCHDOG_V1", feature_gate)
        self.assertIn("PSLINK_GOOGLE_SPEECH_MODEL_RUNTIME_ENSURE_V1", feature_gate)
        self.assertIn("PSLINK_AUDIO_STATUS_DIAGNOSTICS_VISIBILITY_V3", feature_gate)
        self.assertIn("PSLINK_AUDIO_CAPTION_RENDER_DISPATCH_V1", feature_gate)
        self.assertIn("PSLINK_OCR_GUARD_FOR_AUDIO_MODE_V1", feature_gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
