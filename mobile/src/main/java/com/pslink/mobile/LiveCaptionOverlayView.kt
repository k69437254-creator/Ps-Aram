// SPDX-License-Identifier: AGPL-3.0-only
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

/** PSLINK_CINEMATIC_CAPTION_V1 + PSLINK_SPATIAL_PHONE_CAPTION_V1 + PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1: mask source glyphs and draw Arabic in the same region. */
class LiveCaptionOverlayView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {
    private var targetSurface: View? = null
    private var captionLines: List<LiveGameTranslator.CaptionLine> = emptyList()
    private val density = resources.displayMetrics.density
    private val scaledDensity = resources.displayMetrics.scaledDensity
    private val audioTextPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        textSize = 25f * scaledDensity
        isSubpixelText = true
        setShadowLayer(4f * density, 0f, 2f * density, Color.BLACK)
    }
    private val audioOutlinePaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(220, 0, 0, 0)
        typeface = Typeface.create("sans-serif-medium", Typeface.NORMAL)
        textSize = 25f * scaledDensity
        style = Paint.Style.STROKE
        strokeWidth = 2.4f * density
    }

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
                animate().alpha(0f).translationY(12f * density).setDuration(180L).withEndAction {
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
        val audioCaption = captionLines.any { it.sourceType == LiveGameTranslator.CaptionSource.AUDIO }
        translationY = if (audioCaption) 14f * density else 0f
        animate().alpha(1f).translationY(0f)
            .setDuration(if (audioCaption) 210L else 90L)
            .setInterpolator(DecelerateInterpolator()).start()
        invalidate()
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        if (captionLines.any { it.sourceType == LiveGameTranslator.CaptionSource.AUDIO }) {
            drawAudioCaption(canvas)
            return
        }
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

    // PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1: audio dialogue is text-only, with no backing rectangle.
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
            .take(220)
        if (spoken.isBlank()) return
        val contentWidth = (surfaceWidth * 0.92f).toInt().coerceAtLeast(120)
        val fontSize = min(27f * scaledDensity, max(21f * scaledDensity, surfaceHeight * 0.036f))
        audioTextPaint.textSize = fontSize
        audioOutlinePaint.textSize = fontSize
        fun build(paint: TextPaint) = StaticLayout.Builder
            .obtain(spoken, 0, spoken.length, paint, contentWidth)
            .setAlignment(Layout.Alignment.ALIGN_CENTER)
            .setTextDirection(TextDirectionHeuristics.RTL)
            .setIncludePad(false)
            .setMaxLines(2)
            .setEllipsize(android.text.TextUtils.TruncateAt.END)
            .setLineSpacing(0f, 1.08f)
            .build()
        val outline = build(audioOutlinePaint)
        val fill = build(audioTextPaint)
        val left = surfaceLeft + (surfaceWidth - contentWidth) / 2f
        val bottomInset = 30f * density
        val top = surfaceTop + surfaceHeight - bottomInset - fill.height
        val save = canvas.save()
        canvas.clipRect(surfaceLeft, surfaceTop, surfaceLeft + surfaceWidth, surfaceTop + surfaceHeight)
        canvas.translate(left, top.coerceAtLeast(surfaceTop + 8f * density))
        outline.draw(canvas)
        fill.draw(canvas)
        canvas.restoreToCount(save)
    }

}
