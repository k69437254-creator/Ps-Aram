// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile.capture

import org.junit.Assert.assertEquals
import org.junit.Test

class PcmPresentationTimelineTest {
    @Test
    fun advancesByPcmDurationInsteadOfCallbackArrival() {
        val timeline = PcmPresentationTimeline(48_000, 2)

        assertEquals(10_000_000L, timeline.timestampFor(10_000_000_000L, 3_840))
        assertEquals(10_020_000L, timeline.timestampFor(10_025_000_000L, 3_840))
        assertEquals(10_040_000L, timeline.timestampFor(10_026_000_000L, 1_920))
    }

    @Test
    fun carriesFractionalMicrosecondsAcrossChunks() {
        val timeline = PcmPresentationTimeline(44_100, 1)

        assertEquals(1_000_000L, timeline.timestampFor(1_000_000_000L, 2))
        assertEquals(1_000_022L, timeline.timestampFor(1_010_000_000L, 2))
        assertEquals(1_000_045L, timeline.timestampFor(1_020_000_000L, 2))
        assertEquals(1_000_068L, timeline.timestampFor(1_030_000_000L, 2))
    }

    @Test
    fun avoidsLongTermRoundingDriftAt44100Hz() {
        val timeline = PcmPresentationTimeline(44_100, 1)
        repeat(44_100) {
            timeline.timestampFor(2_000_000_000L, 2)
        }
        assertEquals(3_000_000L, timeline.timestampFor(2_000_000_000L, 2))
    }
}
