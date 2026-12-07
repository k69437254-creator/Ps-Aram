// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GamePackTextMatcherTest {
    @Test
    fun normalizationUnifiesPunctuationAndCurlyApostrophes() {
        assertEquals(
            GamePackTextMatcher.normalize("What's wrong with you?!"),
            GamePackTextMatcher.normalize("What’s   wrong with you")
        )
    }

    @Test
    fun fuzzyMatchingAcceptsAMinorOcrCharacterSubstitutionInLongDialogue() {
        assertTrue(
            GamePackTextMatcher.isSafeFuzzyMatch(
                "What's wrong with your brother?",
                "What's wrong with your brothor?"
            )
        )
    }

    @Test
    fun shortFragmentsAreNotFuzzyMatched() {
        assertFalse(GamePackTextMatcher.isSafeFuzzyMatch("Get down!", "Get in!"))
    }

    @Test
    fun exactShortFragmentsRemainEquivalentAfterNormalization() {
        assertEquals(
            1.0,
            GamePackTextMatcher.similarity("No!", "No."),
            0.0
        )
    }
}
