#!/usr/bin/env python3
"""Coordinate PS Link voice, legacy audio-dialogue and OCR engines on one TV session."""
from __future__ import annotations
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
STREAM = ROOT / "third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
MARKER = "PSLINK_VOICE_ENGINE_EXCLUSIVITY_V1"


IMPORT_LINE = re.compile(
    r"^(?P<indent>[ \t]*)import[ \t]+"
    r"(?P<target>[A-Za-z_][A-Za-z0-9_.]*)"
    r"(?:[ \t]+as[ \t]+(?P<alias>[A-Za-z_][A-Za-z0-9_]*))?[ \t]*$"
)
ACTIVITY_RESULT_IMPORT = "androidx.activity.result.contract.ActivityResultContracts"


def normalize_stream_imports(source: str) -> str:
    """Remove duplicate Kotlin imports and guarantee ActivityResultContracts is available."""
    newline = "\r\n" if "\r\n" in source else "\n"
    output: list[str] = []
    seen_imports: set[tuple[str, str | None]] = set()
    imported_names: dict[str, str] = {}
    last_import_index: int | None = None

    for line in source.splitlines(keepends=True):
        match = IMPORT_LINE.fullmatch(line.rstrip("\r\n"))
        if match is None:
            output.append(line)
            continue

        target = match.group("target")
        alias = match.group("alias")
        imported_name = alias or (target if target.endswith(".*") else target.rsplit(".", 1)[-1])
        previous_target = imported_names.get(imported_name)
        if previous_target is not None and previous_target != target:
            raise SystemExit(
                "Voice-engine coordinator: ambiguous Kotlin import "
                f"{imported_name!r} from {previous_target!r} and {target!r}"
            )
        imported_names[imported_name] = target

        identity = (target, alias)
        if identity in seen_imports:
            continue
        seen_imports.add(identity)
        output.append(line)
        last_import_index = len(output) - 1

    if (ACTIVITY_RESULT_IMPORT, None) not in seen_imports:
        if "ActivityResultContracts" in imported_names:
            raise SystemExit(
                "Voice-engine coordinator: ActivityResultContracts is imported from an unexpected package"
            )
        if last_import_index is None:
            package_index = next(
                (i for i, line in enumerate(output) if line.lstrip().startswith("package ")),
                -1,
            )
            insert_at = package_index + 1
        else:
            insert_at = last_import_index + 1
        output.insert(insert_at, f"import {ACTIVITY_RESULT_IMPORT}{newline}")

    return "".join(output)



def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new and new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise SystemExit(f"Voice-engine coordinator: expected one {label} anchor, found {count}")
    return source.replace(old, new, 1)


def patch_stream_activity(source: str) -> str:
    # Bootstrap overlays share imports; normalize even already-marked generated sources.
    source = normalize_stream_imports(source)
    if MARKER in source:
        required = (
            "private fun stopPsLinkVoiceCaptionForLegacyMode()",
            "psLinkAudioDialogueTranslator?.stop()",
            "stopPsLinkVoiceCaptionForLegacyMode()",
            "VoiceCaptionController(\n",
            "\ttvClient,",
            "val wasVoiceTvReady = voiceTvReady",
            "PSLINK_VOICE_ENGINE_EXCLUSIVITY_V1",
        )
        missing = [item for item in required if item not in source]
        if missing:
            raise SystemExit("Voice-engine coordinator marker is incomplete: " + ", ".join(missing))
        return source

    # Stop OCR and the legacy speech engine before enabling the Google on-device path.
    listener_old = (
        "\t\tbinding.liveDialogueTranslationSwitch.setOnCheckedChangeListener { _, enabled ->\n"
        "\t\t\tif(enabled) requestLiveDialogueTranslation() else voiceCaptionController?.stop()\n"
        "\t\t}\n"
    )
    listener_new = (
        "\t\tbinding.liveDialogueTranslationSwitch.setOnCheckedChangeListener { _, enabled ->\n"
        "\t\t\tif(enabled) {\n"
        "\t\t\t\tif(psLinkAudioDialogueTranslator?.isRunning == true) {\n"
        "\t\t\t\t\tpsLinkAudioDialogueTranslator?.stop()\n"
        "\t\t\t\t\tbinding.psLinkAudioTranslateButton.text = \"ترجمة صوتية\"\n"
        "\t\t\t\t}\n"
        "\t\t\t\tif(psLinkTranslator?.isEnabled == true) {\n"
        "\t\t\t\t\tpsLinkTranslator?.stop()\n"
        "\t\t\t\t\tgetSharedPreferences(\"pslink_live\", MODE_PRIVATE).edit().putBoolean(\"enabled\", false).apply()\n"
        "\t\t\t\t\tbinding.psLinkLiveOcrButton.text = \"ترجمة حية\"\n"
        "\t\t\t\t}\n"
        "\t\t\t\trequestLiveDialogueTranslation()\n"
        "\t\t\t} else voiceCaptionController?.stop()\n"
        "\t\t}\n"
    )
    source = replace_once(source, listener_old, listener_new, "Google voice switch listener")

    # The existing feature branch already owns the paired TV connection. Track its readiness
    # instead of opening a second WebSocket, which would replace the receiver's active session.
    status_anchor = "\t\t\t\tif(!connected && !psLinkTranslator?.isEnabled.orFalse()) binding.psLinkCaptionText.text = status\n"
    status_addition = (
        "\t\t\t\tval wasVoiceTvReady = voiceTvReady\n"
        "\t\t\t\tvoiceTvReady = connected\n"
        "\t\t\t\tif(wasVoiceTvReady && !connected) {\n"
        "\t\t\t\t\tvoiceCaptionController?.stop()\n"
        "\t\t\t\t\tif(binding.liveDialogueTranslationSwitch.isChecked) binding.liveDialogueTranslationSwitch.isChecked = false\n"
        "\t\t\t\t} else if(!wasVoiceTvReady && connected && binding.liveDialogueTranslationSwitch.isChecked) voiceCaptionController?.start()\n"
        + status_anchor
    )
    source = replace_once(source, status_anchor, status_addition, "reuse the existing TV connection state")
    source = replace_once(
        source,
        "\tprivate var voiceTvClient: TvSubtitleClient? = null\n",
        "",
        "remove the second TV WebSocket client field",
    )

    # Bind VoiceCaptionController to psLinkTvClient, the same authenticated session used by
    # OCR, game video/audio forwarding and the legacy dialogue translator.
    start_pattern = re.compile(
        r"(?ms)^(?P<indent>[ \t]*)private fun startLiveDialogueTranslation\(\)[ \t]*\n"
        r"(?P=indent)\{.*?^(?P=indent)\}[ \t]*\n"
        r"(?=(?:[ \t]*\n)*(?P=indent)private fun reconnect\(\)[ \t]*\n)"
    )
    starts = list(start_pattern.finditer(source))
    if len(starts) != 1:
        raise SystemExit(f"Voice-engine coordinator: expected one startLiveDialogueTranslation() method, found {len(starts)}")
    match = starts[0]
    indent = match.group("indent")
    tab = indent + "\t"
    deeper = tab + "\t"
    new_method = (
        indent + "private fun startLiveDialogueTranslation()\n"
        + indent + "{\n"
        + tab + 'val prefs = getSharedPreferences("pslink_tv", MODE_PRIVATE)\n'
        + tab + 'val host = prefs.getString("host", "").orEmpty().trim()\n'
        + tab + 'val code = prefs.getString("code", "").orEmpty().trim()\n'
        + tab + 'if(host.isBlank() || !code.matches(Regex("\\\\d{6}"))) {\n'
        + deeper + 'binding.liveDialogueTranslationSwitch.isChecked = false\n'
        + deeper + 'binding.liveDialogueStatus.text = "اربط PS Link TV أولًا من شاشة مترجم الألعاب"\n'
        + deeper + 'return\n'
        + tab + '}\n'
        + tab + 'val tvClient = psLinkTvClient\n'
        + tab + 'if(tvClient == null) {\n'
        + deeper + 'binding.liveDialogueTranslationSwitch.isChecked = false\n'
        + deeper + 'binding.liveDialogueStatus.text = "اتصال التلفاز غير جاهز؛ أعد ربط PS Link TV"\n'
        + deeper + 'return\n'
        + tab + '}\n'
        + tab + 'if(voiceCaptionController == null) {\n'
        + deeper + 'voiceCaptionController = VoiceCaptionController(\n'
        + deeper + '\tthis,\n'
        + deeper + '\ttvClient,\n'
        + deeper + '\t{ enabled -> viewModel.session.setAudioCaptureEnabled(enabled) },\n'
        + deeper + '\t{ status -> runOnUiThread { if(!isFinishing) binding.liveDialogueStatus.text = status } }\n'
        + deeper + ')\n'
        + tab + '}\n'
        + tab + 'if(voiceTvReady) voiceCaptionController?.start()\n'
        + tab + 'else binding.liveDialogueStatus.text = "جارٍ ربط التلفاز…"\n'
        + indent + '}\n'
    )
    source = source[:match.start()] + new_method + source[match.end():]

    # When the user returns to either legacy mode, stop Google ASR before starting it.
    state_anchor = "\tprivate fun stateChanged(state: StreamState)\n"
    stop_method = (
        "\t// PSLINK_VOICE_ENGINE_EXCLUSIVITY_V1\n"
        "\tprivate fun stopPsLinkVoiceCaptionForLegacyMode() {\n"
        "\t\tif (::binding.isInitialized && binding.liveDialogueTranslationSwitch.isChecked) {\n"
        "\t\t\tbinding.liveDialogueTranslationSwitch.isChecked = false\n"
        "\t\t} else {\n"
        "\t\t\tvoiceCaptionController?.stop()\n"
        "\t\t}\n"
        "\t}\n\n"
    )
    source = replace_once(source, state_anchor, stop_method + state_anchor, "voice engine lifecycle helper")

    ocr_anchor = (
        "\tprivate fun startPsLinkLiveTranslation(language: String)\n"
        "\t{\n"
    )
    source = replace_once(
        source, ocr_anchor, ocr_anchor + "\t\tstopPsLinkVoiceCaptionForLegacyMode()\n",
        "OCR start exclusivity guard",
    )
    audio_anchor = (
        "\t\t\tengine.start()\n"
        "\t\t\tbinding.psLinkAudioTranslateButton.text = \"إيقاف الصوت\"\n"
    )
    source = replace_once(
        source, audio_anchor,
        "\t\t\tstopPsLinkVoiceCaptionForLegacyMode()\n" + audio_anchor,
        "legacy audio start exclusivity guard",
    )

    # The default-mode dispatcher also starts the legacy engine directly.
    mode_anchor = (
        "\tprivate fun applyPsLinkTranslationMode(requestedMode: String)\n"
        "\t{\n"
    )
    mode_matches = source.count(mode_anchor)
    if mode_matches == 1:
        source = replace_once(
            source, mode_anchor, mode_anchor + "\t\tstopPsLinkVoiceCaptionForLegacyMode()\n",
            "saved translation-mode exclusivity guard",
        )
    elif mode_matches > 1:
        raise SystemExit("Voice-engine coordinator: saved translation-mode method is ambiguous")

    # The shared psLinkTvClient is closed by the pre-existing PS Link overlay on destruction.
    source = replace_once(source, "\t\tvoiceTvClient?.close()\n", "", "remove second TV client close")
    source = replace_once(source, "\t\tvoiceTvClient = null\n", "", "remove second TV client reset")
    source += "\n// " + MARKER + "\n"
    return source


def main() -> None:
    if not STREAM.is_file():
        raise SystemExit("Chiaki StreamActivity is missing; run scripts/bootstrap.sh first")
    old = STREAM.read_text(encoding="utf-8")
    new = patch_stream_activity(old)
    if new != old:
        STREAM.write_text(new, encoding="utf-8", newline="\n")
        print("Installed exclusive Google voice/OCR/audio engines on the existing paired TV connection.")
    else:
        print("Voice-engine exclusivity and shared TV connection are already installed.")


if __name__ == "__main__":
    main()
