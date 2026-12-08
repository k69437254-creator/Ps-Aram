// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

// PSLINK_AUDIO_ASR_HARDENING_V2

import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.SystemClock
import com.google.android.gms.tasks.Tasks
import com.google.mlkit.common.model.DownloadConditions
import com.google.mlkit.common.model.RemoteModelManager
import com.google.mlkit.nl.translate.Translation
import com.google.mlkit.nl.translate.TranslateRemoteModel
import com.google.mlkit.nl.translate.Translator
import com.google.mlkit.nl.translate.TranslatorOptions
import com.pslink.mobile.capture.PhoneReceiverServer
import com.pslink.mobile.gamepacks.GameTranslationPackManager
import java.io.ByteArrayOutputStream
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.LinkedBlockingDeque
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import kotlin.math.floor
import kotlin.math.abs
import kotlin.math.cos
import kotlin.math.sin
import kotlin.math.PI
import kotlin.math.roundToInt
import kotlin.concurrent.withLock
import java.util.concurrent.locks.ReentrantLock

/**
 * Transcribes decoded Chiaki game PCM (never the microphone) and translates final
 * English utterances to Arabic. The native callback only copies/enqueues bounded data.
 */
class LiveAudioDialogueTranslator(
    context: Context,
    private val tvClient: TvSubtitleClient?,
    private val onCaption: (List<LiveGameTranslator.CaptionLine>) -> Unit,
    private val onStatus: (String) -> Unit,
    private val consoleHost: String? = null,
    private val isPs5: Boolean = false
) : AutoCloseable {
    private val appContext = context.applicationContext
    private val gameTranslationPackManager by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        GameTranslationPackManager.get(appContext)
    }
    private val gamePackRefreshExecutor = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "PSLink-Game-Pack-Status").apply { isDaemon = true }
    }
    private val lastGamePackRefreshElapsedMs = AtomicLong(0L)
    private val dialogueCorpusStore by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        LocalDialogueCorpusStore(appContext)
    }
    private data class PcmChunk(
        val bytes: ByteArray,
        val sampleRate: Int,
        val channels: Int,
        val generation: Long
    )

    private val queue = ArrayBlockingQueue<PcmChunk>(96)
    private val executor = Executors.newSingleThreadExecutor { runnable ->
        Thread(runnable, "PSLink-Audio-Dialogue").apply { isDaemon = true }
    }
    private val running = AtomicBoolean(false)
    private val preparing = AtomicBoolean(false)
    private val accepting = AtomicBoolean(false)
    private val closed = AtomicBoolean(false)
    private val workerIds = AtomicLong(0L)
    private val activeWorkerId = AtomicLong(0L)
    private val streamGeneration = AtomicLong(0L)
    private val captionGeneration = AtomicLong(0L)
    private val mainHandler = Handler(Looper.getMainLooper())
    @Volatile private var lastFinalText = ""
    @Volatile private var lastFinalAtMs = 0L
    private val translationEpoch = AtomicLong(0L)
    // PSLINK_AUDIO_SENTENCE_COALESCER_V4: translate only complete utterances, never evolving partial hypotheses.
    private val firstPcmReported = AtomicBoolean(false)
    private val invalidPcmReported = AtomicBoolean(false)
    private val firstPcmAtElapsedMs = AtomicLong(0L)
    private val audioGenerationStartedAtMs = AtomicLong(0L)
    private val droppedPcmChunks = AtomicLong(0L)
    // PSLINK_AUDIO_QUEUE_DISCONTINUITY_RESET_V1: never join ASR text across dropped PCM.
    private val audioDiscontinuity = AtomicBoolean(false)
    private val recognizedPhraseCount = AtomicLong(0L)
    // PSLINK_AUDIO_STOP_RACE_FIX_V1: serialize caption publish/clear against stop and stale timers.
    private val captionPublicationLock = Any()
    // PSLINK_LIVE_AUDIO_LOW_LATENCY_CONTEXT_V1
    private data class AudioCaptionEntry(
        val line: LiveGameTranslator.CaptionLine,
        val expiresAtElapsedMs: Long
    )
    private val audioCaptionHistory = java.util.ArrayDeque<AudioCaptionEntry>()
    private var partialAudioCaption: LiveGameTranslator.CaptionLine? = null

    val isRunning: Boolean get() = running.get()

    // PSLINK_AUDIO_MODEL_PRELOAD_V2: download and validate the Google ML Kit Speech Recognition Basic model.
    fun prepareAssets(onFinished: (Boolean) -> Unit = {}) {
        if (closed.get() || running.get() || !preparing.compareAndSet(false, true)) return
        try {
            executor.execute {
                var translator: Translator? = null
                var failure: Exception? = null
                try {
                    emitStatus("جارٍ تجهيز Google ML Kit Speech Recognition Basic…")
                    GoogleMlKitStreamingAsr.ensureModelDownloaded(appContext) { message ->
                        emitStatus(message)
                    }

                    val remoteModel = TranslateRemoteModel.Builder(
                        com.google.mlkit.nl.translate.TranslateLanguage.ARABIC
                    ).build()
                    val translationReady = Tasks.await(
                        RemoteModelManager.getInstance().isModelDownloaded(remoteModel)
                    )
                    translator = Translation.getClient(
                        TranslatorOptions.Builder()
                            .setSourceLanguage(com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH)
                            .setTargetLanguage(com.google.mlkit.nl.translate.TranslateLanguage.ARABIC)
                            .build()
                    )
                    if (translationReady) {
                        emitStatus("نموذج ترجمة ML Kit الإنجليزية إلى العربية موجود مسبقاً.")
                    } else {
                        emitStatus("جارٍ تنزيل نموذج الترجمة العربية للاستخدام دون إنترنت…")
                        ensureTranslationModel(translator)
                    }
                    emitStatus("اكتمل تجهيز نموذج Google الصوتي والترجمة العربية.")
                } catch (error: LinkageError) {
                    failure = IllegalStateException(
                        "تعذر تهيئة محرك Google ML Kit Speech Recognition على هذا الجهاز",
                        error
                    )
                } catch (error: Exception) {
                    failure = error
                } finally {
                    runCatching { translator?.close() }
                    preparing.set(false)
                    if (failure != null) {
                        emitStatus("تعذر تجهيز محركات الترجمة الصوتية: ${failure.message ?: "خطأ غير معروف"}")
                    }
                    val success = failure == null
                    mainHandler.post {
                        if (!closed.get()) onFinished(success)
                    }
                }
            }
        } catch (error: Exception) {
            preparing.set(false)
            emitStatus("تعذر بدء تجهيز محركات الترجمة الصوتية: ${error.message ?: "خطأ غير معروف"}")
            onFinished(false)
        }
    }


    fun start() {
        if (closed.get() || !running.compareAndSet(false, true)) return

        // Share the active console/game target with the OCR translation path.
        gameTranslationPackManager.setConsoleTarget(consoleHost, isPs5)
        gameTranslationPackManager.refreshAsync(force = false) {
            refreshActiveGameIfDue(force = true)
        }
        queue.clear()
        audioDiscontinuity.set(false)
        firstPcmReported.set(false)
        firstPcmAtElapsedMs.set(0L)
        audioGenerationStartedAtMs.set(SystemClock.elapsedRealtime())
        accepting.set(true)
        val workerId = workerIds.incrementAndGet()
        activeWorkerId.set(workerId)
        // PSLINK_AUDIO_WORKER_START_GUARD_V1: executor shutdown must not leave a phantom running state.
        try {
            executor.execute { runRecognition(workerId) }
        } catch (error: java.util.concurrent.RejectedExecutionException) {
            if (activeWorkerId.get() == workerId) {
                accepting.set(false)
                running.set(false)
                emitStatus("تعذر بدء محرك الترجمة الصوتية: ${error.message ?: "منفذ المحرك مغلق"}")
            }
        }
    }

    /** Called directly from Chiaki's decoded-audio callback; this method never blocks. */
    fun offerPcm(data: ByteArray, sampleRate: Int, channels: Int, ptsNs: Long) {
        if (!running.get() || !accepting.get() || data.isEmpty()) return
        val invalidReason = when {
            ptsNs <= 0L -> "Chiaki أرسل طابعاً زمنياً غير صالح للصوت"
            sampleRate !in 8_000..96_000 -> "Chiaki أرسل معدل عينات صوت غير مدعوم: ${sampleRate}Hz"
            channels !in 1..8 -> "Chiaki أرسل عدداً غير مدعوم من قنوات الصوت: $channels"
            data.size > MAX_PCM_CHUNK_BYTES -> "حجم كتلة صوت Chiaki تجاوز الحد الآمن: ${data.size} bytes"
            data.size % (channels * 2) != 0 -> "كتلة صوت Chiaki ليست PCM16 مكتملة: ${data.size} bytes / $channels channels"
            else -> null
        }
        if (invalidReason != null) {
            if (invalidPcmReported.compareAndSet(false, true)) emitStatus("تعذر تمرير صوت اللعبة إلى محرك الترجمة: $invalidReason")
            return
        }
        val chunk = PcmChunk(data.copyOf(), sampleRate, channels, streamGeneration.get())
        val queued = if (queue.offer(chunk)) {
            true
        } else {
            // PSLINK_AUDIO_QUEUE_DROP_OLDEST_V2: discard only the oldest queued chunk.
            // Reset ASR before consuming the remaining audio so text cannot bridge the gap.
            audioDiscontinuity.set(true)
            queue.poll()
            val accepted = queue.offer(chunk)
            val dropped = droppedPcmChunks.incrementAndGet()
            if (dropped == 1L || dropped % 50L == 0L) {
                emitStatus("محرك الصوت يتأخر عن البث؛ أُسقطت كتل صوت قديمة: $dropped")
            }
            accepted
        }
        if (queued && firstPcmReported.compareAndSet(false, true)) {
            firstPcmAtElapsedMs.set(SystemClock.elapsedRealtime())
            emitStatus("تم استقبال صوت اللعبة من Chiaki (${sampleRate}Hz، $channels قناة)؛ يجري تحويله إلى 16kHz أحادي وتحليل الحوار…")
        }
    }

    fun pause() {
        if (!running.get()) return
        accepting.set(false)
        audioGenerationStartedAtMs.set(0L)
        firstPcmReported.set(false)
        firstPcmAtElapsedMs.set(0L)
        streamGeneration.incrementAndGet()
        queue.clear()
        audioDiscontinuity.set(false)
        translationEpoch.incrementAndGet()
        clearDialogueContext()
        clearCaptions()
    }

    fun resume() {
        if (running.get() && !closed.get()) {
            refreshActiveGameIfDue()
            firstPcmReported.set(false)
            firstPcmAtElapsedMs.set(0L)
            audioGenerationStartedAtMs.set(SystemClock.elapsedRealtime())
            accepting.set(true)
        }
    }

    fun stop() {
        accepting.set(false)
        audioGenerationStartedAtMs.set(0L)
        firstPcmReported.set(false)
        firstPcmAtElapsedMs.set(0L)
        queue.clear()
        audioDiscontinuity.set(false)
        streamGeneration.incrementAndGet()
        translationEpoch.incrementAndGet()
        clearDialogueContext()
        val workerId = activeWorkerId.get()
        running.set(false)
        clearCaptions()
        if (workerId == 0L) return
    }

    override fun close() {
        if (!closed.compareAndSet(false, true)) return
        stop()
        executor.shutdownNow()
        gamePackRefreshExecutor.shutdownNow()
    }

    // Poll PS5 game identity off the ASR and translation workers.
    // The manager is shared with OCR; polling is throttled to one check per 45 seconds.
    private fun refreshActiveGameIfDue(force: Boolean = false) {
        if (!isPs5 || closed.get()) return

        val now = SystemClock.elapsedRealtime()
        while (true) {
            val previous = lastGamePackRefreshElapsedMs.get()
            if (!force && now - previous < 45_000L) return
            if (lastGamePackRefreshElapsedMs.compareAndSet(previous, now)) break
        }

        try {
            gamePackRefreshExecutor.execute {
                if (!closed.get()) {
                    runCatching { gameTranslationPackManager.updateActiveGame() }
                }
            }
        } catch (_: java.util.concurrent.RejectedExecutionException) {
            // The stream is closing; do not affect ASR or translation.
        }
    }

    private data class RecognizedSegment(
        val text: String,
        val generation: Long,
        val receivedAtMs: Long
    )

    private data class TranslationRequest(
        val text: String,
        val generation: Long,
        val previousDialogue: List<String>
    )

    // PSLINK_AMERICAN_DIALOGUE_CONTEXT_V1: bounded context for reviewed idiom disambiguation.
    private val dialogueContextLock = Any()
    private val dialogueContext = java.util.ArrayDeque<String>()

    private fun clearDialogueContext() {
        synchronized(dialogueContextLock) { dialogueContext.clear() }
    }

    // PSLINK_AUDIO_TRANSLATION_SESSION_V3: completed utterances only; partial ASR hypotheses never enter ML Kit.
    private inner class TranslationSession(
        private val translator: Translator,
        private val workerId: Long
    ) : AutoCloseable {
        // Final utterances are retained in FIFO order; interim hypotheses are coalesced to the newest.
        // Completed utterances are translated in FIFO order; no unstable ASR hypothesis is published.
        private val finals = LinkedBlockingDeque<TranslationRequest>()
        private val modelReady = AtomicBoolean(false)
        private val pumping = AtomicBoolean(false)
        private val closed = AtomicBoolean(false)
        private val executor = Executors.newSingleThreadExecutor { runnable ->
            Thread(runnable, "PSLink-Audio-Translation").apply { isDaemon = true }
        }

        init {
            emitStatus("جارٍ تجهيز نموذج الترجمة الإنجليزية إلى العربية بالتوازي مع تحليل الصوت…")
            try {
                executor.execute {
                    val preparation = runCatching { ensureTranslationModel(translator) }
                    if (closed.get()) return@execute
                    preparation.onSuccess {
                        modelReady.set(true)
                        emitStatus("نموذج الترجمة العربية جاهز؛ تستمر ترجمة الحوار الصوتي.")
                        pump()
                    }.onFailure { error ->
                        emitStatus("تعذر تجهيز نموذج الترجمة العربية: ${error.message ?: "خطأ غير معروف"}")
                    }
                }
            } catch (error: java.util.concurrent.RejectedExecutionException) {
                if (!closed.get()) emitStatus("تعذر بدء تجهيز نموذج الترجمة العربية: ${error.message ?: "خطأ غير معروف"}")
            }
        }

        fun offerFinal(text: String, generation: Long) {
            val clean = text.trim().take(MAX_UTTERANCE_CHARS)
            if (clean.length < 2 || closed.get()) return
            val now = SystemClock.elapsedRealtime()
            if (clean.equals(lastFinalText, ignoreCase = true) && now - lastFinalAtMs < DUPLICATE_WINDOW_MS) return
            lastFinalText = clean
            lastFinalAtMs = now

            val previousDialogue = synchronized(dialogueContextLock) {
                val snapshot = dialogueContext.toList()
                dialogueContext.addLast(clean)
                while (dialogueContext.size > MAX_DIALOGUE_CONTEXT) dialogueContext.removeFirst()
                snapshot
            }
            finals.offerLast(TranslationRequest(clean, generation, previousDialogue))
            pump()
        }

        private fun pump() {
            if (closed.get() || !modelReady.get() || !pumping.compareAndSet(false, true)) return
            try {
                executor.execute {
                    val request = finals.pollFirst()
                    if (request == null) {
                        pumping.set(false)
                        if (finals.isNotEmpty()) pump()
                        return@execute
                    }
                    if (!isRequestCurrent(request)) {
                        pumping.set(false)
                        pump()
                        return@execute
                    }

                    // PSLINK_AMERICAN_CONTEXT_DICTIONARY_V1: only reviewed exact/contextual matches override Google text translation.
                    // Private local lookup: only context metadata reaches the phrase rules.
                    val corpusContext = runCatching {
                        dialogueCorpusStore.lookupContext(request.text, request.previousDialogue)
                    }.getOrDefault(DialogueContextSnapshot.UNKNOWN)
                    val contextualArabic = GameDialogueLexicon.contextualOverride(
                        request.text,
                        request.previousDialogue,
                        corpusContext
                    )
                    if (!contextualArabic.isNullOrBlank()) {
                        publishTranslatedCaption(request.text, contextualArabic, clearAfter = true)
                        emitStatus("فسّر قاموس PS-Link تعبيرًا أمريكيًا معروفًا.")
                        pumping.set(false)
                        pump()
                        return@execute
                    }

                    // Match recognized dialogue against the same game pack used by OCR.
                    // Existing reviewed dialogue-context rules remain higher priority.
                    refreshActiveGameIfDue()
                    val gamePackArabic = runCatching {
                        gameTranslationPackManager.lookupArabic(request.text)
                    }.getOrNull()

                    if (!gamePackArabic.isNullOrBlank()) {
                        publishTranslatedCaption(
                            request.text,
                            gamePackArabic,
                            clearAfter = true
                        )
                        emitStatus("استُخدمت ترجمة حزمة اللعبة للنص المتعرّف عليه.")
                        pumping.set(false)
                        pump()
                        return@execute
                    }

                    // Unmatched recognized text is translated by Google ML Kit without forced rewriting.
                    val translationTask = try {
                        // PSLINK_NO_PROFANITY_REDACTION_V1: pass the recognized source utterance to Google ML Kit unchanged; do not apply app-level profanity redaction.
                        translator.translate(request.text)
                    } catch (error: Exception) {
                        emitTranslationError(error, request)
                        pumping.set(false)
                        pump()
                        return@execute
                    }
                    translationTask.addOnCompleteListener { task ->
                        try {
                            if (task.isSuccessful) {
                                val translated = task.result?.trim().orEmpty()
                                if (translated.isNotBlank() && isRequestCurrent(request)) {
                                    publishTranslatedCaption(request.text, translated, clearAfter = true)
                                    emitStatus("أُرسلت الترجمة العربية إلى شاشة اللعبة.")
                                }
                            } else {
                                emitTranslationError(task.exception ?: IllegalStateException("ML Kit translation failed"), request)
                            }
                        } finally {
                            pumping.set(false)
                            pump()
                        }
                    }
                }
            } catch (_: java.util.concurrent.RejectedExecutionException) {
                pumping.set(false)
            }
        }

        private fun isRequestCurrent(request: TranslationRequest): Boolean {
            return !closed.get() && isWorkerActive(workerId) && accepting.get() &&
                streamGeneration.get() == request.generation
        }

        private fun emitTranslationError(error: Throwable, request: TranslationRequest) {
            if (isWorkerActive(workerId) && accepting.get() && streamGeneration.get() == request.generation) {
                emitStatus("تعذرت ترجمة الحوار: ${error.message ?: "خطأ في خدمة الترجمة"}")
            }
        }

        override fun close() {
            if (!closed.compareAndSet(false, true)) return
            finals.clear()
            executor.shutdownNow()
        }
    }

    private fun runRecognition(workerId: Long) {
        var asr: GoogleMlKitStreamingAsr? = null
        var translator: Translator? = null
        var translationSession: TranslationSession? = null
        var failure: Exception? = null
        val resampler = StreamingMonoResampler()
        // ASR emits text, not PCM; retain every completed segment in FIFO order.
        val recognizedSegments = LinkedBlockingQueue<RecognizedSegment>()
        val lastPartialActivityAtMs = AtomicLong(0L)
        // Any terminal Google stream/pipe error must terminate this worker, not leave a dead recognizer marked running.
        val recognizerFailure = java.util.concurrent.atomic.AtomicReference<Throwable?>(null)
        val phraseCountAtWorkerStart = recognizedPhraseCount.get()
        var pcmArrivalWarningReported = false
        var speechResultWarningReported = false
        var currentGeneration = -1L

        try {
            emitStatus("جارٍ تحميل نموذج Google ML Kit Speech Recognition Basic…")
            if (!isWorkerActive(workerId)) return

            asr = GoogleMlKitStreamingAsr(
                appContext,
                onFinalText = { recognizedText ->
                    val rawText = recognizedText.trim()
                    if (rawText.isNotEmpty() && isWorkerActive(workerId) && accepting.get()) {
                        val item = RecognizedSegment(
                            rawText,
                            streamGeneration.get(),
                            SystemClock.elapsedRealtime()
                        )
                        recognizedSegments.offer(item)
                        val phraseNumber = recognizedPhraseCount.incrementAndGet()
                        if (phraseNumber == 1L || phraseNumber % 10L == 0L) {
                            emitStatus("تعرّف Google ML Kit على جملة حوار إنجليزية ($phraseNumber)؛ جارٍ ترجمتها…")
                        }
                    }
                },
                onPartialText = { recognizedText ->
                    if (recognizedText.isNotBlank() && isWorkerActive(workerId) && accepting.get()) {
                        // Partial callbacks are timing signals only; they are never translated.
                        lastPartialActivityAtMs.set(SystemClock.elapsedRealtime())
                    }
                },
                onStatus = { message -> emitStatus(message) },
                onError = { error ->
                    if (isWorkerActive(workerId)) {
                        recognizerFailure.compareAndSet(null, error)
                        emitStatus("توقف مسار تعرف Google ML Kit على الصوت: ${error.message ?: "خطأ غير معروف"}")
                    }
                }
            )
            asr.loadAndStart()

            val activeTranslator = Translation.getClient(
                TranslatorOptions.Builder()
                    .setSourceLanguage(com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH)
                    .setTargetLanguage(com.google.mlkit.nl.translate.TranslateLanguage.ARABIC)
                    .build()
            )
            translator = activeTranslator
            // Prepare ML Kit on the dedicated translation executor; PCM consumption continues meanwhile.
            translationSession = TranslationSession(activeTranslator, workerId)
            if (!isWorkerActive(workerId)) return

            lastFinalText = ""
            lastFinalAtMs = 0L
            emitStatus(if (firstPcmReported.get()) {
                "تم استقبال صوت اللعبة؛ Google ML Kit Speech Recognition Basic يحلل الحوار الإنجليزي محلياً"
            } else {
                "Google ML Kit Speech Recognition Basic جاهز؛ بانتظار صوت اللعبة المفكوك من Chiaki…"
            })

            val recognitionLoopStartedAtMs = SystemClock.elapsedRealtime()
            var pendingUtterance = ""
            var pendingUtteranceAtMs = 0L

            fun submitPendingUtterance() {
                val sentence = pendingUtterance.trim()
                if (sentence.length >= 2 && currentGeneration >= 0L) {
                    translationSession?.offerFinal(sentence, currentGeneration)
                }
                pendingUtterance = ""
                pendingUtteranceAtMs = 0L
            }

            // PSLINK_AUDIO_FINAL_UTTERANCE_LOOP_V1: sentence boundaries and quiet gaps gate translation.
            while (isWorkerActive(workerId)) {
                recognizerFailure.getAndSet(null)?.let { error ->
                    throw IllegalStateException("تعطل مجرى Google الصوتي؛ أُوقفت جلسة الترجمة بدلاً من إبقائها عالقة", error)
                }
                val chunk = queue.poll(120, TimeUnit.MILLISECONDS)
                if (chunk != null && (!accepting.get() || chunk.generation != streamGeneration.get())) {
                    continue
                }

                // A lost PCM block is a hard ASR boundary. Clear all text buffered on the old stream.
                if (audioDiscontinuity.getAndSet(false)) {
                    if (currentGeneration >= 0L && (chunk == null || chunk.generation == currentGeneration)) {
                        asr.resetStream()
                    }
                    recognizedSegments.clear()
                    resampler.reset()
                    pendingUtterance = ""
                    clearDialogueContext()
                    pendingUtteranceAtMs = 0L
                    lastPartialActivityAtMs.set(0L)
                    lastFinalText = ""
                    lastFinalAtMs = 0L
                    emitStatus("حدث انقطاع في تدفق صوت اللعبة؛ أُعيد ضبط التعرف لمنع دمج كلمات غير متصلة.")
                }

                if (chunk != null && chunk.generation != currentGeneration) {
                    if (currentGeneration >= 0L) {
                        // Reset Google recognition so PCM from different pause/session generations cannot join.
                        asr.resetStream()
                    }
                    recognizedSegments.clear()
                    resampler.reset()
                    pendingUtterance = ""
                    clearDialogueContext()
                    pendingUtteranceAtMs = 0L
                    lastPartialActivityAtMs.set(0L)
                    lastFinalText = ""
                    lastFinalAtMs = 0L
                    currentGeneration = chunk.generation
                }

                if (chunk != null) {
                    val mono16kPcm = resampler.convert(chunk.bytes, chunk.sampleRate, chunk.channels)
                    if (mono16kPcm.isNotEmpty()) {
                        // Google ML Kit expects raw mono PCM16; the helper converts signed 16-bit LE.
                        if (!asr.addPcm16Le(mono16kPcm, TARGET_SAMPLE_RATE)) {
                            // Queue overflow means a real-time audio gap; reset ASR before joining later speech.
                            audioDiscontinuity.set(true)
                        }
                    }
                }

                while (true) {
                    val segment = recognizedSegments.poll() ?: break
                    if (segment.generation != currentGeneration) continue

                    if (pendingUtterance.isNotBlank()) {
                        val gapSincePreviousFinal = (segment.receivedAtMs - pendingUtteranceAtMs).coerceAtLeast(0L)
                        if (isSentenceTerminated(pendingUtterance) ||
                            gapSincePreviousFinal >= SENTENCE_QUIET_WINDOW_MS) {
                            submitPendingUtterance()
                        }
                    }

                    pendingUtterance = mergeSpeechSegments(pendingUtterance, segment.text)
                        .take(MAX_UTTERANCE_CHARS)
                    pendingUtteranceAtMs = segment.receivedAtMs

                    if (isSentenceTerminated(pendingUtterance) ||
                        pendingUtterance.length >= MAX_UTTERANCE_CHARS) {
                        submitPendingUtterance()
                    }
                }

                // PSLINK_AUDIO_PIPELINE_WATCHDOG_V1: make a silent/broken stage visible.
                val nowElapsedMs = SystemClock.elapsedRealtime()
                val generationStartedAtMs = audioGenerationStartedAtMs.get()
                if (accepting.get() && !firstPcmReported.get() && !pcmArrivalWarningReported &&
                    generationStartedAtMs > 0L && nowElapsedMs - generationStartedAtMs >= PCM_ARRIVAL_TIMEOUT_MS) {
                    pcmArrivalWarningReported = true
                    emitStatus("محرك Google يعمل، لكنه لم يستقبل صوت PCM من Chiaki خلال المهلة. مسار التقاط صوت اللعبة لا يرسل عينات إلى محرك الترجمة.")
                }
                val latestSpeechSignalAtMs = maxOf(
                    recognitionLoopStartedAtMs,
                    firstPcmAtElapsedMs.get(),
                    lastPartialActivityAtMs.get()
                )
                if (accepting.get() && firstPcmReported.get() && !speechResultWarningReported &&
                    recognizedPhraseCount.get() == phraseCountAtWorkerStart &&
                    nowElapsedMs - latestSpeechSignalAtMs >= SPEECH_RESULT_TIMEOUT_MS) {
                    speechResultWarningReported = true
                    emitStatus("وصل صوت PCM من Chiaki، لكن Google ML Kit لم يُخرج نصًا إنجليزيًا بعد. افحص جاهزية نموذج التعرف ومستوى صوت اللعبة.")
                }
                val lastSpeechActivityAtMs = maxOf(
                    pendingUtteranceAtMs,
                    lastPartialActivityAtMs.get()
                )
                if (pendingUtterance.isNotBlank() &&
                    nowElapsedMs - lastSpeechActivityAtMs >= SENTENCE_QUIET_WINDOW_MS) {
                    submitPendingUtterance()
                }
            }
        } catch (interrupted: InterruptedException) {
            Thread.currentThread().interrupt()
        } catch (error: LinkageError) {
            failure = IllegalStateException(
                "تعذر تهيئة محرك Google ML Kit Speech Recognition على هذا الجهاز",
                error
            )
        } catch (error: Exception) {
            failure = error
        } finally {
            runCatching { translationSession?.close() }
            runCatching { asr?.close() }
            runCatching { translator?.close() }
            // PSLINK_AUDIO_WORKER_OWNED_CLEANUP_V1: an old worker must never disable a newer session.
            if (activeWorkerId.get() == workerId) {
                accepting.set(false)
                running.set(false)
                if (failure != null && !closed.get()) {
                    emitStatus("تعذر تشغيل الترجمة الصوتية: ${failure.message ?: "خطأ في محرك الصوت"}")
                } else if (!closed.get()) {
                    emitStatus("الترجمة الصوتية متوقفة")
                }
            }
        }
    }

    // PSLINK_AUDIO_TRANSLATION_MODEL_DOWNLOAD_SERIALIZED_V1
    private fun ensureTranslationModel(translator: Translator) {
        TRANSLATION_MODEL_LOCK.withLock {
            Tasks.await(translator.downloadModelIfNeeded(DownloadConditions.Builder().build()))
        }
    }

    private fun isWorkerActive(workerId: Long): Boolean =
        running.get() && activeWorkerId.get() == workerId && !closed.get()

    // PSLINK_AUDIO_SENTENCE_COALESCER_V4: merge final Google ML Kit lines without duplicate boundary words.
    private fun isSentenceTerminated(text: String): Boolean {
        val value = text.trim().trimEnd('\"', '”', '’', ')', ']', '}')
        val terminal = value.lastOrNull()
        return terminal == '.' || terminal == '!' || terminal == '?' ||
            terminal == '…' || terminal == '؟'
    }

    private fun mergeSpeechSegments(current: String, next: String): String {
        val left = current.trim()
        val right = next.trim()
        if (left.isEmpty()) return right
        if (right.isEmpty()) return left

        fun words(value: String) = value.split(Regex("\\s+")).filter { it.isNotBlank() }
        fun key(word: String) = word.lowercase().trim { !it.isLetterOrDigit() && it != '\'' }

        val leftWords = words(left)
        val rightWords = words(right)
        val leftKeys = leftWords.map(::key)
        val rightKeys = rightWords.map(::key)
        if (leftKeys == rightKeys) return left
        if (leftKeys.size >= rightKeys.size && leftKeys.takeLast(rightKeys.size) == rightKeys) return left
        if (rightKeys.size >= leftKeys.size && rightKeys.take(leftKeys.size) == leftKeys) return right

        val maxOverlap = minOf(10, leftWords.size, rightWords.size)
        for (overlap in maxOverlap downTo 1) {
            if (leftKeys.takeLast(overlap) == rightKeys.take(overlap)) {
                return (left + " " + rightWords.drop(overlap).joinToString(" ")).trim()
            }
        }
        return "$left $right"
    }

    // PSLINK_AUDIO_STOP_RACE_FIX_V1: captions are now published by TranslationSession callbacks.

    // PSLINK_AUDIO_CAPTION_HISTORY_V2: retain recent final lines and keep one evolving preview.
    private fun publishTranslatedCaption(
        source: String,
        translatedValue: String,
        clearAfter: Boolean = true
    ) {
        val translated = translatedValue.trim().take(MAX_TRANSLATED_CHARS)
        if (translated.isBlank()) return
        synchronized(captionPublicationLock) {
            if (closed.get() || !running.get() || !accepting.get()) return
            val line = LiveGameTranslator.CaptionLine(
                source = source.trim().take(MAX_UTTERANCE_CHARS),
                translated = translated,
                left = 0.04f,
                top = 0.78f,
                right = 0.96f,
                bottom = 0.97f,
                sourceType = LiveGameTranslator.CaptionSource.AUDIO
            )
            if (clearAfter) {
                partialAudioCaption = null
                val expiresAt = SystemClock.elapsedRealtime() + captionVisibleDurationMs(translated)
                audioCaptionHistory.addLast(AudioCaptionEntry(line, expiresAt))
                while (audioCaptionHistory.size > MAX_AUDIO_CAPTION_HISTORY) {
                    audioCaptionHistory.removeFirst()
                }
                mainHandler.postDelayed({ pruneExpiredAudioCaptions() }, captionVisibleDurationMs(translated) + 30L)
            } else {
                partialAudioCaption = line
            }
            publishAudioCaptionSnapshotLocked()
        }
    }

    private fun publishAudioCaptionSnapshotLocked() {
        val lines = ArrayList<LiveGameTranslator.CaptionLine>(audioCaptionHistory.size + 1)
        val iterator = audioCaptionHistory.iterator()
        while (iterator.hasNext()) lines.add(iterator.next().line)
        partialAudioCaption?.let { lines.add(it) }
        val generation = captionGeneration.incrementAndGet()
        val timestampNs = System.nanoTime()
        mainHandler.post {
            if (!closed.get() && captionGeneration.get() == generation) onCaption(lines)
        }
        runCatching { tvClient?.sendCaptions(lines, timestampNs) }
            .onFailure { emitStatus("تعذر إرسال الترجمة إلى التلفاز: ${it.message ?: "خطأ في الاتصال"}") }
        runCatching { PhoneReceiverServer.publishCaptionsToReceivers(lines, timestampNs) }
            .onFailure { emitStatus("تعذر إرسال الترجمة إلى المتصفح: ${it.message ?: "خطأ في الاتصال"}") }
    }

    private fun pruneExpiredAudioCaptions() {
        synchronized(captionPublicationLock) {
            if (closed.get() || !running.get() || !accepting.get()) return
            val now = SystemClock.elapsedRealtime()
            var changed = false
            val iterator = audioCaptionHistory.iterator()
            while (iterator.hasNext()) {
                if (iterator.next().expiresAtElapsedMs <= now) {
                    iterator.remove()
                    changed = true
                }
            }
            if (changed) publishAudioCaptionSnapshotLocked()
        }
    }

    private fun captionVisibleDurationMs(text: String): Long {
        val wordCount = text.trim().split(Regex("\\s+")).count { it.isNotBlank() }
        return (2_100L + wordCount * 330L).coerceIn(2_600L, 7_800L)
    }

    private fun clearCaptions() {
        synchronized(captionPublicationLock) {
            audioCaptionHistory.clear()
            partialAudioCaption = null
            val generation = captionGeneration.incrementAndGet()
            publishClearLocked(generation)
        }
    }

    private fun publishClearLocked(generation: Long) {
        val timestampNs = System.nanoTime()
        mainHandler.post {
            if (!closed.get() && captionGeneration.get() == generation) onCaption(emptyList())
        }
        runCatching { tvClient?.sendCaptions(emptyList(), timestampNs) }
        runCatching { PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), timestampNs) }
    }

    private fun emitStatus(message: String) {
        if (closed.get()) return
        mainHandler.post { if (!closed.get()) onStatus(message) }
    }

    // PSLINK_AUDIO_ASR_BANDLIMITED_RESAMPLER_V1
    internal class StreamingMonoResampler {
        private var inputRate = 0
        private var inputFrames = 0L
        private var nextOutputPosition = 0.0
        private var previousSample = 0.0
        private var hasPrevious = false
        private var filterCoefficients = doubleArrayOf(1.0)
        private var filterHistory = doubleArrayOf(0.0)
        private var filterWriteIndex = 0

        fun reset() {
            inputRate = 0
            inputFrames = 0L
            nextOutputPosition = 0.0
            previousSample = 0.0
            hasPrevious = false
            filterCoefficients = doubleArrayOf(1.0)
            filterHistory = doubleArrayOf(0.0)
            filterWriteIndex = 0
        }

        fun convert(pcm: ByteArray, sampleRate: Int, channels: Int): ByteArray {
            if (sampleRate !in 8_000..96_000 || channels !in 1..8 || pcm.size % (channels * 2) != 0) return ByteArray(0)
            if (inputRate != sampleRate) {
                reset()
                inputRate = sampleRate
                configureLowPass(sampleRate)
            }
            val frames = pcm.size / (channels * 2)
            if (frames == 0) return ByteArray(0)
            val mono = DoubleArray(frames)
            var offset = 0
            for (frame in 0 until frames) {
                var sum = 0
                for (channel in 0 until channels) {
                    val low = pcm[offset++].toInt() and 0xff
                    val high = pcm[offset++].toInt()
                    sum += ((high shl 8) or low).toShort().toInt()
                }
                mono[frame] = sum.toDouble() / channels
            }

            // Anti-alias before reducing 22.05/24/32/44.1/48/96 kHz to 16 kHz.
            val filtered = applyLowPass(mono)
            val start = inputFrames.toDouble()
            val end = start + frames
            val step = sampleRate.toDouble() / TARGET_SAMPLE_RATE.toDouble()
            val output = ByteArrayOutputStream((frames * TARGET_SAMPLE_RATE / sampleRate + 4) * 2)
            var position = nextOutputPosition
            while (position < end) {
                val relative = position - start
                val sample = if (relative < 0.0) {
                    if (!hasPrevious || filtered.isEmpty()) break
                    val fraction = (relative + 1.0).coerceIn(0.0, 1.0)
                    previousSample + (filtered[0] - previousSample) * fraction
                } else {
                    val left = floor(relative).toInt()
                    if (left < 0 || left + 1 >= filtered.size) break
                    val fraction = relative - left
                    filtered[left] + (filtered[left + 1] - filtered[left]) * fraction
                }
                val value = sample.roundToInt().coerceIn(Short.MIN_VALUE.toInt(), Short.MAX_VALUE.toInt())
                output.write(value and 0xff)
                output.write((value shr 8) and 0xff)
                position += step
            }
            nextOutputPosition = position
            inputFrames += frames
            previousSample = filtered.last()
            hasPrevious = true
            return output.toByteArray()
        }

        private fun configureLowPass(sampleRate: Int) {
            if (sampleRate <= TARGET_SAMPLE_RATE) {
                filterCoefficients = doubleArrayOf(1.0)
                filterHistory = doubleArrayOf(0.0)
                filterWriteIndex = 0
                return
            }
            val tapCount = RESAMPLER_FILTER_TAPS
            val cutoffHz = minOf(TARGET_SAMPLE_RATE * 0.45, sampleRate * 0.45)
            val normalizedCutoff = cutoffHz / sampleRate.toDouble()
            val coefficients = DoubleArray(tapCount)
            val center = (tapCount - 1) / 2.0
            for (index in 0 until tapCount) {
                val offset = index - center
                val x = 2.0 * normalizedCutoff * offset
                val sinc = if (abs(x) < 1e-12) 1.0 else sin(PI * x) / (PI * x)
                val ideal = 2.0 * normalizedCutoff * sinc
                val phase = 2.0 * PI * index / (tapCount - 1)
                val window = 0.42 - 0.5 * cos(phase) + 0.08 * cos(2.0 * phase)
                coefficients[index] = ideal * window
            }
            val total = coefficients.sum()
            if (total != 0.0) {
                for (index in coefficients.indices) coefficients[index] /= total
            }
            filterCoefficients = coefficients
            filterHistory = DoubleArray(tapCount)
            filterWriteIndex = 0
        }

        private fun applyLowPass(input: DoubleArray): DoubleArray {
            if (filterCoefficients.size == 1) return input
            val output = DoubleArray(input.size)
            for (index in input.indices) {
                filterHistory[filterWriteIndex] = input[index]
                var historyIndex = filterWriteIndex
                var value = 0.0
                for (tap in filterCoefficients.indices) {
                    value += filterCoefficients[tap] * filterHistory[historyIndex]
                    historyIndex = if (historyIndex == 0) filterHistory.lastIndex else historyIndex - 1
                }
                output[index] = value
                filterWriteIndex = (filterWriteIndex + 1) % filterHistory.size
            }
            return output
        }
    }

    companion object {
        private val MODEL_INSTALL_LOCK = ReentrantLock()
        private val TRANSLATION_MODEL_LOCK = ReentrantLock()
        private const val RESAMPLER_FILTER_TAPS = 63
        private const val TARGET_SAMPLE_RATE = 16_000
        private const val MAX_PCM_CHUNK_BYTES = 256 * 1024
        private const val MAX_SUPPORTED_PCM_CHANNELS = 8
        private const val MAX_UTTERANCE_CHARS = 500
        private const val MAX_TRANSLATED_CHARS = 700
        private const val DUPLICATE_WINDOW_MS = 1_200L
        private const val SENTENCE_QUIET_WINDOW_MS = 420L
        private const val PCM_ARRIVAL_TIMEOUT_MS = 5_000L
        private const val SPEECH_RESULT_TIMEOUT_MS = 12_000L
        private const val MAX_AUDIO_CAPTION_HISTORY = 3
        private const val MAX_DIALOGUE_CONTEXT = 5
    }
}
