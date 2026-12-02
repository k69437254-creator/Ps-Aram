#!/usr/bin/env python3
# PSLINK_PREMIUM_TOUCH_CONTROLS_PACK_V1
# PSLINK_GAMEPLAY_EXPERIENCE_HELPER_V1
# -*- coding: utf-8 -*-
"""Persistent PS Link landscape gameplay + dialogue-caption overlay."""
from __future__ import annotations

import argparse
import os
import re
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET
from pathlib import Path

BRANCH = "feature/platform-completion-pack"
HELPER_VERSION = "PSLINK_GAMEPLAY_EXPERIENCE_V4"
INSTALL_MARKER = "PSLINK_GAMEPLAY_EXPERIENCE_AUTORUN_V1"
RUNTIME_MARKER = "PSLINK_LANDSCAPE_CONTROLS_V1"
ROOT = Path(__file__).resolve().parents[1]
ANDROID_NS = "http://schemas.android.com/apk/res/android"
APP_NS = "http://schemas.android.com/apk/res-auto"
TOOLS_NS = "http://schemas.android.com/tools"
A = "{" + ANDROID_NS + "}"
P = "{" + APP_NS + "}"


def fail(message: str) -> None:
    raise SystemExit(message)


def read(path: Path) -> str:
    if not path.is_file():
        fail(f"الملف المطلوب غير موجود: {path}")
    return path.read_text(encoding="utf-8")


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        fail(f"Anchor mismatch ({label}): expected exactly one match, found {count}")
    return source.replace(old, new, 1)


def git(root: Path, *args: str) -> str:
    p = subprocess.run(["git", *args], cwd=root, text=True, stdout=subprocess.PIPE,
                       stderr=subprocess.PIPE, check=False)
    if p.returncode:
        fail(f"git {' '.join(args)} failed: {p.stderr.strip()}")
    return p.stdout.strip()


def ensure_branch(root: Path) -> None:
    branch = git(root, "branch", "--show-current")
    if branch != BRANCH:
        fail(f"الفرع الحالي {branch!r} وليس {BRANCH!r}. لم يتغير أي ملف.")


def ensure_targets_unmodified(root: Path, paths: list[str]) -> None:
    """Do not overwrite pre-existing user edits in files this installer owns."""
    dirty = []
    for rel in paths:
        p = subprocess.run(["git", "diff", "--quiet", "HEAD", "--", rel], cwd=root, check=False)
        if p.returncode not in (0, 1):
            fail(f"تعذر فحص حالة الملف: {rel}")
        if p.returncode == 1:
            dirty.append(rel)
    if dirty:
        fail("توجد تعديلات محلية سابقة في ملفات سيعدلها هذا التحديث؛ حفاظًا عليها لم أكتب شيئًا:\n  " + "\n  ".join(dirty))


def write_transaction(root: Path, changes: dict[Path, str]) -> list[Path]:
    stamp = time.strftime("%Y%m%d-%H%M%S")
    staged: list[tuple[Path, Path, bytes | None, int]] = []
    backups: list[Path] = []
    written: list[Path] = []
    try:
        for path, content in changes.items():
            new_bytes = content.encode("utf-8")
            old_bytes = path.read_bytes() if path.exists() else None
            if old_bytes == new_bytes:
                continue
            mode = (path.stat().st_mode & 0o777) if path.exists() else 0o644
            if old_bytes is not None:
                rel = path.resolve().relative_to(root.resolve())
                backup = root / ".pslink-backups" / "gameplay-experience" / rel.parent / (path.name + f".before-{stamp}.bak")
                backup.parent.mkdir(parents=True, exist_ok=True)
                if backup.exists():
                    fail(f"مسار النسخة الاحتياطية موجود مسبقًا: {backup}")
                backup.write_bytes(old_bytes)
                os.chmod(backup, mode)
                backups.append(backup)
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".pslink-tmp-", dir=str(path.parent))
            tmp = Path(tmp_name)
            with os.fdopen(fd, "wb") as f:
                f.write(new_bytes)
                f.flush()
                os.fsync(f.fileno())
            os.chmod(tmp, mode)
            staged.append((path, tmp, old_bytes, mode))
        for path, tmp, _old, _mode in staged:
            tmp.replace(path)
            written.append(path)
        return backups
    except BaseException:
        for path, tmp, old_bytes, mode in reversed(staged):
            try:
                tmp.unlink(missing_ok=True)
                if path in written:
                    if old_bytes is None:
                        path.unlink(missing_ok=True)
                    else:
                        restore = path.with_name(path.name + ".pslink-rollback")
                        restore.write_bytes(old_bytes)
                        os.chmod(restore, mode)
                        restore.replace(path)
            except Exception:
                pass
        raise


def snapshot_changes(changes: dict[Path, str]) -> dict[Path, tuple[bytes, int] | None]:
    snapshot: dict[Path, tuple[bytes, int] | None] = {}
    for path in changes:
        snapshot[path] = (path.read_bytes(), path.stat().st_mode & 0o777) if path.exists() else None
    return snapshot


def restore_snapshot(snapshot: dict[Path, tuple[bytes, int] | None]) -> None:
    for path, previous in reversed(list(snapshot.items())):
        try:
            if previous is None:
                path.unlink(missing_ok=True)
                continue
            content, mode = previous
            path.parent.mkdir(parents=True, exist_ok=True)
            fd, name = tempfile.mkstemp(prefix=path.name + ".rollback-", dir=str(path.parent))
            temporary = Path(name)
            with os.fdopen(fd, "wb") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
            os.chmod(temporary, mode)
            temporary.replace(path)
        except Exception as error:
            fail(f"فشل استرجاع النسخة السابقة من {path}: {error}")


def patch_translator(source: str) -> str:
    if "PSLINK_DIALOGUE_CROP_V1" in source:
        return source

    source = replace_once(
        source,
        """    private data class ArabicOcrLine(
        val text: String,
        val left: Float,
        val top: Float,
        val right: Float,
        val bottom: Float
    )
""",
        """    private data class ArabicOcrLine(
        val text: String,
        val left: Float,
        val top: Float,
        val right: Float,
        val bottom: Float
    )

    // PSLINK_DIALOGUE_CROP_V1: crop the lower central dialogue band before OCR.
    private data class DialogueCrop(val bitmap: Bitmap, val left: Int, val top: Int)
""",
        "add dialogue crop metadata",
    )

    source = replace_once(
        source,
        """                            try {
                                if (activeLanguage.script == Script.ARABIC) {
""",
        """                            try {
                                val dialogueCrop = cropDialogueRegion(bitmap)
                                val dialogueBitmap = dialogueCrop.bitmap
                                try {
                                    if (activeLanguage.script == Script.ARABIC) {
""",
        "open dialogue crop scope before OCR",
    )
    source = replace_once(source, "ocrArabic(tessAPI, bitmap)", "ocrArabic(tessAPI, dialogueBitmap)", "run Arabic OCR on cropped dialogue region")
    source = replace_once(
        source,
        "val heightPixels = (line.bottom - line.top) * bitmap.height",
        "val heightPixels = (line.bottom - line.top) * dialogueBitmap.height",
        "measure Arabic OCR line height in crop coordinates",
    )
    source = replace_once(
        source,
        """                                                centerY >= 0.48f &&
                                                    width >= 0.06f &&
                                                    heightPixels >= 8f
""",
        """                                                centerY >= 0.05f && centerY <= 0.98f &&
                                                    width >= 0.025f &&
                                                    heightPixels >= 6f
""",
        "filter Arabic text inside the cropped dialogue band",
    )
    source = replace_once(
        source,
        """                                            .sortedWith(compareBy({ it.top }, { it.left }))
                                            .take(3)
""",
        """                                            .sortedWith(compareBy({ it.top }, { it.left }))
                                            .take(2)
""",
        "limit Arabic dialogue to two lines",
    )
    source = replace_once(
        source,
        """                                                    left = line.left,
                                                    top = line.top,
                                                    right = line.right,
                                                    bottom = line.bottom
""",
        """                                                    left = ((dialogueCrop.left + line.left * dialogueBitmap.width) / bitmap.width).coerceIn(0f, 1f),
                                                    top = ((dialogueCrop.top + line.top * dialogueBitmap.height) / bitmap.height).coerceIn(0f, 1f),
                                                    right = ((dialogueCrop.left + line.right * dialogueBitmap.width) / bitmap.width).coerceIn(0f, 1f),
                                                    bottom = ((dialogueCrop.top + line.bottom * dialogueBitmap.height) / bitmap.height).coerceIn(0f, 1f)
""",
        "map Arabic crop coordinates back to the original stream frame",
    )
    source = replace_once(
        source,
        "InputImage.fromBitmap(bitmap, 0)",
        "InputImage.fromBitmap(dialogueBitmap, 0)",
        "run ML Kit OCR on cropped dialogue region",
    )
    source = replace_once(
        source,
        """                                            if (sourceText.length < 2 || sourceText.length > MAX_OCR_CHARS ||
                                                rect.centerY() < bitmap.height * 0.48f ||
                                                rect.width() < bitmap.width * 0.06f ||
                                                rect.height() < 8
""",
        """                                            if (sourceText.length < 2 || sourceText.length > MAX_OCR_CHARS ||
                                                rect.centerY() < dialogueBitmap.height * 0.05f ||
                                                rect.centerY() > dialogueBitmap.height * 0.98f ||
                                                rect.width() < dialogueBitmap.width * 0.025f ||
                                                rect.height() < 6
""",
        "filter ML Kit detections inside the cropped dialogue band",
    )
    source = replace_once(
        source,
        """                                                left = (rect.left.toFloat() / bitmap.width).coerceIn(0f, 1f),
                                                top = (rect.top.toFloat() / bitmap.height).coerceIn(0f, 1f),
                                                right = (rect.right.toFloat() / bitmap.width).coerceIn(0f, 1f),
                                                bottom = (rect.bottom.toFloat() / bitmap.height).coerceIn(0f, 1f)
""",
        """                                                left = ((dialogueCrop.left + rect.left).toFloat() / bitmap.width).coerceIn(0f, 1f),
                                                top = ((dialogueCrop.top + rect.top).toFloat() / bitmap.height).coerceIn(0f, 1f),
                                                right = ((dialogueCrop.left + rect.right).toFloat() / bitmap.width).coerceIn(0f, 1f),
                                                bottom = ((dialogueCrop.top + rect.bottom).toFloat() / bitmap.height).coerceIn(0f, 1f)
""",
        "map ML Kit crop coordinates back to the original stream frame",
    )
    source = replace_once(
        source,
        """                                        .sortedWith(compareBy<CaptionLine> { it.top }.thenBy { it.left })
                                        .take(3)
""",
        """                                        .sortedWith(compareBy<CaptionLine> { it.top }.thenBy { it.left })
                                        .take(2)
""",
        "limit translated dialogue to two lines",
    )
    source = replace_once(
        source,
        """                            } finally {
                                if (!bitmap.isRecycled) bitmap.recycle()
                            }
""",
        """                                } finally {
                                    if (!dialogueBitmap.isRecycled) dialogueBitmap.recycle()
                                }
                            } finally {
                                if (!bitmap.isRecycled) bitmap.recycle()
                            }
""",
        "release cropped and source bitmaps independently",
    )
    source = replace_once(
        source,
        """    // PSLINK_ARABIC_OCR_V1 — Tesseract-based Arabic OCR
""",
        """    // PSLINK_DIALOGUE_CROP_V1
    private fun cropDialogueRegion(frame: Bitmap): DialogueCrop {
        // Keep the lower-center dialogue area; exclude corner HUD/minimap regions before OCR.
        val left = (frame.width * 0.12f).toInt().coerceIn(0, frame.width - 1)
        val top = (frame.height * 0.62f).toInt().coerceIn(0, frame.height - 1)
        val right = (frame.width * 0.88f).toInt().coerceIn(left + 1, frame.width)
        val bottom = (frame.height * 0.96f).toInt().coerceIn(top + 1, frame.height)
        return DialogueCrop(Bitmap.createBitmap(frame, left, top, right - left, bottom - top), left, top)
    }

    // PSLINK_ARABIC_OCR_V1 — Tesseract-based Arabic OCR
""",
        "install lower-center pre-OCR crop helper",
    )
    return source


def caption_view_source() -> str:
    return r'''// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.Context
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.RectF
import android.graphics.Typeface
import android.text.Layout
import android.text.StaticLayout
import android.text.TextDirectionHeuristics
import android.text.TextPaint
import android.util.AttributeSet
import android.view.View
import kotlin.math.max
import kotlin.math.min

/** PSLINK_CINEMATIC_CAPTION_V1: one discreet Arabic subtitle centered at the bottom of the game image. */
class LiveCaptionOverlayView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {
    private var targetSurface: View? = null
    private var captionText: String = ""
    private val density = resources.displayMetrics.density
    private val scaledDensity = resources.displayMetrics.scaledDensity

    private val backgroundPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(184, 0, 0, 0)
        style = Paint.Style.FILL
    }
    private val textPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        textSize = 20f * scaledDensity
        isSubpixelText = true
        setShadowLayer(1.2f * density, 0f, 1f * density, Color.BLACK)
    }

    fun setCaptions(surface: View, lines: List<LiveGameTranslator.CaptionLine>) {
        targetSurface = surface
        val nextText = lines.asSequence()
            .map { it.translated.trim() }
            .filter { it.isNotEmpty() }
            .take(2)
            .joinToString("\n")

        if (nextText.isEmpty()) {
            captionText = ""
            if (visibility != VISIBLE) return
            animate().cancel()
            animate()
                .alpha(0f)
                .setDuration(190L)
                .withEndAction {
                    if (captionText.isEmpty()) visibility = GONE
                }
                .start()
            return
        }

        captionText = nextText
        if (visibility != VISIBLE) {
            animate().cancel()
            alpha = 0f
            visibility = VISIBLE
        }
        animate().cancel()
        animate().alpha(1f).setDuration(150L).start()
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val surface = targetSurface ?: return
        val text = captionText
        if (text.isEmpty() || surface.width <= 0 || surface.height <= 0 || width <= 0 || height <= 0) return

        val surfaceLocation = IntArray(2)
        val overlayLocation = IntArray(2)
        surface.getLocationOnScreen(surfaceLocation)
        getLocationOnScreen(overlayLocation)
        val surfaceLeft = (surfaceLocation[0] - overlayLocation[0]).toFloat()
        val surfaceTop = (surfaceLocation[1] - overlayLocation[1]).toFloat()
        val surfaceWidth = surface.width.toFloat()
        val surfaceHeight = surface.height.toFloat()

        val horizontalPadding = 18f * density
        val verticalPadding = 8f * density
        val boxWidth = min(surfaceWidth * 0.80f, width.toFloat() - 24f * density).coerceAtLeast(120f * density)
        val contentWidth = (boxWidth - horizontalPadding * 2f).toInt().coerceAtLeast(48)
        textPaint.textSize = 20f * scaledDensity
        val layout = StaticLayout.Builder
            .obtain(text, 0, text.length, textPaint, contentWidth)
            .setAlignment(Layout.Alignment.ALIGN_CENTER)
            .setTextDirection(TextDirectionHeuristics.RTL)
            .setIncludePad(false)
            .setMaxLines(2)
            .setEllipsize(android.text.TextUtils.TruncateAt.END)
            .setLineSpacing(0f, 1.04f)
            .build()

        val preferredHeight = layout.height + verticalPadding * 2f
        val boxHeight = min(preferredHeight, min(82f * density, surfaceHeight * 0.19f))
        val bottomInset = max(10f * density, surfaceHeight * 0.045f)
        val boxBottom = surfaceTop + surfaceHeight - bottomInset
        val boxTop = max(surfaceTop + 8f * density, boxBottom - boxHeight)
        val centerX = surfaceLeft + surfaceWidth / 2f
        val box = RectF(centerX - boxWidth / 2f, boxTop, centerX + boxWidth / 2f, boxBottom)

        val save = canvas.save()
        canvas.clipRect(surfaceLeft, surfaceTop, surfaceLeft + surfaceWidth, surfaceTop + surfaceHeight)
        canvas.drawRoundRect(box, 11f * density, 11f * density, backgroundPaint)
        val textTop = box.centerY() - layout.height / 2f
        canvas.translate(box.left + horizontalPadding, textTop)
        layout.draw(canvas)
        canvas.restoreToCount(save)
    }
}
'''


def patch_control_editor(source: str) -> str:
    if "PSLINK_LANDSCAPE_SAVED_FRAME_CLAMP_V1" not in source:
        old = """                view.layoutParams = lp
            }
            if (prefs.contains(\"alpha_$id\")) {
"""
        new = """                view.layoutParams = lp
                // PSLINK_LANDSCAPE_SAVED_FRAME_CLAMP_V1: preserve custom frames but keep them visible after rotation.
                view.post {
                    val parentView = view.parent as? View ?: return@post
                    if (parentView.width > 0 && parentView.height > 0) {
                        val current = view.layoutParams as? ConstraintLayout.LayoutParams ?: return@post
                        val safeWidth = if (current.width > 0) current.width.coerceAtMost(parentView.width) else current.width
                        val safeHeight = if (current.height > 0) current.height.coerceAtMost(parentView.height) else current.height
                        val maxLeft = (parentView.width - (if (safeWidth > 0) safeWidth else view.width)).coerceAtLeast(0)
                        val maxTop = (parentView.height - (if (safeHeight > 0) safeHeight else view.height)).coerceAtLeast(0)
                        val safeLeft = current.leftMargin.coerceIn(0, maxLeft)
                        val safeTop = current.topMargin.coerceIn(0, maxTop)
                        if (safeWidth != current.width || safeHeight != current.height ||
                            safeLeft != current.leftMargin || safeTop != current.topMargin) {
                            current.width = safeWidth
                            current.height = safeHeight
                            current.leftMargin = safeLeft
                            current.topMargin = safeTop
                            view.layoutParams = current
                        }
                    }
                }
            }
            if (prefs.contains(\"alpha_$id\")) {
"""
        source = replace_once(source, old, new, "clamp saved custom control frames inside the landscape display")

    if "PSLINK_TOUCH_LAYOUT_PRESET_MIGRATION_V2" not in source:
        source = replace_once(
            source,
            "    init { applySavedFrames() }\n",
            "    init { migrateTouchLayoutPreset(); applySavedFrames() }\n",
            "initialize the premium touch layout preset before applying saved geometry",
        )
        migration = """    // PSLINK_TOUCH_LAYOUT_PRESET_MIGRATION_V2: remove obsolete geometry only; keep button remaps.
    private fun migrateTouchLayoutPreset() {
        if (prefs.getInt(\"layout_preset_version\", 0) >= 2) return
        val edit = prefs.edit()
        prefs.all.keys.filter { key ->
            key.startsWith(\"x_\") || key.startsWith(\"y_\") ||
                key.startsWith(\"w_\") || key.startsWith(\"h_\") ||
                key.startsWith(\"alpha_\")
        }.forEach { edit.remove(it) }
        edit.putInt(\"layout_preset_version\", 2).apply()
    }

"""
        source = replace_once(
            source,
            "    private fun applySavedFrames() {\n",
            migration + "    private fun applySavedFrames() {\n",
            "install one-time saved-layout migration while preserving custom button mappings",
        )
    return source

def patch_check_features(source: str) -> str:
    if "PSLINK_GAMEPLAY_EXPERIENCE_CHECKS_V1" not in source:
        addition = r'''

# PSLINK_GAMEPLAY_EXPERIENCE_CHECKS_V1
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'PSLINK_DIALOGUE_CROP_V1'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'InputImage.fromBitmap(dialogueBitmap, 0)'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'ocrArabic(tessAPI, dialogueBitmap)'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt 'PSLINK_CINEMATIC_CAPTION_V1'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt '.setMaxLines(2)'
need mobile/src/main/AndroidManifest.xml 'android:screenOrientation="landscape"'
need scripts/prepare_pslink_gameplay_experience.py 'PSLINK_GAMEPLAY_EXPERIENCE_HELPER_V1'
if [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/fragment_controls.xml" ]]; then
  grep -Fq 'PSLINK_LANDSCAPE_CONTROLS_V1' "$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/fragment_controls.xml"
  grep -Fq 'PSLINK_AUTO_TRANSLATION_PER_SESSION_V1' "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
  grep -Fq 'PSLINK_STICK_BOUNDS_V1' "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/touchcontrols/AnalogStickView.kt"
fi
echo "PS Link landscape gameplay and dialogue-caption checks passed."
'''
        source = source.rstrip() + addition.rstrip() + "\n"

    if "PSLINK_PREMIUM_TOUCH_CONTROLS_CHECKS_V1" not in source:
        addition = r'''

# PSLINK_PREMIUM_TOUCH_CONTROLS_CHECKS_V1
grep -Fq 'PSLINK_TOUCH_LAYOUT_PRESET_MIGRATION_V2' "$ROOT/mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt"
grep -Fq 'PSLINK_PREMIUM_TOUCH_CONTROLS_V1' "$ROOT/scripts/prepare_pslink_gameplay_experience.py"
python3 "$ROOT/tests/test_pslink_touch_controls_design.py"
if [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/fragment_controls.xml" ]]; then
  CHI_CONTROLS="$ROOT/third_party/chiaki-ng/android/app/src/main/res/layout/fragment_controls.xml"
  CHI_BUTTONS="$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/touchcontrols/ButtonView.kt"
  grep -Fq '@drawable/pslink_analog_base' "$CHI_CONTROLS"
  grep -Fq '@drawable/pslink_face_cross_idle' "$CHI_CONTROLS"
  grep -Fq '@drawable/pslink_control_chip' "$CHI_CONTROLS"
  grep -Fq 'PSLINK_BUTTON_VIEW_PRESS_STATE_V1' "$CHI_BUTTONS"
  for drawable in pslink_analog_base pslink_analog_handle pslink_dpad_surface pslink_touchpad_surface pslink_control_chip pslink_face_cross_idle pslink_face_cross_pressed pslink_face_circle_idle pslink_face_circle_pressed pslink_face_square_idle pslink_face_square_pressed pslink_face_triangle_idle pslink_face_triangle_pressed; do
    [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/res/drawable/$drawable.xml" ]] || {
      echo "Missing premium touch-control drawable: $drawable" >&2
      exit 1
    }
  done
fi
echo "PS Link premium DualSense-style touch controls and layout migration checks passed."
'''
        source = source.rstrip() + addition.rstrip() + "\n"
    return source

def patch_check_source(source: str) -> str:
    marker = "scripts/prepare_pslink_gameplay_experience.py"
    if marker in source:
        return source
    anchor = "scripts/prepare_pslink_complete_fix.py scripts/prepare_pslink_live_tv_streaming.py"
    return replace_once(
        source, anchor, anchor + " " + marker,
        "include gameplay experience helper in Python syntax validation",
    )


def patch_manifest(source: str) -> str:
    # Edit the XML tree instead of inserting an attribute into raw text. This
    # prevents malformed tags when the activity uses a self-closing or multiline form.
    try:
        root = ET.fromstring(source)
    except ET.ParseError as error:
        fail(f"AndroidManifest.xml الأصلي غير صالح عند السطر {error.position[0]}، العمود {error.position[1]}: {error}")
    matches = [
        node for node in root.iter("activity")
        if node.get(A + "name") == "com.metallic.chiaki.stream.StreamActivity"
    ]
    if len(matches) != 1:
        fail(f"تعذر تحديد StreamActivity بشكل فريد داخل AndroidManifest.xml (عدد النتائج: {len(matches)})")
    matches[0].set(A + "screenOrientation", "landscape")
    ET.register_namespace("android", ANDROID_NS)
    ET.register_namespace("tools", TOOLS_NS)
    result = ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"
    try:
        ET.fromstring(result)
    except ET.ParseError as error:
        fail(f"توليد AndroidManifest.xml أنتج XML غير صالح عند السطر {error.position[0]}، العمود {error.position[1]}: {error}")
    return result


def patch_bootstrap_hook(source: str) -> str:
    if INSTALL_MARKER in source:
        return source
    anchor = '_pslink_complete_subprocess.run([_pslink_complete_sys.executable, str(_pslink_complete_script)], check=True)'
    if source.count(anchor) != 1:
        fail("لم أجد نقطة الربط الوحيدة بعد complete-fix داخل prepare_pslink_upstream.py")
    addition = f'''\n\n# {INSTALL_MARKER}\n# Apply the landscape controller/caption layout after the upstream and complete-fix overlays.\nimport pathlib as _pslink_gameplay_pathlib\nimport subprocess as _pslink_gameplay_subprocess\nimport sys as _pslink_gameplay_sys\n_pslink_gameplay_script = _pslink_gameplay_pathlib.Path(__file__).resolve().parent / "prepare_pslink_gameplay_experience.py"\nif not _pslink_gameplay_script.is_file():\n    raise SystemExit(f"Missing PS Link gameplay experience overlay: {{_pslink_gameplay_script}}")\n_pslink_gameplay_subprocess.run([_pslink_gameplay_sys.executable, str(_pslink_gameplay_script), "--runtime"], check=True)\n'''
    return source.rstrip() + addition.rstrip() + "\n"


def find_one(root: ET.Element, view_id: str, label: str) -> ET.Element:
    wanted = "@+id/" + view_id
    matches = [el for el in root.iter() if el.get(A + "id") == wanted]
    if len(matches) != 1:
        fail(f"{label}: expected one @{view_id}, found {len(matches)}")
    return matches[0]


def set_view_layout(el: ET.Element, width: str, height: str, constraints: dict[str, str], margins: dict[str, str] | None = None) -> None:
    for key in list(el.attrib):
        if key.startswith(P + "layout_constraint") or key in {
            A + "layout_margin", A + "layout_marginTop", A + "layout_marginBottom",
            A + "layout_marginLeft", A + "layout_marginRight", A + "layout_marginStart", A + "layout_marginEnd",
        }:
            el.attrib.pop(key, None)
    el.set(A + "layout_width", width)
    el.set(A + "layout_height", height)
    for key, value in constraints.items():
        el.set(P + key, value)
    for key, value in (margins or {}).items():
        el.set(A + key, value)


def xml_bytes(root: ET.Element) -> str:
    ET.register_namespace("android", ANDROID_NS)
    ET.register_namespace("app", APP_NS)
    ET.register_namespace("tools", TOOLS_NS)
    return ET.tostring(root, encoding="unicode", xml_declaration=True) + "\n"


def patch_controls_layout(source: str) -> str:
    ET.register_namespace("android", ANDROID_NS)
    ET.register_namespace("app", APP_NS)
    ET.register_namespace("tools", TOOLS_NS)
    root = ET.fromstring(source)

    # PSLINK_PREMIUM_TOUCH_CONTROLS_V1: dedicated left/right play zones with stable hit targets.
    dpad = find_one(root, "dpadView", "controls layout")
    dpad.set(A + "padding", "10dp")
    dpad.set(A + "background", "@drawable/pslink_dpad_surface")
    dpad.set(A + "elevation", "3dp")
    set_view_layout(dpad, "124dp", "124dp", {
        "layout_constraintStart_toStartOf": "parent",
        "layout_constraintTop_toTopOf": "parent",
        "layout_constraintBottom_toBottomOf": "parent",
    }, {"layout_marginStart": "10dp"})

    left_stick = find_one(root, "leftAnalogStickView", "controls layout")
    left_stick.set(P + "drawableBase", "@drawable/pslink_analog_base")
    left_stick.set(P + "drawableHandle", "@drawable/pslink_analog_handle")
    set_view_layout(left_stick, "176dp", "176dp", {
        "layout_constraintStart_toEndOf": "@id/dpadView",
        "layout_constraintBottom_toBottomOf": "parent",
    }, {"layout_marginStart": "10dp", "layout_marginBottom": "10dp"})

    right_stick = find_one(root, "rightAnalogStickView", "controls layout")
    right_stick.set(P + "drawableBase", "@drawable/pslink_analog_base")
    right_stick.set(P + "drawableHandle", "@drawable/pslink_analog_handle")
    set_view_layout(right_stick, "176dp", "176dp", {
        "layout_constraintEnd_toStartOf": "@id/faceButtonsLayout",
        "layout_constraintBottom_toBottomOf": "parent",
    }, {"layout_marginEnd": "10dp", "layout_marginBottom": "10dp"})

    face = find_one(root, "faceButtonsLayout", "controls layout")
    set_view_layout(face, "176dp", "176dp", {
        "layout_constraintEnd_toEndOf": "parent",
        "layout_constraintBottom_toBottomOf": "parent",
    }, {"layout_marginEnd": "10dp", "layout_marginBottom": "10dp"})

    face_specs = {
        "crossButtonView": ("pslink_face_cross_idle", "pslink_face_cross_pressed"),
        "moonButtonView": ("pslink_face_circle_idle", "pslink_face_circle_pressed"),
        "boxButtonView": ("pslink_face_square_idle", "pslink_face_square_pressed"),
        "pyramidButtonView": ("pslink_face_triangle_idle", "pslink_face_triangle_pressed"),
    }
    face_labels = {
        "crossButtonView": "زر X",
        "moonButtonView": "زر الدائرة",
        "boxButtonView": "زر المربع",
        "pyramidButtonView": "زر المثلث",
    }
    for view_id, (idle, pressed) in face_specs.items():
        view = find_one(root, view_id, "face controls")
        view.set(P + "drawableIdle", "@drawable/" + idle)
        view.set(P + "drawablePressed", "@drawable/" + pressed)
        view.set(A + "contentDescription", face_labels[view_id])

    touchpad = find_one(root, "touchpadView", "controls layout")
    touchpad.set(A + "padding", "0dp")
    touchpad.set(A + "background", "@drawable/pslink_touchpad_surface")
    set_view_layout(touchpad, "184dp", "76dp", {
        "layout_constraintStart_toStartOf": "parent",
        "layout_constraintEnd_toEndOf": "parent",
        "layout_constraintTop_toTopOf": "parent",
    }, {"layout_marginTop": "56dp"})

    # Shoulder and system controls use the same tactile chip surface and active-state feedback.
    shoulder_specs = {
        "l2ButtonView": ("64dp", "52dp", {"layout_constraintStart_toStartOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginStart": "10dp", "layout_marginTop": "8dp"}),
        "l1ButtonView": ("58dp", "52dp", {"layout_constraintStart_toStartOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginStart": "82dp", "layout_marginTop": "8dp"}),
        "shareButtonView": ("42dp", "42dp", {"layout_constraintStart_toStartOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginStart": "148dp", "layout_marginTop": "13dp"}),
        "r2ButtonView": ("64dp", "52dp", {"layout_constraintEnd_toEndOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginEnd": "10dp", "layout_marginTop": "8dp"}),
        "r1ButtonView": ("58dp", "52dp", {"layout_constraintEnd_toEndOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginEnd": "82dp", "layout_marginTop": "8dp"}),
        "optionsButtonView": ("42dp", "42dp", {"layout_constraintEnd_toEndOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginEnd": "148dp", "layout_marginTop": "13dp"}),
    }
    for view_id, (width, height, constraints, margins) in shoulder_specs.items():
        view = find_one(root, view_id, "shoulder controls")
        set_view_layout(view, width, height, constraints, margins)
        view.set(A + "background", "@drawable/pslink_control_chip")
        view.set(A + "padding", "7dp")
        view.set(A + "elevation", "4dp")

    for view_id, side in (("l3ButtonView", "start"), ("r3ButtonView", "end")):
        view = find_one(root, view_id, "stick-click controls")
        if side == "start":
            constraints = {
                "layout_constraintStart_toEndOf": "@id/leftAnalogStickView",
                "layout_constraintTop_toTopOf": "parent",
            }
            margins = {"layout_marginStart": "2dp", "layout_marginTop": "178dp"}
        else:
            constraints = {
                "layout_constraintEnd_toStartOf": "@id/rightAnalogStickView",
                "layout_constraintTop_toTopOf": "parent",
            }
            margins = {"layout_marginEnd": "2dp", "layout_marginTop": "178dp"}
        set_view_layout(view, "48dp", "48dp", constraints, margins)
        view.set(A + "background", "@drawable/pslink_control_chip")
        view.set(A + "padding", "7dp")
        view.set(A + "elevation", "3dp")

    ps = find_one(root, "psButtonView", "system controls")
    set_view_layout(ps, "40dp", "40dp", {
        "layout_constraintStart_toStartOf": "parent",
        "layout_constraintEnd_toEndOf": "parent",
        "layout_constraintTop_toTopOf": "parent",
    }, {"layout_marginTop": "8dp"})
    ps.set(A + "background", "@drawable/pslink_control_chip")
    ps.set(A + "padding", "7dp")
    ps.set(A + "elevation", "4dp")
    ps.set(A + "contentDescription", "زر PlayStation")

    body = ET.tostring(root, encoding="unicode")
    return "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<!-- " + RUNTIME_MARKER + " -->\n<!-- PSLINK_PREMIUM_TOUCH_CONTROLS_V1 -->\n" + body + "\n"

def patch_activity_layout(source: str) -> str:
    ET.register_namespace("android", ANDROID_NS)
    ET.register_namespace("app", APP_NS)
    ET.register_namespace("tools", TOOLS_NS)
    root = ET.fromstring(source)
    # PSLINK_OPTIONAL_STREAM_MENU_LAYOUT_V1: The pinned Chiaki layout used by this project may not define psLinkMenuButton.
    # Settings are provided by the PS Link app settings screen; this stream-only
    # menu decoration is optional and must never block the remaining runtime overlay.
    matches = [el for el in root.iter() if el.get(A + "id") == "@+id/psLinkMenuButton"]
    if len(matches) > 1:
        fail(f"stream layout: expected at most one @psLinkMenuButton, found {len(matches)}")
    if len(matches) == 1:
        menu = matches[0]
        menu.set(A + "layout_gravity", "top|end")
        menu.set(A + "layout_margin", "8dp")
        menu.set(A + "contentDescription", "إعدادات PS Link")
    else:
        print("NOTE: pinned Chiaki stream layout has no psLinkMenuButton; skipped optional menu decoration.")
    return xml_bytes(root)


def patch_stream_activity(source: str) -> str:
    """Preserve the newer saved-mode dispatcher; do not reinstall its deleted legacy anchor."""
    mode_session_marker = "PSLINK_TRANSLATION_MODE_SESSION_HELPER_V1"
    auto_marker = "PSLINK_AUTO_TRANSLATION_PER_SESSION_V1"

    # The session helper already owns startup and guarantees one active engine.
    # Its startup call replaces the old livePrefs.getBoolean(...) stanza, so
    # looking for that legacy stanza here would be both incorrect and destructive.
    if mode_session_marker in source:
        required = (
            'getString("translation_mode", "ocr")',
            'applyPsLinkTranslationMode(psLinkSavedTranslationMode)',
            'binding.psLinkTranslationModeButton.setOnClickListener',
            'private fun applyPsLinkTranslationMode(requestedMode: String)',
            'putString("translation_mode", mode)',
            'psLinkAudioDialogueTranslator',
            'binding.psLinkAudioTranslateButton',
        )
        missing = [token for token in required if token not in source]
        if missing:
            fail("Existing translation-mode session helper is incomplete: " + ", ".join(missing))
        setup_match = re.search(
            r"(?m)^(?P<i>[ \t]*)private fun setupPsLinkFeatures\(\)\s*\{\n", source
        )
        if not setup_match:
            fail("Cannot locate setupPsLinkFeatures() while preserving the saved translation mode")
        setup_end_match = re.search(
            r"(?m)^[ \t]*private fun [A-Za-z0-9_]+\(", source[setup_match.end():]
        )
        if not setup_end_match:
            fail("Cannot locate the end of setupPsLinkFeatures()")
        setup_end = setup_match.end() + setup_end_match.start()
        setup = source[setup_match.start():setup_end]
        if "applyPsLinkTranslationMode(psLinkSavedTranslationMode)" not in setup:
            fail("Saved translation mode is not applied from setupPsLinkFeatures()")
        if setup.count("applyPsLinkTranslationMode(psLinkSavedTranslationMode)") != 1:
            fail("Saved translation mode startup is duplicated or ambiguous")

    elif auto_marker in source:
        # Older premium helper versions may already have installed this startup.
        # Validate it rather than adding a second startup path.
        if "startPsLinkLiveTranslation(psLinkSourceLanguage)" not in source:
            fail("Existing automatic translation startup marker is incomplete")
        if "psLinkAudioDialogueTranslator" not in source or "binding.psLinkAudioTranslateButton" not in source:
            fail("Audio translation runtime is not wired beside the existing automatic startup")

    else:
        # Compatibility only for an unconverted legacy stream source. Match the
        # enabled block independent of tabs and of its saved source-language default.
        setup_match = re.search(
            r"(?m)^(?P<i>[ \t]*)private fun setupPsLinkFeatures\(\)\s*\{\n", source
        )
        if not setup_match:
            fail("Cannot locate setupPsLinkFeatures() gameplay bootstrap")
        setup_end_match = re.search(
            r"(?m)^[ \t]*private fun [A-Za-z0-9_]+\(", source[setup_match.end():]
        )
        if not setup_end_match:
            fail("Cannot locate the end of setupPsLinkFeatures()")
        setup_end = setup_match.end() + setup_end_match.start()
        setup = source[setup_match.start():setup_end]
        enabled_matches = list(re.finditer(
            r'(?m)^(?P<i>[ \t]*)if\s*\(\s*livePrefs\.getBoolean\("enabled",\s*false\)\s*\)\s*\{\s*$',
            setup,
        ))
        if len(enabled_matches) != 1:
            fail(
                "Legacy translation startup block not found or ambiguous; "
                "no startup code was guessed. Expected the saved-mode session helper "
                "or exactly one livePrefs enabled block."
            )
        block = enabled_matches[0]
        depth = 0
        end_offset = None
        for line_match in re.finditer(r"[^\n]*(?:\n|$)", setup[block.start():]):
            line = line_match.group(0)
            if not line:
                continue
            code = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
            code = code.split("//", 1)[0]
            depth += code.count("{") - code.count("}")
            if depth == 0:
                end_offset = block.start() + line_match.end()
                break
            if depth < 0:
                fail("Malformed legacy translation startup block")
        if end_offset is None:
            fail("Malformed legacy translation startup block: closing brace not found")
        indent = block.group("i")
        tab = indent + "\t"
        replacement = (
            f'{indent}// {auto_marker} + PSLINK_TRANSLATION_MODE_DEFAULT_V1\n'
            f'{tab}val psLinkSourceLanguage = livePrefs.getString("language", com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH).orEmpty()\n'
            f'{tab}val psLinkPreferredMode = livePrefs.getString("translation_mode", "ocr").orEmpty()\n'
            f'{tab}if (psLinkPreferredMode == "audio") {{\n'
            f'{tab}\tpsLinkAudioDialogueTranslator?.start()\n'
            f'{tab}\tif (binding.psLinkAudioTranslateButton.text.isNullOrEmpty()) binding.psLinkAudioTranslateButton.text = "إيقاف الصوت"\n'
            f'{tab}}} else {{\n'
            f'{tab}\tstartPsLinkLiveTranslation(psLinkSourceLanguage)\n'
            f'{tab}}}\n'
        )
        setup = setup[:block.start()] + replacement + setup[end_offset:]
        source = source[:setup_match.start()] + setup + source[setup_end:]

    # Keep the diagnostic TextView out of the game image. Insert once at the
    # start of setupPsLinkFeatures(), irrespective of the project's indentation.
    if "PSLINK_HIDE_GAMEPLAY_STATUS_LABEL_V1" not in source:
        setup_header = re.search(
            r"(?m)^(?P<i>[ \t]*)private fun setupPsLinkFeatures\(\)\s*\{\n", source
        )
        if not setup_header:
            fail("Cannot locate setupPsLinkFeatures() to hide the diagnostic status label")
        indent = setup_header.group("i") + "\t"
        insertion = (
            setup_header.group(0)
            + indent + "// PSLINK_HIDE_GAMEPLAY_STATUS_LABEL_V1\n"
            + indent + "binding.psLinkCaptionText.isGone = true\n"
        )
        source = source[:setup_header.start()] + insertion + source[setup_header.end():]
    elif "binding.psLinkCaptionText.isGone = true" not in source:
        fail("Gameplay status-label marker exists without its visibility assignment")

    aspect_ratio = re.search(
        r"binding\.aspectRatioLayout\.aspectRatio\s*=\s*"
        r"videoProfile\.width\.toFloat\(\)\s*/\s*videoProfile\.height\.toFloat\(\)",
        source,
    )
    if not aspect_ratio:
        fail("StreamActivity no longer exposes the verified source-video aspect-ratio assignment")
    if "TransformMode.FIT" not in source and "enum class TransformMode" not in source:
        fail("StreamActivity's fit-to-source aspect-ratio mode could not be verified")
    return source

def patch_analog_stick_view(source: str) -> str:
    marker = "PSLINK_STICK_BOUNDS_V1"
    if marker in source:
        return source
    old = """		val center: Vector = this.center ?: position
"""
    new = """		// PSLINK_STICK_BOUNDS_V1: keep the complete base/handle circle inside the hit target.
		val edgeInset = (radius + handleRadius).coerceAtMost(minOf(width, height) / 2f)
		val minX = edgeInset
		val maxX = (width.toFloat() - edgeInset).coerceAtLeast(minX)
		val minY = edgeInset
		val maxY = (height.toFloat() - edgeInset).coerceAtLeast(minY)
		val center: Vector = this.center ?: Vector(
			position.x.coerceIn(minX, maxX),
			position.y.coerceIn(minY, maxY)
		)
"""
    return replace_once(source, old, new, "keep analog stick artwork inside its landscape touch target")


def premium_touch_drawables(chi: Path) -> dict[Path, str]:
    drawable_dir = chi / "res/drawable"
    files: dict[Path, str] = {}

    glyphs = {
        "cross": """<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="72dp" android:height="72dp" android:viewportWidth="72" android:viewportHeight="72">
    <path android:pathData="M21,17 L36,32 L51,17 L55,21 L40,36 L55,51 L51,55 L36,40 L21,55 L17,51 L32,36 L17,21 Z" android:fillColor="#FFB6D8FF"/>
</vector>
""",
        "circle": """<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="72dp" android:height="72dp" android:viewportWidth="72" android:viewportHeight="72">
    <path android:pathData="M36,14 A22,22 0,1 0,36 58 A22,22 0,1 0,36 14 Z" android:fillColor="#00000000" android:strokeColor="#FFFF9AA9" android:strokeWidth="6" />
</vector>
""",
        "square": """<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="72dp" android:height="72dp" android:viewportWidth="72" android:viewportHeight="72">
    <path android:pathData="M25,17 L47,17 Q55,17 55,25 L55,47 Q55,55 47,55 L25,55 Q17,55 17,47 L17,25 Q17,17 25,17 Z" android:fillColor="#00000000" android:strokeColor="#FFE2B8FF" android:strokeWidth="6" android:strokeLineJoin="round"/>
</vector>
""",
        "triangle": """<?xml version="1.0" encoding="utf-8"?>
<vector xmlns:android="http://schemas.android.com/apk/res/android" android:width="72dp" android:height="72dp" android:viewportWidth="72" android:viewportHeight="72">
    <path android:pathData="M36,14 L59,55 L13,55 Z" android:fillColor="#00000000" android:strokeColor="#FF9AF0C0" android:strokeWidth="6" android:strokeLineJoin="round"/>
</vector>
""",
    }
    for name, content in glyphs.items():
        files[drawable_dir / ("pslink_glyph_" + name + ".xml")] = content

    files[drawable_dir / "pslink_analog_base.xml"] = """<?xml version="1.0" encoding="utf-8"?>
<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
    <item><shape android:shape="oval"><gradient android:type="linear" android:angle="270" android:startColor="#D91A2A43" android:endColor="#B80A1424"/><stroke android:width="2dp" android:color="#A66DA9E8"/></shape></item>
    <item android:inset="13dp"><shape android:shape="oval"><solid android:color="#321D3654"/><stroke android:width="1dp" android:color="#558CBDEB"/></shape></item>
</layer-list>
"""
    files[drawable_dir / "pslink_analog_handle.xml"] = """<?xml version="1.0" encoding="utf-8"?>
<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
    <item><shape android:shape="oval"><gradient android:type="linear" android:angle="270" android:startColor="#F0F7FF" android:endColor="#819BBC"/><stroke android:width="2dp" android:color="#F2FFFFFF"/></shape></item>
    <item android:inset="4dp"><shape android:shape="oval"><solid android:color="#3D6388"/><stroke android:width="1dp" android:color="#8CC4E7FF"/></shape></item>
</layer-list>
"""
    files[drawable_dir / "pslink_dpad_surface.xml"] = """<?xml version="1.0" encoding="utf-8"?>
<selector xmlns:android="http://schemas.android.com/apk/res/android">
    <item android:state_selected="true"><shape android:shape="oval"><solid android:color="#C72A4A70"/><stroke android:width="1.5dp" android:color="#D69DCCFF"/></shape></item>
    <item android:state_pressed="true"><shape android:shape="oval"><solid android:color="#E2356EAA"/><stroke android:width="1.5dp" android:color="#F2FFFFFF"/></shape></item>
    <item><shape android:shape="oval"><gradient android:angle="270" android:startColor="#B91C2D46" android:endColor="#A20B1526"/><stroke android:width="1.5dp" android:color="#776F9BCB"/></shape></item>
</selector>
"""
    files[drawable_dir / "pslink_touchpad_surface.xml"] = """<?xml version="1.0" encoding="utf-8"?>
<shape xmlns:android="http://schemas.android.com/apk/res/android" android:shape="rectangle">
    <corners android:radius="22dp"/><gradient android:angle="270" android:startColor="#A92B405F" android:endColor="#87101C30"/><stroke android:width="1dp" android:color="#777DAEDB"/>
</shape>
"""
    files[drawable_dir / "pslink_control_chip.xml"] = """<?xml version="1.0" encoding="utf-8"?>
<selector xmlns:android="http://schemas.android.com/apk/res/android">
    <item android:state_pressed="true"><shape android:shape="rectangle"><corners android:radius="15dp"/><gradient android:angle="270" android:startColor="#F25A9DE8" android:endColor="#E02B5B98"/><stroke android:width="1.5dp" android:color="#EAF5FF"/></shape></item>
    <item android:state_selected="true"><shape android:shape="rectangle"><corners android:radius="15dp"/><solid android:color="#D0446D9B"/><stroke android:width="1.5dp" android:color="#D6B8DFFF"/></shape></item>
    <item><shape android:shape="rectangle"><corners android:radius="15dp"/><gradient android:angle="270" android:startColor="#D92A3D59" android:endColor="#C3132034"/><stroke android:width="1dp" android:color="#8B91B7D5"/></shape></item>
</selector>
"""

    palettes = {
        "cross": ("#E83B77B7", "#C91A467F", "#A6A8D0FF", "#F45696DE", "#E42B66AB"),
        "circle": ("#E84E3349", "#CA2C1D32", "#B2FF9AA9", "#F06B405A", "#E03E283E"),
        "square": ("#E84E3A68", "#CA291F40", "#BFE0B4FF", "#F06F5498", "#E23A2B5C"),
        "triangle": ("#E83B5B4B", "#C9213E32", "#B19AF0C0", "#F05A936C", "#E02F704F"),
    }
    for name, (top, bottom, border, pressed_top, pressed_bottom) in palettes.items():
        idle = f"""<?xml version="1.0" encoding="utf-8"?>
<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
    <item><shape android:shape="oval"><gradient android:angle="270" android:startColor="{top}" android:endColor="{bottom}"/><stroke android:width="1.5dp" android:color="{border}"/></shape></item>
    <item android:drawable="@drawable/pslink_glyph_{name}" android:inset="7dp"/>
</layer-list>
"""
        pressed = f"""<?xml version="1.0" encoding="utf-8"?>
<layer-list xmlns:android="http://schemas.android.com/apk/res/android">
    <item><shape android:shape="oval"><gradient android:angle="270" android:startColor="{pressed_top}" android:endColor="{pressed_bottom}"/><stroke android:width="2dp" android:color="#F4FFFFFF"/></shape></item>
    <item android:drawable="@drawable/pslink_glyph_{name}" android:inset="7dp"/>
</layer-list>
"""
        files[drawable_dir / f"pslink_face_{name}_idle.xml"] = idle
        files[drawable_dir / f"pslink_face_{name}_pressed.xml"] = pressed
    return files


def patch_button_view(source: str) -> str:
    marker = "PSLINK_BUTTON_VIEW_PRESS_STATE_V1"
    if marker in source:
        return source
    source = replace_once(
        source,
        "\t\t\tif(diff)\n\t\t\t{\n",
        "\t\t\tif(diff)\n\t\t\t{\n\t\t\t\t// " + marker + ": drive selector backgrounds from the real controller state.\n\t\t\t\tisPressed = value\n",
        "synchronize ButtonView visual pressed state",
    )
    source = replace_once(
        source,
        "\t\t\tMotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP -> {\n\t\t\t\tbuttonPressed = false\n\t\t\t}\n",
        "\t\t\tMotionEvent.ACTION_UP, MotionEvent.ACTION_POINTER_UP, MotionEvent.ACTION_CANCEL -> {\n\t\t\t\tbuttonPressed = false\n\t\t\t}\n",
        "clear pressed state when a touch gesture is cancelled",
    )
    return source


def apply_runtime(root: Path) -> None:
    chi = root / "third_party/chiaki-ng/android/app/src/main"
    controls_path = chi / "res/layout/fragment_controls.xml"
    activity_layout_path = chi / "res/layout/activity_stream.xml"
    stream_path = chi / "java/com/metallic/chiaki/stream/StreamActivity.kt"
    analog_path = chi / "java/com/metallic/chiaki/touchcontrols/AnalogStickView.kt"
    button_path = chi / "java/com/metallic/chiaki/touchcontrols/ButtonView.kt"
    if not all(path.is_file() for path in (controls_path, activity_layout_path, stream_path, analog_path, button_path)):
        fail("ملفات Chiaki المولّدة غير موجودة؛ شغّل scripts/bootstrap.sh أولًا")

    controls = patch_controls_layout(read(controls_path))
    activity_layout = patch_activity_layout(read(activity_layout_path))
    stream = patch_stream_activity(read(stream_path))
    analog = patch_analog_stick_view(read(analog_path))
    button = patch_button_view(read(button_path))
    drawables = premium_touch_drawables(chi)
    changes = {
        controls_path: controls,
        activity_layout_path: activity_layout,
        stream_path: stream,
        analog_path: analog,
        button_path: button,
        **drawables,
    }
    before = snapshot_changes(changes)
    backups = write_transaction(root, changes)
    try:
        # Parse generated resources again after the write, and assert every required view is present.
        ET.parse(controls_path)
        ET.parse(activity_layout_path)
        persisted_controls = controls_path.read_text(encoding="utf-8")
        if RUNTIME_MARKER not in persisted_controls:
            fail("لم يثبت تخطيط أزرار landscape بعد الكتابة")
        # PSLINK_SESSION_RUNTIME_VALIDATION_V2
        # The current project uses a saved-mode dispatcher. Its marker is different
        # from the older unconditional auto-start marker, but it is the real startup
        # path for both OCR and audio. Validate the dispatcher and its single call
        # from setupPsLinkFeatures() rather than requiring the obsolete marker.
        persisted_stream = stream_path.read_text(encoding="utf-8")
        mode_session_required = (
            "PSLINK_TRANSLATION_MODE_SESSION_HELPER_V1",
            "private fun applyPsLinkTranslationMode(requestedMode: String)",
            'putString("translation_mode", mode)',
            'if (mode == "audio") {',
            "if (!audioEngine.isRunning) audioEngine.start()",
            "startPsLinkLiveTranslation(language)",
        )
        mode_session_ready = all(token in persisted_stream for token in mode_session_required)
        mode_bootstrap_ready = False
        if mode_session_ready:
            setup_match = re.search(
                r"(?m)^[ \t]*private fun setupPsLinkFeatures\(\)\s*\{\n",
                persisted_stream,
            )
            if setup_match:
                next_method = re.search(
                    r"(?m)^[ \t]*private fun [A-Za-z0-9_]+\(",
                    persisted_stream[setup_match.end():],
                )
                if next_method:
                    setup_end = setup_match.end() + next_method.start()
                    setup_source = persisted_stream[setup_match.start():setup_end]
                    mode_bootstrap_ready = (
                        setup_source.count("applyPsLinkTranslationMode(psLinkSavedTranslationMode)") == 1
                    )

        # Backward compatibility for installations that still use the previous
        # marker-based auto-start block.
        legacy_auto_ready = (
            "PSLINK_AUTO_TRANSLATION_PER_SESSION_V1" in persisted_stream
            and "startPsLinkLiveTranslation(psLinkSourceLanguage)" in persisted_stream
            and "psLinkAudioDialogueTranslator?.start()" in persisted_stream
            and "binding.psLinkAudioTranslateButton" in persisted_stream
        )
        if not ((mode_session_ready and mode_bootstrap_ready) or legacy_auto_ready):
            fail(
                "لم يثبت تشغيل وضع الترجمة داخل جلسة اللعب: "
                "موزّع الوضع المحفوظ أو كتلة التشغيل القديمة غير مكتملة"
            )
        if "PSLINK_STICK_BOUNDS_V1" not in analog_path.read_text(encoding="utf-8"):
            fail("لم يثبت منع قصّ رسومات العصي التناظرية")
        if "PSLINK_PREMIUM_TOUCH_CONTROLS_V1" not in persisted_controls:
            fail("لم يثبت تخطيط أزرار التحكم الاحترافي")
        if "PSLINK_BUTTON_VIEW_PRESS_STATE_V1" not in button_path.read_text(encoding="utf-8"):
            fail("لم يثبت تحديث الحالة المرئية عند الضغط على الأزرار")
        for drawable_path in drawables:
            ET.parse(drawable_path)
    except BaseException:
        restore_snapshot(before)
        raise
    print("Applied premium DualSense-style touch controls, bounded analog sticks, Arabic dialogue translation and source-aspect FIT layout.")
    if backups:
        print(f"Runtime backups created: {len(backups)}")


def helper_path_marker(root: Path) -> bool:
    helper = root / "scripts/prepare_pslink_gameplay_experience.py"
    return helper.is_file() and "PSLINK_GAMEPLAY_EXPERIENCE_HELPER_V1" in read(helper) and HELPER_VERSION in read(helper)


def install_project(root: Path) -> None:
    ensure_branch(root)
    owned = [
        "mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt",
        "mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt",
        "mobile/src/main/java/com/metallic/chiaki/touchcontrols/ControlLayoutEditor.kt",
        "mobile/src/main/AndroidManifest.xml",
        "scripts/prepare_pslink_upstream.py",
        "scripts/check-pslink-features.sh",
        "scripts/check-source.sh",
        "scripts/prepare_pslink_gameplay_experience.py",
    ]
    marker_paths = [root / rel for rel in owned]
    already_installed = (
        all(path.is_file() for path in marker_paths)
        and "PSLINK_DIALOGUE_CROP_V1" in read(marker_paths[0])
        and "PSLINK_CINEMATIC_CAPTION_V1" in read(marker_paths[1])
        and "PSLINK_LANDSCAPE_SAVED_FRAME_CLAMP_V1" in read(marker_paths[2])
        and "PSLINK_TOUCH_LAYOUT_PRESET_MIGRATION_V2" in read(marker_paths[2])
        and 'android:screenOrientation="landscape"' in read(marker_paths[3])
        and INSTALL_MARKER in read(marker_paths[4])
        and "PSLINK_GAMEPLAY_EXPERIENCE_CHECKS_V1" in read(marker_paths[5])
        and helper_path_marker(root)
    )
    if already_installed:
        print("Gameplay experience update is already installed; no project source was rewritten.")
        if (root / "third_party/chiaki-ng/CMakeLists.txt").is_file():
            apply_runtime(root)
        return
    ensure_targets_unmodified(root, owned)

    translator_path = root / owned[0]
    caption_path = root / owned[1]
    editor_path = root / owned[2]
    manifest_path = root / owned[3]
    upstream_path = root / owned[4]
    check_features_path = root / owned[5]
    check_source_path = root / owned[6]
    helper_path = root / owned[7]

    if helper_path.exists():
        existing = read(helper_path)
        if "PSLINK_GAMEPLAY_EXPERIENCE_HELPER_V1" not in existing:
            fail(f"يوجد ملف آخر بالاسم نفسه ولم أستبدله: {helper_path}")

    translator = patch_translator(read(translator_path))
    caption = caption_view_source()
    editor = patch_control_editor(read(editor_path))
    manifest = patch_manifest(read(manifest_path))
    upstream = patch_bootstrap_hook(read(upstream_path))
    check_features = patch_check_features(read(check_features_path))
    check_source = patch_check_source(read(check_source_path))

    changes = {
        translator_path: translator,
        caption_path: caption,
        editor_path: editor,
        manifest_path: manifest,
        upstream_path: upstream,
        check_features_path: check_features,
        check_source_path: check_source,
        helper_path: Path(__file__).read_text(encoding="utf-8"),
    }
    # Keep the helper itself marked so an accidental filename collision is rejected above.
    helper_text = changes[helper_path]
    if "PSLINK_GAMEPLAY_EXPERIENCE_HELPER_V1" not in helper_text:
        helper_text = "# PSLINK_GAMEPLAY_EXPERIENCE_HELPER_V1\n" + helper_text
    if HELPER_VERSION not in helper_text:
        helper_text = helper_text.replace("INSTALL_MARKER =", f'HELPER_VERSION = "{HELPER_VERSION}"\nINSTALL_MARKER =', 1)
    changes[helper_path] = helper_text

    # Validate all generated project XML before writing any file.
    ET.fromstring(manifest)
    if 'android:screenOrientation="landscape"' not in manifest:
        fail("تعذر تثبيت اتجاه landscape في Manifest")
    if "PSLINK_DIALOGUE_CROP_V1" not in translator or "InputImage.fromBitmap(dialogueBitmap, 0)" not in translator:
        fail("فشل التحقق من قص منطقة الحوار قبل OCR")
    if "PSLINK_CINEMATIC_CAPTION_V1" not in caption or ".setMaxLines(2)" not in caption:
        fail("فشل التحقق من تصميم الترجمة السينمائي")
    if INSTALL_MARKER not in upstream:
        fail("فشل تثبيت ربط مولّد تجربة اللعب")
    if "PSLINK_GAMEPLAY_EXPERIENCE_CHECKS_V1" not in check_features:
        fail("فشل تثبيت اختبارات تجربة اللعب في بوابة الميزات")
    if "scripts/prepare_pslink_gameplay_experience.py" not in check_source:
        fail("فشل إضافة فحص صياغة مساعد تجربة اللعب")

    before = snapshot_changes(changes)
    backups = write_transaction(root, changes)
    try:
        # Keep syntax/whitespace checks scoped to the files this update owns.
        git(root, "diff", "--check", "--", *owned, "scripts/prepare_pslink_gameplay_experience.py")
        for shell_path in (check_features_path, check_source_path):
            syntax = subprocess.run(["bash", "-n", str(shell_path)], cwd=root, check=False)
            if syntax.returncode != 0:
                fail(f"Bash syntax validation failed: {shell_path.relative_to(root)}")
        ET.parse(manifest_path)
        compile(helper_path.read_text(encoding="utf-8"), str(helper_path), "exec")
    except BaseException:
        restore_snapshot(before)
        raise

    print("PS Link gameplay experience update installed.")
    print("Verified: landscape-only StreamActivity, pre-OCR lower-center crop, Arabic target, two-line fading caption, saved-control clamping, and bootstrap persistence.")
    print("No commit, push, branch switch or unrelated-file changes were performed.")
    print(f"Backups created: {len(backups)}")
    for backup in backups:
        print("  " + str(backup.relative_to(root)))
    if (root / "third_party/chiaki-ng/CMakeLists.txt").is_file():
        print("Pinned Chiaki source is already present; applying generated runtime overlay now.")
        apply_runtime(root)
    else:
        print("Chiaki source is generated by scripts/bootstrap.sh; runtime layout will be patched automatically during the next GitHub Actions build.")


def main() -> None:
    parser = argparse.ArgumentParser()
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--runtime", action="store_true", help="patch generated Chiaki runtime files after bootstrap")
    group.add_argument("--install", action="store_true", help="install persistent project sources and bootstrap hook")
    args = parser.parse_args()
    cwd = Path.cwd().resolve()
    if (cwd / "scripts/prepare_pslink_upstream.py").is_file():
        root = cwd
    elif (ROOT / "scripts/prepare_pslink_upstream.py").is_file():
        root = ROOT.resolve()
    else:
        fail("شغّل السكربت من جذر مستودع PS-Link الذي يحتوي scripts/prepare_pslink_upstream.py")
    ensure_branch(root)
    if args.runtime:
        apply_runtime(root)
    else:
        install_project(root)


if __name__ == "__main__":
    main()
