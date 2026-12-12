#!/usr/bin/env python3
"""Regression contracts for PS-Link Android compilation and Google-only game-audio ASR."""
from __future__ import annotations

from pathlib import Path
import importlib.util
import re
import tempfile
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

    def test_room_ksp_compiler_matches_runtime_and_handles_ksp2_unit_returns(self) -> None:
        versions = self.read("gradle/libs.versions.toml")
        self.assertRegex(versions, r'(?m)^room = "2\.8\.5"$')
        for alias in ("room-runtime", "room-compiler", "room-ktx"):
            with self.subTest(room_artifact=alias):
                self.assertRegex(
                    versions,
                    rf'(?m)^{alias} = \{{ module = "androidx\.room:[^"]+", version\.ref = "room" \}}$',
                )
        self.assertEqual(len(re.findall(r"(?m)^room = ", versions)), 1)

    def test_bootstrap_renames_room_dao_java_keyword_before_ksp(self) -> None:
        bootstrap = self.read("scripts/prepare_upstream.py")
        source_gate = self.read("scripts/check-source.sh")
        helper_path = ROOT / "scripts/fix_chiaki_room_dao_reserved_method.py"
        spec = importlib.util.spec_from_file_location("pslink_room_dao_keyword_fix_test", helper_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)

        self.assertIn("from fix_chiaki_room_dao_reserved_method import patch_serialized_settings", bootstrap)
        self.assertIn('patch_serialized_settings(_pslink_room_dao_source)', bootstrap)
        self.assertIn("open importSettings", bootstrap)
        self.assertIn("fix_chiaki_room_dao_reserved_method.py", source_gate)

        # The pinned upstream DAO method is concrete, @Transaction, and final by
        # Kotlin default. Room must be able to override it in the generated DAO.
        fixture = """package com.metallic.chiaki.common

fun importSettingsFromUri(activity: Activity) {
    getDatabase(activity).importDao().import(settings)
}

@Dao
abstract class ImportDao {
    @Transaction
    fun import(settings: SerializedSettings)
    {
        insertRegisteredHosts(settings.registeredHosts)
    }
}
"""
        patched = helper.transform_source(fixture)
        self.assertIn("getDatabase(activity).importDao().importSettings(settings)", patched)
        self.assertIn("@Transaction\n    open fun importSettings(settings: SerializedSettings)", patched)
        self.assertNotIn("fun import(settings: SerializedSettings)", patched)
        self.assertEqual(helper.transform_source(patched), patched)

        # Upgrade the exact V1.5 output as well: the old call/name are already
        # fixed there, but the missing `open` modifier is the current CI failure.
        v15_fixture = fixture.replace(
            "getDatabase(activity).importDao().import(settings)",
            "getDatabase(activity).importDao().importSettings(settings)",
        ).replace(
            "fun import(settings: SerializedSettings)",
            "fun importSettings(settings: SerializedSettings)",
        )
        upgraded = helper.transform_source(v15_fixture)
        self.assertIn("@Transaction\n    open fun importSettings(settings: SerializedSettings)", upgraded)
        self.assertEqual(helper.transform_source(upgraded), upgraded)

        with tempfile.TemporaryDirectory(prefix="pslink-room-dao-patch-") as tmp:
            source_file = Path(tmp) / "SerializedSettings.kt"
            source_file.write_text(v15_fixture, encoding="utf-8")
            self.assertTrue(helper.patch_serialized_settings(source_file))
            self.assertEqual(source_file.read_text(encoding="utf-8"), upgraded)
            self.assertFalse(helper.patch_serialized_settings(source_file))

        with self.assertRaises(RuntimeError):
            helper.transform_source(fixture.replace(
                "getDatabase(activity).importDao().import(settings)",
                "getDatabase(activity).importDao().importSettings(settings)",
            ))

        # When the pinned upstream checkout exists locally, validate that the
        # exact bootstrap transform leaves the @Transaction method overridable.
        upstream_source = ROOT / "third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/common/SerializedSettings.kt"
        if upstream_source.is_file():
            real_source = upstream_source.read_text(encoding="utf-8")
            real_patched = helper.transform_source(real_source)
            self.assertIn("open fun importSettings(settings: SerializedSettings)", real_patched)
            self.assertIn("importDao().importSettings(settings)", real_patched)

    def test_source_gate_compiles_and_runs_this_contract(self) -> None:
        gate = self.read("scripts/check-source.sh")
        self.assertIn(
            "python3 -m py_compile tests/test_pslink_android_compile_contract.py",
            gate,
        )
        self.assertIn("python3 tests/test_pslink_android_compile_contract.py", gate)


    def test_bootstrap_preserves_root_gradle_wrapper_required_by_agp(self) -> None:
        bootstrap = self.read("scripts/prepare_upstream.py")
        wrapper = self.read("gradle/wrapper/gradle-wrapper.properties")
        self.assertIn(
            r"distributionUrl=https\://services.gradle.org/distributions/gradle-8.13-bin.zip",
            wrapper,
        )
        self.assertIn("Preserved root Gradle wrapper", bootstrap)
        self.assertIn("gradle-8.13-bin.zip", bootstrap)
        self.assertIn("root_wrapper_jar", bootstrap)
        self.assertIn("root_wrapper_properties", bootstrap)
        self.assertIn("root_wrapper_script.chmod(0o755)", bootstrap)
        self.assertNotIn("(wrapper_dst / name).write_bytes(src.read_bytes())", bootstrap)
        self.assertNotIn('(ROOT / "gradlew").write_bytes(wrapper_script.read_bytes())', bootstrap)

    def test_all_android_modules_use_typed_kotlin_compiler_options(self) -> None:
        modules = (
            "mobile/build.gradle.kts",
            "core/shared/build.gradle.kts",
            "tv/app/build.gradle.kts",
            "tv-google/app/build.gradle.kts",
            "tv-fire/app/build.gradle.kts",
        )
        for relative in modules:
            with self.subTest(module=relative):
                gradle = self.read(relative)
                self.assertNotIn("kotlinOptions", gradle)
                self.assertIn("kotlin {", gradle)
                self.assertIn("compilerOptions {", gradle)
                self.assertIn("JvmTarget.JVM_17", gradle)
                self.assertIn("\n}\n\nkotlin {\n    compilerOptions", gradle)

        mobile = self.read("mobile/build.gradle.kts")
        self.assertIn('optIn.add("kotlin.ExperimentalUnsignedTypes")', mobile)
        self.assertNotIn("freeCompilerArgs", mobile)

    def test_mobile_gradle_uses_supported_ndk_and_process_apis(self) -> None:
        mobile = self.read("mobile/build.gradle.kts")
        self.assertNotIn("ndkDir == null", mobile)
        self.assertIn("if (!ndkDir.isDirectory)", mobile)
        self.assertNotIn("project.exec", mobile)
        self.assertIn("ProcessBuilder(", mobile)
        self.assertIn("cargoProcess.waitFor()", mobile)
        self.assertIn("cargoProcess failed with exit code", mobile)

    def test_google_bootstrap_injects_pcm_after_legacy_cleanup(self) -> None:
        overlay_path = ROOT / "scripts/prepare_pslink_audio_dialogue.py"
        spec = importlib.util.spec_from_file_location("pslink_audio_dialogue_overlay_test", overlay_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        overlay = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(overlay)

        fixture = '''import com.pslink.mobile.VoiceCaptionController
import com.pslink.mobile.LiveGameTranslator
import androidx.activity.result.contract.ActivityResultContracts

class StreamActivity {
\tprivate var psLinkTranslator: LiveGameTranslator? = null
\tprivate var voiceCaptionController: VoiceCaptionController? = null
\tprivate var voiceTvReady = false
\tprivate val voicePermissionLauncher = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted -> }
\tprivate val unrelatedLauncher = registerForActivityResult(ActivityResultContracts.StartActivityForResult()) { result -> }

\tprivate fun oldControls() {
\t\tviewModel.session.audioFrameCallback = { frame -> }
\t\tbinding.liveDialogueTranslationSwitch.setOnCheckedChangeListener { _, checked -> }
\t\tval wasVoiceTvReady = voiceTvReady
\t\tif (wasVoiceTvReady) voiceCaptionController?.start()
\t\telse if (voiceCaptionController != null) voiceCaptionController?.start()
\t}

\tprivate fun installStreamTools() {
\t\tpsLinkTranslator = LiveGameTranslator(this, sessionId = java.util.UUID.randomUUID().toString())
\t\tviewModel.session.decodedAudioSampleCallback = { data, sampleRate, channels, ptsNs ->
\t\t\tpsLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)
\t\t\tcom.pslink.mobile.capture.ChiakiPcmHlsBridge.publish(data, sampleRate, channels, ptsNs)
\t\t}
\t\tbinding.psLinkScreenshotButton.setOnClickListener {
\t\t}
\t\tbinding.psLinkLiveOcrButton.setOnClickListener {
\t\t}
\t\tpsLinkTranslator?.resume()
\t\tpsLinkTranslator?.pause()
\t\tpsLinkTvClient?.close()
\t}

\tprivate fun requestLiveDialogueTranslation() { }
\tprivate fun startLiveDialogueTranslation() { }
\tprivate fun stopPsLinkVoiceCaptionForLegacyMode() { }
\tprivate fun startPsLinkLiveTranslation(language: String)
\t{
\t}
}
'''
        with tempfile.TemporaryDirectory(prefix="pslink-google-pcm-bootstrap-") as tmp:
            stream = Path(tmp) / "StreamActivity.kt"
            stream.write_text(fixture, encoding="utf-8")
            overlay.STREAM = stream
            overlay.patch_stream_activity()
            result = stream.read_text(encoding="utf-8")
            # A second application must be harmless; this models repeated bootstrap runs.
            overlay.patch_stream_activity()
            result = stream.read_text(encoding="utf-8")

        offer = overlay.AUDIO_OFFER
        callback_start = result.find("decodedAudioSampleCallback")
        self.assertGreaterEqual(callback_start, 0)
        offer_pos = result.find(offer, callback_start)
        tv_pos = result.find("psLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)", callback_start)
        hls_pos = result.find(overlay.HLS_CALL, callback_start)
        self.assertEqual(result.count(offer), 1)
        self.assertLess(callback_start, offer_pos)
        self.assertLess(offer_pos, tv_pos)
        self.assertLess(tv_pos, hls_pos)
        self.assertIn("ActivityResultContracts.StartActivityForResult()", result)
        self.assertNotIn("VoiceCaptionController", result)
        self.assertNotIn("voiceCaptionController", result)



    def test_google_retired_asr_cleanup_allows_native_recorder_without_activity_result_contracts(self) -> None:
        overlay_path = ROOT / "scripts/prepare_pslink_audio_dialogue.py"
        spec = importlib.util.spec_from_file_location("pslink_audio_dialogue_native_recorder_test", overlay_path)
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        overlay = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(overlay)

        # The native Chiaki recorder removes the legacy MediaProjection / ActivityResultContracts path.
        # Audio ASR only requires the decoded PCM callback and its TV/HLS forwarding path.
        fixture = """class StreamActivity {
\tprivate fun attachNativePcmCallback() {
\t\tviewModel.session.decodedAudioSampleCallback = { data, sampleRate, channels, ptsNs ->
\t\t\tpsLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)
\t\t\tcom.pslink.mobile.capture.ChiakiPcmHlsBridge.publish(data, sampleRate, channels, ptsNs)
\t\t}
\t}
}
"""
        cleaned = overlay.remove_retired_stream_asr(fixture)
        self.assertNotIn("ActivityResultContracts", cleaned)
        self.assertIn("decodedAudioSampleCallback", cleaned)
        self.assertIn("psLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)", cleaned)
        self.assertIn(overlay.HLS_CALL, cleaned)


    def test_room_converters_are_visible_to_generated_dao_implementations(self) -> None:
        bootstrap = self.read("scripts/prepare_upstream.py")
        self.assertIn(
            "from fix_chiaki_room_converters_visibility import patch_app_database_converters",
            bootstrap,
        )
        self.assertIn(
            "patch_app_database_converters(_pslink_room_database_source)", bootstrap
        )

        helper_path = ROOT / "scripts/fix_chiaki_room_converters_visibility.py"
        spec = importlib.util.spec_from_file_location(
            "pslink_room_converters_visibility_test", helper_path
        )
        self.assertIsNotNone(spec)
        self.assertIsNotNone(spec.loader)
        helper = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(helper)

        fixture = """package com.metallic.chiaki.common

@Database(entities = [], version = 1)
@TypeConverters(Converters::class)
abstract class AppDatabase : RoomDatabase()

private class Converters {
    @TypeConverter fun fromValue(value: Long) = MacAddress(value)
}
"""
        patched = helper.transform_source(fixture)
        self.assertIn("@TypeConverters(Converters::class)", patched)
        self.assertIn("class Converters {", patched)
        self.assertNotIn("private class Converters", patched)
        self.assertEqual(helper.transform_source(patched), patched)

        with tempfile.TemporaryDirectory(prefix="pslink-room-converters-") as tmp:
            source_file = Path(tmp) / "AppDatabase.kt"
            source_file.write_text(fixture, encoding="utf-8")
            self.assertTrue(helper.patch_app_database_converters(source_file))
            self.assertEqual(source_file.read_text(encoding="utf-8"), patched)
            self.assertFalse(helper.patch_app_database_converters(source_file))

        with self.assertRaises(RuntimeError):
            helper.transform_source(fixture.replace("private class Converters", "private class OtherConverters"))

    def test_google_asr_imports_the_timeout_function_it_calls(self) -> None:
        engine = self.read(
            "mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt"
        )
        self.assertIn("import kotlinx.coroutines.withTimeoutOrNull", engine)
        self.assertIn("withTimeoutOrNull(STOP_TIMEOUT_MS)", engine)


if __name__ == "__main__":
    unittest.main(verbosity=2)
