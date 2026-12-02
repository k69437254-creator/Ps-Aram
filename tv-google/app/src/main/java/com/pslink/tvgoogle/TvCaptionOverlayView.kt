// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.tvgoogle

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

/** PSLINK_SPATIAL_TV_CAPTION_V1 + PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1: replace source text in its detected on-video region. */
class TvCaptionOverlayView @JvmOverloads constructor(
    context: Context,
    attrs: AttributeSet? = null
) : View(context, attrs) {
    private var lines: List<TvCaptionLine> = emptyList()
    private var captionUpdateGeneration = 0L
    private val density = resources.displayMetrics.density
    private val audioTextPaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        typeface = Typeface.create("sans-serif", Typeface.BOLD)
        textSize = 36f * density
        isSubpixelText = true
        setShadowLayer(5f * density, 0f, 2f * density, Color.BLACK)
    }
    private val audioOutlinePaint = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.argb(220, 0, 0, 0)
        typeface = Typeface.create("sans-serif", Typeface.BOLD)
        textSize = 36f * density
        style = Paint.Style.STROKE
        strokeWidth = 3f * density
    }
    private val background = Paint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.BLACK
        alpha = 238
        style = Paint.Style.FILL
    }
    private val text = TextPaint(Paint.ANTI_ALIAS_FLAG).apply {
        color = Color.WHITE
        typeface = Typeface.create("sans-serif-medium", Typeface.BOLD)
        textSize = 25f * density
        isSubpixelText = true
        setShadowLayer(1f * density, 0f, 1f * density, Color.BLACK)
    }

    fun setCaptions(next: List<TvCaptionLine>) {
        val nextLines = next.filter { it.text.isNotBlank() && it.left in 0f..1f && it.top in 0f..1f &&
            it.right in 0f..1f && it.bottom in 0f..1f && it.right > it.left && it.bottom > it.top }.take(8)
        val generation = ++captionUpdateGeneration
        val nextIsAudio = nextLines.any { it.sourceType == "audio" }
        val currentIsAudio = lines.any { it.sourceType == "audio" }

        // PSLINK_CINEMATIC_SUBTITLE_FADE_V2: cross-fade audio phrases; no vertical pop or slide.
        if (nextLines.isEmpty()) {
            if (visibility == VISIBLE && lines.isNotEmpty()) {
                animate().cancel()
                animate().alpha(0f).setDuration(210L)
                    .setInterpolator(DecelerateInterpolator()).withEndAction {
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
            // Keep the previous audio phrase visible until its fade-out completes, then swap text.
            animate().cancel()
            animate().alpha(0f).setDuration(120L)
                .setInterpolator(DecelerateInterpolator()).withEndAction {
                    if (generation == captionUpdateGeneration) {
                        lines = nextLines
                        translationY = 0f
                        invalidate()
                        animate().alpha(1f).setDuration(260L)
                            .setInterpolator(DecelerateInterpolator()).start()
                    }
                }.start()
        } else {
            animate().cancel()
            val shouldFadeIn = visibility != VISIBLE || alpha <= 0.01f || nextIsAudio
            lines = nextLines
            translationY = 0f
            visibility = VISIBLE
            if (shouldFadeIn) alpha = 0f
            invalidate()
            if (shouldFadeIn) {
                animate().alpha(1f).setDuration(280L)
                    .setInterpolator(DecelerateInterpolator()).start()
            }
        }
    }

    override fun onDraw(canvas: Canvas) {
        super.onDraw(canvas)
        if (lines.any { it.sourceType == "audio" }) {
            drawAudioCaption(canvas)
            return
        }
        if (width <= 0 || height <= 0) return
        val maxBoxWidth = (width * 0.94f).coerceAtLeast(64f * density)
        val maxBoxHeight = min(height * 0.22f, 112f * density).coerceAtLeast(42f * density)
        lines.forEach { line ->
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
            if (layout.height + paddingY * 2f > maxBoxHeight) {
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
            }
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
        }
    }

    // PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1 + PSLINK_CINEMATIC_SUBTITLE_FADE_V2.
    // Full sentence wrapping, high-contrast Arabic lettering, and no max-line ellipsis.
    private fun drawAudioCaption(canvas: Canvas) {
        val spoken = lines.asSequence()
            .filter { it.sourceType == "audio" }
            .map { it.text.trim() }
            .filter { it.isNotEmpty() }
            .joinToString(" ")
            .trim()
        if (spoken.isBlank() || width <= 0 || height <= 0) return
        val contentWidth = (width * 0.94f).toInt().coerceAtLeast(180)
        var fontSize = min(40f * density, max(30f * density, height * 0.055f))
        val minimumFontSize = 23f * density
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
        canvas.clipRect(0f, 0f, width.toFloat(), height.toFloat())
        canvas.translate(left, top)
        outline.draw(canvas)
        fill.draw(canvas)
        canvas.restore()
    }

}
