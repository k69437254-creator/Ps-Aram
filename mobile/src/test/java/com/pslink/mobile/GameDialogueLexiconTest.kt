// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

class GameDialogueLexiconTest {
    @Test fun exactAmericanPhraseUsesReviewedArabicEquivalent() {
        assertEquals("عندك مشكلة معي؟", GameDialogueLexicon.contextualOverride("You got beef with me?", emptyList()))
    }

    @Test fun commonStreetPhrasesAndProfanityKeepTheirForce() {
        assertEquals("تبًا لك، ابتعد عني!", GameDialogueLexicon.contextualOverride("Fuck off", emptyList()))
        assertEquals("ابن العاهرة!", GameDialogueLexicon.contextualOverride("Son of a bitch", emptyList()))
        assertEquals("إنه كمين!", GameDialogueLexicon.contextualOverride("It's a setup", emptyList()))
    }

    @Test fun ambiguousSingleWordNeedsPriorDialogueContext() {
        assertNull(GameDialogueLexicon.contextualOverride("sick", emptyList()))
        assertEquals("مذهل!", GameDialogueLexicon.contextualOverride("sick", listOf("That was a great move")))
        assertNull(GameDialogueLexicon.contextualOverride("cold", emptyList()))
        assertEquals("بارع إلى حد مخيف!", GameDialogueLexicon.contextualOverride("cold", listOf("That was a clean shot")))
    }

    @Test fun unknownPhrasesAreLeftToGoogleTranslation() {
        assertNull(GameDialogueLexicon.contextualOverride("I will see you tomorrow", emptyList()))
    }
}
