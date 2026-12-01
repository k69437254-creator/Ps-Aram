// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile.capture

/**
 * Continuous PCM presentation clock.
 * The first chunk shares Android's monotonic clock domain with video.
 * Later chunks advance by their actual PCM sample-frame duration.
 * Fractional microseconds are retained to prevent long-term drift.
 */
internal class PcmPresentationTimeline(
    private val sampleRate: Int,
    private val channels: Int
) {
    private var nextPtsUs: Long? = null
    private var durationRemainder = 0L

    init {
        require(sampleRate > 0)
        require(channels in 1..2)
    }

    @Synchronized
    fun timestampFor(monotonicPtsNs: Long, pcmByteCount: Int): Long {
        require(monotonicPtsNs > 0L)
        require(pcmByteCount > 0 && pcmByteCount % (channels * 2) == 0) {
            "PCM byte count must contain complete 16-bit sample frames"
        }

        val ptsUs = nextPtsUs ?: (monotonicPtsNs / 1_000L)
        val frameCount = pcmByteCount.toLong() / (channels.toLong() * 2L)
        val numerator = frameCount * 1_000_000L + durationRemainder
        val durationUs = numerator / sampleRate

        durationRemainder = numerator % sampleRate
        nextPtsUs = Math.addExact(ptsUs, durationUs)
        return ptsUs
    }
}
