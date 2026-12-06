// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.Context
import android.content.Intent
import android.media.AudioFormat
import android.os.Build
import android.os.Handler
import android.os.Looper
import android.os.ParcelFileDescriptor
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer
import android.os.Bundle
import com.google.mlkit.common.model.DownloadConditions
import com.google.mlkit.nl.translate.TranslateLanguage
import com.google.mlkit.nl.translate.Translation
import com.google.mlkit.nl.translate.Translator
import com.google.mlkit.nl.translate.TranslatorOptions
import com.pslink.core.SubtitlePacket
import java.io.IOException
import java.util.ArrayDeque
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.math.floor

/**
 * Sends the decoded Chiaki game audio to Android's on-device SpeechRecognizer through
 * the API-33 custom PCM audio-source pipe, then translates recognized English with the
 * existing Google ML Kit Translation SDK. It does not create an AudioRecord or capture
 * microphone samples in this application.
 *
 * IMPORTANT: Android documents that a recognizer implementation which ignores
 * EXTRA_AUDIO_SOURCE may open the microphone instead. Therefore the selected on-device
 * recognizer/provider must support custom audio-source injection on the target device.
 * This cannot be proven by static code checks; verify on the target phone before use.
 */
class VoiceCaptionController(
    context: Context,
    private val tvClient: TvSubtitleClient,
    private val onCaptureEnabled: (Boolean) -> Unit,
    private val onStatus: (String) -> Unit
) {
    private data class PcmBlock(val samples: ShortArray, val channels: Int, val sampleRate: Int)

    private val appContext = context.applicationContext
    private val mainHandler = Handler(Looper.getMainLooper())
    private val running = AtomicBoolean(false)
    private val startRequested = AtomicBoolean(false)
    private val pcmQueue = ArrayBlockingQueue<PcmBlock>(10)
    private val dialogueHistory = ArrayDeque<String>(3)
    private val translator: Translator = Translation.getClient(
        TranslatorOptions.Builder()
            .setSourceLanguage(TranslateLanguage.ENGLISH)
            .setTargetLanguage(TranslateLanguage.ARABIC)
            .build()
    )

    private var recognizer: SpeechRecognizer? = null
    private var sourceRead: ParcelFileDescriptor? = null
    private var sourceWrite: ParcelFileDescriptor? = null
    private var writerThread: Thread? = null
    private var partialTask: Runnable? = null
    private var lastFinalSource = ""
    private var requestSequence = 0L
    private var lastSentSequence = 0L
    private var modelReady = false

    /** Must be called on the main thread after the Android RECORD_AUDIO permission is granted. */
    fun start() {
        checkMainThread()
        if (running.get()) return
        startRequested.set(true)
        if (Build.VERSION.SDK_INT < 33) {
            startRequested.set(false)
            onStatus("الترجمة الصوتية المباشرة تحتاج Android 13 أو أحدث لإدخال صوت Chiaki مباشرة")
            return
        }
        if (!SpeechRecognizer.isOnDeviceRecognitionAvailable(appContext)) {
            startRequested.set(false)
            onStatus("لا تتوفر خدمة تعرف صوتي تعمل على الجهاز. لم يتم تشغيل التعرف السحابي أو استخدام مفتاح API")
            return
        }

        onStatus("جارٍ تجهيز حزمة الترجمة الإنجليزية إلى العربية عبر Wi‑Fi…")
        translator.downloadModelIfNeeded(DownloadConditions.Builder().requireWifi().build())
            .addOnSuccessListener {
                if (!startRequested.get()) return@addOnSuccessListener
                if (Thread.currentThread() != Looper.getMainLooper().thread) {
                    mainHandler.post { if (startRequested.get()) startRecognition() }
                } else {
                    startRecognition()
                }
            }
            .addOnFailureListener { error ->
                startRequested.set(false)
                onStatus("تعذر تجهيز حزمة Google الإنجليزية إلى العربية. اتصل بشبكة Wi‑Fi ثم أعد المحاولة: ${error.localizedMessage ?: "خطأ تنزيل"}")
            }
    }

    private fun startRecognition() {
        checkMainThread()
        if (running.get() || !startRequested.get()) return
        try {
            val pipe = ParcelFileDescriptor.createPipe()
            sourceRead = pipe[0]
            sourceWrite = pipe[1]

            val audioRecognizer = SpeechRecognizer.createOnDeviceSpeechRecognizer(appContext)
            recognizer = audioRecognizer
            audioRecognizer.setRecognitionListener(listener)

            val intent = Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH).apply {
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                putExtra(RecognizerIntent.EXTRA_LANGUAGE, "en-US")
                putExtra(RecognizerIntent.EXTRA_LANGUAGE_PREFERENCE, "en-US")
                putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true)
                putExtra(RecognizerIntent.EXTRA_PREFER_OFFLINE, true)
                putExtra(RecognizerIntent.EXTRA_MAX_RESULTS, 1)
                putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE, sourceRead)
                putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_CHANNEL_COUNT, 1)
                putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_ENCODING, AudioFormat.ENCODING_PCM_16BIT)
                putExtra(RecognizerIntent.EXTRA_AUDIO_SOURCE_SAMPLING_RATE, TARGET_SAMPLE_RATE)
                putExtra(RecognizerIntent.EXTRA_SEGMENTED_SESSION, RecognizerIntent.EXTRA_AUDIO_SOURCE)
                putStringArrayListExtra(RecognizerIntent.EXTRA_BIASING_STRINGS, GameDialogueLexicon.recognitionBiasingStrings)
            }

            // The pipe is fed only with PCM copied from Chiaki's decoded game-audio callback.
            // The app never substitutes a microphone source; Android provider fallback is warned about in the UI.
            running.set(true)
            modelReady = true
            audioRecognizer.startListening(intent)
            startWriter()
            onCaptureEnabled(true)
            onStatus("الترجمة الصوتية نشطة: صوت Remote Play ← تعرف Android المحلي ← Google ML Kit ← التلفاز")
        } catch (error: Exception) {
            startRequested.set(false)
            running.set(false)
            onCaptureEnabled(false)
            closePipe()
            recognizer?.destroy()
            recognizer = null
            onStatus("تعذر بدء مصدر الصوت المخصص في خدمة التعرف على هذا الجهاز: ${error.localizedMessage ?: "غير مدعوم"}")
        }
    }

    /** Called from Chiaki's native decoded-audio callback. This method never blocks. */
    fun offerPcm(samples: ShortArray, channels: Int, sampleRate: Int) {
        if (!running.get() || !modelReady || channels !in 1..8 || sampleRate !in 8_000..192_000 || samples.isEmpty()) return
        val block = PcmBlock(samples, channels, sampleRate)
        if (!pcmQueue.offer(block)) {
            pcmQueue.poll()
            pcmQueue.offer(block)
        }
    }

    private fun startWriter() {
        writerThread?.interrupt()
        writerThread = Thread({
            try {
                val fd = sourceWrite ?: return@Thread
                ParcelFileDescriptor.AutoCloseOutputStream(fd).use { output ->
                    while (running.get() && !Thread.currentThread().isInterrupted) {
                        val block = pcmQueue.poll(200, TimeUnit.MILLISECONDS) ?: continue
                        val bytes = toMonoPcm16k(block.samples, block.channels, block.sampleRate)
                        if (bytes.isNotEmpty()) {
                            output.write(bytes)
                            output.flush()
                        }
                    }
                }
            } catch (error: IOException) {
                if (running.get()) mainHandler.post {
                    stop("انقطع تدفق الصوت إلى خدمة التعرف: ${error.localizedMessage ?: "خطأ قناة صوت"}")
                }
            } catch (_: InterruptedException) {
                Thread.currentThread().interrupt()
            }
        }, "PSLink-GameAudio-Pipe").apply {
            isDaemon = true
            start()
        }
    }

    private val listener = object : RecognitionListener {
        override fun onReadyForSpeech(params: Bundle?) {
            onStatus("خدمة التعرف جاهزة لاستقبال صوت اللعبة")
        }
        override fun onBeginningOfSpeech() = Unit
        override fun onRmsChanged(rmsdB: Float) = Unit
        override fun onBufferReceived(buffer: ByteArray?) = Unit
        override fun onEndOfSpeech() = Unit
        override fun onError(error: Int) {
            if (running.get()) {
                stop("توقف التعرف الصوتي (رمز Android: $error). تحقق من توفر حزمة en-US ودعم مصدر PCM المخصص")
            }
        }
        override fun onResults(results: Bundle?) {
            results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                ?.firstOrNull()?.let { acceptText(it, final = true) }
        }
        override fun onPartialResults(partialResults: Bundle?) {
            partialResults?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                ?.firstOrNull()?.let { acceptText(it, final = false) }
        }
        override fun onEvent(eventType: Int, params: Bundle?) = Unit

        override fun onSegmentResults(segmentResults: Bundle) {
            segmentResults.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)
                ?.firstOrNull()?.let { acceptText(it, final = true) }
        }

        override fun onEndOfSegmentedSession() {
            if (running.get()) stop("انتهت جلسة التعرف الصوتي؛ أوقف الميزة وأعد تشغيلها")
        }
    }

    private fun acceptText(raw: String, final: Boolean) {
        if (!running.get()) return
        val text = raw.trim().replace(Regex("\\s+"), " ")
        if (text.isBlank()) return
        if (final) {
            if (text.equals(lastFinalSource, ignoreCase = true)) return
            partialTask?.let(mainHandler::removeCallbacks)
            partialTask = null
            lastFinalSource = text
            val previous = dialogueHistory.toList()
            rememberFinal(text)
            translateAndSend(text, previous, final = true)
        } else {
            if (text.equals(lastFinalSource, ignoreCase = true) || text.split(' ').size < 3) return
            partialTask?.let(mainHandler::removeCallbacks)
            val previous = dialogueHistory.toList()
            partialTask = Runnable {
                if (running.get() && !text.equals(lastFinalSource, ignoreCase = true)) {
                    translateAndSend(text, previous, final = false)
                }
            }.also { mainHandler.postDelayed(it, PARTIAL_STABILITY_MS) }
        }
    }

    private fun rememberFinal(text: String) {
        dialogueHistory.addLast(text)
        while (dialogueHistory.size > CONTEXT_UTTERANCES) dialogueHistory.removeFirst()
    }

    private fun translateAndSend(source: String, previous: List<String>, final: Boolean) {
        val sequence = ++requestSequence
        translator.translate(source)
            .addOnSuccessListener { googleArabic ->
                if (!running.get() || sequence < requestSequence || sequence <= lastSentSequence) return@addOnSuccessListener
                val override = GameDialogueLexicon.contextualOverride(source, previous)
                val chosen = override ?: googleArabic
                if (chosen.isBlank()) return@addOnSuccessListener
                val packet = SubtitlePacket(
                    game = "PS Link • Live Game Audio",
                    sourceText = source,
                    translatedText = chosen,
                    sessionId = tvClient.sessionId
                )
                if (tvClient.send(packet)) {
                    lastSentSequence = sequence
                    if (final) onStatus("ترجمة حوار مكتملة أُرسلت إلى التلفاز")
                } else {
                    onStatus("اكتملت الترجمة، لكن التلفاز غير متصل")
                }
            }
            .addOnFailureListener { error ->
                if (sequence == requestSequence) {
                    onStatus("تعذرت ترجمة مقطع الحوار عبر Google ML Kit: ${error.localizedMessage ?: "خطأ ترجمة"}")
                }
            }
    }

    fun stop(statusMessage: String = "الترجمة الصوتية متوقفة") {
        checkMainThread()
        startRequested.set(false)
        onCaptureEnabled(false)
        running.set(false)
        modelReady = false
        requestSequence += 1 // invalidate translations still completing asynchronously
        partialTask?.let(mainHandler::removeCallbacks)
        partialTask = null
        pcmQueue.clear()
        dialogueHistory.clear()
        lastFinalSource = ""
        runCatching { recognizer?.stopListening() }
        runCatching { recognizer?.cancel() }
        recognizer?.destroy()
        recognizer = null
        writerThread?.interrupt()
        writerThread = null
        closePipe()
        onStatus(statusMessage)
    }

    fun close() {
        stop()
        translator.close()
    }

    private fun closePipe() {
        runCatching { sourceWrite?.close() }
        runCatching { sourceRead?.close() }
        sourceWrite = null
        sourceRead = null
    }

    private fun toMonoPcm16k(input: ShortArray, channels: Int, sourceRate: Int): ByteArray {
        val inputFrames = input.size / channels
        if (inputFrames < 2) return ByteArray(0)
        val outputFrames = (inputFrames.toDouble() * TARGET_SAMPLE_RATE / sourceRate).toInt()
        if (outputFrames <= 0) return ByteArray(0)
        val output = ByteArray(outputFrames * 2)
        val step = sourceRate.toDouble() / TARGET_SAMPLE_RATE
        for (outIndex in 0 until outputFrames) {
            val sourcePosition = outIndex * step
            val leftIndex = floor(sourcePosition).toInt().coerceIn(0, inputFrames - 1)
            val rightIndex = (leftIndex + 1).coerceAtMost(inputFrames - 1)
            val fraction = (sourcePosition - leftIndex).toFloat()
            val left = monoSample(input, leftIndex, channels)
            val right = monoSample(input, rightIndex, channels)
            val sample = (left + (right - left) * fraction).toInt().coerceIn(Short.MIN_VALUE.toInt(), Short.MAX_VALUE.toInt())
            output[outIndex * 2] = sample.toByte()
            output[outIndex * 2 + 1] = (sample shr 8).toByte()
        }
        return output
    }

    private fun monoSample(input: ShortArray, frame: Int, channels: Int): Float {
        val start = frame * channels
        var sum = 0L
        for (channel in 0 until channels) sum += input[start + channel].toLong()
        return sum.toFloat() / channels
    }

    private fun checkMainThread() {
        check(Looper.myLooper() == Looper.getMainLooper()) { "VoiceCaptionController must be controlled on the main thread" }
    }

    companion object {
        private const val TARGET_SAMPLE_RATE = 16_000
        private const val PARTIAL_STABILITY_MS = 260L
        private const val CONTEXT_UTTERANCES = 3
    }
}
