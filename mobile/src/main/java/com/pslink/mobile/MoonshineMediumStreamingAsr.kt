// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import ai.moonshine.voice.AssetDownloader
import ai.moonshine.voice.JNI
import ai.moonshine.voice.ModelCache
import ai.moonshine.voice.ModelSpec
import ai.moonshine.voice.Transcriber
import ai.moonshine.voice.TranscriptEvent
import android.content.Context
import java.io.File
import java.util.concurrent.atomic.AtomicBoolean

/**
 * Offline, on-device Moonshine Medium Streaming ASR for decoded Chiaki game audio.
 * This class deliberately accepts PCM supplied by PS Link; it never opens the microphone.
 * Transcript text is passed through unchanged apart from trimming outer whitespace.
 */
internal class MoonshineMediumStreamingAsr(
    context: Context,
    private val onFinalText: (String) -> Unit,
    private val onPartialText: (String) -> Unit,
    private val onStatus: (String) -> Unit,
    private val onError: (Throwable) -> Unit
) : AutoCloseable {
    private val appContext = context.applicationContext
    private val suppressFinalEvents = AtomicBoolean(false)

    @Volatile private var transcriber: Transcriber? = null
    @Volatile private var streamHandle: Int = INVALID_STREAM
    @Volatile private var started = false

    /** Downloads the official English Medium Streaming assets and starts the native engine. */
    fun loadAndStart() {
        check(transcriber == null) { "Moonshine engine is already loaded" }
        val modelDirectory = ensureModelDownloaded(appContext, onStatus)
        val engine = Transcriber()
        var createdStream = INVALID_STREAM
        try {
            engine.loadFromFiles(modelDirectory.absolutePath, JNI.MOONSHINE_MODEL_ARCH_MEDIUM_STREAMING)
            engine.setUpdateInterval(DEFAULT_UPDATE_INTERVAL_SECONDS)
            createdStream = engine.createStream()
            if (createdStream < 0) {
                throw IllegalStateException("Moonshine could not create an audio stream")
            }

            val callbackStream = createdStream
            engine.addListener { event ->
                when (event) {
                    // PSLINK_MOONSHINE_PARTIAL_TRANSCRIPTS_V1: publish evolving ASR text while speech is still arriving.
                    is TranscriptEvent.LineTextChanged -> {
                        if (event.streamHandle == callbackStream && !suppressFinalEvents.get()) {
                            val partialText = event.line.text?.trim().orEmpty()
                            if (partialText.isNotEmpty()) runCatching { onPartialText(partialText) }
                        }
                    }
                    is TranscriptEvent.LineCompleted -> {
                        if (event.streamHandle == callbackStream && !suppressFinalEvents.get()) {
                            // Keep the recognized words intact: no profanity masking, replacement,
                            // vocabulary filtering, or normalization is applied in PS Link.
                            val rawText = event.line.text?.trim().orEmpty()
                            if (rawText.isNotEmpty()) {
                                runCatching { onFinalText(rawText) }
                            }
                        }
                    }
                    is TranscriptEvent.Error -> runCatching { onError(event.cause) }
                    else -> Unit
                }
            }

            engine.startStream(createdStream)
            streamHandle = createdStream
            transcriber = engine
            started = true
            onStatus("Moonshine Medium Streaming يعمل محلياً على صوت اللعبة")
        } catch (error: Throwable) {
            if (createdStream >= 0) runCatching { engine.freeStream(createdStream) }
            runCatching { engine.close() }
            throw error
        }
    }

    /** Accepts mono signed 16-bit little-endian PCM at the supplied rate (PS Link uses 16 kHz). */
    fun addPcm16Le(pcm: ByteArray, sampleRate: Int = TARGET_SAMPLE_RATE) {
        if (!started || pcm.isEmpty() || pcm.size % 2 != 0) return
        require(sampleRate in 8_000..96_000) { "Unsupported Moonshine input sample rate: $sampleRate" }

        val samples = FloatArray(pcm.size / 2)
        var inputOffset = 0
        for (index in samples.indices) {
            val low = pcm[inputOffset++].toInt() and 0xff
            val high = pcm[inputOffset++].toInt()
            val signedSample = ((high shl 8) or low).toShort().toInt()
            samples[index] = signedSample / 32768.0f
        }

        transcriber?.addAudioToStream(streamHandle, samples, sampleRate)
    }

    /** Drops any unfinished phrase when Chiaki audio jumps to a new PCM generation. */
    fun resetStream() {
        val engine = transcriber ?: return
        if (!started || streamHandle < 0) return
        suppressFinalEvents.set(true)
        try {
            engine.stopStream(streamHandle)
            engine.startStream(streamHandle)
        } finally {
            suppressFinalEvents.set(false)
        }
    }

    override fun close() {
        val engine = transcriber ?: return
        transcriber = null
        started = false
        suppressFinalEvents.set(true)
        val handle = streamHandle
        streamHandle = INVALID_STREAM
        try {
            if (handle >= 0) {
                runCatching { engine.stopStream(handle) }
                runCatching { engine.freeStream(handle) }
            }
        } finally {
            runCatching { engine.close() }
            suppressFinalEvents.set(false)
        }
    }

    companion object {
        // PSLINK_MOONSHINE_MODEL_DOWNLOAD_SERIALIZATION_V1: Hub preload and gameplay must not write the same model cache concurrently.
        private val MODEL_DOWNLOAD_LOCK = Any()
        private const val TARGET_SAMPLE_RATE = 16_000
        // PSLINK_MOONSHINE_LOW_LATENCY_INTERVAL_V2: publish streaming hypotheses more frequently.
        private const val DEFAULT_UPDATE_INTERVAL_SECONDS = 0.2
        private const val INVALID_STREAM = -1

        private fun mediumEnglishSpec(): ModelSpec =
            ModelSpec.stt("en", JNI.MOONSHINE_MODEL_ARCH_MEDIUM_STREAMING, false)

        /**
         * Ensures the official English Medium Streaming model is cached on disk.
         * Downloads are free and do not require an API key; subsequent runs are offline.
         */
        fun ensureModelDownloaded(context: Context, reportStatus: (String) -> Unit = {}): File = synchronized(MODEL_DOWNLOAD_LOCK) {
            val appContext = context.applicationContext
            val spec = mediumEnglishSpec()
            val modelDirectory = ModelCache.directoryFor(appContext, spec, null)
            val downloader = AssetDownloader()
            var lastReportedPercent = -5

            downloader.ensureModelPresent(
                modelDirectory,
                spec,
                AssetDownloader.ProgressListener { relativePath, fileIndex, totalFiles, bytesDownloaded, bytesTotal ->
                    if (bytesTotal > 0L) {
                        val percent = ((bytesDownloaded * 100L) / bytesTotal).toInt().coerceIn(0, 100)
                        if (percent >= lastReportedPercent + 5) {
                            lastReportedPercent = (percent / 5) * 5
                            reportStatus("تنزيل Moonshine Medium: $relativePath — $percent% ($fileIndex/$totalFiles)")
                        }
                    } else {
                        reportStatus("تنزيل ملفات Moonshine Medium: $relativePath ($fileIndex/$totalFiles)")
                    }
                }
            )

            if (!downloader.isModelPresent(modelDirectory, spec)) {
                throw IllegalStateException("ملفات نموذج Moonshine Medium غير مكتملة")
            }
            val emptyFile = modelDirectory.walkTopDown().firstOrNull {
                it.isFile && it.length() <= 0L
            }
            if (emptyFile != null) {
                throw IllegalStateException("ملف نموذج Moonshine فارغ: ${emptyFile.name}")
            }
            modelDirectory
        }
    }
}
