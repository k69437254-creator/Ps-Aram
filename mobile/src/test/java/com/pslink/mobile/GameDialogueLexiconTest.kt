// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class GameDialogueLexiconTest {
    @Test fun exactAmericanPhraseUsesReviewedArabicEquivalent() {
        assertEquals("عندك مشكلة معي؟", GameDialogueLexicon.contextualOverride("You got beef with me?", emptyList()))
    }

    @Test fun ambiguousSingleWordNeedsContext() {
        assertNull(GameDialogueLexicon.contextualOverride("sick", emptyList()))
        assertEquals("مذهل!", GameDialogueLexicon.contextualOverride("sick", listOf("That was a great move")))
    }

    @Test fun unmatchedPhraseIsNotForceRewritten() {
        assertNull(GameDialogueLexicon.contextualOverride("I will see you tomorrow", emptyList()))
    }
}
