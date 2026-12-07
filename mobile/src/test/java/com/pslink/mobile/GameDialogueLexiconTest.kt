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

    @Test fun ambiguousCommandsNeedAConfidentContext() {
        assertNull(GameDialogueLexicon.contextualOverride("Get down", emptyList()))
        val threatContext = DialogueContextSnapshot(
            DialogueContextKind.THREAT_COMMAND, 0.9f, true, 2
        )
        assertEquals(
            "انبطح على الأرض!",
            GameDialogueLexicon.contextualOverride("Get down", emptyList(), threatContext)
        )
        assertEquals(
            "ارمِ السلاح!",
            GameDialogueLexicon.contextualOverride("Drop it", emptyList(), threatContext)
        )
        assertEquals("ارفع إيديك!", GameDialogueLexicon.contextualOverride("Hands up", emptyList()))
    }

    @Test fun unknownPhrasesAreLeftToGoogleTranslation() {
        assertNull(GameDialogueLexicon.contextualOverride("I will see you tomorrow", emptyList()))
    }
}
