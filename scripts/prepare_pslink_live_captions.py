#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Install PS Link live Arabic caption pipeline repairs, idempotently."""
from __future__ import annotations

import argparse
import re
import shutil
import stat
import sys
import subprocess
import time
from pathlib import Path

MARKER = "PSLINK_LIVE_CAPTION_SCOPE_V1"
MAX_LINES = 8


def fail(message: str) -> None:
    raise SystemExit(f"ERROR: {message}")


def read(root: Path, rel: str) -> str:
    path = root / rel
    if not path.is_file():
        fail(f"Required source file is missing: {rel}")
    return path.read_text(encoding="utf-8")


def write(root: Path, rel: str, content: str, changes: dict[str, str]) -> None:
    old = read(root, rel)
    if old != content:
        changes[rel] = content


def replace_once(src: str, old: str, new: str, label: str) -> str:
    if new in src:
        return src
    count = src.count(old)
    if count != 1:
        fail(f"Anchor mismatch ({label}): expected exactly one occurrence, found {count}")
    return src.replace(old, new, 1)


def patch_translator(src: str) -> str:
    if MARKER in src:
        return src

    src = replace_once(
        src,
        "    enum class Script { LATIN, JAPANESE, CHINESE, KOREAN, ARABIC }\n",
        "    enum class Script { LATIN, JAPANESE, CHINESE, KOREAN, ARABIC }\n"
        "    // PSLINK_LIVE_CAPTION_SCOPE_V1\n"
        "    enum class CaptionScope { DIALOGUE_ONLY, ALL_ON_SCREEN }\n",
        "add caption-scope model",
    )
    src = replace_once(
        src,
        "        private const val MAX_CAPTURE_WIDTH = 960\n",
        "        private const val MAX_CAPTURE_WIDTH = 960\n"
        "        private const val MAX_ALL_TEXT_LINES = 8\n"
        "        private const val MAX_CAPTION_LINE_STATES = 64\n"
        "        private const val CAPTION_LINE_CACHE_TTL_MS = 3_000L\n",
        "add bounded all-text OCR and line-cache limits",
    )
    src = replace_once(
        src,
        "    private var lastTranslation = \"\"\n",
        "    private var lastTranslation = \"\"\n"
        "    private var captionScope = CaptionScope.DIALOGUE_ONLY\n"
        "    private var lastGeometrySignature = \"\"\n"
        "    private data class CaptionLineState(\n"
        "        val stability: StableTextGate = StableTextGate(requiredMatches = 2),\n"
        "        var translated: String? = null,\n"
        "        var lastSeenElapsedMs: Long = 0L\n"
        "    )\n"
        "    private val captionLineStates = LinkedHashMap<String, CaptionLineState>()\n",
        "add per-line caption state cache",
    )
    src = replace_once(
        src,
        "    private val stableTextGate = StableTextGate(requiredMatches = 2)\n",
        "",
        "replace aggregate OCR stability gate with per-line gates",
    )

    # A changed source language or stopped session must discard every per-line gate/cache.
    old_language_reset = '''            lastSource = ""
            lastTranslation = ""
            stableTextGate.reset()
            emptyFrameCount = 0
            consecutiveCaptureFailures = 0
'''
    src = replace_once(
        src,
        old_language_reset,
        '''            resetCaptionCache()
            consecutiveCaptureFailures = 0
''',
        "reset per-line caches on language changes",
    )
    old_stop_reset = '''        lastSource = ""
        lastTranslation = ""
        stableTextGate.reset()
        emptyFrameCount = 0
        consecutiveCaptureFailures = 0
'''
    src = replace_once(
        src,
        old_stop_reset,
        '''        resetCaptionCache()
        consecutiveCaptureFailures = 0
''',
        "reset per-line caches on stop",
    )

    api = r'''
    // PSLINK_LIVE_CAPTION_SCOPE_V1
    fun setCaptionScope(value: String) {
        val next = if (value.equals("all", ignoreCase = true)) {
            CaptionScope.ALL_ON_SCREEN
        } else {
            CaptionScope.DIALOGUE_ONLY
        }
        if (next == captionScope) return
        captionScope = next
        resetCaptionCache()
        val clearPtsNs = System.nanoTime()
        onCaption(emptyList())
        tvClient?.sendCaptions(emptyList(), clearPtsNs, sessionId)
        PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), clearPtsNs)
        onStatus(if (next == CaptionScope.ALL_ON_SCREEN) {
            "نطاق الترجمة: كل النصوص الظاهرة على الشاشة"
        } else {
            "نطاق الترجمة: الحوارات فقط"
        })
    }

    private fun resetCaptionCache() {
        lastSource = ""
        lastTranslation = ""
        lastGeometrySignature = ""
        emptyFrameCount = 0
        captionLineStates.clear()
    }

    private fun clearCaptionOutput(timestampNs: Long) {
        onCaption(emptyList())
        tvClient?.sendCaptions(emptyList(), timestampNs, sessionId)
        PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), timestampNs)
        resetCaptionCache()
    }

    /** Stabilize each OCR line independently so changing HUD counters cannot block dialogue translation. */
    private suspend fun resolveCaptionLines(
        lines: List<CaptionLine>,
        translate: suspend (String) -> String
    ): List<CaptionLine> {
        val now = SystemClock.elapsedRealtime()
        val observedThisFrame = HashSet<String>()
        val output = ArrayList<CaptionLine>(lines.size)
        for (line in lines) {
            val key = line.source.trim().lowercase().replace(Regex("\\s+"), " ")
            if (key.isBlank()) continue
            val state = captionLineStates.getOrPut(key) { CaptionLineState() }
            state.lastSeenElapsedMs = now
            if (state.translated.isNullOrBlank() && observedThisFrame.add(key) &&
                state.stability.offer(key, now) != null) {
                val translated = translate(line.source).trim()
                currentCoroutineContext().ensureActive()
                if (translated.isNotBlank()) state.translated = translated
            }
            state.translated?.takeIf { it.isNotBlank() }?.let { output.add(line.copy(translated = it)) }
        }

        val iterator = captionLineStates.entries.iterator()
        while (iterator.hasNext()) {
            val entry = iterator.next()
            if (now - entry.value.lastSeenElapsedMs > CAPTION_LINE_CACHE_TTL_MS) iterator.remove()
        }
        while (captionLineStates.size > MAX_CAPTION_LINE_STATES) {
            val oldest = captionLineStates.entries.minByOrNull { it.value.lastSeenElapsedMs }?.key ?: break
            captionLineStates.remove(oldest)
        }
        return output
    }

    /** Publish only when Arabic text or its sub-percent position changes. */
    private fun publishCaptionGeometry(lines: List<CaptionLine>, timestampNs: Long) {
        val geometry = lines.joinToString("|") { line ->
            "${line.translated.take(1000)}@${(line.left * 200f).toInt()},${(line.top * 200f).toInt()}," +
                "${(line.right * 200f).toInt()},${(line.bottom * 200f).toInt()}"
        }
        if (geometry == lastGeometrySignature) return
        lastGeometrySignature = geometry
        lastSource = lines.joinToString("|") { it.source }
        lastTranslation = lines.joinToString("\n") { it.translated }
        onCaption(lines)
        tvClient?.sendCaptions(lines, timestampNs, sessionId)
        PhoneReceiverServer.publishCaptionsToReceivers(lines, timestampNs)
    }
'''
    src = replace_once(
        src,
        "    val isEnabled: Boolean get() = enabled\n",
        "    val isEnabled: Boolean get() = enabled\n" + api,
        "install live caption scope and geometry helpers",
    )

    src = replace_once(
        src,
        "        private const val SAMPLE_INTERVAL_MS = 350L\n",
        "        private const val SAMPLE_INTERVAL_MS = 250L\n",
        "increase OCR cadence",
    )

    old_crop = '''    // PSLINK_DIALOGUE_CROP_V1
    private fun cropDialogueRegion(frame: Bitmap): DialogueCrop {
        // Keep the lower-center dialogue area; exclude corner HUD/minimap regions before OCR.
        val left = (frame.width * 0.12f).toInt().coerceIn(0, frame.width - 1)
        val top = (frame.height * 0.62f).toInt().coerceIn(0, frame.height - 1)
        val right = (frame.width * 0.88f).toInt().coerceIn(left + 1, frame.width)
        val bottom = (frame.height * 0.96f).toInt().coerceIn(top + 1, frame.height)
        return DialogueCrop(Bitmap.createBitmap(frame, left, top, right - left, bottom - top), left, top)
    }
'''
    new_crop = '''    // PSLINK_DIALOGUE_CROP_V1 + PSLINK_LIVE_CAPTION_SCOPE_V1
    private fun cropDialogueRegion(frame: Bitmap): DialogueCrop {
        // Dialogue-only avoids corner HUDs; all-on-screen explicitly scans the complete frame.
        val left = if (captionScope == CaptionScope.ALL_ON_SCREEN) 0 else
            (frame.width * 0.12f).toInt().coerceIn(0, frame.width - 1)
        val top = if (captionScope == CaptionScope.ALL_ON_SCREEN) 0 else
            (frame.height * 0.62f).toInt().coerceIn(0, frame.height - 1)
        val right = if (captionScope == CaptionScope.ALL_ON_SCREEN) frame.width else
            (frame.width * 0.88f).toInt().coerceIn(left + 1, frame.width)
        val bottom = if (captionScope == CaptionScope.ALL_ON_SCREEN) frame.height else
            (frame.height * 0.96f).toInt().coerceIn(top + 1, frame.height)
        return DialogueCrop(Bitmap.createBitmap(frame, left, top, right - left, bottom - top), left, top)
    }
'''
    src = replace_once(src, old_crop, new_crop, "make OCR area selectable")

    # Full-screen mode must retain smaller HUD and menu labels; dialogue mode stays conservative.
    src = replace_once(
        src,
        """                                                centerY >= 0.05f && centerY <= 0.98f &&
                                                    width >= 0.025f &&
                                                    heightPixels >= 6f
""",
        """                                                centerY >= (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.005f else 0.05f) &&
                                                    centerY <= (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.995f else 0.98f) &&
                                                    width >= (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.008f else 0.025f) &&
                                                    heightPixels >= (if (captionScope == CaptionScope.ALL_ON_SCREEN) 4f else 6f)
""",
        "lower Arabic OCR size threshold in all-text mode",
    )
    src = replace_once(
        src,
        """                                                rect.centerY() < dialogueBitmap.height * 0.05f ||
                                                rect.centerY() > dialogueBitmap.height * 0.98f ||
                                                rect.width() < dialogueBitmap.width * 0.025f ||
                                                rect.height() < 6
""",
        """                                                rect.centerY() < dialogueBitmap.height * (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.005f else 0.05f) ||
                                                rect.centerY() > dialogueBitmap.height * (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.995f else 0.98f) ||
                                                rect.width() < dialogueBitmap.width * (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.008f else 0.025f) ||
                                                rect.height() < (if (captionScope == CaptionScope.ALL_ON_SCREEN) 4 else 6)
""",
        "lower Latin OCR size threshold in all-text mode",
    )

    # Dialogue mode remains at two lines; all-screen mode is bounded to eight.
    scope_take = ".take(if (captionScope == CaptionScope.DIALOGUE_ONLY) 2 else MAX_ALL_TEXT_LINES)"
    src, arabic_take_count = re.subn(
        r"(?m)^(?P<i>[ \t]*)\.take\(2\)\n(?P=i)\.map \{ line ->",
        lambda match: match.group("i") + scope_take + "\n" + match.group("i") + ".map { line ->",
        src,
        count=1,
    )
    src, translated_take_count = re.subn(
        r"(?m)^(?P<i>[ \t]*)\.take\(2\)\n(?P<n>[ \t]*)val signature = detected\.joinToString",
        lambda match: match.group("i") + scope_take + "\n" + match.group("n") + "val signature = detected.joinToString",
        src,
        count=1,
    )
    if arabic_take_count != 1 or translated_take_count != 1:
        fail("Could not install scope-based OCR line limit in both OCR engines")

    old_ar = '''                                        val signature = detected.joinToString("|") { it.source }
                                        if (detected.isEmpty()) {
                                            stableTextGate.offer("")
                                            emptyFrameCount++
                                            if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                                lastSource = ""
                                                lastTranslation = ""
                                                stableTextGate.reset()
                                                onCaption(emptyList())
                                                tvClient?.sendCaptions(emptyList(), samplePtsNs, sessionId)
                                                PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), samplePtsNs)
                                            }
                                        } else {
                                            emptyFrameCount = 0
                                            if (stableTextGate.offer(signature) != null &&
                                                signature != lastSource) {
                                                lastSource = signature
                                                lastTranslation = detected.joinToString("\\n") { it.translated }
                                                onCaption(detected)
                                                tvClient?.sendCaptions(detected, samplePtsNs, sessionId)
                                                PhoneReceiverServer.publishCaptionsToReceivers(detected, samplePtsNs)
                                            }
                                        }
'''
    new_ar = '''                                        if (detected.isEmpty()) {
                                            emptyFrameCount++
                                            if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                                clearCaptionOutput(samplePtsNs)
                                            }
                                        } else {
                                            emptyFrameCount = 0
                                            val captions = resolveCaptionLines(detected) { original -> original }
                                            publishCaptionGeometry(captions, samplePtsNs)
                                        }
'''
    src = replace_once(src, old_ar, new_ar, "stabilize Arabic OCR lines independently")

    old_tess_clear = '''                                        if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                            lastSource = ""
                                            lastTranslation = ""
                                            onCaption(emptyList())
                                            tvClient?.sendCaptions(emptyList(), samplePtsNs, sessionId)
                                            PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), samplePtsNs)
                                        }
'''
    new_tess_clear = '''                                        if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                            clearCaptionOutput(samplePtsNs)
                                        }
'''
    src = replace_once(src, old_tess_clear, new_tess_clear, "clear stale Arabic captions on OCR initialization failure")

    old_en = '''                                    val signature = detected.joinToString("|") {
                                        "${it.source}@${(it.left * 1000).toInt()},${(it.top * 1000).toInt()},${(it.right * 1000).toInt()},${(it.bottom * 1000).toInt()}"
                                    }
                                    if (detected.isEmpty()) {
                                        stableTextGate.offer("")
                                        emptyFrameCount++
                                        if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                            lastSource = ""
                                            lastTranslation = ""
                                            stableTextGate.reset()
                                            onCaption(emptyList())
                                            tvClient?.sendCaptions(emptyList(), samplePtsNs, sessionId)
                                            PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), samplePtsNs)
                                        }
                                    } else {
                                        emptyFrameCount = 0
                                        if (stableTextGate.offer(signature) != null &&
                                            signature != lastSource) {
                                            val translatedLines = mutableListOf<String>()
                                            for (line in detected) {
                                                val translated = translator.translate(line.source).awaitResult().trim()
                                                currentCoroutineContext().ensureActive()
                                                translatedLines.add(translated)
                                            }
                                            val captions = detected.zip(translatedLines)
                                                .mapNotNull { (line, translated) ->
                                                    if (translated.isBlank()) null else line.copy(translated = translated)
                                                }
                                            lastSource = signature
                                            lastTranslation = captions.joinToString("\\n") { it.translated }
                                            onCaption(captions)
                                            // The TV receives the exact OCR geometry so Arabic covers the
                                            // source dialogue in the streamed game image, not in a text panel.
                                            tvClient?.sendCaptions(captions, samplePtsNs, sessionId)
                                            PhoneReceiverServer.publishCaptionsToReceivers(captions, samplePtsNs)
                                        }
                                    }
'''
    new_en = '''                                    if (detected.isEmpty()) {
                                        emptyFrameCount++
                                        if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                            clearCaptionOutput(samplePtsNs)
                                        }
                                    } else {
                                        emptyFrameCount = 0
                                        val captions = resolveCaptionLines(detected) { original ->
                                            translator.translate(original).awaitResult().trim()
                                        }
                                        publishCaptionGeometry(captions, samplePtsNs)
                                    }
'''
    src = replace_once(src, old_en, new_en, "stabilize and translate each English OCR line independently")

    # pause()/stop() and fatal errors release all per-line state and clear all receivers.
    old_pause = '''    fun pause() {
        val clearPtsNs = System.nanoTime()
        tvClient?.sendCaptions(emptyList(), clearPtsNs, sessionId)
        PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), clearPtsNs)
        loop?.cancel()
        lastSource = ""
        lastTranslation = ""
        emptyFrameCount = 0
        stableTextGate.reset()
        onCaption(emptyList())
    }
'''
    new_pause = '''    fun pause() {
        val clearPtsNs = System.nanoTime()
        tvClient?.sendCaptions(emptyList(), clearPtsNs, sessionId)
        PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), clearPtsNs)
        loop?.cancel()
        resetCaptionCache()
        onCaption(emptyList())
    }
'''
    src = replace_once(src, old_pause, new_pause, "reset all caption caches on pause")
    old_error = '''                        enabled = false
                        stableTextGate.reset()
                        val clearPtsNs = System.nanoTime()
'''
    new_error = '''                        enabled = false
                        resetCaptionCache()
                        val clearPtsNs = System.nanoTime()
'''
    src = replace_once(src, old_error, new_error, "reset all caption caches on OCR failure")
    return src

def phone_caption_view_source() -> str:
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
import android.view.animation.DecelerateInterpolator
import kotlin.math.max
import kotlin.math.min

/** PSLINK_CINEMATIC_CAPTION_V1 + PSLINK_SPATIAL_PHONE_CAPTION_V1: mask source glyphs and draw Arabic in the same region. */
class LiveCaptionOverlayView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {
    private var targetSurface: View? = null
    private var captionLines: List<LiveGameTranslator.CaptionLine> = emptyList()
    private val density = resources.displayMetrics.density
    private val scaledDensity = resources.displayMetrics.scaledDensity

    private val backgroundPaint = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(238, 0, 0, 0)
        style = Paint.Style.FILL
    }
    private val textPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        textSize = 19f * scaledDensity
        isSubpixelText = true
        setShadowLayer(1.0f * density, 0f, 1f * density, Color.BLACK)
    }

    fun setCaptions(surface: View, lines: List<LiveGameTranslator.CaptionLine>) {
        targetSurface = surface
        captionLines = lines.asSequence()
            .filter { it.translated.isNotBlank() }
            .filter { it.left in 0f..1f && it.top in 0f..1f && it.right in 0f..1f && it.bottom in 0f..1f }
            .filter { it.right > it.left && it.bottom > it.top }
            .take(8)
            .toList()
        if (captionLines.isEmpty()) {
            if (visibility == VISIBLE) {
                animate().cancel()
                animate().alpha(0f).setDuration(100L).withEndAction {
                    if (captionLines.isEmpty()) visibility = GONE
                }.start()
            }
            return
        }
        animate().cancel()
        if (visibility != VISIBLE) {
            alpha = 0f
            visibility = VISIBLE
        }
        animate().alpha(1f).setDuration(90L).setInterpolator(DecelerateInterpolator()).start()
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        val surface = targetSurface ?: return
        if (captionLines.isEmpty() || surface.width <= 0 || surface.height <= 0 || width <= 0 || height <= 0) return

        val surfaceLocation = IntArray(2)
        val overlayLocation = IntArray(2)
        surface.getLocationOnScreen(surfaceLocation)
        getLocationOnScreen(overlayLocation)
        val surfaceLeft = (surfaceLocation[0] - overlayLocation[0]).toFloat()
        val surfaceTop = (surfaceLocation[1] - overlayLocation[1]).toFloat()
        val surfaceWidth = surface.width.toFloat()
        val surfaceHeight = surface.height.toFloat()
        val save = canvas.save()
        canvas.clipRect(surfaceLeft, surfaceTop, surfaceLeft + surfaceWidth, surfaceTop + surfaceHeight)

        captionLines.forEach { line ->
            val sourceLeft = surfaceLeft + line.left * surfaceWidth
            val sourceTop = surfaceTop + line.top * surfaceHeight
            val sourceRight = surfaceLeft + line.right * surfaceWidth
            val sourceBottom = surfaceTop + line.bottom * surfaceHeight
            val sourceWidth = max(1f, sourceRight - sourceLeft)
            val sourceHeight = max(1f, sourceBottom - sourceTop)
            val maxBoxWidth = min(surfaceWidth * 0.94f, width.toFloat() - 12f * density).coerceAtLeast(64f * density)
            val horizontalPadding = 10f * density
            val verticalPadding = 6f * density
            textPaint.textSize = min(20f * scaledDensity, max(15f * scaledDensity, sourceHeight * 0.72f))
            val desiredWidth = textPaint.measureText(line.translated) + horizontalPadding * 2f
            val boxWidth = min(maxBoxWidth, max(sourceWidth + horizontalPadding * 2f, min(desiredWidth, maxBoxWidth)))
            val contentWidth = (boxWidth - horizontalPadding * 2f).toInt().coerceAtLeast(48)
            var layout = StaticLayout.Builder
                .obtain(line.translated, 0, line.translated.length, textPaint, contentWidth)
                .setAlignment(Layout.Alignment.ALIGN_CENTER)
                .setTextDirection(TextDirectionHeuristics.RTL)
                .setIncludePad(false)
                .setMaxLines(2)
                .setEllipsize(android.text.TextUtils.TruncateAt.END)
                .setLineSpacing(0f, 1.04f)
                .build()
            val maxBoxHeight = min(104f * density, surfaceHeight * 0.22f).coerceAtLeast(42f * density)
            val boxHeight = min(maxBoxHeight, maxOf(sourceHeight + verticalPadding * 2f, layout.height + verticalPadding * 2f, 42f * density))
            if (layout.height + verticalPadding * 2f > maxBoxHeight) {
                textPaint.textSize = max(13f * scaledDensity, textPaint.textSize * 0.82f)
                layout = StaticLayout.Builder
                    .obtain(line.translated, 0, line.translated.length, textPaint, contentWidth)
                    .setAlignment(Layout.Alignment.ALIGN_CENTER)
                    .setTextDirection(TextDirectionHeuristics.RTL)
                    .setIncludePad(false)
                    .setMaxLines(2)
                    .setEllipsize(android.text.TextUtils.TruncateAt.END)
                    .setLineSpacing(0f, 1.02f)
                    .build()
            }
            val centerX = (sourceLeft + sourceRight) / 2f
            val centerY = (sourceTop + sourceBottom) / 2f
            val left = (centerX - boxWidth / 2f).coerceIn(surfaceLeft + 3f * density, surfaceLeft + surfaceWidth - boxWidth - 3f * density)
            val top = (centerY - boxHeight / 2f).coerceIn(surfaceTop + 3f * density, surfaceTop + surfaceHeight - boxHeight - 3f * density)
            val box = RectF(left, top, left + boxWidth, top + boxHeight)
            canvas.drawRoundRect(box, 8f * density, 8f * density, backgroundPaint)
            canvas.save()
            canvas.translate(box.left + horizontalPadding, box.centerY() - layout.height / 2f)
            layout.draw(canvas)
            canvas.restore()
        }
        canvas.restoreToCount(save)
    }
}
'''


def tv_caption_view_source(package: str) -> str:
    return f'''// SPDX-License-Identifier: AGPL-3.0-only
package {package}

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

/** PSLINK_SPATIAL_TV_CAPTION_V1: replace source text in its detected on-video region. */
class TvCaptionOverlayView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {{
    private var lines: List<TvCaptionLine> = emptyList()
    private val density = resources.displayMetrics.density
    private val background = Paint(Paint.ANTI_ALIAS_FLAG).apply {{
        color = Color.BLACK
        alpha = 238
        style = Paint.Style.FILL
    }}
    private val text = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {{
        color = Color.WHITE
        typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
        textSize = 25f * density
        isSubpixelText = true
        setShadowLayer(1f * density, 0f, 1f * density, Color.BLACK)
    }}

    fun setCaptions(next: List<TvCaptionLine>) {{
        lines = next.filter {{ it.text.isNotBlank() && it.left in 0f..1f && it.top in 0f..1f &&
            it.right in 0f..1f && it.bottom in 0f..1f && it.right > it.left && it.bottom > it.top }}.take(8)
        visibility = if (lines.isEmpty()) INVISIBLE else VISIBLE
        invalidate()
    }}

    override fun onDraw(canvas: Canvas) {{
        super.onDraw(canvas)
        if (width <= 0 || height <= 0) return
        val maxBoxWidth = (width * 0.94f).coerceAtLeast(64f * density)
        val maxBoxHeight = min(height * 0.22f, 112f * density).coerceAtLeast(42f * density)
        lines.forEach {{ line ->
            val sourceLeft = line.left * width
            val sourceTop = line.top * height
            val sourceRight = line.right * width
            val sourceBottom = line.bottom * height
            val sourceWidth = max(1f, sourceRight - sourceLeft)
            val sourceHeight = max(1f, sourceBottom - sourceTop)
            val paddingX = 12f * density
            val paddingY = 7f * density
            text.textSize = min(28f * density, max(16f * density, sourceHeight * 0.68f))
            val desired = text.measureText(line.text) + paddingX * 2f
            val boxWidth = min(maxBoxWidth, max(sourceWidth + paddingX * 2f, min(desired, maxBoxWidth)))
            val contentWidth = (boxWidth - paddingX * 2f).toInt().coerceAtLeast(48)
            var layout = StaticLayout.Builder
                .obtain(line.text, 0, line.text.length, text, contentWidth)
                .setAlignment(Layout.Alignment.ALIGN_CENTER)
                .setTextDirection(TextDirectionHeuristics.RTL)
                .setIncludePad(false)
                .setMaxLines(2)
                .setEllipsize(android.text.TextUtils.TruncateAt.END)
                .setLineSpacing(0f, 1.03f)
                .build()
            var boxHeight = min(maxBoxHeight, maxOf(sourceHeight + paddingY * 2f, layout.height + paddingY * 2f, 44f * density))
            if (layout.height + paddingY * 2f > maxBoxHeight) {{
                text.textSize = max(14f * density, text.textSize * 0.82f)
                layout = StaticLayout.Builder
                    .obtain(line.text, 0, line.text.length, text, contentWidth)
                    .setAlignment(Layout.Alignment.ALIGN_CENTER)
                    .setTextDirection(TextDirectionHeuristics.RTL)
                    .setIncludePad(false)
                    .setMaxLines(2)
                    .setEllipsize(android.text.TextUtils.TruncateAt.END)
                    .build()
                boxHeight = min(maxBoxHeight, maxOf(sourceHeight + paddingY * 2f, layout.height + paddingY * 2f, 44f * density))
            }}
            val centerX = (sourceLeft + sourceRight) / 2f
            val centerY = (sourceTop + sourceBottom) / 2f
            val left = (centerX - boxWidth / 2f).coerceIn(3f * density, width - boxWidth - 3f * density)
            val top = (centerY - boxHeight / 2f).coerceIn(3f * density, height - boxHeight - 3f * density)
            val box = RectF(left, top, left + boxWidth, top + boxHeight)
            canvas.drawRoundRect(box, 9f * density, 9f * density, background)
            canvas.save()
            canvas.translate(box.left + paddingX, box.centerY() - layout.height / 2f)
            layout.draw(canvas)
            canvas.restore()
        }}
    }}
}}
'''


def patch_protocol_caps(src: str, label: str) -> str:
    # Keep the cap consistent across all receivers; the limit is deliberately bounded.
    replacements = [
        ("lines.take(3)", f"lines.take({MAX_LINES})"),
        ("lines.take(3).forEach", f"lines.take({MAX_LINES}).forEach"),
        ("val boundedLines = lines.take(3)", f"val boundedLines = lines.take({MAX_LINES})"),
        ("ArrayList<TvCaptionLine>(3)", f"ArrayList<TvCaptionLine>({MAX_LINES})"),
        ("minOf(array.length(), 3)", f"minOf(array.length(), {MAX_LINES})"),
        ("lines = next.take(3)", f"lines = next.take({MAX_LINES})"),
    ]
    for old, new in replacements:
        if old in src:
            src = src.replace(old, new)
    # The result must contain at least one matching known cap change for the relevant source.
    if label == "tv-server" and f"minOf(array.length(), {MAX_LINES})" not in src:
        fail("TV subtitle server caption limit anchor not found")
    if label == "tv-view" and f"take({MAX_LINES})" not in src:
        fail("TV caption overlay line limit anchor not found")
    if label == "phone-client" and f"lines.take({MAX_LINES})" not in src:
        fail("Phone TV client caption limit anchor not found")
    if label == "phone-server" and f"lines.take({MAX_LINES})" not in src:
        fail("Phone receiver server caption limit anchor not found")
    return src


def patch_spatial_js(src: str) -> str:
    if "PSLINK_SPATIAL_CAPTION_FIT_V1" in src:
        return src
    helper = '''
  // PSLINK_SPATIAL_CAPTION_FIT_V1: expand around source glyphs so Arabic is readable without drifting away.
  function fitCaptionBox(mapped, rect, baseFontSize) {
    if (!mapped || !rect || rect.width <= 0 || rect.height <= 0) return null;
    var fontSize = clamp(baseFontSize || 24, 14, 36);
    var maxWidth = Math.max(24, rect.width * 0.92);
    var maxHeight = Math.max(32, rect.height * 0.22);
    var desiredWidth = String(mapped.text || "").length * fontSize * 0.56 + 26;
    var width = clamp(Math.max(mapped.width + 18, desiredWidth), Math.min(112, maxWidth), maxWidth);
    var estimatedLines = clamp(Math.ceil(desiredWidth / Math.max(1, width - 20)), 1, 3);
    var height = clamp(Math.max(mapped.height + 14, fontSize * 1.28 * estimatedLines + 14),
      Math.min(42, maxHeight), maxHeight);
    var centerX = mapped.left + mapped.width / 2;
    var centerY = mapped.top + mapped.height / 2;
    var minLeft = rect.left + 3;
    var maxLeft = rect.left + rect.width - width - 3;
    var minTop = rect.top + 3;
    var maxTop = rect.top + rect.height - height - 3;
    return {
      left: clamp(centerX - width / 2, minLeft, Math.max(minLeft, maxLeft)),
      top: clamp(centerY - height / 2, minTop, Math.max(minTop, maxTop)),
      width: width,
      height: height,
      fontSize: fontSize
    };
  }

'''
    src = replace_once(src, "  function clear() {\n", helper + "  function clear() {\n", "add adaptive caption box layout")
    src = replace_once(src, "message.lines.slice(0, 3)", f"message.lines.slice(0, {MAX_LINES})", "increase spatial caption bound")
    old = '''      var mapped = mapLine(line, rect);
      if (!mapped) return;

      var item = document.createElement("div");
'''
    new = '''      var mapped = mapLine(line, rect);
      if (!mapped) return;
      var fitted = fitCaptionBox(mapped, rect, clamp(rect.width * 0.020, 16, 36));
      if (!fitted) return;

      var item = document.createElement("div");
'''
    src = replace_once(src, old, new, "apply adaptive caption box geometry")
    for old, new in [
        ("item.style.left = mapped.left + \"px\";", "item.style.left = fitted.left + \"px\";"),
        ("item.style.top = mapped.top + \"px\";", "item.style.top = fitted.top + \"px\";"),
        ("item.style.width = Math.max(24, mapped.width) + \"px\";", "item.style.width = fitted.width + \"px\";"),
        ("item.style.height = Math.max(20, mapped.height) + \"px\";", "item.style.height = fitted.height + \"px\";"),
        ("item.style.fontSize = \"clamp(16px, 2.2vw, 36px)\";", "item.style.fontSize = fitted.fontSize + \"px\";"),
    ]:
        src = replace_once(src, old, new, "use fitted caption geometry")
    src = replace_once(src, "      item.style.lineHeight = \"1.25\";\n", "      item.style.lineHeight = \"1.22\";\n      item.style.overflowWrap = \"anywhere\";\n", "prevent long Arabic caption overflow")
    src = replace_once(src, "    mapLine: mapLine\n", "    mapLine: mapLine,\n    fitCaptionBox: fitCaptionBox\n", "export adaptive caption layout for tests")
    return src


def patch_web_app(src: str) -> str:
    src = src.replace("lines.slice(0, 3)", f"lines.slice(0, {MAX_LINES})")
    return src


def patch_stream_activity(src: str) -> str:
    marker = "PSLINK_CAPTION_SCOPE_PICKER_V1"
    if marker in src:
        return src

    scope_setup = (
        '\t\t// PSLINK_LIVE_CAPTION_SCOPE_V1\n'
        '\t\tpsLinkTranslator?.setCaptionScope('
        'getSharedPreferences("pslink_live", MODE_PRIVATE)'
        '.getString("scope", "dialogue").orEmpty())\n'
    )
    # The audio/OCR mode dispatcher may wrap the old direct start() call. Restore
    # the saved scope when the OCR start method is entered, which covers both
    # automatic and manual starts and survives the mode-dispatch wrapper.
    function_anchor = (
        "\tprivate fun startPsLinkLiveTranslation(language: String)\n"
        "\t{\n"
    )
    if src.count(function_anchor) == 1:
        src = replace_once(
            src, function_anchor, function_anchor + scope_setup,
            "restore caption scope on automatic/manual start"
        )
    else:
        start_pattern = re.compile(r"(?m)^(?P<indent>[ \t]*)psLinkTranslator\?\.start\([^\n]*\)\n")
        matches = list(start_pattern.finditer(src))
        if len(matches) != 1:
            fail(
                "Cannot locate a unique OCR start method for caption scope restoration "
                f"(method={src.count(function_anchor)}, direct_start={len(matches)})"
            )
        match = matches[0]
        indent = match.group("indent")
        addition = (
            indent + "// PSLINK_LIVE_CAPTION_SCOPE_V1\n"
            + indent + "psLinkTranslator?.setCaptionScope("
            + 'getSharedPreferences("pslink_live", MODE_PRIVATE)'
            + '.getString("scope", "dialogue").orEmpty())\n'
        )
        src = src[:match.start()] + addition + src[match.start():]

    click_anchor = (
        '\t\tbinding.psLinkControlsButton.setOnClickListener '
        '{ togglePsLinkControlEditor() }\n'
    )
    click_addition = click_anchor + (
        "\t\tbinding.psLinkControlsButton.setOnLongClickListener {\n"
        "\t\t\tshowPsLinkCaptionScopePicker()\n"
        "\t\t\ttrue\n"
        "\t\t}\n"
    )
    src = replace_once(
        src, click_anchor, click_addition,
        "wire caption scope picker to controls button"
    )

    method = r"""
    // PSLINK_CAPTION_SCOPE_PICKER_V1
    private fun showPsLinkCaptionScopePicker() {
        val prefs = getSharedPreferences("pslink_live", MODE_PRIVATE)
        val current = prefs.getString("scope", "dialogue").orEmpty()
        val choices = arrayOf(
            "الحوارات فقط (موصى به)",
            "كل النصوص الظاهرة على الشاشة"
        )
        val selected = if (current == "all") 1 else 0

        AlertDialog.Builder(this)
            .setTitle("نطاق الترجمة العربية")
            .setSingleChoiceItems(choices, selected) { dialog, index ->
                val scope = if (index == 1) "all" else "dialogue"
                prefs.edit().putString("scope", scope).apply()
                psLinkTranslator?.setCaptionScope(scope)
                dialog.dismiss()
                Toast.makeText(
                    this,
                    if (scope == "all")
                        "ستُترجم النصوص الظاهرة كلها"
                    else
                        "ستُترجم الحوارات فقط",
                    Toast.LENGTH_SHORT
                ).show()
            }
            .setNegativeButton("إغلاق", null)
            .show()
    }

"""
    src = replace_once(
        src,
        "\tprivate fun stateChanged(state: StreamState)\n",
        method + "\tprivate fun stateChanged(state: StreamState)\n",
        "install caption scope picker"
    )
    return src


def patch_live_tv_helper(src: str) -> str:
    # Permit the 250ms cadence without having the older bootstrap overlay reset it to 350ms.
    if "1_150|650|350|250" not in src:
        src = replace_once(src, 'r"(?P<value>1_150|650|350)L$"',
                           'r"(?P<value>1_150|650|350|250)L$"', "allow 250ms OCR cadence")
    if 'if interval_match.group("value") != "250":' not in src:
        src = replace_once(src, 'if interval_match.group("value") != "350":',
                           'if interval_match.group("value") != "250":', "normalize live OCR cadence")
    if 'f"{interval_indent}private const val SAMPLE_INTERVAL_MS = 250L"' not in src:
        src = replace_once(src, 'f"{interval_indent}private const val SAMPLE_INTERVAL_MS = 350L"',
                           'f"{interval_indent}private const val SAMPLE_INTERVAL_MS = 250L"', "persist 250ms OCR cadence")
    if 'r"(?m)^(?P<indent>[ \\t]*)private const val SAMPLE_INTERVAL_MS = 250L$"' not in src:
        src = replace_once(src, 'r"(?m)^(?P<indent>[ \\t]*)private const val SAMPLE_INTERVAL_MS = 350L$"',
                           'r"(?m)^(?P<indent>[ \\t]*)private const val SAMPLE_INTERVAL_MS = 250L$"', "locate 250ms OCR cadence")

    # The live translator's scope/cache clear path supersedes the older regex-based rewrite.
    clear_anchor = "def ensure_caption_clear_paths(src: str) -> str:\n"
    clear_guard = '''def ensure_caption_clear_paths(src: str) -> str:
    if "PSLINK_LIVE_CAPTION_SCOPE_V1" in src:
        required = (
            "resetCaptionCache()",
            "private fun clearCaptionOutput(timestampNs: Long)",
            "tvClient?.sendCaptions(emptyList(), timestampNs, sessionId)",
            "PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), timestampNs)",
            "clearCaptionOutput(samplePtsNs)",
        )
        if not all(token in src for token in required):
            raise SystemExit("Live caption scope clear-path contract is incomplete")
        return src
'''
    if '"PSLINK_LIVE_CAPTION_SCOPE_V1" in src' not in src:
        src = replace_once(src, clear_anchor, clear_guard, "preserve scope-aware caption clear paths")

    geometry_anchor = "def ensure_caption_geometry_signature(src: str) -> str:\n"
    geometry_guard = '''def ensure_caption_geometry_signature(src: str) -> str:
    if "PSLINK_LIVE_CAPTION_SCOPE_V1" in src and "resolveCaptionLines(detected)" in src and "publishCaptionGeometry" in src:
        return src
'''
    if 'if "resolveCaptionLines(detected)" in src' not in src:
        src = replace_once(src, geometry_anchor, geometry_guard, "preserve text-only stable signature")

    # Current spatial-caption translator already publishes through its geometry helper.
    if 'if \"PSLINK_LIVE_CAPTION_SCOPE_V1\" not in src and not re.search' not in src:
        src = replace_once(
            src,
            '    if not re.search(\n        r"tvClient\\?\\.sendCaptions\\(captions,\\s*samplePtsNs(?:,\\s*sessionId)?\\)",\n        src,\n    ):',
            '    if "PSLINK_LIVE_CAPTION_SCOPE_V1" not in src and not re.search(\n        r"tvClient\\?\\.sendCaptions\\(captions,\\s*samplePtsNs(?:,\\s*sessionId)?\\)",\n        src,\n    ):',
            "preserve spatial publisher during future bootstrap",
        )

    # Accept the new source-aligned phone view; do not downgrade it to the legacy full-width caption bar.
    old = "    cinematic_phone_overlay_is_current = all(\n        marker in src for marker in cinematic_phone_overlay_markers\n    )"
    new = "    cinematic_phone_overlay_is_current = (\n        \"PSLINK_SPATIAL_PHONE_CAPTION_V1\" in src or all(\n            marker in src for marker in cinematic_phone_overlay_markers\n        )\n    )"
    if new not in src:
        src = replace_once(src, old, new, "preserve spatial phone caption overlay")
    return src


def patch_upstream_hook(src: str) -> str:
    marker = "PSLINK_LIVE_CAPTIONS_AUTORUN_V1"
    if marker in src:
        return src
    return src.rstrip() + r'''

# PSLINK_LIVE_CAPTIONS_AUTORUN_V1
# Reapply the live caption pipeline and settings menu after all pinned Chiaki overlays.
import pathlib as _pslink_live_captions_pathlib
import subprocess as _pslink_live_captions_subprocess
import sys as _pslink_live_captions_sys
_pslink_live_captions_script = _pslink_live_captions_pathlib.Path(__file__).resolve().parent / "prepare_pslink_live_captions.py"
if not _pslink_live_captions_script.is_file():
    raise SystemExit(f"Missing PS Link live captions overlay: {_pslink_live_captions_script}")
_pslink_live_captions_subprocess.run([_pslink_live_captions_sys.executable, str(_pslink_live_captions_script), "--from-bootstrap"], check=True)
'''.rstrip() + "\n"


def patch_shell_checks(src: str) -> str:
    src = src.replace(
        "need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'stableTextGate.offer(signature)'",
        "need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'state.stability.offer(key, now)'",
    )
    marker = "PSLINK_LIVE_CAPTION_PIPELINE_CHECKS_V1"
    if marker in src:
        return src
    addition = r'''

# PSLINK_LIVE_CAPTION_PIPELINE_CHECKS_V1
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'PSLINK_LIVE_CAPTION_SCOPE_V1'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'private const val SAMPLE_INTERVAL_MS = 250L'
need mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt 'PSLINK_SPATIAL_PHONE_CAPTION_V1'
need mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt 'private fun publishCaptionGeometry'
need receivers/shared/pslink-spatial-captions.js 'PSLINK_SPATIAL_CAPTION_FIT_V1'
need scripts/prepare_pslink_live_captions.py 'PSLINK_LIVE_CAPTIONS_AUTORUN_V1'
if [[ -f "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt" ]]; then
  grep -Fq 'PSLINK_CAPTION_SCOPE_PICKER_V1' "$ROOT/third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
fi
echo "PS Link live Arabic caption pipeline source checks passed."
'''
    return src.rstrip() + addition + "\n"


def patch_source_check(src: str) -> str:
    script = "scripts/prepare_pslink_live_captions.py"
    if script in src:
        return src
    # The source checker maintains a quoted Python helper list; add beside the existing live-TV overlay.
    candidates = ["scripts/prepare_pslink_live_tv_streaming.py", "scripts/prepare_pslink_gameplay_experience.py"]
    for candidate in candidates:
        if candidate in src:
            src = src.replace(candidate, candidate + " " + script, 1)
            return src
    fail("Could not locate Python helper list in scripts/check-source.sh")


def patch_platform_test(src: str) -> str:
    if "PSLINK_VIDAA_SPATIAL_CAPTION_FIT_V1" in src:
        return src
    addition = '''
// PSLINK_VIDAA_SPATIAL_CAPTION_FIT_V1
var spatialCaptions = require("../shared/pslink-spatial-captions.js");
var sampleRect = { left: 0, top: 0, width: 1280, height: 720 };
var fittedDialogue = spatialCaptions.fitCaptionBox({
  text: "هذه ترجمة عربية أطول من النص الإنجليزي الأصلي",
  left: 500, top: 600, width: 180, height: 28
}, sampleRect, 28);
assert.ok(fittedDialogue, "VIDAA must create an adaptive spatial Arabic caption box");
assert.ok(fittedDialogue.width > 180, "Arabic caption box must expand beyond the English source glyph width");
assert.ok(fittedDialogue.height >= 42, "Arabic caption box must have readable height");
assert.ok(fittedDialogue.left >= sampleRect.left, "Caption must remain inside the visible video frame");
assert.ok(fittedDialogue.top >= sampleRect.top, "Caption must remain inside the visible video frame");
assert.ok(fittedDialogue.left + fittedDialogue.width <= sampleRect.width, "Caption must not overflow the video frame");
assert.ok(fittedDialogue.top + fittedDialogue.height <= sampleRect.height, "Caption must not overflow the video frame");
'''
    return src.rstrip() + "\n" + addition + "\n"


def patch_spatial_test(src: str) -> str:
    if "adaptive source-aligned Arabic caption box" in src:
        return src
    addition = '''
// adaptive source-aligned Arabic caption box
const fitted = captions.fitCaptionBox(
  { text: "هذه ترجمة عربية أطول من النص الإنجليزي", left: 450, top: 500, width: 120, height: 22 },
  { left: 0, top: 0, width: 1280, height: 720 },
  26
);
assert.ok(fitted, "Long Arabic line should receive a fitted box");
assert.ok(fitted.width > 120, "Fitted box should expand around the original English glyphs");
assert.ok(fitted.height >= 42, "Fitted box should be tall enough for Arabic glyphs");
assert.ok(fitted.left >= 0 && fitted.top >= 0, "Fitted box should not start outside the video");
assert.ok(fitted.left + fitted.width <= 1280, "Fitted box should not exceed video width");
assert.ok(fitted.top + fitted.height <= 720, "Fitted box should not exceed video height");
'''
    return src.rstrip() + "\n" + addition + "\n"


def patch_regression_gate(src: str) -> str:
    marker = "PSLINK_LIVE_CAPTION_REGRESSION_TESTS_V1"
    if marker in src:
        return src
    needle = "node receivers/platform-tests/vidaa.test.js\n"
    src = replace_once(src, needle, needle + "node receivers/shared/tests/spatial-captions.test.js\n", "run spatial-caption fit tests in cross-platform gate")
    needle2 = "python3 -m unittest tests.test_pslink_audit_contracts tests.test_v2_protocol_source_contracts\n"
    src = replace_once(src, needle2, needle2 + "python3 -m unittest tests.test_pslink_live_caption_pipeline\n", "run live-caption source contract tests")
    return src + "\n# " + marker + "\n"


def patch_docs(src: str) -> str:
    marker = "## Live Arabic caption scope"
    if marker in src:
        return src
    addition = '''

## Live Arabic caption scope

The gameplay quick menu offers two on-device OCR scopes: **dialogue only** (default; lower-center dialogue band) and **all visible text** (full streamed frame, including HUD and prompts). The selection is saved on the phone and applied to the phone overlay and every paired receiver. Captions are positioned from OCR bounds and replace the source glyph area; they are not rendered as a separate transcript strip. VIDAA uses the same browser receiver at `/tv` and the shared spatial-caption renderer.

Automated source and layout tests do not certify a specific Hisense model or firmware. Validate the selected scope, Arabic shaping, subtitle timing, and HLS playback on the physical TV before marking VIDAA as fully supported.
'''
    return src.rstrip() + addition + "\n"


# PSLINK_TRANSLATION_MODE_TEMPLATE_V1
AUDIO_MARKER = 'PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1'
READABILITY_MARKER = "PSLINK_AUDIO_CAPTION_READABILITY_V2"


def enforce_phone_caption_readability_v2(source: str) -> str:
    # Normalize both newly generated and previously generated phone overlays.
    source = source.replace(
        "textSize = 22f * scaledDensity",
        "textSize = 18f * scaledDensity"
    )
    source = source.replace(
        "textSize = 30f * scaledDensity",
        "textSize = 18f * scaledDensity"
    )

    old_font = (
        "        var fontSize = min(24f * scaledDensity, max(18f * scaledDensity, surfaceHeight * 0.042f))\n"
        "        val minimumFontSize = 15f * scaledDensity\n"
    )
    old_legacy_font = (
        "        var fontSize = min(34f * scaledDensity, max(27f * scaledDensity, surfaceHeight * 0.06f))\n"
        "        val minimumFontSize = 16f * scaledDensity\n"
    )
    new_font = (
        "        var fontSize = min(18f * scaledDensity, max(13f * scaledDensity, surfaceHeight * 0.034f))\n"
        "        val minimumFontSize = 13f * scaledDensity\n"
    )

    if old_font in source:
        source = source.replace(old_font, new_font, 1)
    elif old_legacy_font in source:
        source = source.replace(old_legacy_font, new_font, 1)

    expected_font = (
        "var fontSize = min(18f * scaledDensity, "
        "max(13f * scaledDensity, surfaceHeight * 0.034f))"
    )
    if expected_font not in source:
        raise SystemExit("Could not enforce the V2 phone caption font")

    # Keep finalized dialogue turns visually separate.
    source = source.replace(
        '            .joinToString(" ")',
        r'            .joinToString("\n")',
        1
    )

    if r'joinToString("\n")' not in source:
        raise SystemExit("Could not enforce newline-separated dialogue")

    if READABILITY_MARKER not in source:
        anchor = "        val spoken = captionLines.asSequence()"
        if source.count(anchor) != 1:
            raise SystemExit("Could not locate the phone audio caption renderer")
        source = source.replace(
            anchor,
            "        // PSLINK_AUDIO_CAPTION_READABILITY_V2: preserve distinct dialogue turns.\n"
            + anchor,
            1
        )

    # Update audio captions immediately instead of fading the old phrase away.
    old_fade = '''        if (nextIsAudio && currentIsAudio && visibility == VISIBLE && captionLines.isNotEmpty() && alpha > 0.01f) {
            animate().cancel()
            animate().alpha(0f).setDuration(120L).withEndAction {
                if (generation == captionUpdateGeneration) {
                    captionLines = nextLines
                    invalidate()
                    animate().alpha(1f).setDuration(260L).start()
                }
            }.start()
        } else {
'''
    new_fade = '''        if (nextIsAudio && currentIsAudio && visibility == VISIBLE && captionLines.isNotEmpty()) {
            animate().cancel()
            captionLines = nextLines
            alpha = 1f
            invalidate()
        } else {
'''
    if old_fade in source:
        source = source.replace(old_fade, new_fade, 1)

    if "alpha(0f).setDuration(120L)" in source:
        raise SystemExit("The stale 120ms audio caption fade remains")

    return source


def add_phone_audio_caption(source: str) -> str:
    if AUDIO_MARKER in source:
        source = source.replace("textSize = 30f * scaledDensity", "textSize = 22f * scaledDensity")
        old_font = (
            "        var fontSize = min(34f * scaledDensity, max(27f * scaledDensity, surfaceHeight * 0.06f))\n"
            "        val minimumFontSize = 16f * scaledDensity\n"
        )
        new_font = (
            "        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1\n"
            "        var fontSize = min(24f * scaledDensity, max(18f * scaledDensity, surfaceHeight * 0.042f))\n"
            "        val minimumFontSize = 15f * scaledDensity\n"
        )
        if old_font in source:
            source = source.replace(old_font, new_font, 1)
        elif "var fontSize = min(24f * scaledDensity" in source:
            if "PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1" not in source:
                source = source.replace("        var fontSize = min(24f * scaledDensity", "        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1\n        var fontSize = min(24f * scaledDensity", 1)
        return enforce_phone_caption_readability_v2(source)
    source = replace_once(
        source,
        "    private val scaledDensity = resources.displayMetrics.scaledDensity\n",
        "    private val scaledDensity = resources.displayMetrics.scaledDensity\n"
        "    private var captionUpdateGeneration = 0L\n"
        "    private val audioTextPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {\n"
        "        color = Color.WHITE\n"
        "        typeface = Typeface.create(\"sans-serif\", Typeface.BOLD)\n"
        "        textSize = 22f * scaledDensity\n"
        "        isSubpixelText = true\n"
        "        setShadowLayer(4f * density, 0f, 2f * density, Color.BLACK)\n"
        "    }\n"
        "    private val audioOutlinePaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {\n"
        "        color = Color.argb(220, 0, 0, 0)\n"
        "        typeface = Typeface.create(\"sans-serif\", Typeface.BOLD)\n"
        "        textSize = 22f * scaledDensity\n"
        "        style = Paint.Style.STROKE\n"
        "        strokeWidth = 2.7f * density\n"
        "    }\n",
        "add cinematic audio caption state and paint",
    )
    set_start = source.index("    fun setCaptions(")
    set_end = source.index("\n    override fun onDraw", set_start)
    set_captions = r'''    fun setCaptions(surface: View, lines: List<LiveGameTranslator.CaptionLine>) {
        targetSurface = surface
        val nextLines = lines.asSequence()
            .filter { it.translated.isNotBlank() }
            .filter { it.left in 0f..1f && it.top in 0f..1f && it.right in 0f..1f && it.bottom in 0f..1f }
            .filter { it.right > it.left && it.bottom > it.top }
            .take(8)
            .toList()
        val generation = ++captionUpdateGeneration
        val nextIsAudio = nextLines.any { it.sourceType == LiveGameTranslator.CaptionSource.AUDIO }
        val currentIsAudio = captionLines.any { it.sourceType == LiveGameTranslator.CaptionSource.AUDIO }

        // PSLINK_CINEMATIC_SUBTITLE_FADE_V2: phrase cross-fade only; never move captions vertically.
        if (nextLines.isEmpty()) {
            if (visibility == VISIBLE && captionLines.isNotEmpty()) {
                animate().cancel()
                animate().alpha(0f).setDuration(210L).withEndAction {
                    if (generation == captionUpdateGeneration) {
                        captionLines = emptyList()
                        visibility = GONE
                        invalidate()
                    }
                }.start()
            } else {
                captionLines = emptyList()
                visibility = GONE
                invalidate()
            }
            return
        }

        if (nextIsAudio && currentIsAudio && visibility == VISIBLE && captionLines.isNotEmpty() && alpha > 0.01f) {
            animate().cancel()
            animate().alpha(0f).setDuration(120L).withEndAction {
                if (generation == captionUpdateGeneration) {
                    captionLines = nextLines
                    invalidate()
                    animate().alpha(1f).setDuration(260L).start()
                }
            }.start()
        } else {
            animate().cancel()
            val shouldFadeIn = visibility != VISIBLE || alpha <= 0.01f || nextIsAudio
            captionLines = nextLines
            visibility = VISIBLE
            if (shouldFadeIn) alpha = 0f
            invalidate()
            if (shouldFadeIn) animate().alpha(1f).setDuration(280L).start()
        }
    }
'''
    source = source[:set_start] + set_captions + source[set_end:]
    source = replace_once(
        source,
        "        super.onDraw(canvas)\n",
        "        super.onDraw(canvas)\n"
        "        // PSLINK_AUDIO_CAPTION_RENDER_DISPATCH_V1: route speech captions through the text-only renderer.\n"
        "        if (captionLines.any { it.sourceType == LiveGameTranslator.CaptionSource.AUDIO }) {\n"
        "            drawAudioCaption(canvas)\n"
        "            return\n"
        "        }\n",
        "route phone speech captions to text-only renderer",
    )

    helper = r'''
    // PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1 + PSLINK_CINEMATIC_SUBTITLE_FADE_V2.
    // Complete phrases wrap naturally; no panel, line clamp, ellipsis, or input truncation.
    private fun drawAudioCaption(canvas: Canvas) {
        val surface = targetSurface ?: return
        if (surface.width <= 0 || surface.height <= 0 || width <= 0 || height <= 0) return
        val surfaceLocation = IntArray(2)
        val overlayLocation = IntArray(2)
        surface.getLocationOnScreen(surfaceLocation)
        getLocationOnScreen(overlayLocation)
        val surfaceLeft = (surfaceLocation[0] - overlayLocation[0]).toFloat()
        val surfaceTop = (surfaceLocation[1] - overlayLocation[1]).toFloat()
        val surfaceWidth = surface.width.toFloat()
        val surfaceHeight = surface.height.toFloat()
        val spoken = captionLines.asSequence()
            .filter { it.sourceType == LiveGameTranslator.CaptionSource.AUDIO }
            .map { it.translated.trim() }
            .filter { it.isNotEmpty() }
            .joinToString(" ")
            .trim()
        if (spoken.isBlank()) return

        val contentWidth = (surfaceWidth * 0.94f).toInt().coerceAtLeast(160)
        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1
        var fontSize = min(24f * scaledDensity, max(18f * scaledDensity, surfaceHeight * 0.042f))
        val minimumFontSize = 15f * scaledDensity
        fun build(paint: TextPaint) = StaticLayout.Builder
            .obtain(spoken, 0, spoken.length, paint, contentWidth)
            .setAlignment(Layout.Alignment.ALIGN_CENTER)
            .setTextDirection(TextDirectionHeuristics.RTL)
            .setIncludePad(false)
            .setLineSpacing(0f, 1.08f)
            .build()

        audioTextPaint.textSize = fontSize
        audioOutlinePaint.textSize = fontSize
        var fill = build(audioTextPaint)
        while (fill.lineCount > 3 && fontSize > minimumFontSize) {
            fontSize = max(minimumFontSize, fontSize - scaledDensity)
            audioTextPaint.textSize = fontSize
            audioOutlinePaint.textSize = fontSize
            fill = build(audioTextPaint)
        }
        val outline = build(audioOutlinePaint)
        val left = surfaceLeft + (surfaceWidth - contentWidth) / 2f
        val bottomInset = max(18f * density, surfaceHeight * 0.045f)
        val top = (surfaceTop + surfaceHeight - bottomInset - fill.height)
            .coerceAtLeast(surfaceTop + 8f * density)
        val save = canvas.save()
        canvas.clipRect(surfaceLeft, surfaceTop, surfaceLeft + surfaceWidth, surfaceTop + surfaceHeight)
        canvas.translate(left, top)
        outline.draw(canvas)
        fill.draw(canvas)
        canvas.restoreToCount(save)
    }
'''
    end = source.rfind("\n}")
    if end < 0:
        fail('Could not find end of phone caption overlay class')
    source = source[:end] + '\n' + helper + source[end:]
    source = source.replace(
        'PSLINK_SPATIAL_PHONE_CAPTION_V1:',
        'PSLINK_SPATIAL_PHONE_CAPTION_V1 + PSLINK_CINEMATIC_SUBTITLE_FADE_V2:',
        1,
    )
    return enforce_phone_caption_readability_v2(source)
def add_tv_audio_caption(source: str) -> str:
    # Upgrade already-generated views as well as future bootstrap templates.
    if AUDIO_MARKER in source:
        source = source.replace("textSize = 36f * density", "textSize = 24f * density")
        old_font = (
            "        var fontSize = min(36f * density, max(27f * density, height * 0.046f))\n"
            "        val minimumFontSize = 16f * density\n"
        )
        new_font = (
            "        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1\n"
            "        var fontSize = min(28f * density, max(18f * density, height * 0.032f))\n"
            "        val minimumFontSize = 14f * density\n"
        )
        if old_font in source:
            source = source.replace(old_font, new_font, 1)
        elif "var fontSize = min(28f * density" in source:
            if "PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1" not in source:
                source = source.replace("        var fontSize = min(28f * density", "        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1\n        var fontSize = min(28f * density", 1)
        source = source.replace(
            "val bottomInset = max(18f * density, height * 0.045f)",
            "val bottomInset = max(22f * density, height * 0.045f)",
        )
        return source
    source = replace_once(
        source,
        "    private var lines: List<TvCaptionLine> = emptyList()\n",
        "    private var lines: List<TvCaptionLine> = emptyList()\n"
        "    private var captionUpdateGeneration = 0L\n",
        "add TV caption update generation",
    )
    source = replace_once(
        source,
        "    private val density = resources.displayMetrics.density\n",
        "    private val density = resources.displayMetrics.density\n"
        "    private val audioTextPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {\n"
        "        color = Color.WHITE\n"
        "        typeface = Typeface.create(\"sans-serif\", Typeface.BOLD)\n"
        "        textSize = 24f * density\n"
        "        isSubpixelText = true\n"
        "        setShadowLayer(5f * density, 0f, 2f * density, Color.BLACK)\n"
        "    }\n"
        "    private val audioOutlinePaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {\n"
        "        color = Color.argb(220, 0, 0, 0)\n"
        "        typeface = Typeface.create(\"sans-serif\", Typeface.BOLD)\n"
        "        textSize = 24f * density\n"
        "        style = Paint.Style.STROKE\n"
        "        strokeWidth = 3f * density\n"
        "    }\n",
        "add cinematic TV audio caption paint",
    )
    set_start = source.index("    fun setCaptions(")
    set_end = source.index("\n    override fun onDraw", set_start)
    set_captions = r'''    fun setCaptions(next: List<TvCaptionLine>) {
        val nextLines = next.filter { it.text.isNotBlank() && it.left in 0f..1f && it.top in 0f..1f &&
            it.right in 0f..1f && it.bottom in 0f..1f && it.right > it.left && it.bottom > it.top }.take(8)
        val generation = ++captionUpdateGeneration
        val nextIsAudio = nextLines.any { it.sourceType == "audio" }
        val currentIsAudio = lines.any { it.sourceType == "audio" }

        // PSLINK_CINEMATIC_SUBTITLE_FADE_V2: cross-fade phrases without vertical motion.
        if (nextLines.isEmpty()) {
            if (visibility == VISIBLE && lines.isNotEmpty()) {
                animate().cancel()
                animate().alpha(0f).setDuration(210L).withEndAction {
                    if (generation == captionUpdateGeneration) {
                        lines = emptyList()
                        visibility = INVISIBLE
                        invalidate()
                    }
                }.start()
            } else {
                lines = emptyList()
                visibility = INVISIBLE
                invalidate()
            }
            return
        }

        if (nextIsAudio && currentIsAudio && visibility == VISIBLE && lines.isNotEmpty() && alpha > 0.01f) {
            animate().cancel()
            animate().alpha(0f).setDuration(120L).withEndAction {
                if (generation == captionUpdateGeneration) {
                    lines = nextLines
                    invalidate()
                    animate().alpha(1f).setDuration(260L).start()
                }
            }.start()
        } else {
            animate().cancel()
            val shouldFadeIn = visibility != VISIBLE || alpha <= 0.01f || nextIsAudio
            lines = nextLines
            visibility = VISIBLE
            if (shouldFadeIn) alpha = 0f
            invalidate()
            if (shouldFadeIn) animate().alpha(1f).setDuration(280L).start()
        }
    }
'''
    source = source[:set_start] + set_captions + source[set_end:]
    source = replace_once(
        source,
        '        super.onDraw(canvas)\n',
        '        super.onDraw(canvas)\n'
        '        if (lines.any { it.sourceType == "audio" }) {\n'
        '            drawAudioCaption(canvas)\n'
        '            return\n'
        '        }\n',
        'route TV speech captions to transparent renderer',
    )
    helper = r'''
    // PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1 + PSLINK_CINEMATIC_SUBTITLE_FADE_V2.
    // Keep the full translated phrase; shrink to a readable three-line target without ellipsis.
    private fun drawAudioCaption(canvas: Canvas) {
        val spoken = lines.asSequence()
            .filter { it.sourceType == "audio" }
            .map { it.text.trim() }
            .filter { it.isNotEmpty() }
            .joinToString(" ")
            .trim()
        if (spoken.isBlank() || width <= 0 || height <= 0) return
        val contentWidth = (width * 0.94f).toInt().coerceAtLeast(160)
        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1
        var fontSize = min(28f * density, max(18f * density, height * 0.032f))
        val minimumFontSize = 14f * density
        fun build(paint: TextPaint) = StaticLayout.Builder
            .obtain(spoken, 0, spoken.length, paint, contentWidth)
            .setAlignment(Layout.Alignment.ALIGN_CENTER)
            .setTextDirection(TextDirectionHeuristics.RTL)
            .setIncludePad(false)
            .setLineSpacing(0f, 1.10f)
            .build()
        audioTextPaint.textSize = fontSize
        audioOutlinePaint.textSize = fontSize
        var fill = build(audioTextPaint)
        while (fill.lineCount > 3 && fontSize > minimumFontSize) {
            fontSize = max(minimumFontSize, fontSize - density)
            audioTextPaint.textSize = fontSize
            audioOutlinePaint.textSize = fontSize
            fill = build(audioTextPaint)
        }
        val outline = build(audioOutlinePaint)
        val left = (width - contentWidth) / 2f
        val bottomInset = max(22f * density, height * 0.045f)
        val top = (height - bottomInset - fill.height).coerceAtLeast(8f * density)
        canvas.save()
        canvas.translate(left, top)
        outline.draw(canvas)
        fill.draw(canvas)
        canvas.restore()
    }
'''
    end = source.rfind("\n}")
    if end < 0:
        fail('Could not find end of TV caption overlay class')
    source = source[:end] + '\n' + helper + source[end:]
    source = source.replace(
        'PSLINK_SPATIAL_TV_CAPTION_V1:',
        'PSLINK_SPATIAL_TV_CAPTION_V1 + PSLINK_CINEMATIC_SUBTITLE_FADE_V2:',
        1,
    )
    return source

def patch_tv_models(src: str, label: str) -> str:
    if label == "phone-client":
        if '"sourceType", if (line.sourceType' not in src:
            src = replace_once(
                src,
                '.put("text", line.translated.take(1000))\n',
                '.put("text", line.translated.take(1000))\n'
                '                .put("sourceType", if (line.sourceType == LiveGameTranslator.CaptionSource.AUDIO) "audio" else "ocr")\n',
                "serialize the caption source for Android TV",
            )
    elif label == "phone-server":
        if '"sourceType", if (line.sourceType' not in src:
            src = replace_once(
                src,
                '.put("text", text)\n',
                '.put("text", text)\n'
                '                    .put("sourceType", if (line.sourceType == LiveGameTranslator.CaptionSource.AUDIO) "audio" else "ocr")\n',
                "serialize caption source for browser receivers",
            )
        if '"sourceType", if (boundedLines.any' not in src:
            src = replace_once(
                src,
                '.put("translation", combinedText)\n',
                '.put("translation", combinedText)\n'
                '                    .put("sourceType", if (boundedLines.any { it.sourceType == LiveGameTranslator.CaptionSource.AUDIO }) "audio" else "ocr")\n',
                "retain source type in Roku subtitle history",
            )
    elif label == "tv-server":
        declaration = "data class TvCaptionLine(val text: String, val left: Float, val top: Float, val right: Float, val bottom: Float)"
        if declaration in src:
            src = replace_once(
                src,
                declaration,
                'data class TvCaptionLine(val text: String, val left: Float, val top: Float, val right: Float, val bottom: Float, val sourceType: String = "ocr")',
                "extend TV caption model with source type",
            )
        old = "lines.add(TvCaptionLine(text, left, top, right, bottom))"
        new = 'lines.add(TvCaptionLine(text, left, top, right, bottom, if (item.optString("sourceType") == "audio") "audio" else "ocr"))'
        if new not in src:
            src = replace_once(src, old, new, "read audio or OCR source from receiver frame")
    return src

def patch_audio_spatial_renderer(src: str) -> str:
    # Existing generated receivers already carry AUDIO_MARKER. Upgrade their
    # audio font in place rather than returning before the font repair.
    reduced_font = '        fontSize: clamp(rect.height * 0.024, 15, 26)\n'
    marked_reduced_font = (
        '        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1\n'
        + reduced_font
    )
    old_font = '        fontSize: clamp(rect.height * 0.040, 21, 39)\n'

    if AUDIO_MARKER in src:
        old_count = src.count(old_font)
        reduced_count = src.count(reduced_font)
        if old_count == 1 and reduced_count == 0:
            src = src.replace(old_font, marked_reduced_font, 1)
        elif old_count == 0 and reduced_count == 1:
            if "PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1" not in src:
                src = src.replace(reduced_font, marked_reduced_font, 1)
        else:
            raise SystemExit(
                "Browser audio font repair: expected exactly one old or reduced font rule; "
                f"found old={old_count}, reduced={reduced_count}"
            )
        return src

    src = replace_once(
        src,
        '      direction: line.direction === "ltr" ? "ltr" : "rtl"\n',
        '      sourceType: line.sourceType === "audio" ? "audio" : "ocr",\n'
        '      direction: line.direction === "ltr" ? "ltr" : "rtl"\n',
        "preserve the audio/OCR source in browser caption geometry",
    )
    src = replace_once(
        src,
        '      var fitted = fitCaptionBox(mapped, rect, clamp(rect.width * 0.020, 16, 36));\n',
        '      var audioCaption = mapped.sourceType === "audio";\n'
        '      var fitted = audioCaption ? {\n'
        '        left: rect.left + rect.width * 0.04,\n'
        '        top: rect.top + rect.height * 0.82,\n'
        '        width: rect.width * 0.92,\n'
        '        height: Math.min(rect.height * 0.16, 108),\n'
        '        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1\n'
        '        fontSize: clamp(rect.height * 0.024, 15, 26)\n'
        '      } : fitCaptionBox(mapped, rect, clamp(rect.width * 0.020, 16, 36));\n',
        "place smaller audio captions in the lower safe area",
    )
    pairs = [
        ('      item.className = "pslink-caption-box";\n',
         '      item.className = audioCaption ? "pslink-caption-box pslink-caption-audio" : "pslink-caption-box";\n',
         "add audio-only caption styling"),
        ('      item.style.padding = "2px 7px";\n',
         '      item.style.padding = audioCaption ? "0" : "2px 7px";\n',
         "remove audio caption padding"),
        ('      item.style.fontWeight = "700";\n',
         '      item.style.fontWeight = audioCaption ? "600" : "700";\n'
         '      if (audioCaption) item.style.fontFamily = "Noto Naskh Arabic, Noto Sans Arabic, Geeza Pro, sans-serif";\n',
         "set spoken Arabic typography"),
        ('      item.style.background = "rgba(0,0,0,.84)";\n',
         '      item.style.background = audioCaption ? "transparent" : "rgba(0,0,0,.84)";\n',
         "remove black audio caption background"),
        ('      item.style.border = "1px solid rgba(255,255,255,.3)";\n',
         '      item.style.border = audioCaption ? "0" : "1px solid rgba(255,255,255,.3)";\n',
         "remove audio caption border"),
        ('      item.style.borderRadius = "5px";\n',
         '      item.style.borderRadius = audioCaption ? "0" : "5px";\n',
         "remove audio caption panel radius"),
        ('      item.style.textShadow = "0 1px 2px #000";\n',
         '      item.style.textShadow = audioCaption ? "0 2px 4px rgba(0,0,0,.98), 0 0 10px rgba(0,0,0,.72)" : "0 1px 2px #000";\n',
         "keep white audio text readable against gameplay"),
    ]
    for old, new, label in pairs:
        src = replace_once(src, old, new, label)
    src = replace_once(
        src,
        '      layer.appendChild(item);\n',
        '      if (audioCaption) {\n'
        '        item.style.opacity = "0";\n'
        '        item.style.transform = "translateY(14px)";\n'
        '        item.style.transition = "opacity 210ms cubic-bezier(.2,.8,.2,1), transform 210ms cubic-bezier(.2,.8,.2,1)";\n'
        '      }\n'
        '      layer.appendChild(item);\n'
        '      if (audioCaption) setTimeout(function () { item.style.opacity = "1"; item.style.transform = "translateY(0)"; }, 0);\n',
        "animate audio caption arrival",
    )
    clear_old = (
        '    var old = document.getElementById("pslink-spatial-overlay");\n'
        '    if (old && old.parentNode) old.parentNode.removeChild(old);\n'
    )
    clear_new = (
        '    var old = document.getElementById("pslink-spatial-overlay");\n'
        '    if (old && old.parentNode) {\n'
        '      old.style.transition = "opacity 180ms ease, transform 180ms ease";\n'
        '      old.style.opacity = "0";\n'
        '      old.style.transform = "translateY(10px)";\n'
        '      var staleLayer = old;\n'
        '      setTimeout(function () { if (staleLayer.parentNode) staleLayer.parentNode.removeChild(staleLayer); }, 190);\n'
        '    }\n'
    )
    src = replace_once(src, clear_old, clear_new, "fade captions away without stale text")
    return src.replace(
        "/* PSLINK_SPATIAL_CAPTIONS_V1 */",
        "/* PSLINK_SPATIAL_CAPTIONS_V1 + " + AUDIO_MARKER + " */",
        1,
    )

def patch_tv_caption_source(src, label):
    return patch_tv_models(src, label)

def patch_browser_audio_source(src):
    return patch_audio_spatial_renderer(src)

def build_changes(root: Path) -> dict[str, str]:
    changes: dict[str, str] = {}
    # This same helper is invoked at the end of every future bootstrap run.
    persistent_helper = Path(__file__).read_text(encoding="utf-8")
    helper_path = "scripts/prepare_pslink_live_captions.py"
    if not (root / helper_path).is_file() or read(root, helper_path) != persistent_helper:
        changes[helper_path] = persistent_helper

    rel = "mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt"
    write(root, rel, patch_translator(read(root, rel)), changes)

    rel = "mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt"
    write(root, rel, add_phone_audio_caption(phone_caption_view_source()), changes)

    # Mobile -> native Android TV/Google TV/Fire TV receiver path.
    rel = "mobile/src/main/java/com/pslink/mobile/TvSubtitleClient.kt"
    write(root, rel, patch_tv_caption_source(patch_protocol_caps(read(root, rel), "phone-client"), "phone-client"), changes)
    rel = "mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt"
    write(root, rel, patch_tv_caption_source(patch_protocol_caps(read(root, rel), "phone-server"), "phone-server"), changes)

    for folder, package in [("tv", "com.pslink.tv"), ("tv-google", "com.pslink.tvgoogle"), ("tv-fire", "com.pslink.tvfire")]:
        server = f"{folder}/app/src/main/java/{package.replace('.', '/')}/TvSubtitleServer.kt"
        view = f"{folder}/app/src/main/java/{package.replace('.', '/')}/TvCaptionOverlayView.kt"
        write(root, server, patch_tv_caption_source(patch_protocol_caps(read(root, server), "tv-server"), "tv-server"), changes)
        write(root, view, add_tv_audio_caption(tv_caption_view_source(package)), changes)

    # VIDAA Hisense browser receiver shares receivers/web + receivers/shared.
    for rel in [
        "receivers/shared/pslink-spatial-captions.js",
        "receivers/tizen/shared/pslink-spatial-captions.js",
        "receivers/webos/shared/pslink-spatial-captions.js",
    ]:
        write(root, rel, patch_browser_audio_source(patch_spatial_js(read(root, rel))), changes)
    rel = "receivers/web/app.js"
    write(root, rel, patch_web_app(read(root, rel)), changes)
    rel = "receivers/shared/tests/spatial-captions.test.js"
    write(root, rel, patch_spatial_test(read(root, rel)), changes)
    rel = "receivers/platform-tests/vidaa.test.js"
    write(root, rel, patch_platform_test(read(root, rel)), changes)

    # Persistent bootstrap overlays: keep the fixes after Chiaki is re-fetched at its pin.
    rel = "scripts/prepare_pslink_live_tv_streaming.py"
    write(root, rel, patch_live_tv_helper(read(root, rel)), changes)
    rel = "scripts/prepare_pslink_upstream.py"
    write(root, rel, patch_upstream_hook(read(root, rel)), changes)
    rel = "scripts/check-pslink-features.sh"
    write(root, rel, patch_shell_checks(read(root, rel)), changes)
    rel = "scripts/check-source.sh"
    source_check = patch_source_check(read(root, rel))
    if "tests/test_pslink_live_caption_pipeline.py" not in source_check:
        source_anchor = '    "tests/test_v2_protocol_source_contracts.py" ' + chr(92)
        source_replacement = source_anchor + "\n    \"tests/test_pslink_live_caption_pipeline.py\" " + chr(92)
        source_check = replace_once(source_check, source_anchor, source_replacement,
                                    "run live-caption source regression test")
    write(root, rel, source_check, changes)
    rel = "scripts/check-platform-regressions.sh"
    write(root, rel, patch_regression_gate(read(root, rel)), changes)
    rel = "docs/VIDAA_RECEIVER_AR.md"
    write(root, rel, patch_docs(read(root, rel)), changes)

    tests_path = "tests/test_pslink_live_caption_pipeline.py"
    test_content = r'''#!/usr/bin/env python3
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

def source(path):
    return (ROOT / path).read_text(encoding="utf-8")

class LiveCaptionPipelineTests(unittest.TestCase):
    def test_text_identity_is_independent_of_ocr_box_geometry(self):
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt")
        self.assertIn("private suspend fun resolveCaptionLines(", translator)
        self.assertIn("state.stability.offer(key, now)", translator)
        self.assertEqual(translator.count("resolveCaptionLines(detected)"), 2)
        self.assertIn("private fun publishCaptionGeometry", translator)
        self.assertIn("lastGeometrySignature", translator)

    def test_scope_is_persistable_and_full_frame_is_supported(self):
        translator = source("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt")
        self.assertIn("enum class CaptionScope { DIALOGUE_ONLY, ALL_ON_SCREEN }", translator)
        self.assertIn("fun setCaptionScope(value: String)", translator)
        self.assertIn("CaptionScope.ALL_ON_SCREEN) frame.width", translator)
        self.assertIn("MAX_ALL_TEXT_LINES = 8", translator)
        self.assertIn("private const val SAMPLE_INTERVAL_MS = 250L", translator)
        self.assertIn("0.008f else 0.025f", translator)
        self.assertIn("4 else 6", translator)

    def test_phone_replaces_source_glyphs_using_rtl_geometry(self):
        view = source("mobile/src/main/java/com/pslink/mobile/LiveCaptionOverlayView.kt")
        self.assertIn("PSLINK_SPATIAL_PHONE_CAPTION_V1", view)
        self.assertIn("TextDirectionHeuristics.RTL", view)
        self.assertIn("line.left * surfaceWidth", view)
        self.assertIn("setMaxLines(2)", view)

    def test_receiver_pipeline_accepts_eight_positioned_lines(self):
        client = source("mobile/src/main/java/com/pslink/mobile/TvSubtitleClient.kt")
        phone = source("mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt")
        self.assertIn("lines.take(8)", client)
        self.assertIn("lines.take(8)", phone)
        for folder, package in [("tv", "com/pslink/tv"), ("tv-google", "com/pslink/tvgoogle"), ("tv-fire", "com/pslink/tvfire")]:
            base = folder + "/app/src/main/java/" + package.replace(".", "/")
            server = source(base + "/TvSubtitleServer.kt")
            view = source(base + "/TvCaptionOverlayView.kt")
            self.assertIn("minOf(array.length(), 8)", server)
            self.assertIn("take(8)", view)
            self.assertIn("TextDirectionHeuristics.RTL", view)

    def test_vidaa_browser_expands_caption_boxes_without_leaving_video(self):
        spatial = source("receivers/shared/pslink-spatial-captions.js")
        self.assertIn("PSLINK_SPATIAL_CAPTION_FIT_V1", spatial)
        self.assertIn("fitCaptionBox", spatial)
        vidaa = source("receivers/platform-tests/vidaa.test.js")
        self.assertIn("PSLINK_VIDAA_SPATIAL_CAPTION_FIT_V1", vidaa)

    def test_scope_picker_survives_chiaki_bootstrap(self):
        upstream = source("scripts/prepare_pslink_upstream.py")
        helper = source("scripts/prepare_pslink_live_captions.py")
        self.assertIn("PSLINK_LIVE_CAPTIONS_AUTORUN_V1", upstream)
        self.assertIn("--from-bootstrap", upstream)
        self.assertIn("--from-bootstrap", helper)
        self.assertIn("PSLINK_CAPTION_SCOPE_PICKER_V1", helper)
        self.assertIn("نطاق الترجمة", helper)

    def test_vidaa_is_not_promoted_without_hardware_validation(self):
        targets = json.loads(source("platforms/targets.json"))
        target = next(item for item in targets["targets"] if item["id"] == "hisense-vidaa")
        self.assertEqual(target["state"], "compatibility-pending")

if __name__ == "__main__":
    unittest.main(verbosity=2)
'''
    test_file = root / tests_path
    if not test_file.is_file() or test_file.read_text(encoding="utf-8") != test_content:
        changes[tests_path] = test_content

    # Patch already-bootstrapped Chiaki now; future bootstrap runs the new hook above.
    chi_stream = root / "third_party/chiaki-ng/android/app/src/main/java/com/metallic/chiaki/stream/StreamActivity.kt"
    if chi_stream.is_file():
        old = chi_stream.read_text(encoding="utf-8")
        new = patch_stream_activity(old)
        if new != old:
            changes[str(chi_stream.relative_to(root))] = new
    return changes


def atomic_apply(root: Path, changes: dict[str, str]) -> Path | None:
    if not changes:
        print("Already installed: no source changes were required.")
        return None
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup_root = root / ".pslink-backups" / "live-captions" / stamp
    for rel in changes:
        path = root / rel
        if path.exists():
            backup = backup_root / rel
            backup.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, backup)
    staged: list[tuple[Path, Path, bytes | None, int]] = []
    written: list[Path] = []
    try:
        for rel, content in changes.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            old_bytes = path.read_bytes() if path.exists() else None
            mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
            tmp = path.with_name(path.name + ".pslink-live-captions-tmp")
            tmp.write_text(content, encoding="utf-8", newline="\n")
            tmp.chmod(mode)
            staged.append((path, tmp, old_bytes, mode))
        for path, tmp, _old, _mode in staged:
            tmp.replace(path)
            written.append(path)
    except BaseException:
        for path, tmp, old_bytes, mode in reversed(staged):
            try:
                tmp.unlink(missing_ok=True)
                if path in written:
                    if old_bytes is None:
                        path.unlink(missing_ok=True)
                    else:
                        restore = path.with_name(path.name + ".pslink-live-captions-rollback")
                        restore.write_bytes(old_bytes)
                        restore.chmod(mode)
                        restore.replace(path)
            except Exception:
                pass
        raise
    return backup_root


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("project", nargs="?", default=".", help="PS Link repository root")
    parser.add_argument(
        "--from-bootstrap", action="store_true",
        help="allow detached HEAD when reapplying the already-installed overlay from the bootstrap script",
    )
    args = parser.parse_args()
    root = Path(args.project).resolve()
    if not (root / ".git").is_dir():
        fail(f"Not a Git working tree: {root}")
    branch_result = subprocess.run(
        ["git", "-C", str(root), "branch", "--show-current"],
        check=True,
        capture_output=True,
        text=True,
    )
    branch = branch_result.stdout.strip()
    if branch != "feature/platform-completion-pack" and not args.from_bootstrap:
        fail(f"Expected branch feature/platform-completion-pack, found {branch!r}")

    changes = build_changes(root)
    backup = atomic_apply(root, changes)
    print(f"Applied live Arabic caption repair: {len(changes)} file(s).")
    if backup:
        print(f"Backups: {backup}")
    print("Default scope: dialogue only; optional scope: all visible text.")
    print("VIDAA remains compatibility-pending until the exact Hisense model/firmware passes physical tests.")


if __name__ == "__main__":
    main()
