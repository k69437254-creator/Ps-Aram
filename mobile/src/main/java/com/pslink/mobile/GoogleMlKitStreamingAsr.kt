// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.Context
import android.os.Build
import android.os.ParcelFileDescriptor
import com.google.mlkit.genai.common.DownloadStatus
import com.google.mlkit.genai.common.FeatureStatus
import com.google.mlkit.genai.common.audio.AudioSource
import com.google.mlkit.genai.speechrecognition.SpeechRecognition
import com.google.mlkit.genai.speechrecognition.SpeechRecognizer
import com.google.mlkit.genai.speechrecognition.SpeechRecognizerOptions
import com.google.mlkit.genai.speechrecognition.SpeechRecognizerResponse
import com.google.mlkit.genai.speechrecognition.speechRecognizerOptions
import com.google.mlkit.genai.speechrecognition.speechRecognizerRequest
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.cancelAndJoin
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.runBlocking
import kotlinx.coroutines.withContext
import kotlinx.coroutines.withTimeoutOrNull
import kotlinx.coroutines.flow.collect
import java.util.Locale
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.atomics.ExperimentalAtomicApi

/**
 * Google ML Kit GenAI Speech Recognition, Basic mode.
 * Input is ONLY decoded Chiaki game PCM: mono, signed 16-bit LE, 16 kHz.
 * No microphone, Android platform SpeechRecognizer, cloud endpoint, or fallback engine.
 */
@OptIn(ExperimentalAtomicApi::class)
internal class GoogleMlKitStreamingAsr(
    context: Context,
    private val onFinalText: (String) -> Unit,
    private val onPartialText: (String) -> Unit,
    private val onStatus: (String) -> Unit,
    private val onError: (Throwable) -> Unit
) : AutoCloseable {
    private val appContext = context.applicationContext
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val pcmQueue = ArrayBlockingQueue<ByteArray>(PCM_QUEUE_CAPACITY)
    private val started = AtomicBoolean(false)
    private val suppressCallbacks = AtomicBoolean(false)
    private val sessionLock = Any()

    private val recognizer: SpeechRecognizer = SpeechRecognition.getClient(
        speechRecognizerOptions {
            locale = Locale.US
            preferredMode = SpeechRecognizerOptions.Mode.MODE_BASIC
        }
    )

    @Volatile private var audioSource: AudioSource? = null
    @Volatile private var recognitionJob: Job? = null
    @Volatile private var writerJob: Job? = null

    fun loadAndStart() {
        synchronized(sessionLock) {
            check(!started.get()) { "Google ML Kit speech recognizer is already started" }
            if (Build.VERSION.SDK_INT < MIN_BASIC_API) {
                throw IllegalStateException("Google ML Kit Speech Recognition Basic requires Android API $MIN_BASIC_API or newer")
            }
            // PSLINK_GOOGLE_SPEECH_MODEL_RUNTIME_ENSURE_V1: the gameplay session must
            // tolerate the model still downloading; the hub preloader is only an optimization.
            var status = runBlocking { recognizer.checkStatus() }
            if (status != FeatureStatus.AVAILABLE) {
                onStatus("نموذج Google الصوتي غير جاهز بعد؛ جارٍ التحقق من تنزيله قبل بدء التعرف…")
                ensureModelDownloaded(
                    appContext,
                    reportStatus = { message -> onStatus(message) },
                    warmup = false
                )
                status = runBlocking { recognizer.checkStatus() }
            }
            if (status != FeatureStatus.AVAILABLE) {
                throw IllegalStateException(
                    "Google ML Kit Speech Recognition Basic is not ready after model preparation (status=$status)."
                )
            }
            runBlocking { recognizer.warmup() }
            started.set(true)
            startStreamingSession()
            onStatus("Google ML Kit Speech Recognition Basic جاهز؛ يتعرف على صوت اللعبة محلياً")
        }
    }

    /** Called by the dialogue worker after its existing 16 kHz mono resampler. */
    /** Returns false when a queue gap occurred and the caller must reset ASR context. */
    fun addPcm16Le(pcm: ByteArray, sampleRate: Int = TARGET_SAMPLE_RATE): Boolean {
        if (!started.get() || pcm.isEmpty()) return false
        require(sampleRate == TARGET_SAMPLE_RATE) {
            "Google ML Kit custom audio requires 16 kHz mono signed 16-bit PCM"
        }
        require(pcm.size % 2 == 0) { "PCM16 data must contain complete samples" }
        // Non-blocking: never stall the Chiaki/ASR worker behind a full custom-audio pipe queue.
        val copy = pcm.copyOf()
        if (pcmQueue.offer(copy)) return true
        pcmQueue.poll()
        pcmQueue.offer(copy)
        return false
    }

    /** End the previous audio generation so recognition never joins speech across a PCM gap. */
    fun resetStream() {
        synchronized(sessionLock) {
            if (!started.get()) return
            suppressCallbacks.set(true)
            try {
                stopStreamingSession()
                pcmQueue.clear()
                startStreamingSession()
            } finally {
                suppressCallbacks.set(false)
            }
        }
    }

    private fun startStreamingSession() {
        val pipe = ParcelFileDescriptor.createPipe()
        val source = try {
            // AudioSource owns the read-end descriptor and must be closed after recognition stops.
            AudioSource.fromPfd(pipe[0], AudioSource.Mode.STREAMING)
        } catch (error: Throwable) {
            runCatching { pipe[0].close() }
            runCatching { pipe[1].close() }
            throw error
        }
        audioSource = source
        val request = speechRecognizerRequest { audioSource = source }

        recognitionJob = scope.launch(Dispatchers.IO) {
            try {
                recognizer.startRecognition(request).collect { response ->
                    if (!started.get() || suppressCallbacks.get()) return@collect
                    when (response) {
                        is SpeechRecognizerResponse.PartialTextResponse -> {
                            response.text.trim().takeIf(String::isNotEmpty)?.let(onPartialText)
                        }
                        is SpeechRecognizerResponse.FinalTextResponse -> {
                            response.text.trim().takeIf(String::isNotEmpty)?.let(onFinalText)
                        }
                        is SpeechRecognizerResponse.ErrorResponse -> {
                            onError(IllegalStateException(
                                "Google ML Kit speech recognition error ${response.e.errorCode}: ${response.e.message ?: "unknown error"}"
                            ))
                        }
                        else -> Unit
                    }
                }
                if (started.get() && !suppressCallbacks.get()) {
                    onError(IllegalStateException("Google ML Kit recognition stream ended unexpectedly"))
                }
            } catch (cancelled: CancellationException) {
                throw cancelled
            } catch (error: Throwable) {
                if (started.get() && !suppressCallbacks.get()) onError(error)
            }
        }

        // PSLINK_GOOGLE_PFD_REALTIME_PACER_V1: Google's custom STREAMING PFD must be fed at real time.
        writerJob = scope.launch(Dispatchers.IO) {
            try {
                ParcelFileDescriptor.AutoCloseOutputStream(pipe[1]).use { output ->
                var nextWriteAtNs = System.nanoTime()
                while (isActive && started.get()) {
                    val bytes = withContext(Dispatchers.IO) {
                        pcmQueue.poll(250, TimeUnit.MILLISECONDS)
                    } ?: continue
                    output.write(bytes)
                    output.flush()
                    val audioDurationNs = bytes.size.toLong() * NANOS_PER_SECOND / BYTES_PER_SECOND
                    nextWriteAtNs += audioDurationNs
                    val remainingNs = nextWriteAtNs - System.nanoTime()
                    if (remainingNs > 0L) {
                        delay((remainingNs + NANOS_PER_MILLISECOND - 1L) / NANOS_PER_MILLISECOND)
                    } else {
                        nextWriteAtNs = System.nanoTime()
                    }
                }
                }
        } catch (cancelled: CancellationException) {
            throw cancelled
        } catch (error: Throwable) {
            if (started.get() && !suppressCallbacks.get()) {
                onError(IllegalStateException("تعذر إرسال PCM إلى Google ML Kit عبر مجرى الصوت: ${error.message ?: "خطأ في قناة الصوت"}", error))
            }
        }
    }
    }

    private fun stopStreamingSession() {
        // Google documents stopRecognition() before closing the AudioSource/PFD.
        runBlocking {
            runCatching {
                withTimeoutOrNull(STOP_TIMEOUT_MS) { recognizer.stopRecognition() }
            }
        }
        writerJob?.cancel()
        runBlocking { runCatching { writerJob?.cancelAndJoin() } }
        writerJob = null
        runCatching { audioSource?.close() }
        audioSource = null
        recognitionJob?.cancel()
        runBlocking { runCatching { recognitionJob?.cancelAndJoin() } }
        recognitionJob = null
    }

    override fun close() {
        synchronized(sessionLock) {
            if (!started.compareAndSet(true, false)) {
                runCatching { recognizer.close() }
                scope.cancel()
                return
            }
            suppressCallbacks.set(true)
            stopStreamingSession()
            pcmQueue.clear()
            runCatching { recognizer.close() }
            scope.cancel()
        }
    }

    companion object {
        private const val MIN_BASIC_API = 31
        private const val TARGET_SAMPLE_RATE = 16_000
        private const val BYTES_PER_SECOND = 32_000L
        private const val NANOS_PER_SECOND = 1_000_000_000L
        private const val NANOS_PER_MILLISECOND = 1_000_000L
        private const val PCM_QUEUE_CAPACITY = 96
        private const val STATUS_POLL_INTERVAL_MS = 500L
        private const val STATUS_POLL_LIMIT = 600
        private const val STOP_TIMEOUT_MS = 2_000L

        /** Downloads Google's local Basic speech model, then warms up the recognizer. */
        @OptIn(ExperimentalAtomicApi::class)
        fun ensureModelDownloaded(context: Context, warmup: Boolean = true, reportStatus: (String) -> Unit = {}) {
            if (Build.VERSION.SDK_INT < MIN_BASIC_API) {
                throw IllegalStateException("Google ML Kit Speech Recognition Basic requires Android API $MIN_BASIC_API or newer")
            }
            val client = SpeechRecognition.getClient(
                speechRecognizerOptions {
                    locale = Locale.US
                    preferredMode = SpeechRecognizerOptions.Mode.MODE_BASIC
                }
            )
            try {
                runBlocking {
                    var status = client.checkStatus()
                    if (status == FeatureStatus.DOWNLOADABLE) {
                        reportStatus("جارٍ تنزيل نموذج Google ML Kit Speech Recognition Basic…")
                        client.download().collect { downloadStatus ->
                            when (downloadStatus) {
                                is DownloadStatus.DownloadStarted -> reportStatus("بدأ تنزيل نموذج التعرف الصوتي من Google…")
                                is DownloadStatus.DownloadProgress -> reportStatus("جارٍ تنزيل نموذج التعرف الصوتي من Google…")
                                is DownloadStatus.DownloadCompleted -> reportStatus("اكتمل تنزيل نموذج التعرف الصوتي من Google.")
                                is DownloadStatus.DownloadFailed -> throw IllegalStateException(
                                    "Google speech model download failed: ${downloadStatus.e.message ?: "unknown error"}",
                                    downloadStatus.e
                                )
                                else -> Unit
                            }
                        }
                        status = client.checkStatus()
                    } else if (status == FeatureStatus.DOWNLOADING) {
                        var polls = 0
                        while (status == FeatureStatus.DOWNLOADING && polls < STATUS_POLL_LIMIT) {
                            delay(STATUS_POLL_INTERVAL_MS)
                            status = client.checkStatus()
                            polls += 1
                        }
                    }
                    if (status != FeatureStatus.AVAILABLE) {
                        throw IllegalStateException(
                            "Google ML Kit Speech Recognition Basic is unavailable on this device (status=$status). No other ASR or cloud fallback is enabled."
                        )
                    }
                    if (warmup) client.warmup()
                }
                reportStatus("نموذج Google ML Kit Speech Recognition Basic جاهز على الجهاز.")
            } finally {
                client.close()
            }
        }
    }
}
