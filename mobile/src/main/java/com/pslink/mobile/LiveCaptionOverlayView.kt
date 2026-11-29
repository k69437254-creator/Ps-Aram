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
