// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class GameDialogueContextTest {
    @Test fun sourceNormalizationRemovesSubtitleTimingWithoutRemovingProfanity() {
        assertEquals("fuck off", DialogueContextClassifier.normalize("\"~sl:0:1.2~Fuck off!\""))
    }

    @Test fun policeAndThreatContextsAreClassifiedSeparately() {
        assertEquals(DialogueContextKind.POLICE_RADIO,
            DialogueContextClassifier.classify("615, reporting a low-level disturbance."))
        assertEquals(DialogueContextKind.THREAT_COMMAND,
            DialogueContextClassifier.classify("Hands where I can see them!"))
        assertEquals(DialogueContextKind.PURSUIT,
            DialogueContextClassifier.classify("Subject is fleeing on foot."))
    }

    @Test fun ambiguousGetDownDoesNotChooseAnUnsafeMeaningWithoutContext() {
        assertEquals(DialogueContextKind.UNKNOWN, DialogueContextClassifier.classify("Get down!"))
        val evidence = listOf(DialogueCorpusEvidence(DialogueContextKind.THREAT_COMMAND, 0.9f, true))
        val snapshot = DialogueContextClassifier.infer("Get down!", listOf("Drop the gun!"), evidence)
        assertTrue(snapshot.supports(DialogueContextKind.THREAT_COMMAND))
        assertTrue(snapshot.exactCorpusMatch)
    }

    @Test fun unrelatedDialogueDoesNotCreateAForcedContext() {
        val snapshot = DialogueContextClassifier.infer(
            "I will see you tomorrow.",
            listOf("The weather is nice today.", "I should get home."),
            emptyList()
        )
        assertEquals(DialogueContextKind.UNKNOWN, snapshot.kind)
        assertFalse(snapshot.exactCorpusMatch)
    }
}
