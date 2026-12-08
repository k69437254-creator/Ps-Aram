// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.app.Activity
import android.graphics.Bitmap
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import android.view.SurfaceView
import android.view.PixelCopy
import com.pslink.core.StableTextGate
import com.pslink.mobile.capture.PhoneReceiverServer
import com.pslink.mobile.gamepacks.GameTranslationPackManager
import com.google.mlkit.common.model.DownloadConditions
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.text.TextRecognition
import com.google.mlkit.vision.text.TextRecognizer
import com.google.mlkit.vision.text.chinese.ChineseTextRecognizerOptions
import com.google.mlkit.vision.text.japanese.JapaneseTextRecognizerOptions
import com.google.mlkit.vision.text.korean.KoreanTextRecognizerOptions
import com.google.mlkit.vision.text.latin.TextRecognizerOptions
import com.google.mlkit.nl.translate.TranslateLanguage
import com.google.mlkit.nl.translate.Translation
import com.google.mlkit.nl.translate.Translator
import com.google.mlkit.nl.translate.TranslatorOptions
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.NonCancellable
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.suspendCancellableCoroutine
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.coroutines.withContext
import kotlin.coroutines.resume
import kotlin.coroutines.resumeWithException
import kotlin.coroutines.suspendCoroutine
import com.google.android.gms.tasks.Task

// PSLINK_ARABIC_OCR_V1
// Arabic OCR uses Tesseract (tess-two) because ML Kit does not support Arabic as an OCR source language.
// Add to app build.gradle.kts:
//   implementation("com.rmtheis:tess-two:9.1.0")
// Copy ara.traineddata to assets/tessdata/ara.traineddata
import com.googlecode.tesseract.android.TessBaseAPI
import com.googlecode.tesseract.android.ResultIterator
import java.io.File
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.atomic.AtomicBoolean

/** Samples the actual Chiaki SurfaceView, performs on-device OCR + translation, and forwards captions to the TV. */
class LiveGameTranslator(
    private val activity: Activity,
    private val surface: SurfaceView,
    private val tvClient: TvSubtitleClient?,
    private val onCaption: (List<CaptionLine>) -> Unit,
    private val onStatus: (String) -> Unit,
    val sessionId: String = "",
    private val consoleHost: String? = null,
    private val isPs5: Boolean = false
) {
    data class Language(val label: String, val code: String, val script: Script)
    enum class Script { LATIN, JAPANESE, CHINESE, KOREAN, ARABIC }
    // PSLINK_LIVE_CAPTION_SCOPE_V1
    enum class CaptionScope { DIALOGUE_ONLY, ALL_ON_SCREEN }

    companion object {
        val languages = listOf(
            Language("الإنجليزية", TranslateLanguage.ENGLISH, Script.LATIN),
            Language("التركية", TranslateLanguage.TURKISH, Script.LATIN),
            Language("اليابانية", TranslateLanguage.JAPANESE, Script.JAPANESE),
            Language("الصينية", TranslateLanguage.CHINESE, Script.CHINESE),
            Language("الكورية", TranslateLanguage.KOREAN, Script.KOREAN),
            Language("العربية", TranslateLanguage.ARABIC, Script.ARABIC)
        )
        // PSLINK_REMAINING_REPAIRS_V3_SAMPLING
        private const val SAMPLE_INTERVAL_MS = 250L
        private const val MAX_OCR_CHARS = 160
        private const val MAX_CAPTURE_WIDTH = 960
        private const val MAX_ALL_TEXT_LINES = 8
        private const val MAX_CAPTION_LINE_STATES = 64
        private const val CAPTION_LINE_CACHE_TTL_MS = 3_000L
        private const val TESSERACT_PSM_SPARSE_TEXT = 11
    }

    enum class CaptionSource { OCR, AUDIO }

    data class CaptionLine(
        val source: String,
        val translated: String,
        val left: Float,
        val top: Float,
        val right: Float,
        val bottom: Float,
        val sourceType: CaptionSource = CaptionSource.OCR
    )

    private data class ArabicOcrLine(
        val text: String,
        val left: Float,
        val top: Float,
        val right: Float,
        val bottom: Float
    )

    // PSLINK_DIALOGUE_CROP_V1: crop the lower central dialogue band before OCR.
    private data class DialogueCrop(val bitmap: Bitmap, val left: Int, val top: Int)

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val mainHandler = Handler(Looper.getMainLooper())
    private val gameTranslationPackManager = GameTranslationPackManager.get(activity.applicationContext)
    private val gameTranslatorReceiverOwner = "ocr:${sessionId.ifBlank { java.util.UUID.randomUUID().toString() }}"
    private var gameTranslatorReceiverOwnerHeld = false
    private var gameTranslatorPairingCode: String? = null
    private var gameTranslatorReceiverError: String? = null
    private var lastGameStatusCheckElapsedMs = 0L
    private var enabled = false
    private var language = languages.first()
    private var loop: Job? = null
    private var loopGeneration = 0L
    private val loopMutex = Mutex()
    private var lastSource = ""
    private var lastTranslation = ""
    private var captionScope = CaptionScope.DIALOGUE_ONLY
    private var lastGeometrySignature = ""
    private data class CaptionLineState(
        val stability: StableTextGate = StableTextGate(requiredMatches = 2),
        var translated: String? = null,
        var lastSeenElapsedMs: Long = 0L
    )
    private val captionLineStates = LinkedHashMap<String, CaptionLineState>()
    private val stableTextGate = StableTextGate(requiredMatches = 2)
    private var emptyFrameCount = 0
    private var consecutiveCaptureFailures = 0

    val isEnabled: Boolean get() = enabled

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
        PhoneReceiverServer.publishGameTranslatorOcrCaptions(emptyList(), clearPtsNs)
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
        PhoneReceiverServer.publishGameTranslatorOcrCaptions(emptyList(), timestampNs)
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
        PhoneReceiverServer.publishGameTranslatorOcrCaptions(lines, timestampNs)
        if (geometry == lastGeometrySignature) return
        lastGeometrySignature = geometry
        lastSource = lines.joinToString("|") { it.source }
        lastTranslation = lines.joinToString("\n") { it.translated }
        onCaption(lines)
        tvClient?.sendCaptions(lines, timestampNs, sessionId)
        PhoneReceiverServer.publishCaptionsToReceivers(lines, timestampNs)
    }

    // PSLINK_GAME_TRANSLATOR_OCR_RECEIVER_LEASE_V1
    private fun acquireGameTranslatorReceiver(): Boolean {
        if (gameTranslatorReceiverOwnerHeld) return true
        val context = activity.applicationContext
        val code = PhoneReceiverServer.getOrCreatePairingCode(context)
        return try {
            PhoneReceiverServer.acquireOcr(context, gameTranslatorReceiverOwner, code)
            gameTranslatorReceiverOwnerHeld = true
            gameTranslatorPairingCode = code
            gameTranslatorReceiverError = null
            true
        } catch (error: Exception) {
            gameTranslatorReceiverError = error.localizedMessage ?: "خطأ في خادم الهاتف"
            onStatus("تعذر تشغيل مستقبل Samsung/LG: $gameTranslatorReceiverError")
            false
        }
    }

    private fun releaseGameTranslatorReceiver() {
        if (!gameTranslatorReceiverOwnerHeld) return
        PhoneReceiverServer.setGameTranslatorOcrActive(false)
        PhoneReceiverServer.release(gameTranslatorReceiverOwner)
        gameTranslatorReceiverOwnerHeld = false
    }

    private fun gameTranslatorPairingHint(): String {
        if (!gameTranslatorReceiverOwnerHeld) {
            return "مستقبل Samsung/LG غير متاح: ${gameTranslatorReceiverError ?: "لم يبدأ خادم الهاتف"}"
        }
        val code = gameTranslatorPairingCode ?: return ""
        val host = PhoneReceiverServer.localIpv4Address()
        return if (host == null) {
            "رمز اقتران Samsung/LG: $code (اتصل بشبكة Wi-Fi لعرض عنوان الهاتف)"
        } else {
            "Samsung/LG HDMI · http://$host:8765 · رمز الاقتران: $code"
        }
    }

    fun start(languageCode: String = language.code) {
        val selected = languages.firstOrNull { it.code == languageCode } ?: languages.first()
        if (selected.code != language.code) {
            pause()
            resetCaptionCache()
            consecutiveCaptureFailures = 0
            onCaption(emptyList())
        }
        language = selected
        enabled = true
        gameTranslationPackManager.setConsoleTarget(consoleHost, isPs5)
        gameTranslationPackManager.refreshAsync(force = false)
        acquireGameTranslatorReceiver()
        PhoneReceiverServer.setGameTranslatorOcrActive(gameTranslatorReceiverOwnerHeld)
        beginLoop()
    }

    fun pause() {
        val clearPtsNs = System.nanoTime()
        tvClient?.sendCaptions(emptyList(), clearPtsNs, sessionId)
        PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), clearPtsNs)
        PhoneReceiverServer.publishGameTranslatorOcrCaptions(emptyList(), clearPtsNs)
        releaseGameTranslatorReceiver()
        loop?.cancel()
        resetCaptionCache()
        onCaption(emptyList())
    }

    fun resume() {
        if (enabled && loop?.isActive != true) {
            gameTranslationPackManager.setConsoleTarget(consoleHost, isPs5)
            acquireGameTranslatorReceiver()
            PhoneReceiverServer.setGameTranslatorOcrActive(gameTranslatorReceiverOwnerHeld)
            beginLoop()
        }
    }

    fun stop() {
        val clearPtsNs = System.nanoTime()
        tvClient?.sendCaptions(emptyList(), clearPtsNs, sessionId)
        PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), clearPtsNs)
        PhoneReceiverServer.publishGameTranslatorOcrCaptions(emptyList(), clearPtsNs)
        enabled = false
        pause()
        resetCaptionCache()
        consecutiveCaptureFailures = 0
        onCaption(emptyList())
    }

    fun close() {
        stop()
        releaseGameTranslatorReceiver()
        val scopeJob = scope.coroutineContext[kotlinx.coroutines.Job]
        scopeJob?.cancel()
    }

    private fun beginLoop() {
        if (loop?.isActive == true) return
        val generation = ++loopGeneration
        loop = scope.launch {
            loopMutex.withLock {
                var activeRecognizer: TextRecognizer? = null
                var activeTranslator: Translator? = null
                var tessBaseApi: TessBaseAPI? = null
                try {
                    val activeLanguage = language
                    onStatus("جارٍ تجهيز OCR والترجمة…\n${gameTranslatorPairingHint()}")
                    if (isPs5) {
                        withContext(Dispatchers.IO) { gameTranslationPackManager.updateActiveGame() }
                        lastGameStatusCheckElapsedMs = SystemClock.elapsedRealtime()
                    }
                    val arabicOcr = activeLanguage.script == Script.ARABIC
                    activeRecognizer = if (arabicOcr) null else createRecognizer(activeLanguage.script)
                    activeTranslator = if (arabicOcr) null else Translation.getClient(
                        TranslatorOptions.Builder()
                            .setSourceLanguage(activeLanguage.code)
                            .setTargetLanguage(TranslateLanguage.ARABIC)
                            .build()
                    )
                    activeTranslator?.downloadModelIfNeeded(
                        DownloadConditions.Builder().requireWifi().build()
                    )?.awaitResult()
                    currentCoroutineContext().ensureActive()
                    onStatus("الترجمة الحية تعمل: ${activeLanguage.label} ← العربية\n${gameTranslatorPairingHint()}")
                    while (isActive && enabled) {
                        currentCoroutineContext().ensureActive()
                        val sampleStartedAt = SystemClock.elapsedRealtime()
                        if (isPs5 && sampleStartedAt - lastGameStatusCheckElapsedMs >= 45_000L) {
                            lastGameStatusCheckElapsedMs = sampleStartedAt
                            withContext(Dispatchers.IO) { gameTranslationPackManager.updateActiveGame() }
                        }
                        val bitmap = captureFrame()
                        val samplePtsNs = System.nanoTime()
                        if (bitmap == null) {
                            consecutiveCaptureFailures++
                            if (consecutiveCaptureFailures == 5) {
                                onStatus("تعذر التقاط إطارات اللعبة من سطح البث. تأكد من أن بث PS5 ظاهر ثم أعد تشغيل الترجمة.")
                            }
                        } else {
                            consecutiveCaptureFailures = 0
                            try {
                                val dialogueCrop = cropDialogueRegion(bitmap)
                                val dialogueBitmap = dialogueCrop.bitmap
                                try {
                                    if (activeLanguage.script == Script.ARABIC) {
                                    // PSLINK_ARABIC_OCR_V1 — Use Tesseract for Arabic OCR (source IS Arabic,
                                    // no translation step needed; ML Kit does not support Arabic OCR).
                                    if (tessBaseApi == null) {
                                        val (api, errorMessage) = withContext(NonCancellable + Dispatchers.IO) {
                                            initTessBaseAPI(activity)
                                        }
                                        tessBaseApi = api
                                        currentCoroutineContext().ensureActive()
                                        if (errorMessage != null) {
                                            onStatus("تعذر تشغيل OCR العربي (Tesseract): $errorMessage")
                                        }
                                    }
                                    val tessAPI = tessBaseApi
                                    if (tessAPI == null) {
                                        emptyFrameCount++
                                        if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                            clearCaptionOutput(samplePtsNs)
                                        }
                                    } else {
                                        val arabicLines = withContext(Dispatchers.Default) {
                                            ocrArabic(tessAPI, dialogueBitmap)
                                        } ?: emptyList()
                                        currentCoroutineContext().ensureActive()
                                        val detected = arabicLines
                                            .asSequence()
                                            .filter { it.text.length <= MAX_OCR_CHARS }
                                            .filter { line ->
                                                val centerY = (line.top + line.bottom) / 2f
                                                val width = line.right - line.left
                                                val heightPixels = (line.bottom - line.top) * dialogueBitmap.height
                                                centerY >= (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.005f else 0.05f) &&
                                                    centerY <= (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.995f else 0.98f) &&
                                                    width >= (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.008f else 0.025f) &&
                                                    heightPixels >= (if (captionScope == CaptionScope.ALL_ON_SCREEN) 4f else 6f)
                                            }
                                            .sortedWith(compareBy({ it.top }, { it.left }))
                                            .take(if (captionScope == CaptionScope.DIALOGUE_ONLY) 2 else MAX_ALL_TEXT_LINES)
                                            .map { line ->
                                                CaptionLine(
                                                    source = line.text,
                                                    translated = line.text,
                                                    left = ((dialogueCrop.left + line.left * dialogueBitmap.width) / bitmap.width).coerceIn(0f, 1f),
                                                    top = ((dialogueCrop.top + line.top * dialogueBitmap.height) / bitmap.height).coerceIn(0f, 1f),
                                                    right = ((dialogueCrop.left + line.right * dialogueBitmap.width) / bitmap.width).coerceIn(0f, 1f),
                                                    bottom = ((dialogueCrop.top + line.bottom * dialogueBitmap.height) / bitmap.height).coerceIn(0f, 1f)
                                                )
                                            }
                                            .toList()
                                        if (detected.isEmpty()) {
                                            emptyFrameCount++
                                            if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                                clearCaptionOutput(samplePtsNs)
                                            }
                                        } else {
                                            emptyFrameCount = 0
                                            val captions = resolveCaptionLines(detected) { original -> original }
                                            publishCaptionGeometry(captions, samplePtsNs)
                                        }
                                    }
                                } else {
                                    val recognizer = activeRecognizer
                                        ?: error("OCR recognizer was not initialized")
                                    val translator = activeTranslator
                                        ?: error("Translation client was not initialized")
                                    val result = recognizer.process(InputImage.fromBitmap(dialogueBitmap, 0)).awaitResult()
                                    currentCoroutineContext().ensureActive()
                                    // Game subtitles normally occupy the lower portion of the streamed frame.
                                    // Keep OCR geometry so the Arabic replacement can cover the original line.
                                    val detected = result.textBlocks
                                        .flatMap { block -> block.lines }
                                        .mapNotNull { line ->
                                            val rect = line.boundingBox ?: return@mapNotNull null
                                            val sourceText = line.text.trim().replace(Regex("[\\t ]+"), " ")
                                            if (sourceText.length < 2 || sourceText.length > MAX_OCR_CHARS ||
                                                rect.centerY() < dialogueBitmap.height * (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.005f else 0.05f) ||
                                                rect.centerY() > dialogueBitmap.height * (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.995f else 0.98f) ||
                                                rect.width() < dialogueBitmap.width * (if (captionScope == CaptionScope.ALL_ON_SCREEN) 0.008f else 0.025f) ||
                                                rect.height() < (if (captionScope == CaptionScope.ALL_ON_SCREEN) 4 else 6)
                                            ) return@mapNotNull null
                                            CaptionLine(
                                                source = sourceText,
                                                translated = "",
                                                left = ((dialogueCrop.left + rect.left).toFloat() / bitmap.width).coerceIn(0f, 1f),
                                                top = ((dialogueCrop.top + rect.top).toFloat() / bitmap.height).coerceIn(0f, 1f),
                                                right = ((dialogueCrop.left + rect.right).toFloat() / bitmap.width).coerceIn(0f, 1f),
                                                bottom = ((dialogueCrop.top + rect.bottom).toFloat() / bitmap.height).coerceIn(0f, 1f)
                                            )
                                        }
                                        .sortedWith(compareBy<CaptionLine> { it.top }.thenBy { it.left })
                                        .take(if (captionScope == CaptionScope.DIALOGUE_ONLY) 2 else MAX_ALL_TEXT_LINES)
                                    if (detected.isEmpty()) {
                                        emptyFrameCount++
                                        if (emptyFrameCount >= 2 && lastSource.isNotEmpty()) {
                                            clearCaptionOutput(samplePtsNs)
                                        }
                                    } else {
                                        emptyFrameCount = 0
                                        val captions = resolveCaptionLines(detected) { original ->
                                            // PSLINK_OCR_GAME_PACK_LOOKUP_V1: exact/reviewed pack text first, existing ML Kit fallback second.
                                            // PSLINK_GAME_TRANSLATOR_ARABIC_PACK_LOOKUP_V1
                                            val packTranslation = if (activeLanguage.code == TranslateLanguage.ENGLISH) {
                                                withContext(Dispatchers.IO) {
                                                    runCatching { gameTranslationPackManager.lookupArabic(original) }.getOrNull()
                                                }
                                            } else null
                                            packTranslation ?: translator.translate(original).awaitResult().trim()
                                        }
                                        publishCaptionGeometry(captions, samplePtsNs)
                                    }
                                }
                                } finally {
                                    if (!dialogueBitmap.isRecycled) dialogueBitmap.recycle()
                                }
                            } finally {
                                if (!bitmap.isRecycled) bitmap.recycle()
                            }
                        }
                        val remaining = SAMPLE_INTERVAL_MS - (SystemClock.elapsedRealtime() - sampleStartedAt)
                        if (remaining > 0) delay(remaining)
                    }
                } catch (cancelled: CancellationException) {
                    throw cancelled
                } catch (error: Exception) {
                    if (generation == loopGeneration) {
                        enabled = false
                        resetCaptionCache()
                        val clearPtsNs = System.nanoTime()
                        tvClient?.sendCaptions(emptyList(), clearPtsNs, sessionId)
                        PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), clearPtsNs)
                        PhoneReceiverServer.publishGameTranslatorOcrCaptions(emptyList(), clearPtsNs)
                        releaseGameTranslatorReceiver()
                        onCaption(emptyList())
                        onStatus("توقفت الترجمة الحية: ${error.localizedMessage ?: "تعذر معالجة إطار الفيديو"}")
                    }
                } finally {
                    val cleanupError = withContext(NonCancellable + Dispatchers.IO) {
                        var failure: Exception? = null
                        try {
                            activeRecognizer?.close()
                        } catch (error: Exception) {
                            failure = error
                        }
                        try {
                            activeTranslator?.close()
                        } catch (error: Exception) {
                            if (failure == null) failure = error
                        }
                        try {
                            tessBaseApi?.end()
                        } catch (error: Exception) {
                            if (failure == null) failure = error
                        }
                        failure
                    }
                    if (cleanupError != null) {
                        onStatus("تعذر تحرير موارد OCR: ${cleanupError.localizedMessage ?: "خطأ غير معروف"}")
                    }
                }
            }
        }
    }

    private fun createRecognizer(script: Script): TextRecognizer = when (script) {
        Script.LATIN -> TextRecognition.getClient(TextRecognizerOptions.DEFAULT_OPTIONS)
        Script.JAPANESE -> TextRecognition.getClient(JapaneseTextRecognizerOptions.Builder().build())
        Script.CHINESE -> TextRecognition.getClient(ChineseTextRecognizerOptions.Builder().build())
        Script.KOREAN -> TextRecognition.getClient(KoreanTextRecognizerOptions.Builder().build())
        Script.ARABIC -> error("Arabic OCR is handled by Tesseract")
    }

    private suspend fun captureFrame(): Bitmap? = withContext(Dispatchers.Main.immediate) {
        if (!surface.isAttachedToWindow || surface.width <= 0 || surface.height <= 0 || !surface.holder.surface.isValid) return@withContext null
        val scale = minOf(1f, MAX_CAPTURE_WIDTH.toFloat() / surface.width.toFloat())
        val width = (surface.width * scale).toInt().coerceAtLeast(1)
        val height = (surface.height * scale).toInt().coerceAtLeast(1)
        val bitmap = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888)
        suspendCancellableCoroutine { continuation ->
            val released = AtomicBoolean(false)
            fun releaseBitmap() {
                if (released.compareAndSet(false, true) && !bitmap.isRecycled) {
                    bitmap.recycle()
                }
            }
            try {
                PixelCopy.request(surface, bitmap, { result ->
                    if (!continuation.isActive) {
                        releaseBitmap()
                    } else if (result == PixelCopy.SUCCESS) {
                        continuation.resume(bitmap) { _ -> releaseBitmap() }
                    } else {
                        releaseBitmap()
                        continuation.resume(null)
                    }
                }, mainHandler)
            } catch (_: Exception) {
                releaseBitmap()
                if (continuation.isActive) continuation.resume(null)
            }
        }
    }


    // PSLINK_DIALOGUE_CROP_V1 + PSLINK_LIVE_CAPTION_SCOPE_V1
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

    // PSLINK_ARABIC_OCR_V1 — Tesseract-based Arabic OCR
    private fun initTessBaseAPI(activity: Activity): Pair<TessBaseAPI?, String?> {
        var api: TessBaseAPI? = null
        try {
            val tessBaseAPI = TessBaseAPI()
            api = tessBaseAPI
            val assets = activity.assets
            val tessdataDir = File(activity.cacheDir, "tessdata")
            if (!tessdataDir.isDirectory && !tessdataDir.mkdirs()) {
                throw IOException("Unable to create tessdata directory")
            }
            val araData = File(tessdataDir, "ara.traineddata")
            fun digest(input: java.io.InputStream): Pair<Long, ByteArray> {
                val messageDigest = MessageDigest.getInstance("SHA-256")
                var byteCount = 0L
                val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                while (true) {
                    val bytesRead = input.read(buffer)
                    if (bytesRead < 0) break
                    messageDigest.update(buffer, 0, bytesRead)
                    byteCount += bytesRead
                }
                return byteCount to messageDigest.digest()
            }

            val source = assets.open("tessdata/ara.traineddata").use { digest(it) }
            if (source.first == 0L) {
                throw IOException("Asset ara.traineddata is empty")
            }
            val cachedIsValid = araData.isFile && araData.length() == source.first &&
                araData.inputStream().use { MessageDigest.isEqual(source.second, digest(it).second) }
            if (!cachedIsValid) {
                val temporaryData = File.createTempFile("ara-", ".tmp", tessdataDir)
                var backupData: File? = null
                var backupContainsOriginal = false
                var operationError: Throwable? = null
                try {
                    var copiedBytes = 0L
                    val copiedDigest = MessageDigest.getInstance("SHA-256")
                    assets.open("tessdata/ara.traineddata").use { input ->
                        temporaryData.outputStream().use { output ->
                            val buffer = ByteArray(DEFAULT_BUFFER_SIZE)
                            while (true) {
                                val bytesRead = input.read(buffer)
                                if (bytesRead < 0) break
                                output.write(buffer, 0, bytesRead)
                                copiedDigest.update(buffer, 0, bytesRead)
                                copiedBytes += bytesRead
                            }
                            output.flush()
                            output.fd.sync()
                        }
                    }
                    val staged = temporaryData.inputStream().use { digest(it) }
                    if (copiedBytes != source.first || temporaryData.length() != source.first ||
                        staged.first != source.first ||
                        !MessageDigest.isEqual(source.second, copiedDigest.digest()) ||
                        !MessageDigest.isEqual(source.second, staged.second)
                    ) {
                        throw IOException("Copied ara.traineddata failed integrity verification")
                    }

                    if (araData.exists()) {
                        backupData = File.createTempFile("ara-backup-", ".tmp", tessdataDir)
                        if (!backupData.delete()) {
                            throw IOException("Unable to prepare ara.traineddata backup")
                        }
                        if (!araData.renameTo(backupData)) {
                            throw IOException("Unable to preserve existing ara.traineddata")
                        }
                        backupContainsOriginal = true
                    }
                    if (!temporaryData.renameTo(araData)) {
                        val replaceError = IOException("Unable to replace ara.traineddata")
                        if (backupContainsOriginal) {
                            val backup = backupData!!
                            if (!backup.renameTo(araData)) {
                                replaceError.addSuppressed(
                                    IOException("Unable to restore previous ara.traineddata; preserved at ${backup.absolutePath}")
                                )
                            } else {
                                backupContainsOriginal = false
                            }
                        } else {
                            backupContainsOriginal = false
                        }
                        throw replaceError
                    }
                    backupContainsOriginal = false
                } catch (error: Throwable) {
                    operationError = error
                    throw error
                } finally {
                    var cleanupError: IOException? = null
                    fun removeTemporary(file: File?) {
                        if (file != null && file.exists() && !file.delete()) {
                            val error = IOException("Unable to remove temporary file: ${file.name}")
                            if (cleanupError == null) cleanupError = error else cleanupError!!.addSuppressed(error)
                        }
                    }
                    removeTemporary(temporaryData)
                    if (!backupContainsOriginal) {
                        removeTemporary(backupData)
                    }
                    val primaryError = operationError
                    val finalCleanupError = cleanupError
                    if (finalCleanupError != null) {
                        if (primaryError != null) primaryError.addSuppressed(finalCleanupError)
                        else throw finalCleanupError
                    }
                }
            }
            val initialized = tessBaseAPI.init(
                activity.cacheDir.absolutePath + File.separator,
                "ara",
                TessBaseAPI.OEM_DEFAULT
            )
            if (!initialized) {
                throw IllegalStateException("Tesseract rejected ara.traineddata")
            }
            return api to null
        } catch (error: Exception) {
            val cleanupError = try {
                api?.end()
                null
            } catch (closeError: Exception) {
                closeError.localizedMessage
            }
            val message = error.localizedMessage ?: "خطأ غير معروف"
            return null to if (cleanupError == null) message else "$message؛ تعذر تحرير المورد: $cleanupError"
        }
    }

    private fun ocrArabic(tessBaseApi: TessBaseAPI, bitmap: Bitmap): List<ArabicOcrLine>? {
        tessBaseApi.setPageSegMode(TESSERACT_PSM_SPARSE_TEXT)
        tessBaseApi.setImage(bitmap)
        val iterator: ResultIterator = tessBaseApi.getResultIterator() ?: return emptyList()
        val lines = ArrayList<ArabicOcrLine>()
        try {
            iterator.begin()
            do {
                val text = iterator.getUTF8Text(TessBaseAPI.PageIteratorLevel.RIL_TEXTLINE)
                    ?.trim()
                    ?.replace(Regex("[\\t ]+"), " ")
                    ?.takeIf { it.length >= 2 }
                    ?: continue
                val bounds = iterator.getBoundingRect(TessBaseAPI.PageIteratorLevel.RIL_TEXTLINE)
                    ?: continue
                if (bounds.width() <= 0 || bounds.height() <= 0) continue
                lines.add(
                    ArabicOcrLine(
                        text = text,
                        left = (bounds.left.toFloat() / bitmap.width).coerceIn(0f, 1f),
                        top = (bounds.top.toFloat() / bitmap.height).coerceIn(0f, 1f),
                        right = (bounds.right.toFloat() / bitmap.width).coerceIn(0f, 1f),
                        bottom = (bounds.bottom.toFloat() / bitmap.height).coerceIn(0f, 1f)
                    )
                )
            } while (iterator.next(TessBaseAPI.PageIteratorLevel.RIL_TEXTLINE))
        } finally {
            iterator.delete()
        }
        return lines
    }
}

// Wait for SDK work to finish before the loop's finally block closes its recognizer.
private suspend fun <T> Task<T>.awaitResult(): T = suspendCoroutine { continuation ->
    addOnSuccessListener { value -> continuation.resume(value) }
    addOnFailureListener { error -> continuation.resumeWithException(error) }
    addOnCanceledListener {
        continuation.resumeWithException(CancellationException("On-device task was cancelled"))
    }
}
