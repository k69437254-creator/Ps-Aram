#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Bind saved OCR/audio translation mode to the real Chiaki gameplay Activity."""
from __future__ import annotations
import argparse
import re
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHI = ROOT / "third_party/chiaki-ng"
STREAM = CHI / "android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
LAYOUT = CHI / "android/app/src/main/res/layout/activity_stream.xml"
MARKER = "PSLINK_TRANSLATION_MODE_SESSION_HELPER_V1"
AUTO_MARKER = "PSLINK_AUTO_TRANSLATION_PER_SESSION_V1"
# PSLINK_AUDIO_MODE_START_STATUS_VISIBILITY_V1
AUDIO_MARKER = "PSLINK_AUDIO_DIALOGUE_STREAM_WIRING_V1"


def fail(message: str) -> None:
    raise SystemExit("ERROR: " + message)


def read(path: Path) -> str:
    if not path.is_file():
        fail(f"Missing required runtime file: {path}")
    return path.read_text(encoding="utf-8")


def write(path: Path, content: str) -> None:
    path.write_text(content, encoding="utf-8", newline="\n")


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        fail(f"Anchor mismatch ({label}): expected one match, found {count}")
    return source.replace(old, new, 1)


def selector_code(indent: str) -> str:
    i = indent
    return (
        f'{i}// PSLINK_GAMEPLAY_TOOLBAR_VISIBILITY_FIX_V1\n'
        f'{i}binding.psLinkToolsScroll.visibility = android.view.View.VISIBLE\n'
        f'{i}binding.psLinkToolsScroll.bringToFront()\n'
        f'{i}binding.psLinkToolsBar.visibility = android.view.View.VISIBLE\n'
        f'{i}binding.psLinkToolsBar.bringToFront()\n'
        f'{i}val psLinkSavedTranslationMode = livePrefs.getString("translation_mode", "ocr").orEmpty()\n'
        f'{i}binding.psLinkTranslationModeButton.text = if (psLinkSavedTranslationMode == "audio") "الوضع: صوت" else "الوضع: OCR"\n'
        f'{i}binding.psLinkTranslationModeButton.setOnClickListener {{\n'
        f'{i}\tval choices = arrayOf("ترجمة النصوص من الشاشة (OCR)", "ترجمة صوت اللعبة")\n'
        f'{i}\tval selected = if (livePrefs.getString("translation_mode", "ocr") == "audio") 1 else 0\n'
        f'{i}\tandroidx.appcompat.app.AlertDialog.Builder(this)\n'
        f'{i}\t\t.setTitle("طريقة الترجمة الافتراضية")\n'
        f'{i}\t\t.setSingleChoiceItems(choices, selected) {{ dialog, which ->\n'
        f'{i}\t\t\tapplyPsLinkTranslationMode(if (which == 1) "audio" else "ocr")\n'
        f'{i}\t\t\tdialog.dismiss()\n'
        f'{i}\t\t}}.show()\n'
        f'{i}}}\n'
        f'{i}applyPsLinkTranslationMode(psLinkSavedTranslationMode)\n'
    )


def dispatcher_method(indent: str) -> str:
    i = indent
    return (
        f'{i}// {MARKER}: exactly one translation engine is active for the selected default.\n'
        f'{i}private fun applyPsLinkTranslationMode(requestedMode: String)\n'
        f'{i}{{\n'
        f'{i}\tval livePrefs = getSharedPreferences("pslink_live", MODE_PRIVATE)\n'
        f'{i}\tval mode = if (requestedMode.equals("audio", ignoreCase = true)) "audio" else "ocr"\n'
        f'{i}\tlivePrefs.edit().putString("translation_mode", mode).apply()\n'
        f'{i}\tbinding.psLinkTranslationModeButton.text = if (mode == "audio") "الوضع: صوت" else "الوضع: OCR"\n'
        f'{i}\tif (mode == "audio") {{\n'
        f'{i}\t\tif (psLinkTranslator?.isEnabled == true) psLinkTranslator?.stop()\n'
        f'{i}\t\tlivePrefs.edit().putBoolean("enabled", false).apply()\n'
        f'{i}\t\tbinding.psLinkLiveOcrButton.text = "ترجمة حية"\n'
        f'{i}\t\tval audioEngine = psLinkAudioDialogueTranslator\n'
        f'{i}\t\tif (audioEngine == null) {{\n'
        f'{i}\t\t\tbinding.psLinkCaptionText.text = "محرك الترجمة الصوتية غير جاهز"\n'
        f'{i}\t\t\tbinding.psLinkCaptionText.isGone = false\n'
        f'{i}\t\t\treturn\n'
        f'{i}\t\t}}\n'
        f'{i}\t\tif (!audioEngine.isRunning) audioEngine.start()\n'
        f'{i}\t\tbinding.psLinkAudioTranslateButton.text = "إيقاف الصوت"\n'
        f'{i}\t\tbinding.psLinkCaptionText.text = "جارٍ تجهيز الترجمة الصوتية…"\n'
        f'{i}\t\tbinding.psLinkCaptionText.isGone = false\n'
        f'{i}\t}} else {{\n'
        f'{i}\t\tif (psLinkAudioDialogueTranslator?.isRunning == true) psLinkAudioDialogueTranslator?.stop()\n'
        f'{i}\t\tbinding.psLinkAudioTranslateButton.text = "ترجمة صوتية"\n'
        f'{i}\t\tval language = livePrefs.getString("language", com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH).orEmpty()\n'
        f'{i}\t\tstartPsLinkLiveTranslation(language)\n'
        f'{i}\t}}\n'
        f'{i}}}\n\n'
    )


def _remove_old_bootstrap(setup: str) -> str:
    """Remove the previous per-session auto-start block, including its mode branch.

    The current Chiaki overlay emits a marker followed by source-language and
    preferred-mode declarations, then an if/else that starts OCR or audio.
    Older overlays emitted a simpler marker + unconditional OCR call.
    """
    lines = setup.splitlines(keepends=True)
    marker_rows = [i for i, line in enumerate(lines) if AUTO_MARKER in line]
    if len(marker_rows) > 1:
        fail(f"Ambiguous startup blocks in setupPsLinkFeatures(): auto markers={len(marker_rows)}")

    if marker_rows:
        marker_row = marker_rows[0]
        mode_if_rows = [
            i for i in range(marker_row + 1, len(lines))
            if re.match(r'^[ \t]*if\s*\(\s*psLinkPreferredMode\s*==\s*"audio"\s*\)\s*\{\s*$', lines[i])
        ]
        if len(mode_if_rows) == 1:
            # Find the matching closing brace for the old if/else startup branch.
            depth = 0
            end_row = None
            for i in range(mode_if_rows[0], len(lines)):
                # Ignore braces inside Kotlin string literals and line comments.
                code = re.sub(r'"(?:\\.|[^"\\])*"', '""', lines[i])
                code = code.split('//', 1)[0]
                depth += code.count('{') - code.count('}')
                if depth == 0:
                    end_row = i
                    break
                if depth < 0:
                    fail("Malformed saved-mode startup block: unexpected closing brace")
            if end_row is None:
                fail("Malformed saved-mode startup block: matching closing brace not found")
            return ''.join(lines[:marker_row] + lines[end_row + 1:])
        if len(mode_if_rows) > 1:
            fail("Ambiguous saved-mode startup branches in setupPsLinkFeatures()")

        # Compatibility with the earlier unconditional OCR startup marker.
        old_marker_pattern = re.compile(
            r"(?m)^[ \t]*// PSLINK_AUTO_TRANSLATION_PER_SESSION_V1[^\n]*\n"
            r"[ \t]*val psLinkSourceLanguage = [^\n]*\n"
            r"[ \t]*startPsLinkLiveTranslation\(psLinkSourceLanguage\)\n?"
        )
        old_marker_matches = list(old_marker_pattern.finditer(setup))
        if len(old_marker_matches) == 1:
            return old_marker_pattern.sub("", setup, count=1)
        fail("Found the automatic-start marker but could not identify its complete startup block")

    legacy_pattern = re.compile(
        r"(?m)^[ \t]*if\s*\(\s*livePrefs\.getBoolean\(\"enabled\",\s*false\)\s*\)\s*\{\n"
        r"[ \t]*startPsLinkLiveTranslation\([^\n]*\)\n"
        r"[ \t]*\}\n?"
    )
    legacy_matches = list(legacy_pattern.finditer(setup))
    if len(legacy_matches) == 1:
        return legacy_pattern.sub("", setup, count=1)
    if len(legacy_matches) > 1:
        fail(f"Ambiguous legacy OCR startup blocks in setupPsLinkFeatures(): {len(legacy_matches)}")
    # Some regenerated Chiaki overlays already omit the old startup stanza.
    return setup


def ensure_ocr_mode_guard(source: str) -> str:
    """Block every OCR start while the saved gameplay mode is audio.

    Accept both normal multi-line Kotlin bodies and compact `{}` fixture bodies.
    """
    marker = "PSLINK_OCR_GUARD_FOR_AUDIO_MODE_V1"
    signature = re.compile(
        r"(?m)^(?P<indent>[ \t]*)"
        r"(?:(?:private|protected|internal|public)\s+)?"
        r"fun\s+startPsLinkLiveTranslation\s*\(\s*"
        r"language\s*:\s*String(?:\s*=\s*[^,\n)]+)?\s*"
        r"\)\s*(?::\s*[A-Za-z_][A-Za-z0-9_?.<>]*\s*)?\{"
    )
    matches = list(signature.finditer(source))
    if len(matches) != 1:
        fail(
            "Cannot uniquely locate startPsLinkLiveTranslation(language: String) "
            f"to enforce saved audio mode (matches={len(matches)})"
        )

    match = matches[0]
    # Idempotence: do not insert a second guard when the generated Kotlin already has it.
    next_method = re.search(
        r"(?m)^[ \t]*(?:(?:private|protected|internal|public)\s+)?fun\s+[A-Za-z0-9_]+\s*\(",
        source[match.end():],
    )
    function_tail = source[match.end():]
    if next_method:
        function_tail = function_tail[:next_method.start()]
    if marker in function_tail:
        return source

    indent = match.group("indent")
    body_indent = indent + "\t"
    deeper_indent = body_indent + "\t"
    guard_lines = [
        f"{body_indent}// {marker}",
        f'{body_indent}val psLinkSavedMode = getSharedPreferences("pslink_live", MODE_PRIVATE)',
        f'{body_indent}    .getString("translation_mode", "ocr").orEmpty()',
        f'{body_indent}if (psLinkSavedMode == "audio") {{',
        f'{deeper_indent}psLinkTranslator?.stop()',
        f'{deeper_indent}binding.psLinkLiveOcrButton.text = "ترجمة حية"',
        f'{deeper_indent}return',
        f'{body_indent}}}',
    ]
    guard = "\n".join(guard_lines)
    newline = "\r\n" if source[match.end():].startswith("\r\n") else "\n"

    # If the opening brace already has a line ending, insert after that one.
    # Otherwise (including compact `{}` fixtures), create a properly indented body.
    if source[match.end():].startswith("\r\n"):
        insertion_at = match.end() + 2
        insertion = guard + newline + indent
    elif source[match.end():].startswith("\n"):
        insertion_at = match.end() + 1
        insertion = guard + newline + indent
    else:
        insertion_at = match.end()
        insertion = newline + guard + newline + indent

    return source[:insertion_at] + insertion + source[insertion_at:]


def patch_stream_activity(source: str) -> str:
    if MARKER in source:
        required = (
            'getString("translation_mode", "ocr")',
            'applyPsLinkTranslationMode(psLinkSavedTranslationMode)',
            'binding.psLinkTranslationModeButton.setOnClickListener',
            'private fun applyPsLinkTranslationMode(requestedMode: String)',
            'putString("translation_mode", mode)',
        )
        missing = [item for item in required if item not in source]
        if missing:
            fail("Existing translation-mode marker is incomplete: " + ", ".join(missing))
        setup_match = re.search(r"(?m)^(?P<i>[ \t]*)private fun setupPsLinkFeatures\(\)\s*\{\n", source)
        if not setup_match:
            fail("Cannot locate setupPsLinkFeatures() while repairing an existing mode dispatcher")
        next_method = re.search(r"(?m)^[ \t]*private fun [A-Za-z0-9_]+\(", source[setup_match.end():])
        if not next_method:
            fail("Cannot locate the end of setupPsLinkFeatures()")
        setup_end = setup_match.end() + next_method.start()
        setup = source[setup_match.start():setup_end]
        cleaned = _remove_old_bootstrap(setup)
        if "binding.psLinkToolsBar.visibility = android.view.View.VISIBLE" not in cleaned:
            header = re.search(r"(?m)^(?P<i>[ \t]*)private fun setupPsLinkFeatures\(\)\s*\{\n", cleaned)
            if not header:
                fail("Cannot expose the gameplay toolbar in an existing setupPsLinkFeatures()")
            indent = header.group("i") + "\t"
            visible = (
                indent + "// PSLINK_GAMEPLAY_TOOLBAR_VISIBILITY_FIX_V1\n" +
                indent + "binding.psLinkToolsScroll.visibility = android.view.View.VISIBLE\n" +
                indent + "binding.psLinkToolsScroll.bringToFront()\n" +
                indent + "binding.psLinkToolsBar.visibility = android.view.View.VISIBLE\n" +
                indent + "binding.psLinkToolsBar.bringToFront()\n"
            )
            cleaned = cleaned[:header.end()] + visible + cleaned[header.end():]
        return ensure_ocr_mode_guard(source[:setup_match.start()] + cleaned + source[setup_end:])

    for token in (AUDIO_MARKER, "psLinkAudioDialogueTranslator = LiveAudioDialogueTranslator(",
                  "private fun togglePsLinkAudioDialogueTranslation()", "psLinkAudioTranslateButton"):
        if token not in source:
            fail("Audio-dialogue runtime prerequisite missing: " + token)

    setup_match = re.search(r"(?m)^(?P<i>[ \t]*)private fun setupPsLinkFeatures\(\)\s*\{\n", source)
    if not setup_match:
        fail("Cannot locate the actual setupPsLinkFeatures() gameplay bootstrap")
    next_method = re.search(r"(?m)^[ \t]*private fun [A-Za-z0-9_]+\(", source[setup_match.end():])
    if not next_method:
        fail("Cannot locate the end of setupPsLinkFeatures()")
    setup_end = setup_match.end() + next_method.start()
    setup = source[setup_match.start():setup_end]
    setup = _remove_old_bootstrap(setup)

    indent = setup_match.group("i") + "\t"
    close_matches = list(re.finditer(r"(?m)^" + re.escape(indent[:-1]) + r"\}\s*$", setup))
    if not close_matches:
        # Kotlin source convention in this repository uses a tab-indented method close.
        close_matches = list(re.finditer(r"(?m)^\t\}\s*$", setup))
    if not close_matches:
        fail("Cannot locate the closing brace of setupPsLinkFeatures()")
    close = close_matches[-1]
    setup = setup[:close.start()] + selector_code(indent) + setup[close.start():]
    source = source[:setup_match.start()] + setup + source[setup_end:]

    # Selecting/tapping the OCR control also makes OCR the saved default.
    ocr_click = re.compile(r"(?m)^(?P<i>[ \t]*)binding\.psLinkLiveOcrButton\.setOnClickListener \{\n")
    ocr_matches = list(ocr_click.finditer(source))
    if len(ocr_matches) != 1:
        fail(f"Cannot persist OCR selection: expected one OCR click listener, found {len(ocr_matches)}")
    ocr_match = ocr_matches[0]
    oi = ocr_match.group("i")
    ocr_insert = (ocr_match.group(0)
                  + oi + "\t" + 'livePrefs.edit().putString("translation_mode", "ocr").apply()\n'
                  + oi + "\t" + 'binding.psLinkTranslationModeButton.text = "الوضع: OCR"\n')
    source = source[:ocr_match.start()] + ocr_insert + source[ocr_match.end():]
    language_save = 'livePrefs.edit().putString("language", languages[index].code).putBoolean("enabled", true).apply()'
    language_save_new = 'livePrefs.edit().putString("language", languages[index].code).putString("translation_mode", "ocr").putBoolean("enabled", true).apply()'
    source = replace_once(source, language_save, language_save_new, "persist OCR mode when changing source language")

    toggle_match = re.search(r"(?m)^(?P<i>[ \t]*)private fun togglePsLinkAudioDialogueTranslation\(\)\n(?P=i)\{\n", source)
    if not toggle_match:
        fail("Cannot locate togglePsLinkAudioDialogueTranslation()")
    ti = toggle_match.group("i")
    toggle_anchor = toggle_match.group(0)
    toggle_prefix = (
        toggle_anchor
        + ti + "\t" + 'val livePrefs = getSharedPreferences("pslink_live", MODE_PRIVATE)\n'
        + ti + "\t" + 'livePrefs.edit().putString("translation_mode", "audio").putBoolean("enabled", false).apply()\n'
        + ti + "\t" + 'binding.psLinkTranslationModeButton.text = "الوضع: صوت"\n'
    )
    source = source[:toggle_match.start()] + toggle_prefix + source[toggle_match.end():]

    method = dispatcher_method(ti)
    source = replace_once(source, toggle_prefix, method + toggle_prefix, "add the exclusive saved-mode dispatcher")
    source = source.replace(
        "// " + AUDIO_MARKER + "\n",
        "// " + AUDIO_MARKER + "\n// " + MARKER + "\n",
        1,
    )
    if MARKER not in source:
        fail("Failed to mark the saved translation-mode runtime")
    return ensure_ocr_mode_guard(source)


def patch_layout(source: str) -> str:
    mode_id = 'android:id="@+id/psLinkTranslationModeButton"'
    if mode_id in source:
        return source
    audio_id = 'android:id="@+id/psLinkAudioTranslateButton"'
    pos = source.find(audio_id)
    if pos < 0:
        fail("activity_stream.xml does not contain psLinkAudioTranslateButton")
    tag = "<com.google.android.material.button.MaterialButton"
    start = source.rfind(tag, 0, pos)
    if start < 0:
        fail("Cannot locate the MaterialButton element for the audio control")
    self_close = source.find("/>", pos)
    close_tag = "</com.google.android.material.button.MaterialButton>"
    close_end = source.find(close_tag, pos)
    if self_close >= 0 and (close_end < 0 or self_close < close_end):
        end = self_close + 2
    elif close_end >= 0:
        end = close_end + len(close_tag)
    else:
        fail("Cannot locate the end of the audio MaterialButton element")
    button = '''
        <com.google.android.material.button.MaterialButton
            android:id="@+id/psLinkTranslationModeButton"
            android:layout_width="wrap_content"
            android:layout_height="42dp"
            android:minWidth="0dp"
            android:text="الوضع: OCR"
            android:textAllCaps="false"
            android:textSize="10sp"
            app:cornerRadius="10dp" />'''
    return source[:end] + button + source[end:]


def install() -> None:
    if not STREAM.is_file() or not LAYOUT.is_file():
        fail("Chiaki StreamActivity/layout are missing; run scripts/bootstrap.sh first")
    stream_old = STREAM.read_bytes()
    layout_old = LAYOUT.read_bytes()
    try:
        stream = patch_stream_activity(read(STREAM))
        layout = patch_layout(read(LAYOUT))
        if MARKER not in stream or 'android:id="@+id/psLinkTranslationModeButton"' not in layout:
            fail("Translation-mode runtime verification failed before write")
        if stream != STREAM.read_text(encoding="utf-8"):
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = ROOT / ".pslink-backups" / "translation-mode-session-v7" / (STREAM.name + f".before-{stamp}.bak")
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(stream_old)
            write(STREAM, stream)
            print("BACKUP:", backup.relative_to(ROOT))
        if layout != LAYOUT.read_text(encoding="utf-8"):
            stamp = time.strftime("%Y%m%d-%H%M%S")
            backup = ROOT / ".pslink-backups" / "translation-mode-session-v7" / (LAYOUT.name + f".before-{stamp}.bak")
            backup.parent.mkdir(parents=True, exist_ok=True)
            backup.write_bytes(layout_old)
            write(LAYOUT, layout)
            print("BACKUP:", backup.relative_to(ROOT))
    except BaseException:
        write(STREAM, stream_old.decode("utf-8"))
        write(LAYOUT, layout_old.decode("utf-8"))
        raise
    print("TRANSLATION_MODE_RUNTIME_OK: saved OCR/audio choice is connected to setupPsLinkFeatures().")


def check() -> None:
    if not STREAM.is_file() or not LAYOUT.is_file():
        fail("Chiaki runtime is not present")
    stream = read(STREAM)
    layout = read(LAYOUT)
    for token in (MARKER, 'getString("translation_mode", "ocr")',
                  "applyPsLinkTranslationMode(psLinkSavedTranslationMode)",
                  "private fun applyPsLinkTranslationMode(requestedMode: String)",
                  'putString("translation_mode", mode)',
                  "PSLINK_OCR_GUARD_FOR_AUDIO_MODE_V1",
                  "psLinkAudioDialogueTranslator?.offerPcm(data, sampleRate, channels, ptsNs)"):
        if token not in stream:
            fail("Runtime missing: " + token)
    setup_match = re.search(r"(?m)^(?P<i>[ \t]*)private fun setupPsLinkFeatures\(\)\s*\{\n", stream)
    if not setup_match:
        fail("Runtime has no setupPsLinkFeatures() bootstrap")
    next_method = re.search(r"(?m)^[ \t]*private fun [A-Za-z0-9_]+\(", stream[setup_match.end():])
    setup_end = setup_match.end() + next_method.start() if next_method else len(stream)
    setup = stream[setup_match.start():setup_end]
    if AUTO_MARKER in setup or "psLinkPreferredMode" in setup or "psLinkSourceLanguage" in setup:
        fail("Legacy automatic translation startup still exists beside the saved-mode dispatcher")
    if 'android:id="@+id/psLinkTranslationModeButton"' not in layout:
        fail("Runtime layout missing the saved translation-mode selector")
    print("PASS: saved mode is read during gameplay setup and starts one selected engine")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--install", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if args.check:
        check()
    else:
        install()


if __name__ == "__main__":
    main()