// SPDX-License-Identifier: AGPL-3.0-only
// Based on GameTranslator v1.8.50 / CouchSubs; copyright and notices are retained in docs.
package com.pslink.mobile.gamepacks

/** Keeps dialogue dashes and speaker markers intact around pack lookups. */
object SpeakerPrefix {
    private val pattern = Regex("^(?:[-–—]+|>{1,3})\\s*")

    fun split(text: String): Pair<String, String> {
        val trimmed = text.trim()
        val match = pattern.find(trimmed) ?: return "" to trimmed
        return match.value to trimmed.substring(match.value.length).trim()
    }
}
