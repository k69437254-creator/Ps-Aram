#!/usr/bin/env python3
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
HELPER_VERSION = "PSLINK_GAMEPLAY_EXPERIENCE_V2"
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
    if "PSLINK_LANDSCAPE_SAVED_FRAME_CLAMP_V1" in source:
        return source
    old = """                view.layoutParams = lp
            }
            if (prefs.contains(\"alpha_$id\")) {
"""
    new = """                view.layoutParams = lp
                // PSLINK_LANDSCAPE_SAVED_FRAME_CLAMP_V1: preserve saved custom frames but keep them visible after rotation.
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
    return replace_once(source, old, new, "clamp saved custom control frames inside the landscape display")


def patch_check_features(source: str) -> str:
    marker = "PSLINK_GAMEPLAY_EXPERIENCE_CHECKS_V1"
    if marker in source:
        return source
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
    return source.rstrip() + addition.rstrip() + "\n"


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

    # Fixed-size sticks match their 48dp base + 32dp handle radii (160dp total).
    # Side controls are docked low; the center image and lower dialogue band stay clear.
    dpad = find_one(root, "dpadView", "controls layout")
    dpad.set(A + "padding", "10dp")
    set_view_layout(dpad, "124dp", "124dp", {
        "layout_constraintStart_toStartOf": "parent",
        "layout_constraintTop_toTopOf": "parent",
        "layout_constraintBottom_toBottomOf": "parent",
    }, {"layout_marginStart": "8dp"})

    left_stick = find_one(root, "leftAnalogStickView", "controls layout")
    set_view_layout(left_stick, "176dp", "176dp", {
        "layout_constraintStart_toStartOf": "parent",
        "layout_constraintBottom_toBottomOf": "parent",
    }, {"layout_marginStart": "132dp", "layout_marginBottom": "8dp"})

    right_stick = find_one(root, "rightAnalogStickView", "controls layout")
    set_view_layout(right_stick, "176dp", "176dp", {
        "layout_constraintEnd_toEndOf": "parent",
        "layout_constraintBottom_toBottomOf": "parent",
    }, {"layout_marginEnd": "184dp", "layout_marginBottom": "8dp"})

    face = find_one(root, "faceButtonsLayout", "controls layout")
    set_view_layout(face, "176dp", "176dp", {
        "layout_constraintEnd_toEndOf": "parent",
        "layout_constraintBottom_toBottomOf": "parent",
    }, {"layout_marginEnd": "8dp", "layout_marginBottom": "8dp"})

    touchpad = find_one(root, "touchpadView", "controls layout")
    touchpad.set(A + "padding", "0dp")
    set_view_layout(touchpad, "184dp", "92dp", {
        "layout_constraintStart_toStartOf": "parent",
        "layout_constraintEnd_toEndOf": "parent",
        "layout_constraintTop_toTopOf": "parent",
    }, {"layout_marginTop": "56dp"})

    # Shoulder buttons form compact, symmetric upper rows; the settings icon remains above them.
    shoulder_specs = {
        "l2ButtonView": ("64dp", "52dp", {"layout_constraintStart_toStartOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginStart": "8dp", "layout_marginTop": "58dp"}),
        "l1ButtonView": ("58dp", "52dp", {"layout_constraintStart_toStartOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginStart": "78dp", "layout_marginTop": "58dp"}),
        "shareButtonView": ("42dp", "42dp", {"layout_constraintStart_toStartOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginStart": "142dp", "layout_marginTop": "63dp"}),
        "r2ButtonView": ("64dp", "52dp", {"layout_constraintEnd_toEndOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginEnd": "8dp", "layout_marginTop": "58dp"}),
        "r1ButtonView": ("58dp", "52dp", {"layout_constraintEnd_toEndOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginEnd": "78dp", "layout_marginTop": "58dp"}),
        "optionsButtonView": ("42dp", "42dp", {"layout_constraintEnd_toEndOf": "parent", "layout_constraintTop_toTopOf": "parent"}, {"layout_marginEnd": "142dp", "layout_marginTop": "63dp"}),
    }
    for view_id, (w, h, constraints, margins) in shoulder_specs.items():
        view = find_one(root, view_id, "controls layout")
        set_view_layout(view, w, h, constraints, margins)

    for view_id, side in (("l3ButtonView", "start"), ("r3ButtonView", "end")):
        view = find_one(root, view_id, "controls layout")
        if side == "start":
            constraints = {
                "layout_constraintStart_toEndOf": "@id/leftAnalogStickView",
                "layout_constraintTop_toTopOf": "parent",
            }
            margins = {"layout_marginStart": "0dp", "layout_marginTop": "176dp"}
        else:
            constraints = {
                "layout_constraintEnd_toStartOf": "@id/rightAnalogStickView",
                "layout_constraintTop_toTopOf": "parent",
            }
            margins = {"layout_marginEnd": "0dp", "layout_marginTop": "176dp"}
        # Keep L3/R3 in the center gap above the subtitle-safe lower edge.
        set_view_layout(view, "48dp", "48dp", constraints, margins)

    ps = find_one(root, "psButtonView", "controls layout")
    set_view_layout(ps, "40dp", "40dp", {
        "layout_constraintStart_toStartOf": "parent",
        "layout_constraintEnd_toEndOf": "parent",
        "layout_constraintTop_toTopOf": "parent",
    }, {"layout_marginTop": "8dp"})

    body = ET.tostring(root, encoding="unicode")
    return "<?xml version=\"1.0\" encoding=\"utf-8\"?>\n<!-- " + RUNTIME_MARKER + " -->\n" + body + "\n"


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
    if "PSLINK_AUTO_TRANSLATION_PER_SESSION_V1" not in source:
        old = """\t\tif(livePrefs.getBoolean("enabled", false)) {
\t\t\tstartPsLinkLiveTranslation(livePrefs.getString("language", com.google.mlkit.nl.translate.TranslateLanguage.JAPANESE).orEmpty())
\t\t}
"""
        new = """\t\t// PSLINK_AUTO_TRANSLATION_PER_SESSION_V1 + PSLINK_TRANSLATION_MODE_DEFAULT_V1
\t\tval psLinkSourceLanguage = livePrefs.getString("language", com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH).orEmpty()
\t\tval psLinkPreferredMode = getSharedPreferences("pslink_ui_preferences", MODE_PRIVATE)
\t\t\t.getString("translation_mode", "ocr").orEmpty()
\t\tif (psLinkPreferredMode == "audio") {
\t\t\tpsLinkAudioDialogueTranslator?.start()
\t\t\tbinding.psLinkAudioTranslateButton.text = "إيقاف الصوت"
\t\t} else {
\t\t\tstartPsLinkLiveTranslation(psLinkSourceLanguage)
\t\t}
"""
        source = replace_once(source, old, new, "automatically start Arabic translation for every gameplay session")
    # Keep status text out of the game image; the cinematic caption view is the only subtitle UI.
    if "PSLINK_HIDE_GAMEPLAY_STATUS_LABEL_V1" not in source:
        anchor = "\tprivate fun setupPsLinkFeatures()\n\t{\n"
        addition = (
            anchor
            + "\t\t// PSLINK_HIDE_GAMEPLAY_STATUS_LABEL_V1\n"
            + "\t\tbinding.psLinkCaptionText.isGone = true\n"
        )
        source = replace_once(source, anchor, addition, "hide diagnostic status label during gameplay")
    if "binding.aspectRatioLayout.aspectRatio = videoProfile.width.toFloat() / videoProfile.height.toFloat()" not in source:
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


def apply_runtime(root: Path) -> None:
    chi = root / "third_party/chiaki-ng/android/app/src/main"
    controls_path = chi / "res/layout/fragment_controls.xml"
    activity_layout_path = chi / "res/layout/activity_stream.xml"
    stream_path = chi / "java/com/metallic/chiaki/stream/StreamActivity.kt"
    analog_path = chi / "java/com/metallic/chiaki/touchcontrols/AnalogStickView.kt"
    if not controls_path.is_file() or not activity_layout_path.is_file() or not stream_path.is_file() or not analog_path.is_file():
        fail("ملفات Chiaki المولّدة غير موجودة؛ شغّل scripts/bootstrap.sh أولًا")

    controls = patch_controls_layout(read(controls_path))
    activity_layout = patch_activity_layout(read(activity_layout_path))
    stream = patch_stream_activity(read(stream_path))
    analog = patch_analog_stick_view(read(analog_path))
    changes = {
        controls_path: controls,
        activity_layout_path: activity_layout,
        stream_path: stream,
        analog_path: analog,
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
        if "PSLINK_AUTO_TRANSLATION_PER_SESSION_V1" not in stream_path.read_text(encoding="utf-8"):
            fail("لم يثبت التشغيل التلقائي للترجمة داخل جلسة اللعب")
        if "PSLINK_STICK_BOUNDS_V1" not in analog_path.read_text(encoding="utf-8"):
            fail("لم يثبت منع قصّ رسومات العصي التناظرية")
    except BaseException:
        restore_snapshot(before)
        raise
    print("Applied landscape controls, bounded analog sticks, automatic Arabic dialogue translation and source-aspect FIT layout.")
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
