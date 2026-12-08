#!/usr/bin/env python3
"""Regression tests for chaining PS Link recording onto Chiaki's active PCM callback."""
from pathlib import Path
import importlib.util
import re
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PATCHER_PATH = ROOT / "scripts/prepare_pslink_audio_recording.py"
spec = importlib.util.spec_from_file_location("pslink_audio_recording", PATCHER_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("Cannot import prepare_pslink_audio_recording.py")
patcher = importlib.util.module_from_spec(spec)
spec.loader.exec_module(patcher)

RECORD_SETTER = (
    "android_chiaki_audio_decoder_set_record_cb(&session->audio_decoder, "
    "android_chiaki_audio_recording_frame, session);"
)


def fixture(primary_setter: str) -> str:
    return (
        "typedef struct { int unused; } AndroidChiakiSession;\n\n"
        "JNIEXPORT jboolean JNICALL JNI_FCN(sessionStartVideoRecording)(JNIEnv *env, jobject obj, jlong ptr, jint fd)\n"
        "{\n"
        "\tAndroidChiakiSession *session = (AndroidChiakiSession *)ptr;\n"
        "\tif(!android_chiaki_video_decoder_start_recording(&session->video_decoder, (int)fd))\n"
        "\t\treturn JNI_FALSE;\n"
        "\treturn JNI_TRUE;\n"
        "}\n\n"
        "JNIEXPORT void JNICALL JNI_FCN(sessionCreate)(JNIEnv *env, jobject obj)\n"
        "{\n"
        "\tAndroidChiakiSession *session = NULL;\n"
        "\tsession->audio_output = android_chiaki_audio_output_new(log);\n"
        f"\t{primary_setter}\n"
        "}\n\n"
        "JNIEXPORT void JNICALL JNI_FCN(sessionFree)(JNIEnv *env, jobject obj, jlong ptr)\n"
        "{\n"
        "\tAndroidChiakiSession *session = (AndroidChiakiSession *)ptr;\n"
        "\tandroid_chiaki_video_decoder_fini(&session->video_decoder);\n"
        "\tandroid_chiaki_audio_decoder_fini(&session->audio_decoder);\n"
        "}\n"
    )


class AudioRecorderBridgeTests(unittest.TestCase):
    def run_overlay(self, primary_setter: str) -> str:
        with tempfile.TemporaryDirectory() as tmp:
            chi = Path(tmp)
            target = chi / "android/app/src/main/cpp/chiaki-jni.c"
            target.parent.mkdir(parents=True)
            target.write_text(fixture(primary_setter), encoding="utf-8")
            previous_chi = patcher.CHI
            try:
                patcher.CHI = chi
                patcher.patch_jni()
                first = target.read_text(encoding="utf-8")
                patcher.patch_jni()
                second = target.read_text(encoding="utf-8")
                self.assertEqual(first, second, "patch_jni() must be idempotent")
                return second
            finally:
                patcher.CHI = previous_chi

    def assert_callback_chained(self, source: str, primary_setter: str) -> None:
        self.assertIn(primary_setter, source)
        self.assertIn(RECORD_SETTER, source)
        self.assertEqual(source.count("android_chiaki_audio_recording_frame"), 2)
        callback = re.search(
            r"static void android_chiaki_audio_recording_frame\s*\([^)]*\)\s*\{(.*?)\n\}",
            source,
            re.S,
        )
        self.assertIsNotNone(callback, "decoded-audio callback must exist")
        guard = re.search(r"if\s*\(session\)\s*\{(.*?)\}", callback.group(1), re.S)
        self.assertIsNotNone(guard, "session-dependent calls must be inside a braced null guard")
        self.assertIn(
            "android_chiaki_video_decoder_audio_sample(&session->video_decoder, samples, samples_count);",
            guard.group(1),
        )
        self.assertEqual(source.count(RECORD_SETTER), 1)
        self.assertLess(source.index(primary_setter), source.index(RECORD_SETTER))
        self.assertLess(
            source.index("android_chiaki_audio_decoder_fini(&session->audio_decoder);"),
            source.index("android_chiaki_video_decoder_fini(&session->video_decoder);"),
        )

    def test_chains_after_main_live_audio_callback(self) -> None:
        primary = (
            "android_chiaki_audio_decoder_set_cb(&session->audio_decoder, "
            "pslink_audio_settings, pslink_audio_frame, session);"
        )
        source = self.run_overlay(primary)
        self.assert_callback_chained(source, primary)

    def test_supports_original_upstream_audio_output_callback(self) -> None:
        primary = (
            "android_chiaki_audio_decoder_set_cb(&session->audio_decoder, "
            "android_chiaki_audio_output_settings, android_chiaki_audio_output_frame, session->audio_output);"
        )
        source = self.run_overlay(primary)
        self.assert_callback_chained(source, primary)


if __name__ == "__main__":
    unittest.main(verbosity=2)
