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
import org.json.JSONObject
import org.vosk.Model
import org.vosk.Recognizer
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.File
import java.io.FileOutputStream
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicLong
import java.util.zip.ZipInputStream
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
    private val onStatus: (String) -> Unit
) : AutoCloseable {
    private val appContext = context.applicationContext
    private data class PcmChunk(
        val bytes: ByteArray,
        val sampleRate: Int,
        val channels: Int,
        val generation: Long
    )

    private val queue = ArrayBlockingQueue<PcmChunk>(40)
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
    // PSLINK_AUDIO_SENTENCE_COALESCER_V2: only completed speech segments are published; evolving ASR hypotheses stay private.
    private val firstPcmReported = AtomicBoolean(false)
    // PSLINK_AUDIO_STOP_RACE_FIX_V1: serialize caption publish/clear against stop and stale timers.
    private val captionPublicationLock = Any()

    val isRunning: Boolean get() = running.get()

    // PSLINK_AUDIO_MODEL_PRELOAD_V1: prepare both offline models before a game session.
    fun prepareAssets(onFinished: (Boolean) -> Unit = {}) {
        if (closed.get() || running.get() || !preparing.compareAndSet(false, true)) return
        try {
            executor.execute {
                var translator: Translator? = null
                var failure: Exception? = null
                try {
                    emitStatus("جارٍ فحص ملفات محركات الترجمة الصوتية…")
                    val expectedDirectory = File(
                        File(appContext.noBackupFilesDir, "pslink-models"),
                        MODEL_DIRECTORY
                    )
                    val voskReady = hasRequiredModelFiles(expectedDirectory)
                    // English is built into ML Kit; Arabic is the model that must be downloaded.
                    val remoteModel = TranslateRemoteModel.Builder(
                        com.google.mlkit.nl.translate.TranslateLanguage.ARABIC
                    ).build()
                    val translationReady = Tasks.await(
                        RemoteModelManager.getInstance().isModelDownloaded(remoteModel)
                    )
                    if (!voskReady || !translationReady) {
                        emitStatus("سيتم تنزيل النماذج عبر اتصال الإنترنت المتاح؛ قد يستهلك نموذج Vosk نحو 40 ميغابايت.")
                    }

                    val modelDirectory = if (voskReady) {
                        emitStatus("نموذج Vosk موجود مسبقًا؛ لا حاجة لإعادة تنزيله.")
                        expectedDirectory
                    } else {
                        ensureModelDirectory()
                    }
                    if (!hasRequiredModelFiles(modelDirectory)) {
                        throw IllegalStateException("ملفات نموذج Vosk غير مكتملة")
                    }
                    // PSLINK_ASR_MODEL_RUNTIME_VALIDATION_V1
                    val validationModel = Model(modelDirectory.absolutePath)
                    validationModel.close()
                    emitStatus("اكتمل فحص ملفات وفتح نموذج Vosk.")

                    translator = Translation.getClient(
                        TranslatorOptions.Builder()
                            .setSourceLanguage(com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH)
                            .setTargetLanguage(com.google.mlkit.nl.translate.TranslateLanguage.ARABIC)
                            .build()
                    )
                    if (translationReady) {
                        emitStatus("نموذج ترجمة ML Kit موجود مسبقًا؛ لا حاجة لإعادة تنزيله.")
                    } else {
                        emitStatus("جارٍ تنزيل نموذج ترجمة ML Kit الإنجليزية إلى العربية…")
                        ensureTranslationModel(translator)
                    }
                    emitStatus("اكتمل تجهيز محركي الترجمة الصوتية. الترجمة الصوتية جاهزة للاستخدام.")
                } catch (error: LinkageError) {
                    failure = IllegalStateException(
                        "مكتبة Vosk الأصلية غير متاحة لمعمارية هذا الجهاز أو تعذر تحميلها",
                        error
                    )
                } catch (error: Exception) {
                    failure = error
                } finally {
                    runCatching { translator?.close() }
                    preparing.set(false)
                    if (failure != null) {
                        emitStatus("تعذر تجهيز نماذج الترجمة الصوتية: ${failure.message ?: "خطأ غير معروف"}")
                    }
                    val success = failure == null
                    mainHandler.post {
                        if (!closed.get()) onFinished(success)
                    }
                }
            }
        } catch (error: Exception) {
            preparing.set(false)
            emitStatus("تعذر بدء تجهيز نماذج الترجمة الصوتية: ${error.message ?: "خطأ غير معروف"}")
            onFinished(false)
        }
    }


    fun start() {
        if (closed.get() || !running.compareAndSet(false, true)) return
        queue.clear()
        firstPcmReported.set(false)
        accepting.set(true)
        val workerId = workerIds.incrementAndGet()
        activeWorkerId.set(workerId)
        executor.execute { runRecognition(workerId) }
    }

    /** Called directly from Chiaki's decoded-audio callback; this method never blocks. */
    fun offerPcm(data: ByteArray, sampleRate: Int, channels: Int, ptsNs: Long) {
        if (!running.get() || !accepting.get() || data.isEmpty()) return
        if (ptsNs <= 0L || sampleRate !in 8_000..96_000 || channels !in 1..2) return
        if (data.size > MAX_PCM_CHUNK_BYTES || data.size % (channels * 2) != 0) return
        val chunk = PcmChunk(data.copyOf(), sampleRate, channels, streamGeneration.get())
        val queued = if (queue.offer(chunk)) true else {
            // PSLINK_AUDIO_QUEUE_OVERFLOW_RESYNC_V1: never join PCM across a dropped gap.
            streamGeneration.incrementAndGet()
            translationEpoch.incrementAndGet()
            queue.clear()
            queue.offer(chunk.copy(generation = streamGeneration.get()))
        }
        if (queued && firstPcmReported.compareAndSet(false, true)) {
            emitStatus("تم استقبال صوت اللعبة من Chiaki؛ يجري تحليل الحوار…")
        }
    }

    fun pause() {
        if (!running.get()) return
        accepting.set(false)
        streamGeneration.incrementAndGet()
        queue.clear()
        translationEpoch.incrementAndGet()
        clearCaptions()
    }

    fun resume() {
        if (running.get() && !closed.get()) accepting.set(true)
    }

    fun stop() {
        accepting.set(false)
        queue.clear()
        streamGeneration.incrementAndGet()
        translationEpoch.incrementAndGet()
        val workerId = activeWorkerId.get()
        running.set(false)
        clearCaptions()
        if (workerId == 0L) return
    }

    override fun close() {
        if (!closed.compareAndSet(false, true)) return
        stop()
        executor.shutdownNow()
    }

    private fun runRecognition(workerId: Long) {
        var model: Model? = null
        var recognizer: Recognizer? = null
        var translator: Translator? = null
        var failure: Exception? = null
        val resampler = StreamingMonoResampler()
        var currentGeneration = -1L
        try {
            emitStatus("جارٍ تجهيز نموذج التعرف الصوتي الإنجليزي…")
            val modelDirectory = ensureModelDirectory()
            if (!isWorkerActive(workerId)) return

            model = Model(modelDirectory.absolutePath)
            recognizer = Recognizer(model, TARGET_SAMPLE_RATE.toFloat())
            translator = Translation.getClient(
                TranslatorOptions.Builder()
                    .setSourceLanguage(com.google.mlkit.nl.translate.TranslateLanguage.ENGLISH)
                    .setTargetLanguage(com.google.mlkit.nl.translate.TranslateLanguage.ARABIC)
                    .build()
            )
            emitStatus("جارٍ تجهيز الترجمة الإنجليزية إلى العربية…")
            ensureTranslationModel(translator)
            if (!isWorkerActive(workerId)) return
            // PSLINK_AUDIO_ASR_SESSION_STATE_RESET_V1
            lastPartialSubmittedText = ""
            lastPartialSubmittedAtMs = 0L
            lastFinalText = ""
            lastFinalAtMs = 0L
            emitStatus(if (firstPcmReported.get()) {
                "تم استقبال صوت اللعبة؛ محرك التعرف يعمل على الحوار الإنجليزي"
            } else {
                "محرك الترجمة جاهز؛ بانتظار صوت اللعبة المفكوك من Chiaki…"
            })

            var pendingUtterance = ""
            var pendingUtteranceAtMs = 0L
            while (isWorkerActive(workerId)) {
                val chunk = queue.poll(120, TimeUnit.MILLISECONDS)
                if (chunk != null && (!accepting.get() || chunk.generation != streamGeneration.get())) continue
                if (chunk != null && chunk.generation != currentGeneration) {
                    if (currentGeneration >= 0L) recognizer.reset()
                    resampler.reset()
                    // Never join speech from different stream generations after a queue overflow/restart.
                    pendingUtterance = ""
                    pendingUtteranceAtMs = 0L
                    lastFinalText = ""
                    lastFinalAtMs = 0L
                    currentGeneration = chunk.generation
                }

                // Vosk finalizes on acoustic pauses, not necessarily at sentence boundaries.
                // Coalesce adjacent final segments and translate once the quiet window expires.
                val nowElapsedMs = SystemClock.elapsedRealtime()
                if (pendingUtterance.isNotBlank() &&
                    nowElapsedMs - pendingUtteranceAtMs >= SENTENCE_QUIET_WINDOW_MS) {
                    val sentence = pendingUtterance.trim()
                    pendingUtterance = ""
                    pendingUtteranceAtMs = 0L
                    if (sentence.length >= 2 && currentGeneration >= 0L) {
                        translateAndPublish(sentence, translator, workerId, currentGeneration)
                    }
                }
                if (chunk == null) continue

                val mono16k = resampler.convert(chunk.bytes, chunk.sampleRate, chunk.channels)
                if (mono16k.isNotEmpty() && recognizer.acceptWaveForm(mono16k, mono16k.size)) {
                    translationEpoch.incrementAndGet()
                    val segment = parseRecognizedText(recognizer.result)
                    if (segment.isNotBlank()) {
                        pendingUtterance = mergeSpeechSegments(pendingUtterance, segment)
                            .take(MAX_UTTERANCE_CHARS)
                        pendingUtteranceAtMs = SystemClock.elapsedRealtime()
                    }
                }
                // Unstable partial hypotheses are intentionally not translated or shown.
            }

            // PSLINK_AUDIO_STOP_RACE_FIX_V1
            // Explicit stop/pause discards unfinished speech; never republish after clearCaptions().
        } catch (interrupted: InterruptedException) {
            Thread.currentThread().interrupt()
        } catch (error: LinkageError) {
            failure = IllegalStateException(
                "مكتبة Vosk الأصلية غير متاحة لمعمارية هذا الجهاز أو تعذر تحميلها",
                error
            )
        } catch (error: Exception) {
            failure = error
        } finally {
            runCatching { recognizer?.close() }
            runCatching { translator?.close() }
            runCatching { model?.close() }
            if (activeWorkerId.get() == workerId) {
                accepting.set(false)
                running.set(false)
                if (failure != null && !closed.get()) {
                    emitStatus("تعذر تشغيل الترجمة الصوتية: ${failure.message ?: "خطأ في نموذج الصوت"}")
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

    // PSLINK_AUDIO_SENTENCE_COALESCER_V2: merge adjacent Vosk finals without duplicating boundary words.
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

    private fun parseRecognizedText(json: String): String =
        runCatching { JSONObject(json).optString("text").trim() }.getOrDefault("")
            .take(MAX_UTTERANCE_CHARS)

    // PSLINK_AUDIO_STOP_RACE_FIX_V1
    private fun translateAndPublish(
        source: String,
        translator: Translator,
        workerId: Long,
        expectedGeneration: Long
    ) {
        val text = source.trim().take(MAX_UTTERANCE_CHARS)
        if (text.length < 2) return
        val epoch = translationEpoch.get()
        val now = System.currentTimeMillis()
        if (text.equals(lastFinalText, ignoreCase = true) && now - lastFinalAtMs < DUPLICATE_WINDOW_MS) return
        lastFinalText = text
        lastFinalAtMs = now

        // PSLINK_NO_PROFANITY_REDACTION_V1: pass recognized English words unchanged; no app-level censor or masking.
        val translated = runCatching { Tasks.await(translator.translate(text)).trim() }
            .getOrElse { error ->
                if (isWorkerActive(workerId) && accepting.get() &&
                    translationEpoch.get() == epoch && streamGeneration.get() == expectedGeneration) {
                    emitStatus("تعذرت ترجمة الحوار: ${error.message ?: "خطأ في خدمة الترجمة"}")
                }
                return
            }
        if (!isWorkerActive(workerId) || !accepting.get() ||
            translationEpoch.get() != epoch || streamGeneration.get() != expectedGeneration) return
        publishTranslatedCaption(text, translated)
    }

    private fun publishTranslatedCaption(source: String, translatedValue: String) {
        val translated = translatedValue.trim().take(MAX_TRANSLATED_CHARS)
        if (translated.isBlank()) return
        synchronized(captionPublicationLock) {
            if (closed.get() || !running.get() || !accepting.get()) return
            val lines = listOf(
                LiveGameTranslator.CaptionLine(
                    source = source.trim().take(MAX_UTTERANCE_CHARS),
                    translated = translated,
                    left = 0.04f,
                    top = 0.82f,
                    right = 0.96f,
                    bottom = 0.97f,
                    sourceType = LiveGameTranslator.CaptionSource.AUDIO
                )
            )
            val timestampNs = System.nanoTime()
            val generation = captionGeneration.incrementAndGet()
            tvClient?.sendCaptions(lines, timestampNs)
            PhoneReceiverServer.publishCaptionsToReceivers(lines, timestampNs)
            mainHandler.post { if (!closed.get() && captionGeneration.get() == generation) onCaption(lines) }
            mainHandler.postDelayed({ publishClear(generation) }, captionVisibleDurationMs(translated))
        }
    }

    private fun captionVisibleDurationMs(text: String): Long {
        val wordCount = text.trim().split(Regex("\\s+")).count { it.isNotBlank() }
        return (2_100L + wordCount * 330L).coerceIn(2_600L, 7_800L)
    }

    private fun clearCaptions() {
        synchronized(captionPublicationLock) {
            val generation = captionGeneration.incrementAndGet()
            publishClearLocked(generation)
        }
    }

    private fun publishClear(generation: Long) {
        synchronized(captionPublicationLock) {
            if (closed.get() || captionGeneration.get() != generation) return
            publishClearLocked(generation)
        }
    }

    private fun publishClearLocked(generation: Long) {
        val timestampNs = System.nanoTime()
        tvClient?.sendCaptions(emptyList(), timestampNs)
        PhoneReceiverServer.publishCaptionsToReceivers(emptyList(), timestampNs)
        mainHandler.post { if (!closed.get() && captionGeneration.get() == generation) onCaption(emptyList()) }
    }

    private fun emitStatus(message: String) {
        if (closed.get()) return
        mainHandler.post { if (!closed.get()) onStatus(message) }
    }

    // PSLINK_AUDIO_MODEL_INSTALL_SERIALIZED_ATOMIC_V1
    private fun ensureModelDirectory(): File = MODEL_INSTALL_LOCK.withLock {
        val parent = File(appContext.noBackupFilesDir, "pslink-models")
        val target = File(parent, MODEL_DIRECTORY)
        if (hasRequiredModelFiles(target)) return@withLock target
        if (!parent.exists() && !parent.mkdirs()) throw IllegalStateException("تعذر إنشاء مجلد النموذج")

        val archive = File(appContext.cacheDir, "$MODEL_DIRECTORY.zip.part")
        val extracted = File(appContext.cacheDir, "$MODEL_DIRECTORY.extract-${System.currentTimeMillis()}")
        val staging = File(parent, "$MODEL_DIRECTORY.installing")
        try {
            archive.delete()
            extracted.deleteRecursively()
            staging.deleteRecursively()
            emitStatus("تنزيل نموذج الصوت الإنجليزي (نحو 40 ميغابايت) عبر اتصال الإنترنت المتاح…")
            downloadAndVerifyModel(archive)
            extractModelSafely(archive, extracted)
            val unpacked = File(extracted, MODEL_DIRECTORY)
            if (!hasRequiredModelFiles(unpacked)) {
                throw IllegalStateException("ملفات نموذج Vosk غير مكتملة")
            }

            // Build and validate a complete sibling directory before replacing a prior install.
            if (!unpacked.renameTo(staging)) copyDirectory(unpacked, staging)
            if (!hasRequiredModelFiles(staging)) {
                throw IllegalStateException("تعذر تجهيز جميع ملفات نموذج Vosk")
            }
            if (target.exists() && !target.deleteRecursively()) {
                throw IllegalStateException("تعذر إزالة نسخة نموذج Vosk غير المكتملة")
            }
            if (!staging.renameTo(target)) {
                throw IllegalStateException("تعذر تثبيت نموذج Vosk بصورة ذرية")
            }
            if (!hasRequiredModelFiles(target)) {
                target.deleteRecursively()
                throw IllegalStateException("تعذر التحقق من اكتمال تثبيت نموذج Vosk")
            }
            target
        } finally {
            archive.delete()
            extracted.deleteRecursively()
            staging.deleteRecursively()
        }
    }

    private fun downloadAndVerifyModel(destination: File) {
        val connection = (URL(MODEL_URL).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 20_000
            readTimeout = 30_000
            instanceFollowRedirects = true
            setRequestProperty("User-Agent", "PS-Link-Android")
        }
        try {
            connection.connect()
            if (connection.responseCode !in 200..299) {
                throw IllegalStateException("فشل تنزيل نموذج Vosk: HTTP ${connection.responseCode}")
            }
            val digest = MessageDigest.getInstance("SHA-256")
            var total = 0L
            var lastReportedPercent = -5
            BufferedInputStream(connection.inputStream).use { input ->
                FileOutputStream(destination).use { output ->
                    val buffer = ByteArray(32 * 1024)
                    while (true) {
                        val count = input.read(buffer)
                        if (count < 0) break
                        total += count
                        val percent = ((total * 100L) / MODEL_ARCHIVE_BYTES).toInt().coerceIn(0, 100)
                        if (percent >= lastReportedPercent + 5) {
                            lastReportedPercent = (percent / 5) * 5
                            emitStatus("تنزيل نموذج Vosk: $percent%")
                        }
                        if (total > MODEL_ARCHIVE_BYTES) throw IllegalStateException("حجم نموذج Vosk أكبر من المتوقع")
                        digest.update(buffer, 0, count)
                        output.write(buffer, 0, count)
                    }
                    output.fd.sync()
                }
            }
            val hash = digest.digest().joinToString("") { "%02x".format(it) }
            if (total != MODEL_ARCHIVE_BYTES || hash != MODEL_SHA256) {
                destination.delete()
                throw IllegalStateException("فشل التحقق من سلامة نموذج Vosk (الحجم أو SHA-256)")
            }
        } finally {
            connection.disconnect()
        }
    }

    private fun extractModelSafely(archive: File, destination: File) {
        if (!destination.exists() && !destination.mkdirs()) throw IllegalStateException("تعذر تجهيز فك ضغط النموذج")
        val root = destination.canonicalFile
        var extractedBytes = 0L
        var entryCount = 0
        ZipInputStream(archive.inputStream().buffered()).use { zip ->
            while (true) {
                val entry = zip.nextEntry ?: break
                entryCount++
                if (entryCount > MAX_ZIP_ENTRIES) throw IllegalStateException("عدد ملفات نموذج Vosk غير آمن")
                val output = File(destination, entry.name)
                val canonical = output.canonicalFile
                if (!canonical.path.startsWith(root.path + File.separator) && canonical != root) {
                    throw IllegalStateException("مسار غير آمن داخل نموذج Vosk")
                }
                if (entry.isDirectory) {
                    if (!output.exists() && !output.mkdirs()) throw IllegalStateException("تعذر إنشاء مجلد من النموذج")
                } else {
                    output.parentFile?.let { if (!it.exists() && !it.mkdirs()) throw IllegalStateException("تعذر إنشاء مسار النموذج") }
                    FileOutputStream(output).use { stream ->
                        val buffer = ByteArray(32 * 1024)
                        while (true) {
                            val count = zip.read(buffer)
                            if (count < 0) break
                            extractedBytes += count
                            if (extractedBytes > MAX_UNCOMPRESSED_BYTES) throw IllegalStateException("حجم فك ضغط نموذج Vosk تجاوز الحد الآمن")
                            stream.write(buffer, 0, count)
                        }
                    }
                }
                zip.closeEntry()
            }
        }
    }

    private fun copyDirectory(source: File, destination: File) {
        if (!destination.exists() && !destination.mkdirs()) throw IllegalStateException("تعذر إنشاء مجلد النموذج")
        source.listFiles()?.forEach { child ->
            val target = File(destination, child.name)
            if (child.isDirectory) copyDirectory(child, target) else child.copyTo(target, overwrite = true)
        }
    }

    private fun hasRequiredModelFiles(directory: File): Boolean {
        val requiredFiles = listOf(
            "am/final.mdl",
            "conf/mfcc.conf",
            "conf/model.conf",
            "graph/Gr.fst",
            "graph/HCLr.fst",
            "graph/disambig_tid.int",
            "graph/phones/word_boundary.int",
            "ivector/final.dubm",
            "ivector/final.ie",
            "ivector/final.mat",
            "ivector/global_cmvn.stats",
            "ivector/online_cmvn.conf",
            "ivector/splice.conf"
        )
        return requiredFiles.all { relative ->
            val file = File(directory, relative)
            file.isFile && file.length() > 0L
        }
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
            if (sampleRate !in 8_000..96_000 || channels !in 1..2 || pcm.size % (channels * 2) != 0) return ByteArray(0)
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
        private const val MAX_UTTERANCE_CHARS = 500
        private const val MAX_TRANSLATED_CHARS = 700
        private const val DUPLICATE_WINDOW_MS = 3_000L
        private const val SENTENCE_QUIET_WINDOW_MS = 780L
        private const val MAX_ZIP_ENTRIES = 50_000
        private const val MAX_UNCOMPRESSED_BYTES = 120L * 1024L * 1024L
        private const val MODEL_DIRECTORY = "vosk-model-small-en-us-0.15"
        private const val MODEL_URL = "https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip"
        private const val MODEL_ARCHIVE_BYTES = 41_205_931L
        private const val MODEL_SHA256 = "30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498"
    }
}
