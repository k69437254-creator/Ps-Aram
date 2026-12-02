package com.pslink.mobile

import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.math.PI
import kotlin.math.sin
import kotlin.math.sqrt
import kotlin.math.roundToInt

class StreamingMonoResamplerTest {
    @Test
    fun downsamplingSuppressesOutOfBandAudioBeforeSixteenKhzAsr() {
        val passBandRms = outputRms(resampleTone(1_000))
        val stopBandRms = outputRms(resampleTone(10_000))

        assertTrue("1 kHz speech-band energy should remain present", passBandRms > 5_000.0)
        assertTrue(
            "10 kHz energy must be attenuated before 48 kHz -> 16 kHz decimation; pass=$passBandRms stop=$stopBandRms",
            stopBandRms < passBandRms * 0.05
        )
    }

    private fun resampleTone(frequencyHz: Int): ByteArray {
        val inputRate = 48_000
        val frameCount = inputRate / 4
        val input = ByteArray(frameCount * 2)
        for (frame in 0 until frameCount) {
            val sample = (sin(2.0 * PI * frequencyHz * frame / inputRate) * 12_000.0)
                .roundToInt().coerceIn(Short.MIN_VALUE.toInt(), Short.MAX_VALUE.toInt())
            input[frame * 2] = (sample and 0xff).toByte()
            input[frame * 2 + 1] = (sample shr 8).toByte()
        }
        return LiveAudioDialogueTranslator.StreamingMonoResampler()
            .convert(input, inputRate, 1)
    }

    private fun outputRms(pcm: ByteArray): Double {
        val sampleCount = pcm.size / 2
        val start = 128.coerceAtMost(sampleCount / 4)
        var energy = 0.0
        var count = 0
        for (index in start until sampleCount) {
            val low = pcm[index * 2].toInt() and 0xff
            val high = pcm[index * 2 + 1].toInt()
            val sample = ((high shl 8) or low).toShort().toDouble()
            energy += sample * sample
            count++
        }
        return if (count == 0) 0.0 else sqrt(energy / count)
    }
}
