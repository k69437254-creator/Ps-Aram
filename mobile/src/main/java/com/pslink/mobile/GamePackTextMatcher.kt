// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import java.text.Normalizer
import java.util.Locale

/**
 * Conservative text matching for OCR output against locally imported game packs.
 * Short dialogue fragments are never fuzzy-matched: they must be exact.
 */
internal object GamePackTextMatcher {
    fun normalize(value: String): String = Normalizer.normalize(value, Normalizer.Form.NFKC)
        .lowercase(Locale.ROOT)
        .replace('\u2018', '\'')
        .replace('\u2019', '\'')
        .replace('\u02bc', '\'')
        .replace(Regex("[^\\p{L}\\p{N}']+"), " ")
        .replace(Regex("\\s+"), " ")
        .trim()

    /** Returns a score in [0, 1]. A value of 1 means normalized equality. */
    fun similarity(leftRaw: String, rightRaw: String): Double {
        val left = normalize(leftRaw)
        val right = normalize(rightRaw)
        if (left.isBlank() || right.isBlank()) return 0.0
        if (left == right) return 1.0
        if (left.length < MIN_FUZZY_LENGTH || right.length < MIN_FUZZY_LENGTH) return 0.0
        if (kotlin.math.abs(left.length - right.length) > MAX_LENGTH_DELTA) return 0.0

        val leftTokens = left.split(' ').filter(String::isNotBlank).toSet()
        val rightTokens = right.split(' ').filter(String::isNotBlank).toSet()
        if (leftTokens.size < MIN_FUZZY_TOKENS || rightTokens.size < MIN_FUZZY_TOKENS) return 0.0

        val tokenDenominator = (leftTokens.size + rightTokens.size).coerceAtLeast(1)
        val tokenDice = 2.0 * leftTokens.intersect(rightTokens).size.toDouble() / tokenDenominator
        val editSimilarity = 1.0 - levenshteinDistance(left, right).toDouble() /
            maxOf(left.length, right.length).coerceAtLeast(1)

        // Character similarity catches single-character OCR substitutions. Token
        // overlap is a secondary guard; the caller also rejects ambiguous winners.
        return (0.82 * editSimilarity + 0.18 * tokenDice).coerceIn(0.0, 1.0)
    }

    fun isSafeFuzzyMatch(leftRaw: String, rightRaw: String): Boolean =
        similarity(leftRaw, rightRaw) >= MIN_ACCEPTED_SIMILARITY

    private fun levenshteinDistance(left: String, right: String): Int {
        // Inputs are capped by the importer and OCR pipeline. Keep only two rows in memory.
        var previous = IntArray(right.length + 1) { it }
        var current = IntArray(right.length + 1)
        for (i in left.indices) {
            current[0] = i + 1
            for (j in right.indices) {
                val substitution = if (left[i] == right[j]) 0 else 1
                current[j + 1] = minOf(
                    current[j] + 1,
                    previous[j + 1] + 1,
                    previous[j] + substitution
                )
            }
            val swap = previous
            previous = current
            current = swap
        }
        return previous[right.length]
    }

    const val MIN_ACCEPTED_SIMILARITY = 0.92
    private const val MIN_FUZZY_LENGTH = 14
    private const val MIN_FUZZY_TOKENS = 3
    private const val MAX_LENGTH_DELTA = 18
}
