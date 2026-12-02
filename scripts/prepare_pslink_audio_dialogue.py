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
MOONSHINE_DEP = 'implementation("ai.moonshine:moonshine-voice:0.1.6")'
HLS_CALL = "com.pslink.mobile.capture.ChiakiPcmHlsBridge.publish(data, sampleRate, channels, ptsNs)"
AUDIO_OFFER = "psLinkAudioDialogueTranslator?.offerPcm(data, sampleRate, channels, ptsNs)"
AUDIO_STATUS_VISIBILITY_MARKER = "PSLINK_AUDIO_STATUS_VISIBILITY_FIX_V2"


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
    source = read(STREAM)
    if HLS_CALL not in source:
        overlay = ROOT / "scripts/prepare_pslink_live_tv_streaming.py"
        if not overlay.is_file():
            raise SystemExit("Missing scripts/prepare_pslink_live_tv_streaming.py; cannot repair the HLS PCM callback")
        harden_hls_overlay_lifecycle_anchor()
        subprocess.run([sys.executable, str(overlay)], cwd=ROOT, check=True)
        source = read(STREAM)
    if HLS_CALL not in source:
        raise SystemExit("The Chiaki HLS PCM callback is still absent after reapplying the live-TV overlay")
    if "private var psLinkRecordingActive" not in source:
        anchor = "\tprivate lateinit var binding: ActivityStreamBinding\n"
        source = replace_once(
            source,
            anchor,
            anchor + "\tprivate var psLinkRecordingActive = false\n",
            "restore the native recording state required by the HLS stream contract",
        )
        write(STREAM, source)


def patch_stream_activity() -> None:
    source = read(STREAM)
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

    if "psLinkAudioDialogueTranslator = LiveAudioDialogueTranslator(" not in source:
        audio_setup = '''\t\tpsLinkAudioDialogueTranslator = LiveAudioDialogueTranslator(this, psLinkTvClient,
\t\t\t{ captions -> runOnUiThread {
\t\t\t\tbinding.psLinkCaptionOverlay.setCaptions(binding.surfaceView, captions)
\t\t\t\tbinding.psLinkCaptionText.text = if(captions.isEmpty()) "" else "ترجمة الحوار الصوتي الإنجليزي"
\t\t\t\tbinding.psLinkCaptionText.isGone = true
\t\t\t\t// PSLINK_AUDIO_STATUS_VISIBILITY_FIX_V2
\t\t\t} },
\t\t\t{ status -> runOnUiThread {
\t\t\t\tbinding.psLinkCaptionText.text = status
\t\t\t\tbinding.psLinkCaptionText.isGone = true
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

    # Stop audio ASR before OCR begins so only one engine owns the caption overlay.
    ocr_anchor = "\t\tbinding.psLinkLiveOcrButton.setOnClickListener {\n"
    ocr_guard = '''\t\tbinding.psLinkLiveOcrButton.setOnClickListener {
\t\t\tif(psLinkAudioDialogueTranslator?.isRunning == true) {
\t\t\t\tpsLinkAudioDialogueTranslator?.stop()
\t\t\t\tbinding.psLinkAudioTranslateButton.text = "ترجمة صوتية"
\t\t\t}
'''
    source = replace_once(source, ocr_anchor, ocr_guard, "keep OCR and audio ASR mutually exclusive")

    toggle_method = '''\tprivate fun togglePsLinkAudioDialogueTranslation()
\t{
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
\t\t}
\t}

'''
    source = replace_once(
        source,
        "\tprivate fun startPsLinkLiveTranslation(language: String)\n",
        toggle_method + "\tprivate fun startPsLinkLiveTranslation(language: String)\n",
        "add the audio translation toggle handler",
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
    original = source

    # Vosk/JNA belonged to the retired recognizer. Moonshine is the sole ASR;
    # tess-two remains because it is used by the independent OCR path.
    legacy_modules = (
        "com.alphacephei:vosk-android:",
        "net.java.dev.jna:jna:",
    )
    source = "".join(
        line for line in source.splitlines(keepends=True)
        if not any(module in line for module in legacy_modules)
    )
    if MOONSHINE_DEP not in source:
        anchor = '    implementation("com.rmtheis:tess-two:9.1.0")\n'
        source = replace_once(
            source, anchor, anchor + "    " + MOONSHINE_DEP + "\n",
            "Moonshine Voice Android dependency",
        )
    if source != original:
        write(gradle, source)

    # Keep Moonshine's JNI rule; discard only obsolete Vosk/JNA rules.
    proguard = ROOT / "mobile/proguard-rules.pro"
    source = read(proguard)
    legacy_rules = (
        "PSLINK_VOSK_JNA_KEEP_RULES_V1", "org.vosk.**", "com.sun.jna.**",
    )
    cleaned = "\n".join(
        line for line in source.splitlines()
        if not any(token in line for token in legacy_rules)
    ).rstrip() + "\n"
    if cleaned != source:
        write(proguard, cleaned)

    # Update third-party notices to match the shipped recognizer.
    notices = ROOT / "THIRD_PARTY_NOTICES.md"
    notice = """## Live English audio transcription — Moonshine Voice

PS Link's live game-audio dialogue translator uses ai.moonshine:moonshine-voice:0.1.6
and the English Medium Streaming speech-to-text model. Audio is decoded game PCM
provided by Chiaki; PS Link does not capture microphone audio for this feature.
Recognition runs locally on the Android phone, followed by the existing Google ML Kit
English-to-Arabic translation. Phone, TV and browser receivers display the translated
captions and do not run the speech recognizer.

Moonshine Voice code and its English streaming speech-to-text models are released
under the MIT License. See https://github.com/moonshine-ai/moonshine/blob/main/LICENSE.
"""
    notice_heading = "## Live English audio transcription — "
    current_notices = read(notices)
    if notice_heading in current_notices:
        updated_notices = (
            current_notices[:current_notices.index(notice_heading)].rstrip()
            + "\n\n" + notice.strip() + "\n"
        )
        write(notices, updated_notices)
    else:
        append_section(notices, "## Live English audio transcription — Moonshine Voice", notice)

    # Keep the bootstrap hook installed when Chiaki is regenerated.
    upstream = ROOT / "scripts/prepare_pslink_upstream.py"
    hook = (
        f"# {MARKER}\n"
        "# Keep the optional audio-dialogue feature installed whenever pinned Chiaki is regenerated.\n"
        "import pathlib as _pslink_audio_pathlib\n"
        "import runpy as _pslink_audio_runpy\n"
        "_pslink_audio_script = _pslink_audio_pathlib.Path(__file__).resolve().parent / \"prepare_pslink_audio_dialogue.py\"\n"
        "if not _pslink_audio_script.is_file():\n"
        "    raise SystemExit(f\"Missing PS Link audio dialogue overlay: {_pslink_audio_script}\")\n"
        "_pslink_audio_runpy.run_path(str(_pslink_audio_script), run_name=\"__main__\")\n"
    )
    append_section(upstream, MARKER, hook)

    # Compile and run this contract test in the source gate (idempotently).
    check_source = ROOT / "scripts/check-source.sh"
    source = read(check_source)
    if "scripts/prepare_pslink_audio_dialogue.py" not in source:
        anchor = "scripts/prepare_pslink_gameplay_experience.py\n"
        source = replace_once(
            source, anchor,
            "scripts/prepare_pslink_gameplay_experience.py scripts/prepare_pslink_audio_dialogue.py\n",
            "compile the audio dialogue installer in the source gate",
        )
    test_line = "python3 tests/test_pslink_audio_dialogue_contract.py"
    if test_line not in source:
        anchor = "python3 tests/test_hls_audio_repair_contracts.py\n"
        source = replace_once(source, anchor, anchor + test_line + "\n",
                              "register the audio dialogue contract test")
    write(check_source, source)

    # Remove obsolete Vosk feature assertions and require the real Moonshine path.
    feature_check = ROOT / "scripts/check-pslink-features.sh"
    source = read(feature_check)
    source = "\n".join(
        line for line in source.splitlines()
        if not any(token in line for token in (
            "vosk-android", "acceptWaveForm", "org.vosk", "com.sun.jna"
        ))
    ) + "\n"
    checks = (
        "need mobile/build.gradle.kts 'ai.moonshine:moonshine-voice:0.1.6'",
        "need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'MoonshineMediumStreamingAsr'",
        "need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)'",
        "need mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt 'publishCaptionsToReceivers'",
        "need mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt 'ModelSpec.stt(\"en\", JNI.MOONSHINE_MODEL_ARCH_MEDIUM_STREAMING, false)'",
        "need scripts/prepare_pslink_audio_dialogue.py 'PSLINK_AUDIO_DIALOGUE_AUTORUN_V1'",
    )
    missing_checks = [line for line in checks if line not in source]
    if missing_checks:
        anchor = 'echo "PS Link feature static checks passed. Gradle compilation and live PS5/TV hardware tests are still required."'
        source = replace_once(source, anchor, "\n".join(missing_checks) + "\n" + anchor,
                              "add Moonshine static integration checks")
    write(feature_check, source)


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
    print("Input: Chiaki decoded game PCM -> Moonshine Medium English ASR -> ML Kit English-to-Arabic -> phone/TV/browser captions.")


def check() -> None:
    required = {
        ROOT / "mobile/build.gradle.kts": (MOONSHINE_DEP,),
        ROOT / "mobile/proguard-rules.pro": (
            "PSLINK_MOONSHINE_JNI_KEEP_RULES_V1", "ai.moonshine.voice.**"
        ),
        ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt": (
            "fun offerPcm", "MoonshineMediumStreamingAsr",
            "asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)", "Chiaki",
            "publishCaptionsToReceivers"
        ),
        ROOT / "mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt": (
            "fun addPcm16Le",
            "ModelSpec.stt(\"en\", JNI.MOONSHINE_MODEL_ARCH_MEDIUM_STREAMING, false)"
        ),
        ROOT / "scripts/prepare_pslink_upstream.py": (MARKER,),
        ROOT / "scripts/check-source.sh": ("tests/test_pslink_audio_dialogue_contract.py",),
        ROOT / "scripts/check-pslink-features.sh": ("MoonshineMediumStreamingAsr",),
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
        "com.alphacephei:vosk-android", "net.java.dev.jna:jna",
        "org.vosk.", "com.sun.jna."
    )
    inspected = (
        ROOT / "mobile/build.gradle.kts",
        ROOT / "mobile/proguard-rules.pro",
        ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt",
        ROOT / "mobile/src/main/java/com/pslink/mobile/MoonshineMediumStreamingAsr.kt",
    )
    for path in inspected:
        if path.is_file():
            content = path.read_text(encoding="utf-8")
            for token in forbidden:
                if token in content:
                    missing.append(f"obsolete ASR token {token!r} remains in {path.relative_to(ROOT)}")

    if CHI.is_dir():
        for path, tokens in (
            (STREAM, (HLS_CALL, AUDIO_OFFER, "psLinkAudioTranslateButton",
                      "psLinkTranslationModeButton", "applyPsLinkTranslationMode",
                      "PSLINK_TRANSLATION_MODE_SESSION_HELPER_V1", "psLinkRecordingActive")),
            (LAYOUT, ('android:id="@+id/psLinkAudioTranslateButton"',
                      'android:id="@+id/psLinkTranslationModeButton"')),
        ):
            if not path.is_file():
                missing.append(f"missing {path.relative_to(ROOT)}")
                continue
            content = path.read_text(encoding="utf-8")
            for token in tokens:
                if token not in content:
                    missing.append(f"missing {token!r} in {path.relative_to(ROOT)}")
    if missing:
        raise SystemExit("Audio dialogue verification failed:\n- " + "\n- ".join(missing))
    print("Moonshine audio dialogue source checks passed.")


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
