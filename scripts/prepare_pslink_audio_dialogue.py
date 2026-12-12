#!/usr/bin/env python3
"""Install/check live English game-audio transcription and Arabic translation."""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHI = ROOT / "third_party/chiaki-ng"
STREAM = CHI / "android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
LAYOUT = CHI / "android/app/src/main/res/layout/activity_stream.xml"
MARKER = "PSLINK_AUDIO_DIALOGUE_AUTORUN_V1"
GOOGLE_SPEECH_DEP = 'implementation("com.google.mlkit:genai-speech-recognition:1.0.0-alpha2")'
GOOGLE_NOTICE = "## Live English game-audio transcription — Google ML Kit GenAI Speech Recognition\n\nPS-Link uses Google's `com.google.mlkit:genai-speech-recognition:1.0.0-alpha2` SDK in Basic mode for on-device English speech recognition from decoded Chiaki PCM through a custom `ParcelFileDescriptor` stream. The app does not open the device microphone and does not use Android's platform `SpeechRecognizer`. Recognized English text is translated with the project's Google ML Kit Translation dependency.\n\nGoogle currently documents this speech API as Alpha. Availability and API compatibility may change; the app checks feature/model availability before starting and does not fall back to any other ASR or cloud service. See: https://developers.google.com/ml-kit/genai/speech-recognition/android\n\nThe PS-Link American-dialogue dictionary is original project code. It interprets reviewed phrases and narrow dialogue contexts after recognition; it does not train or modify Google's model weights and does not claim to provide custom speech-recognition biasing.\n"
HLS_CALL = "com.pslink.mobile.capture.ChiakiPcmHlsBridge.publish(data, sampleRate, channels, ptsNs)"
AUDIO_OFFER = "psLinkAudioDialogueTranslator?.offerPcm(data, sampleRate, channels, ptsNs)"
AUDIO_STATUS_VISIBILITY_MARKER = "PSLINK_AUDIO_STATUS_DIAGNOSTICS_VISIBILITY_V3"


def read(path: Path) -> str:
    if not path.is_file():
        raise SystemExit(f"Missing required file: {path.relative_to(ROOT)}")
    return path.read_text(encoding="utf-8")


def write(path: Path, source: str) -> None:
    path.write_text(source, encoding="utf-8", newline="\n")


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Anchor mismatch ({label}): expected one match, found {count}")
    return source.replace(old, new, 1)


def append_section(path: Path, marker: str, section: str) -> None:
    source = read(path)
    if marker not in source:
        write(path, source.rstrip() + "\n\n" + section.strip() + "\n")


def harden_hls_overlay_lifecycle_anchor() -> None:
    """Make the existing live-TV overlay tolerate the current recorder stop() line."""
    overlay = ROOT / "scripts/prepare_pslink_live_tv_streaming.py"
    source = read(overlay)
    old_start = source.find("    # Ensure callbacks do not retain the Activity after its destruction.\n")
    old_end = source.find("    duplicated_close = (\n", old_start)
    if old_start < 0 or old_end < 0:
        raise SystemExit("Cannot harden live-TV overlay lifecycle anchor; source has changed")
    replacement = "\n".join([
        "    # Ensure callbacks do not retain the Activity after its destruction.",
        "    # Target the stable TV client close line; recorder stop() may precede it.",
        "    if \"viewModel.session.encodedVideoSampleCallback = null\" not in src:",
        "        close_line = re.compile(r'(?m)^(?P<i>[ \\t]*)' + re.escape('psLinkTvClient?.close()') + r'$')",
        "        close_matches = list(close_line.finditer(src))",
        "        if len(close_matches) != 1:",
        "            raise SystemExit(f\"Cannot release TV media callback references: expected one TV close line, found {len(close_matches)}\")",
        "        match = close_matches[0]",
        "        indent = match.group(\"i\")",
        "        additions = \"\"",
        "        if \"psLinkTranslator?.stop()\" not in src:",
        "            additions += indent + \"psLinkTranslator?.stop()\\n\"",
        "        additions += indent + \"viewModel.session.encodedVideoSampleCallback = null\\n\"",
        "        additions += indent + \"viewModel.session.decodedAudioSampleCallback = null\\n\"",
        "        src = src[:match.start()] + additions + src[match.start():]",
    ]) + "\n"
    source = source[:old_start] + replacement + source[old_end:]
    write(overlay, source)


def install_hls_stream_wiring() -> None:
    if not CHI.is_dir():
        return
    if not STREAM.is_file():
        raise SystemExit("Chiaki StreamActivity is missing; run scripts/bootstrap.sh before applying this repair")

    # PSLINK_AUDIO_ALWAYS_REPAIR_NATIVE_BRIDGE_V2
    # HLS presence proves only that the Kotlin forwarding call exists; it does not
    # prove the generated Chiaki JNI/decoder callback is intact. Re-run the idempotent
    # live-TV overlay on every audio install/check so it can repair partial native wiring.
    overlay = ROOT / "scripts/prepare_pslink_live_tv_streaming.py"
    if not overlay.is_file():
        raise SystemExit("Missing scripts/prepare_pslink_live_tv_streaming.py; cannot repair the native Chiaki audio bridge")
    harden_hls_overlay_lifecycle_anchor()
    subprocess.run([sys.executable, str(overlay)], cwd=ROOT, check=True)

    source = read(STREAM)
    if HLS_CALL not in source:
        raise SystemExit("The Chiaki HLS PCM callback is still absent after reapplying the live-TV overlay")
    # At this stage only the native Chiaki PCM callback should exist.
    # patch_stream_activity() installs the Google offer below, so checking for
    # AUDIO_OFFER here makes a fresh bootstrap fail before it can install it.
    if "decodedAudioSampleCallback" not in source:
        raise SystemExit("The generated StreamActivity is missing the native decoded PCM callback")
    if "private var psLinkRecordingActive" not in source:
        anchor = "\tprivate lateinit var binding: ActivityStreamBinding\n"
        source = replace_once(
            source,
            anchor,
            anchor + "\tprivate var psLinkRecordingActive = false\n",
            "restore the native recording state required by the HLS stream contract",
        )
        write(STREAM, source)


# PSLINK_GOOGLE_RETIRED_ASR_CLEANUP_V1
# Remove the obsolete platform-recognizer overlay from an already-populated Chiaki checkout.
def remove_retired_stream_asr(source: str) -> str:
    controller = "VoiceCaption" + "Controller"
    controller_field = "voiceCaption" + "Controller"
    speech_recognizer = "Speech" + "Recognizer"
    for name in (controller, speech_recognizer):
        source = re.sub(r"(?m)^[ \t]*import[ \t]+[^\n]*" + re.escape(name) + r"[^\n]*\n?", "", source)

    def remove_block(text: str, anchor_pattern: str, label: str) -> str:
        matches = list(re.finditer(anchor_pattern, text, re.MULTILINE))
        if not matches:
            return text
        if len(matches) != 1:
            raise SystemExit("Retired speech cleanup found ambiguous declarations for " + label)
        match = matches[0]
        line_start = text.rfind("\n", 0, match.start()) + 1
        opening = text.find("{", match.start())
        if opening < 0:
            raise SystemExit("Retired speech cleanup could not locate " + label + " body")
        depth = 0
        state = "code"
        i = opening
        while i < len(text):
            ch = text[i]
            nxt = text[i + 1] if i + 1 < len(text) else ""
            if state == "code":
                if ch == '"':
                    if text.startswith('"""', i): state = "triple"; i += 2
                    else: state = "string"
                elif ch == "'": state = "char"
                elif ch == "/" and nxt == "/": state = "line"; i += 1
                elif ch == "/" and nxt == "*": state = "comment"; i += 1
                elif ch == "{": depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end = i + 1
                        if end < len(text) and text[end] == "\r": end += 1
                        if end < len(text) and text[end] == "\n": end += 1
                        return text[:line_start] + text[end:]
            elif state == "string":
                if ch == "\\": i += 1
                elif ch == '"': state = "code"
            elif state == "triple":
                if text.startswith('"""', i): state = "code"; i += 2
            elif state == "char":
                if ch == "\\": i += 1
                elif ch == "'": state = "code"
            elif state == "line":
                if ch == "\n": state = "code"
            elif state == "comment":
                if ch == "*" and nxt == "/": state = "code"; i += 1
            i += 1
        raise SystemExit("Retired speech cleanup found an unterminated " + label)

    source = remove_block(source, r"^[ \t]*private val voicePermission" + r"Launcher\s*=", "permission launcher")
    source = remove_block(source, r"^[ \t]*viewModel\.session\.audioFrameCallback\s*=\s*\{", "old PCM callback")
    source = remove_block(source, r"^[ \t]*binding\.liveDialogueTranslationSwitch\.setOnCheckedChangeListener\s*\{", "old UI listener")
    for method in ("requestLiveDialogue" + "Translation", "startLiveDialogue" + "Translation", "stopPsLinkVoiceCaptionForLegacyMode"):
        source = remove_block(source, r"^[ \t]*private fun " + re.escape(method) + r"\s*\(", method)

    lines = source.splitlines(keepends=True)
    start = next((i for i, line in enumerate(lines) if "val wasVoiceTvReady = voiceTvReady" in line), None)
    if start is not None:
        end = next((i for i in range(start + 1, len(lines)) if "else if" in lines[i] and "voiceCaptionController" in lines[i] and ".start()" in lines[i]), None)
        if end is None:
            raise SystemExit("Retired speech cleanup could not close the old TV-ready branch")
        del lines[start:end + 1]
    source = "".join(lines)

    fragments = (controller_field, "voiceTv" + "Client", "voiceTv" + "Ready", "setAudioCaptureEnabled(", "audioFrameCallback = null", "liveDialogueTranslationSwitch", "liveDialogueStatus")
    source = "".join("" if any(part in line for part in fragments) else line for line in source.splitlines(keepends=True))
    forbidden = (controller, controller_field, speech_recognizer, "voiceTv" + "Client", "voiceTv" + "Ready", "voicePermission" + "Launcher", "liveDialogueTranslationSwitch", "liveDialogueStatus", "setAudioCaptureEnabled(", "audioFrameCallback")
    remaining = [token for token in forbidden if token in source]
    if remaining:
        raise SystemExit("Retired speech cleanup left references in StreamActivity: " + ", ".join(remaining))
    # The native decoded-PCM/HLS callback is installed by the preceding live-TV overlay.
    # The Google offer is intentionally inserted later by patch_stream_activity().
    if (
        "decodedAudioSampleCallback" not in source
        or "psLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)" not in source
        or HLS_CALL not in source
    ):
        raise SystemExit("Retired speech cleanup cannot confirm the existing decoded PCM / TV / HLS path")
    # ActivityResultContracts belongs to the optional MediaProjection path, not audio ASR.
    # The native Chiaki recorder intentionally removes that legacy import, so its absence is valid.
    return source

def patch_stream_activity() -> None:
    source = remove_retired_stream_asr(read(STREAM))
    source = replace_once(
        source,
        "import com.pslink.mobile.LiveGameTranslator\n",
        "import com.pslink.mobile.LiveGameTranslator\nimport com.pslink.mobile.LiveAudioDialogueTranslator\n",
        "audio dialogue import",
    )
    source = replace_once(
        source,
        "\tprivate var psLinkTranslator: LiveGameTranslator? = null\n",
        "\tprivate var psLinkTranslator: LiveGameTranslator? = null\n\tprivate var psLinkAudioDialogueTranslator: LiveAudioDialogueTranslator? = null\n",
        "audio dialogue state",
    )
    if HLS_CALL not in source:
        raise SystemExit("Chiaki PCM-to-HLS bridge is missing from StreamActivity after overlay repair")
    # PSLINK_AUDIO_FIRST_CALLBACK_V2: offer PCM to local ASR before any optional receiver.
    if AUDIO_OFFER not in source:
        source = replace_once(
            source,
            "psLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)\n",
            AUDIO_OFFER + "\n\t\t\t" + "psLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)" + "\n",
            "feed decoded game PCM into local ASR before TV/HLS forwarding",
        )
    else:
        lines = source.splitlines(keepends=True)
        offer_lines = [i for i, line in enumerate(lines) if AUDIO_OFFER in line]
        tv_lines = [i for i, line in enumerate(lines) if "psLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)" in line]
        if len(offer_lines) == 1 and len(tv_lines) == 1 and offer_lines[0] > tv_lines[0]:
            offer_line = lines.pop(offer_lines[0])
            tv_index = next(i for i, line in enumerate(lines) if "psLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)" in line)
            lines.insert(tv_index, offer_line)
            source = "".join(lines)

    # Verify the Google PCM hook was installed exactly once, ahead of TV/HLS forwarding.
    callback_start = source.find("decodedAudioSampleCallback")
    offer_pos = source.find(AUDIO_OFFER, callback_start)
    tv_pos = source.find("psLinkTvClient?.sendAudioSample(data, sampleRate, channels, ptsNs)", callback_start)
    hls_pos = source.find(HLS_CALL, callback_start)
    if callback_start < 0 or source.count(AUDIO_OFFER) != 1 or not (callback_start < offer_pos < tv_pos < hls_pos):
        raise SystemExit("Google PCM offer was not installed exactly once before TV/HLS forwarding")

    if "psLinkAudioDialogueTranslator = LiveAudioDialogueTranslator(" not in source:
        audio_setup = '''\t\tpsLinkAudioDialogueTranslator = LiveAudioDialogueTranslator(this, psLinkTvClient,
\t\t\t{ captions -> runOnUiThread {
\t\t\t\tbinding.psLinkCaptionOverlay.setCaptions(binding.surfaceView, captions)
\t\t\t\tbinding.psLinkCaptionText.text = if(captions.isEmpty()) "" else "ترجمة الحوار الصوتي الإنجليزي"
\t\t\t\tbinding.psLinkCaptionText.isGone = true
\t\t\t\t// PSLINK_AUDIO_STATUS_DIAGNOSTICS_VISIBILITY_V3
\t\t\t} },
\t\t\t{ status -> runOnUiThread {
\t\t\t\tbinding.psLinkCaptionText.text = status
\t\t\t\tval showAudioDiagnostics = status.contains("تعذر") || status.contains("خطأ") ||
\t\t\t\t\tstatus.contains("جارٍ") || status.contains("بانتظار") ||
\t\t\t\t\tstatus.contains("تم استقبال صوت اللعبة") || status.contains("وصل صوت PCM") ||
\t\t\t\t\tstatus.contains("لم يستقبل صوت PCM") || status.contains("لم يُخرج نصًا") ||
\t\t\t\t\tstatus.contains("تعرّف Google ML Kit")
\t\t\t\tbinding.psLinkCaptionText.isGone = !showAudioDiagnostics
\t\t\t\tif(!psLinkAudioDialogueTranslator?.isRunning.orFalse()) binding.psLinkAudioTranslateButton.text = "ترجمة صوتية"
\t\t\t} })
\t\tbinding.psLinkAudioTranslateButton.setOnClickListener { togglePsLinkAudioDialogueTranslation() }
'''
        source = replace_once(
            source,
            "\t\tbinding.psLinkScreenshotButton.setOnClickListener {\n",
            audio_setup + "\t\tbinding.psLinkScreenshotButton.setOnClickListener {\n",
            "initialize the audio translator and its stream control",
        )

    # Both translators must receive the same real Chiaki console identity.
    console_host_arg = "consoleHost = viewModel.session.connectInfo.host"
    ps5_arg = "isPs5 = viewModel.session.connectInfo.ps5"

    # OCR constructor.
    ocr_start = source.find("psLinkTranslator = LiveGameTranslator(")
    ocr_end = source.find("binding.psLinkLiveOcrButton.setOnClickListener", ocr_start)
    if ocr_start < 0 or ocr_end < 0:
        raise SystemExit("Cannot locate the active OCR translator constructor.")
    ocr_segment = source[ocr_start:ocr_end]

    if console_host_arg not in ocr_segment or ps5_arg not in ocr_segment:
        if "consoleHost =" in ocr_segment or "isPs5 =" in ocr_segment:
            raise SystemExit("OCR constructor contains incomplete game target arguments.")
        ocr_anchor = "sessionId = java.util.UUID.randomUUID().toString())"
        if ocr_segment.count(ocr_anchor) != 1:
            raise SystemExit("Cannot safely identify the OCR constructor closing arguments.")
        ocr_segment = ocr_segment.replace(
            ocr_anchor,
            "sessionId = java.util.UUID.randomUUID().toString(), "
            + console_host_arg + ", " + ps5_arg + ")",
            1,
        )
        source = source[:ocr_start] + ocr_segment + source[ocr_end:]

    # Audio constructor. Add named parameters after the status callback.
    audio_start = source.find(
        "psLinkAudioDialogueTranslator = LiveAudioDialogueTranslator("
    )
    audio_end = source.find(
        "binding.psLinkAudioTranslateButton.setOnClickListener",
        audio_start,
    )
    if audio_start < 0 or audio_end < 0:
        raise SystemExit("Cannot locate the active audio translator constructor.")

    audio_segment = source[audio_start:audio_end]
    if console_host_arg not in audio_segment or ps5_arg not in audio_segment:
        if "consoleHost =" in audio_segment or "isPs5 =" in audio_segment:
            raise SystemExit("Audio constructor contains incomplete game target arguments.")
        closing = "} })"
        if audio_segment.count(closing) != 1:
            raise SystemExit("Cannot safely identify the audio constructor closing callback.")
        audio_segment = audio_segment.replace(
            closing,
            "} }, " + console_host_arg + ", " + ps5_arg + ")",
            1,
        )
        source = source[:audio_start] + audio_segment + source[audio_end:]

    # Stop audio ASR before OCR begins so only one engine owns the caption overlay.
    ocr_anchor = "\t\tbinding.psLinkLiveOcrButton.setOnClickListener {\n"
    ocr_guard = '''\t\tbinding.psLinkLiveOcrButton.setOnClickListener {
\t\t\tif(psLinkAudioDialogueTranslator?.isRunning == true) {
\t\t\t\tpsLinkAudioDialogueTranslator?.stop()
\t\t\t\tbinding.psLinkAudioTranslateButton.text = "ترجمة صوتية"
\t\t\t}
'''
    source = replace_once(source, ocr_anchor, ocr_guard, "keep OCR and audio ASR mutually exclusive")

    method_signature = "\tprivate fun togglePsLinkAudioDialogueTranslation()"

    toggle_method = """\tprivate fun togglePsLinkAudioDialogueTranslation()
\t{
\t\tval livePrefs = getSharedPreferences("pslink_live", MODE_PRIVATE)
\t\tlivePrefs.edit().putString("translation_mode", "audio").putBoolean("enabled", false).apply()
\t\tbinding.psLinkTranslationModeButton.text = "الوضع: صوت"
\t\tval engine = psLinkAudioDialogueTranslator ?: return
\t\tif(engine.isRunning) {
\t\t\tengine.stop()
\t\t\tbinding.psLinkAudioTranslateButton.text = "ترجمة صوتية"
\t\t\tbinding.psLinkCaptionText.text = "الترجمة الصوتية متوقفة"
\t\t} else {
\t\t\tif(psLinkTranslator?.isEnabled == true) {
\t\t\t\tpsLinkTranslator?.stop()
\t\t\t\tgetSharedPreferences("pslink_live", MODE_PRIVATE).edit().putBoolean("enabled", false).apply()
\t\t\t\tbinding.psLinkLiveOcrButton.text = "ترجمة حية"
\t\t\t}
\t\t\tengine.start()
\t\t\tbinding.psLinkAudioTranslateButton.text = "إيقاف الصوت"
\t\t\tbinding.psLinkCaptionText.text = "جارٍ تشغيل محرك الترجمة الصوتية…"
\t\t\tbinding.psLinkCaptionText.isGone = false
\t\t}
\t}
"""

    method_count = source.count(method_signature)

    # Remove only byte-for-byte identical generated duplicates.
    if method_count > 1:
        exact_method_count = source.count(toggle_method)
        if exact_method_count != method_count:
            raise SystemExit(
                "STOP: duplicate audio toggle methods are not identical; "
                "refusing to remove unknown code."
            )
        source = source.replace(toggle_method, "", method_count - 1)
        method_count = source.count(method_signature)

    if method_count == 0:
        source = replace_once(
            source,
            "\tprivate fun startPsLinkLiveTranslation(language: String)\n",
            toggle_method + "\tprivate fun startPsLinkLiveTranslation(language: String)\n",
            "add the audio translation toggle handler",
        )
        method_count = source.count(method_signature)

    if method_count != 1:
        raise SystemExit(
            f"STOP: expected exactly one audio toggle method, found {method_count}"
        )

    source = replace_once(
        source,
        "\tprivate fun startPsLinkLiveTranslation(language: String)\n\t{\n",
        "\tprivate fun startPsLinkLiveTranslation(language: String)\n\t{\n"
        + "\t\tif(psLinkAudioDialogueTranslator?.isRunning == true) {\n"
        + "\t\t\tpsLinkAudioDialogueTranslator?.stop()\n"
        + "\t\t\tbinding.psLinkAudioTranslateButton.text = \"ترجمة صوتية\"\n"
        + "\t\t}\n",
        "enforce OCR/ASR exclusivity for every OCR start path",
    )

    # Tie the engine lifetime to the Chiaki stream Activity.
    source = replace_once(
        source,
        "\t\tpsLinkTranslator?.resume()\n",
        "\t\tpsLinkTranslator?.resume()\n\t\tpsLinkAudioDialogueTranslator?.resume()\n",
        "resume PCM transcription with the stream",
    )
    source = replace_once(
        source,
        "\t\tpsLinkTranslator?.pause()\n",
        "\t\tpsLinkTranslator?.pause()\n\t\tpsLinkAudioDialogueTranslator?.pause()\n",
        "pause PCM transcription with the stream",
    )
    if "psLinkAudioDialogueTranslator?.close()" not in source:
        close_anchor = re.compile(r"(?m)^(?P<i>[ \t]*)psLinkTvClient\?\.close\(\)$")
        matches = list(close_anchor.finditer(source))
        if len(matches) != 1:
            raise SystemExit(f"Cannot locate the TV client close point for audio ASR: found {len(matches)}")
        match = matches[0]
        indent = match.group("i")
        source = source[:match.start()] + indent + "psLinkAudioDialogueTranslator?.close()\n" + source[match.start():]

    if "PSLINK_AUDIO_DIALOGUE_STREAM_WIRING_V1" not in source:
        source = source.replace(
            "class StreamActivity : AppCompatActivity()\n",
            "// PSLINK_AUDIO_DIALOGUE_STREAM_WIRING_V1\nclass StreamActivity : AppCompatActivity()\n",
            1,
        )
    write(STREAM, source)


def patch_layout() -> None:
    source = read(LAYOUT)
    button_id = 'android:id="@+id/psLinkAudioTranslateButton"'
    if button_id not in source:
        old_id = 'android:id="@+id/psLinkLiveOcrButton"'
        id_pos = source.find(old_id)
        if id_pos < 0:
            raise SystemExit("Could not find the live OCR button in activity_stream.xml")
        tag = "<com.google.android.material.button.MaterialButton"
        start = source.rfind(tag, 0, id_pos)
        close_tag = "</com.google.android.material.button.MaterialButton>"
        close_end = source.find(close_tag, id_pos)
        self_close_end = source.find("/>", id_pos)
        if start < 0:
            raise SystemExit("Could not locate the live OCR button XML block")
        if self_close_end >= 0 and (close_end < 0 or self_close_end < close_end):
            end = self_close_end + 2
        elif close_end >= 0:
            end = close_end + len(close_tag)
        else:
            raise SystemExit("Could not locate the end of the live OCR button XML block")
        audio_button = '''
        <com.google.android.material.button.MaterialButton
            android:id="@+id/psLinkAudioTranslateButton"
            android:layout_width="wrap_content"
            android:layout_height="42dp"
            android:minWidth="0dp"
            android:text="ترجمة صوتية"
            android:textAllCaps="false"
            android:textSize="10sp"
            app:cornerRadius="10dp" />'''
        source = source[:end] + audio_button + source[end:]
    write(LAYOUT, source)


def patch_project_files() -> None:
    gradle = ROOT / "mobile/build.gradle.kts"
    source = read(gradle)
    source = "".join(
        line for line in source.splitlines(keepends=True)
        if "ai.moonshine:moonshine-voice" not in line
    )
    if GOOGLE_SPEECH_DEP not in source:
        anchor = "    implementation(libs.mlkit.translate)\n"
        source = replace_once(
            source, anchor,
            anchor + "    // Google ML Kit GenAI Speech Recognition — on-device Basic mode.\n    " + GOOGLE_SPEECH_DEP + "\n",
            "Google GenAI speech-recognition dependency",
        )
    write(gradle, source)

    proguard = ROOT / "mobile/proguard-rules.pro"
    cleaned = "\n".join(
        line for line in read(proguard).splitlines()
        if not any(token in line for token in (
            "PSLINK_MOONSHINE_JNI_KEEP_RULES_V1", "ai.moonshine.voice",
            "PSLINK_VOSK_JNA_KEEP_RULES_V1", "org.vosk.**", "com.sun.jna.**",
        ))
    ).rstrip() + "\n"
    write(proguard, cleaned)

    notices = ROOT / "THIRD_PARTY_NOTICES.md"
    source = read(notices)
    old_heading = "## Live English audio transcription — Moonshine Voice"
    if old_heading in source:
        source = source[:source.index(old_heading)].rstrip() + "\n\n" + GOOGLE_NOTICE.strip() + "\n"
    elif "## Live English game-audio transcription — Google ML Kit GenAI Speech Recognition" not in source:
        source = source.rstrip() + "\n\n" + GOOGLE_NOTICE.strip() + "\n"
    write(notices, source)

    upstream = ROOT / "scripts/prepare_pslink_upstream.py"
    hook = (
        f"# {MARKER}\n"
        "# Keep the Google speech-dialogue overlay installed after pinned Chiaki is regenerated.\n"
        "import pathlib as _pslink_audio_pathlib\n"
        "import runpy as _pslink_audio_runpy\n"
        "_pslink_audio_script = _pslink_audio_pathlib.Path(__file__).resolve().parent / \"prepare_pslink_audio_dialogue.py\"\n"
        "if not _pslink_audio_script.is_file():\n"
        "    raise SystemExit(f\"Missing PS Link audio dialogue overlay: {_pslink_audio_script}\")\n"
        "_pslink_audio_runpy.run_path(str(_pslink_audio_script), run_name=\"__main__\")\n"
    )
    append_section(upstream, MARKER, hook)

    check_source = ROOT / "scripts/check-source.sh"
    source = read(check_source)
    if "scripts/prepare_pslink_audio_dialogue.py" not in source:
        anchor = "scripts/prepare_pslink_gameplay_experience.py\n"
        source = replace_once(source, anchor,
            "scripts/prepare_pslink_gameplay_experience.py scripts/prepare_pslink_audio_dialogue.py\n",
            "register Google audio overlay compile check")
    test_line = "python3 tests/test_pslink_audio_dialogue_contract.py"
    if test_line not in source:
        anchor = "python3 tests/test_hls_audio_repair_contracts.py\n"
        source = replace_once(source, anchor, anchor + test_line + "\n",
                              "register Google audio contract test")
    write(check_source, source)

    feature = ROOT / "scripts/check-pslink-features.sh"
    source = "\n".join(
        line for line in read(feature).splitlines()
        if not any(token in line for token in (
            "Moonshine", "moonshine", "MOONSHINE", "ai.moonshine", "ModelSpec.stt",
        ))
    ) + "\n"
    anchor = "need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'fun offerPcm'\n"
    if "GoogleMlKitStreamingAsr" not in source:
        source = replace_once(source, anchor, anchor +
            "need mobile/build.gradle.kts 'com.google.mlkit:genai-speech-recognition:1.0.0-alpha2'\n"
            "need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'GoogleMlKitStreamingAsr'\n"
            "need mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt 'AudioSource.Mode.STREAMING'\n"
            "need mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt 'SpeechRecognizerOptions.Mode.MODE_BASIC'\n"
            "need mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt 'PSLINK_GOOGLE_PFD_REALTIME_PACER_V1'\n"
            "need mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt 'contextualOverride'\n",
            "add Google GenAI feature gate")
    write(feature, source)

def install() -> None:
    # The ignored Chiaki checkout may predate current tracked overlays. Repair it first;
    # this also satisfies the existing HLS contract test against generated StreamActivity.
    install_hls_stream_wiring()
    if CHI.is_dir():
        patch_stream_activity()
        patch_layout()
        # Apply saved-mode wiring only after the PCM translator and its button exist.
        subprocess.run([sys.executable, str(ROOT / "scripts/prepare_pslink_translation_mode_session.py"), "--install"], cwd=ROOT, check=True)
    patch_project_files()
    print("PS Link audio dialogue source overlay installed.")
    print("Input: Chiaki decoded game PCM -> Google ML Kit Speech Recognition Basic -> Google ML Kit English-to-Arabic -> phone/TV/browser captions.")


def check() -> None:
    required = {
        ROOT / "mobile/build.gradle.kts": (GOOGLE_SPEECH_DEP,),
        ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt": (
            "fun offerPcm", "GoogleMlKitStreamingAsr",
            "asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)",
            "GameDialogueLexicon.contextualOverride", "publishCaptionsToReceivers",
            "GameTranslationPackManager.get(appContext)",
            "lookupArabic(request.text)", "refreshActiveGameIfDue"
        ),
        ROOT / "mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt": (
            "SpeechRecognition.getClient(", "AudioSource.fromPfd",
            "AudioSource.Mode.STREAMING", "SpeechRecognizerOptions.Mode.MODE_BASIC",
            "SpeechRecognizerResponse.PartialTextResponse", "SpeechRecognizerResponse.FinalTextResponse",
            "client.checkStatus()", "client.download()", "client.warmup()"
        ),
        ROOT / "mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt": (
            "fun contextualOverride", "normalizedPhraseTranslations", "previousDialogue"
        ),
        ROOT / "scripts/prepare_pslink_upstream.py": (MARKER,),
        ROOT / "scripts/check-source.sh": ("tests/test_pslink_audio_dialogue_contract.py",),
        ROOT / "scripts/check-pslink-features.sh": ("GoogleMlKitStreamingAsr",),
    }
    missing = []
    for path, tokens in required.items():
        if not path.is_file():
            missing.append(f"missing {path.relative_to(ROOT)}")
            continue
        content = path.read_text(encoding="utf-8")
        for token in tokens:
            if token not in content:
                missing.append(f"missing {token!r} in {path.relative_to(ROOT)}")

    forbidden = (
        "ai.moonshine:moonshine-voice", "ai.moonshine.voice", "MoonshineMediumStreamingAsr",
        "android.speech.SpeechRecognizer", "android.speech.RecognizerIntent",
        "SpeechRecognizer.createOnDeviceSpeechRecognizer", "recognitionBiasingStrings",
    )
    inspected = (
        ROOT / "mobile/build.gradle.kts",
        ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt",
        ROOT / "mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt",
        ROOT / "mobile/src/main/java/com/pslink/mobile/GameDialogueLexicon.kt",
        ROOT / "mobile/proguard-rules.pro",
    )
    for path in inspected:
        if path.is_file():
            content = path.read_text(encoding="utf-8")
            for token in forbidden:
                if token in content:
                    missing.append(f"retired engine token {token!r} remains in {path.relative_to(ROOT)}")

    if CHI.is_dir():
        for path, tokens in (
            (STREAM, (HLS_CALL, AUDIO_OFFER, "psLinkAudioTranslateButton", "psLinkAudioDialogueTranslator", "consoleHost = viewModel.session.connectInfo.host", "isPs5 = viewModel.session.connectInfo.ps5")),
            (LAYOUT, ('android:id="@+id/psLinkAudioTranslateButton"',)),
        ):
            if not path.is_file():
                missing.append(f"missing {path.relative_to(ROOT)}")
                continue
            content = path.read_text(encoding="utf-8")
            for token in tokens:
                if token not in content:
                    missing.append(f"missing {token!r} in {path.relative_to(ROOT)}")
            if path == STREAM:
                method_signature = "private fun togglePsLinkAudioDialogueTranslation()"
                method_count = content.count(method_signature)
                if method_count != 1:
                    missing.append(
                        f"expected exactly one audio toggle method in {path.relative_to(ROOT)}, "
                        f"found {method_count}"
                    )
    if missing:
        raise SystemExit("Google audio dialogue verification failed:\n- " + "\n- ".join(missing))
    print("Google ML Kit Speech Recognition + ML Kit Translation source checks passed.")

def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true", help="apply the source overlay")
    parser.add_argument("--check", action="store_true", help="verify the installed source overlay")
    args = parser.parse_args()
    if args.check:
        check()
    else:
        install()


if __name__ == "__main__":
    main()

# PSLINK_TRANSLATION_MODE_SESSION_AUTORUN_V1
