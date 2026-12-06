#!/usr/bin/env python3
"""Idempotently wire Chiaki's decoded PCM frames into the PS Link speech pipeline."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / "third_party" / "chiaki-ng" / "android" / "app" / "src" / "main"
MARKER = "PSLINK_LIVE_AUDIO_CAPTURE_V1"


def edit(path: Path, replacements: list[tuple[str, str]], marker: str) -> None:
    if not path.is_file():
        raise SystemExit(f"Live audio patch: required upstream file is missing: {path}")
    text = path.read_text(encoding="utf-8")
    if marker in text:
        return
    for old, new in replacements:
        count = text.count(old)
        if count != 1:
            raise SystemExit(
                f"Live audio patch stopped safely: expected one occurrence in {path}, found {count}: {old[:100]!r}"
            )
        text = text.replace(old, new, 1)
    if path.suffix in {".c", ".h"}:
        text += f"\n/* {MARKER}: {marker} */\n"
    elif path.suffix == ".xml":
        text += f"\n<!-- {MARKER}: {marker} -->\n"
    else:
        text += f"\n// {MARKER}: {marker}\n"
    path.write_text(text, encoding="utf-8")


# Kotlin bridge: keep the existing Session JNI surface and add an optional PCM callback.
chiaki = UPSTREAM / "java/com/metallic/chiaki/lib/Chiaki.kt"
edit(chiaki, [
    (
        "\t\t@JvmStatic external fun sessionJoin(ptr: Long): Int\n",
        "\t\t@JvmStatic external fun sessionJoin(ptr: Long): Int\n"
        "\t\t@JvmStatic external fun sessionSetAudioCaptureEnabled(ptr: Long, enabled: Boolean)\n"
    ),
    (
        "\tvar eventCallback: ((event: Event) -> Unit)? = null\n",
        "\tvar eventCallback: ((event: Event) -> Unit)? = null\n"
        "\t@Volatile var audioFrameCallback: ((samples: ShortArray, channels: Int, sampleRate: Int) -> Unit)? = null\n"
    ),
    (
        "\tprivate fun event(event: Event)\n",
        "\tprivate fun eventAudioFrame(samples: ShortArray, channels: Int, sampleRate: Int)\n"
        "\t{\n"
        "\t\taudioFrameCallback?.invoke(samples, channels, sampleRate)\n"
        "\t}\n\n"
        "\tprivate fun event(event: Event)\n"
    ),
    (
        "\tfun setSurface(surface: Surface?)\n",
        "\tfun setAudioCaptureEnabled(enabled: Boolean)\n"
        "\t{\n"
        "\t\tChiakiNative.sessionSetAudioCaptureEnabled(nativePtr, enabled)\n"
        "\t}\n\n"
        "\tfun setSurface(surface: Surface?)\n"
    ),
], "ChiakiSessionAudioCallback")

# StreamSession: pass decoded frames to the active stream UI without altering video/controller paths.
stream_session = UPSTREAM / "java/com/metallic/chiaki/session/StreamSession.kt"
edit(stream_session, [
    (
        "\tprivate var surfaceTexture: SurfaceTexture? = null\n",
        "\tprivate var surfaceTexture: SurfaceTexture? = null\n"
        "\t@Volatile var audioFrameCallback: ((ShortArray, Int, Int) -> Unit)? = null\n"
        "\tprivate var audioCaptureEnabled = false\n"
    ),
    (
        "\t\t\tsession.eventCallback = this::eventCallback\n"
        "\t\t\tsession.start()\n",
        "\t\t\tsession.eventCallback = this::eventCallback\n"
        "\t\t\tsession.audioFrameCallback = { samples, channels, sampleRate ->\n"
        "\t\t\t\taudioFrameCallback?.invoke(samples, channels, sampleRate)\n"
        "\t\t\t}\n"
        "\t\t\tsession.setAudioCaptureEnabled(audioCaptureEnabled)\n"
        "\t\t\tsession.start()\n"
    ),
    (
        "\tfun setLoginPin(pin: String)\n",
        "\tfun setAudioCaptureEnabled(enabled: Boolean)\n"
        "\t{\n"
        "\t\taudioCaptureEnabled = enabled\n"
        "\t\tsession?.setAudioCaptureEnabled(enabled)\n"
        "\t}\n\n"
        "\tfun setLoginPin(pin: String)\n"
    ),
], "StreamSessionAudioFrames")

# JNI: duplicate decoded PCM after the existing Oboe playback enqueue. The recognizer callback
# is only enabled on demand, so normal Remote Play performs no extra PCM->Java allocations.
chiaki_jni = UPSTREAM / "cpp/chiaki-jni.c"
edit(chiaki_jni, [
    (
        "#include <jni.h>\n",
        "#include <jni.h>\n#include <stdatomic.h>\n#include <stdbool.h>\n"
    ),
    (
        "\tjmethodID java_session_event_rumble_meth;\n",
        "\tjmethodID java_session_event_rumble_meth;\n"
        "\tjmethodID java_session_event_audio_frame_meth;\n"
        "\tatomic_bool audio_capture_enabled;\n"
        "\tuint32_t audio_channels;\n"
        "\tuint32_t audio_rate;\n"
    ),
    (
        "static void android_chiaki_event_cb(ChiakiEvent *event, void *user)\n",
        "static void pslink_audio_settings(uint32_t channels, uint32_t rate, void *user)\n"
        "{\n"
        "\tAndroidChiakiSession *session = user;\n"
        "\tsession->audio_channels = channels;\n"
        "\tsession->audio_rate = rate;\n"
        "\tandroid_chiaki_audio_output_settings(channels, rate, session->audio_output);\n"
        "}\n\n"
        "static void pslink_audio_frame(int16_t *buf, size_t samples_count, void *user)\n"
        "{\n"
        "\tAndroidChiakiSession *session = user;\n"
        "\t// Preserve the upstream low-latency speaker path first.\n"
        "\tandroid_chiaki_audio_output_frame(buf, samples_count, session->audio_output);\n"
        "\tif(!atomic_load(&session->audio_capture_enabled) || !session->java_session || !session->java_session_event_audio_frame_meth)\n"
        "\t\treturn;\n"
        "\tJNIEnv *env = NULL;\n"
        "\tif(!global_vm || (*global_vm)->GetEnv(global_vm, (void **)&env, JNI_VERSION_1_6) != JNI_OK || !env) return;\n"
        "\tif(samples_count > 0 && samples_count <= 32768)\n"
        "\t{\n"
        "\t\tjshortArray samples = E->NewShortArray(env, (jsize)samples_count);\n"
        "\t\tif(samples)\n"
        "\t\t{\n"
        "\t\t\tE->SetShortArrayRegion(env, samples, 0, (jsize)samples_count, (const jshort *)buf);\n"
        "\t\t\tif(!E->ExceptionCheck(env))\n"
        "\t\t\t\tE->CallVoidMethod(env, session->java_session, session->java_session_event_audio_frame_meth, samples, (jint)session->audio_channels, (jint)session->audio_rate);\n"
        "\t\t\tif(E->ExceptionCheck(env)) E->ExceptionClear(env);\n"
        "\t\t\tE->DeleteLocalRef(env, samples);\n"
        "\t\t}\n"
        "\t}\n"
        "}\n\n"
        "static void android_chiaki_event_cb(ChiakiEvent *event, void *user)\n"
    ),
    (
        "\tmemset(session, 0, sizeof(AndroidChiakiSession));\n",
        "\tmemset(session, 0, sizeof(AndroidChiakiSession));\n"
        "\tatomic_init(&session->audio_capture_enabled, false);\n"
    ),
    (
        "\tandroid_chiaki_audio_decoder_set_cb(&session->audio_decoder, android_chiaki_audio_output_settings, android_chiaki_audio_output_frame, session->audio_output);\n",
        "\tandroid_chiaki_audio_decoder_set_cb(&session->audio_decoder, pslink_audio_settings, pslink_audio_frame, session);\n"
    ),
    (
        "\tsession->java_session_event_rumble_meth = E->GetMethodID(env, session->java_session_class, \"eventRumble\", \"(II)V\");\n",
        "\tsession->java_session_event_rumble_meth = E->GetMethodID(env, session->java_session_class, \"eventRumble\", \"(II)V\");\n"
        "\tsession->java_session_event_audio_frame_meth = E->GetMethodID(env, session->java_session_class, \"eventAudioFrame\", \"([SII)V\");\n"
    ),
    (
        "JNIEXPORT void JNICALL JNI_FCN(sessionSetControllerState)(JNIEnv *env, jobject obj, jlong ptr, jobject controller_state_java)\n",
        "JNIEXPORT void JNICALL JNI_FCN(sessionSetAudioCaptureEnabled)(JNIEnv *env, jobject obj, jlong ptr, jboolean enabled)\n"
        "{\n"
        "\tAndroidChiakiSession *session = (AndroidChiakiSession *)ptr;\n"
        "\tif(session) atomic_store(&session->audio_capture_enabled, enabled == JNI_TRUE);\n"
        "}\n\n"
        "JNIEXPORT void JNICALL JNI_FCN(sessionSetControllerState)(JNIEnv *env, jobject obj, jlong ptr, jobject controller_state_java)\n"
    ),
], "ChiakiJniDecodedPcmTap")


# Attach the decoder output thread to the JVM once per session rather than attaching and
# detaching on every 20 ms PCM callback. That keeps JNI overhead out of the per-frame path.
audio_decoder = UPSTREAM / "cpp/audio-decoder.c"
edit(audio_decoder, [
    (
        "#include <jni.h>\n",
        "#include <jni.h>\n#include <stdbool.h>\n"
    ),
    (
        "#include <string.h>\n",
        "#include <string.h>\n\nextern JavaVM *global_vm;\n"
    ),
    (
        "\tAndroidChiakiAudioDecoder *decoder = user;\n\n\twhile(1)\n",
        "\tAndroidChiakiAudioDecoder *decoder = user;\n"
        "\tJNIEnv *jni_env = NULL;\n"
        "\tbool detach_jni_thread = false;\n"
        "\tif(global_vm)\n"
        "\t{\n"
        "\t\tjint env_status = (*global_vm)->GetEnv(global_vm, (void **)&jni_env, JNI_VERSION_1_6);\n"
        "\t\tif(env_status == JNI_EDETACHED)\n"
        "\t\t{\n"
        "\t\t\tif((*global_vm)->AttachCurrentThread(global_vm, &jni_env, NULL) == JNI_OK)\n"
        "\t\t\t\tdetach_jni_thread = true;\n"
        "\t\t\telse\n"
        "\t\t\t\tjni_env = NULL;\n"
        "\t\t}\n"
        "\t}\n\n\twhile(1)\n"
    ),
    (
        "\tCHIAKI_LOGI(decoder->log, \"Audio Decoder Output Thread exiting\");\n\n\treturn NULL;\n",
        "\tCHIAKI_LOGI(decoder->log, \"Audio Decoder Output Thread exiting\");\n"
        "\tif(detach_jni_thread && global_vm)\n"
        "\t\t(*global_vm)->DetachCurrentThread(global_vm);\n\n"
        "\treturn NULL;\n"
    ),
], "ChiakiAudioOutputThreadJvmAttachment")

# Stream UI: a small in-session control. It is shown with the existing transient overlay.
stream_layout = UPSTREAM / "res/layout/activity_stream.xml"
edit(stream_layout, [
    (
        "</androidx.constraintlayout.widget.ConstraintLayout>\n\n</FrameLayout>",
        "    </androidx.constraintlayout.widget.ConstraintLayout>\n\n"
        "    <com.google.android.material.card.MaterialCardView\n"
        "        android:id=\"@+id/liveDialoguePanel\"\n"
        "        android:layout_width=\"wrap_content\"\n"
        "        android:layout_height=\"wrap_content\"\n"
        "        android:layout_gravity=\"top|end\"\n"
        "        android:layout_marginTop=\"30dp\"\n"
        "        android:layout_marginEnd=\"16dp\"\n"
        "        app:cardBackgroundColor=\"#E6101827\"\n"
        "        app:cardCornerRadius=\"14dp\"\n"
        "        app:strokeColor=\"#665B9EFF\"\n"
        "        app:strokeWidth=\"1dp\">\n"
        "        <LinearLayout\n"
        "            android:layout_width=\"wrap_content\"\n"
        "            android:layout_height=\"wrap_content\"\n"
        "            android:gravity=\"center_vertical\"\n"
        "            android:orientation=\"vertical\"\n"
        "            android:paddingStart=\"14dp\"\n"
        "            android:paddingTop=\"8dp\"\n"
        "            android:paddingEnd=\"14dp\"\n"
        "            android:paddingBottom=\"8dp\">\n"
        "            <com.google.android.material.switchmaterial.SwitchMaterial\n"
        "                android:id=\"@+id/liveDialogueTranslationSwitch\"\n"
        "                android:layout_width=\"wrap_content\"\n"
        "                android:layout_height=\"wrap_content\"\n"
        "                android:text=\"ترجمة الحوار الصوتي\"\n"
        "                android:textColor=\"#FFFFFF\"\n"
        "                android:textSize=\"13sp\"\n"
        "                app:switchPadding=\"8dp\" />\n"
        "            <TextView\n"
        "                android:id=\"@+id/liveDialogueStatus\"\n"
        "                android:layout_width=\"match_parent\"\n"
        "                android:layout_height=\"wrap_content\"\n"
        "                android:maxWidth=\"270dp\"\n"
        "                android:text=\"متوقفة\"\n"
        "                android:textColor=\"#AAB7CA\"\n"
        "                android:textSize=\"10sp\" />\n"
        "        </LinearLayout>\n"
        "    </com.google.android.material.card.MaterialCardView>\n\n"
        "</FrameLayout>"
    )
], "StreamActivityLiveCaptionControls")

# StreamActivity: only capture after an explicit switch + Android permission; auto-pair with saved TV.
stream_activity = UPSTREAM / "java/com/metallic/chiaki/stream/StreamActivity.kt"
edit(stream_activity, [
    (
        "import android.animation.Animator\n",
        "import android.Manifest\n"
        "import android.content.pm.PackageManager\n"
        "import android.speech.SpeechRecognizer\n"
        "import android.animation.Animator\n"
    ),
    (
        "import androidx.appcompat.app.AppCompatActivity\n",
        "import androidx.activity.result.contract.ActivityResultContracts\n"
        "import androidx.core.content.ContextCompat\n"
        "import androidx.appcompat.app.AppCompatActivity\n"
    ),
    (
        "import com.metallic.chiaki.touchcontrols.TouchpadOnlyFragment\n",
        "import com.metallic.chiaki.touchcontrols.TouchpadOnlyFragment\n"
        "import com.pslink.mobile.TvSubtitleClient\n"
        "import com.pslink.mobile.VoiceCaptionController\n"
    ),
    (
        "\tprivate val uiVisibilityHandler = Handler(Looper.getMainLooper())\n",
        "\tprivate val uiVisibilityHandler = Handler(Looper.getMainLooper())\n"
        "\tprivate var voiceCaptionController: VoiceCaptionController? = null\n"
        "\tprivate var voiceTvClient: TvSubtitleClient? = null\n"
        "\tprivate var voiceTvReady = false\n"
        "\tprivate val voicePermissionLauncher = registerForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->\n"
        "\t\tif(granted) startLiveDialogueTranslation()\n"
        "\t\telse {\n"
        "\t\t\tbinding.liveDialogueTranslationSwitch.isChecked = false\n"
        "\t\t\tbinding.liveDialogueStatus.text = \"لم يُمنح إذن خدمة التعرف الصوتي\"\n"
        "\t\t}\n"
        "\t}\n"
    ),
    (
        "\t\tviewModel.session.attachToSurfaceView(binding.surfaceView)\n",
        "\t\tviewModel.session.attachToSurfaceView(binding.surfaceView)\n"
        "\t\tviewModel.session.audioFrameCallback = { samples, channels, sampleRate ->\n"
        "\t\t\tvoiceCaptionController?.offerPcm(samples, channels, sampleRate)\n"
        "\t\t}\n"
        "\t\tbinding.liveDialogueTranslationSwitch.setOnCheckedChangeListener { _, enabled ->\n"
        "\t\t\tif(enabled) requestLiveDialogueTranslation() else voiceCaptionController?.stop()\n"
        "\t\t}\n"
    ),
    (
        "\tprivate fun reconnect()\n",
        "\tprivate fun requestLiveDialogueTranslation()\n"
        "\t{\n"
        "\t\tif(Build.VERSION.SDK_INT < 33)\n"
        "\t\t{\n"
        "\t\t\tbinding.liveDialogueTranslationSwitch.isChecked = false\n"
        "\t\t\tbinding.liveDialogueStatus.text = \"يتطلب إدخال صوت Chiaki المباشر Android 13 أو أحدث\"\n"
        "\t\t\treturn\n"
        "\t\t}\n"
        "\t\tif(!SpeechRecognizer.isOnDeviceRecognitionAvailable(this))\n"
        "\t\t{\n"
        "\t\t\tbinding.liveDialogueTranslationSwitch.isChecked = false\n"
        "\t\t\tbinding.liveDialogueStatus.text = \"لا تتوفر خدمة تعرف محلية على هذا الجهاز\"\n"
        "\t\t\treturn\n"
        "\t\t}\n"
        "\t\tMaterialAlertDialogBuilder(this)\n"
        "\t\t\t.setTitle(\"مصدر الصوت والخصوصية\")\n"
        "\t\t\t.setMessage(\"سيحاول PS Mobile تمرير صوت اللعبة المفكوك من Chiaki مباشرة إلى خدمة التعرف المحلية. يتطلب Android إذن RECORD_AUDIO لتشغيل SpeechRecognizer. توثيق Android يحذر أن بعض مزودي التعرف قد لا يدعمون مصدر PCM المخصص وقد يفتحون الميكروفون بدلًا منه. لا ينشئ PS Mobile مسجل ميكروفون بنفسه، لكن لا تتابع إلا إذا قبلت هذا الاحتمال، وراقب مؤشر خصوصية الميكروفون أثناء الاختبار.\")\n"
        "\t\t\t.setPositiveButton(\"متابعة\") { _, _ ->\n"
        "\t\t\t\tif(ContextCompat.checkSelfPermission(this, Manifest.permission.RECORD_AUDIO) == PackageManager.PERMISSION_GRANTED)\n"
        "\t\t\t\t\tstartLiveDialogueTranslation()\n"
        "\t\t\t\telse\n"
        "\t\t\t\t\tvoicePermissionLauncher.launch(Manifest.permission.RECORD_AUDIO)\n"
        "\t\t\t}\n"
        "\t\t\t.setNegativeButton(\"إلغاء\") { _, _ -> binding.liveDialogueTranslationSwitch.isChecked = false }\n"
        "\t\t\t.show()\n"

        "\t}\n\n"
        "\tprivate fun startLiveDialogueTranslation()\n"
        "\t{\n"
        "\t\tval prefs = getSharedPreferences(\"pslink_tv\", MODE_PRIVATE)\n"
        "\t\tval host = prefs.getString(\"host\", \"\").orEmpty().trim()\n"
        "\t\tval code = prefs.getString(\"code\", \"\").orEmpty().trim()\n"
        "\t\tif(host.isBlank() || !code.matches(Regex(\"\\\\d{6}\")))\n"
        "\t\t{\n"
        "\t\t\tbinding.liveDialogueTranslationSwitch.isChecked = false\n"
        "\t\t\tbinding.liveDialogueStatus.text = \"اربط PS Link TV أولًا من شاشة مترجم الألعاب\"\n"
        "\t\t\treturn\n"
        "\t\t}\n"
        "\t\tif(voiceTvClient == null)\n"
        "\t\t{\n"
        "\t\t\tvoiceTvClient = TvSubtitleClient { status, connected ->\n"
        "\t\t\t\trunOnUiThread {\n"
        "\t\t\t\t\tval wasReady = voiceTvReady\n"
        "\t\t\t\t\tvoiceTvReady = connected\n"
        "\t\t\t\t\tif(!isFinishing) binding.liveDialogueStatus.text = status\n"
        "\t\t\t\t\tif(wasReady && !connected) {\n"
        "\t\t\t\t\t\tvoiceCaptionController?.stop()\n"
        "\t\t\t\t\t\tif(binding.liveDialogueTranslationSwitch.isChecked) binding.liveDialogueTranslationSwitch.isChecked = false\n"
        "\t\t\t\t\t} else if(connected && binding.liveDialogueTranslationSwitch.isChecked) voiceCaptionController?.start()\n"
        "\t\t\t\t}\n"
        "\t\t\t}\n"
        "\t\t}\n"
        "\t\tif(voiceCaptionController == null)\n"
        "\t\t{\n"
        "\t\t\tvoiceCaptionController = VoiceCaptionController(\n"
        "\t\t\t\tthis,\n"
        "\t\t\t\tvoiceTvClient!!,\n"
        "\t\t\t\t{ enabled -> viewModel.session.setAudioCaptureEnabled(enabled) },\n"
        "\t\t\t\t{ status -> runOnUiThread { if(!isFinishing) binding.liveDialogueStatus.text = status } }\n"
        "\t\t\t)\n"
        "\t\t}\n"
        "\t\tif(voiceTvReady) voiceCaptionController?.start()\n"
        "\t\telse {\n"
        "\t\t\tbinding.liveDialogueStatus.text = \"جارٍ ربط التلفاز…\"\n"
        "\t\t\tvoiceTvClient?.connect(host, code)\n"
        "\t\t}\n"
        "\t}\n\n"
        "\tprivate fun reconnect()\n"
    ),
    (
        "\toverride fun onPause()\n\t{\n\t\tsuper.onPause()\n\t\tviewModel.session.pause()\n\t}\n",
        "\toverride fun onPause()\n\t{\n"
        "\t\tvoiceCaptionController?.stop()\n"
        "\t\tviewModel.session.setAudioCaptureEnabled(false)\n"
        "\t\tif(::binding.isInitialized) binding.liveDialogueTranslationSwitch.isChecked = false\n"
        "\t\tsuper.onPause()\n"
        "\t\tviewModel.session.pause()\n"
        "\t}\n"
    ),
    (
        "\toverride fun onDestroy()\n\t{\n\t\tsuper.onDestroy()\n\t\tcontrolsJob?.cancel()\n\t}\n",
        "\toverride fun onDestroy()\n\t{\n"
        "\t\tvoiceCaptionController?.close()\n"
        "\t\tvoiceCaptionController = null\n"
        "\t\tvoiceTvClient?.close()\n"
        "\t\tvoiceTvClient = null\n"
        "\t\tvoiceTvReady = false\n"
        "\t\tviewModel.session.audioFrameCallback = null\n"
        "\t\tviewModel.session.setAudioCaptureEnabled(false)\n"
        "\t\tsuper.onDestroy()\n"
        "\t\tcontrolsJob?.cancel()\n"
        "\t}\n"
    ),
], "StreamActivityLiveAudioPipeline")

print("Applied PS Link live audio PCM bridge to the pinned Chiaki-NG checkout.")
