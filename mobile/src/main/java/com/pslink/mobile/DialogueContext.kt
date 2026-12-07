// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import java.text.Normalizer
import java.util.Locale

/** Deterministic context signals. Source-file row order is never dialogue order. */
internal enum class DialogueContextKind {
    POLICE_RADIO, THREAT_COMMAND, PURSUIT, STREET_DIALOGUE, UNKNOWN
}

internal data class DialogueContextSnapshot(
    val kind: DialogueContextKind,
    val confidence: Float,
    val exactCorpusMatch: Boolean,
    val matchedCorpusPhrases: Int
) {
    fun supports(vararg expected: DialogueContextKind): Boolean =
        confidence >= 0.58f && expected.contains(kind)

    companion object {
        val UNKNOWN = DialogueContextSnapshot(DialogueContextKind.UNKNOWN, 0f, false, 0)
    }
}

internal data class DialogueCorpusEvidence(
    val kind: DialogueContextKind,
    val similarity: Float,
    val exact: Boolean
)

internal object DialogueContextClassifier {
    private val subtitleMarkup = Regex("~sl:[^~]*~", RegexOption.IGNORE_CASE)
    private val punctuation = Regex("[^\\p{L}\\p{N}\\s']")
    private val whitespace = Regex("\\s+")

    private val threatSignals = listOf(
        "drop the gun", "drop your weapon", "drop the weapon", "hands up",
        "hands where i can see", "on the ground", "stop resisting",
        "you are under arrest", "you're under arrest", "stop or i will shoot",
        "put the gun down", "freeze", "surrender", "open fire", "do not move",
        "everybody get down", "get down and stay down", "get on the ground",
        "get your ass on the ground", "drop it or", "drop it right now"
    )
    private val pursuitSignals = listOf(
        "in pursuit", "fleeing", "on foot", "vehicle", "motorcycle",
        "motorbike", "helicopter", "chopper", "boat", "bicycle",
        "southbound", "northbound", "eastbound", "westbound", "roadblock",
        "ram them", "lost visual", "changed vehicles"
    )
    private val policeSignals = listOf(
        "dispatch", "suspect", "subject", "officer", "backup", "noose",
        "in custody", "10 29", "shots fired", "requesting", "unit",
        "police", "doa", "ems", "air support", "pit them"
    )
    private val streetSignals = listOf(
        "y'all", "gonna", "wanna", "gotta", "ain't", "dude", "buddy",
        "bro", "man", "chill out", "fuck", "shit", "bitch", "asshole",
        "motherfucker", "dumbass", "badass"
    )

    fun normalize(value: String): String {
        var text = Normalizer.normalize(value, Normalizer.Form.NFKC)
        text = subtitleMarkup.replace(text, " ").trim()
        if (text.length >= 2 && text.first() == '"' && text.last() == '"') {
            text = text.substring(1, text.length - 1)
        }
        return punctuation.replace(text.lowercase(Locale.US).replace('’', '\''), " ")
            .let { whitespace.replace(it, " ") }
            .trim()
    }

    fun tokens(value: String): Set<String> =
        normalize(value).split(' ').filter { it.length >= 2 }.toSet()

    fun classify(value: String): DialogueContextKind {
        val text = normalize(value)
        if (text.isBlank()) return DialogueContextKind.UNKNOWN
        if (threatSignals.any(text::contains)) return DialogueContextKind.THREAT_COMMAND
        if (pursuitSignals.any(text::contains)) return DialogueContextKind.PURSUIT
        if (policeSignals.any(text::contains) || Regex("\\b\\d{3}\\b").containsMatchIn(text)) {
            return DialogueContextKind.POLICE_RADIO
        }
        if (streetSignals.any(text::contains)) return DialogueContextKind.STREET_DIALOGUE
        return DialogueContextKind.UNKNOWN
    }

    fun infer(
        source: String,
        previousDialogue: List<String>,
        corpusEvidence: List<DialogueCorpusEvidence> = emptyList()
    ): DialogueContextSnapshot {
        val scores = LinkedHashMap<DialogueContextKind, Float>()
        fun add(kind: DialogueContextKind, score: Float) {
            if (kind == DialogueContextKind.UNKNOWN || score <= 0f) return
            scores[kind] = (scores[kind] ?: 0f) + score
        }
        add(classify(source), 3.0f)
        previousDialogue.takeLast(5).forEachIndexed { index, line ->
            add(classify(line), 0.75f + (index * 0.25f))
        }
        corpusEvidence.forEach { evidence ->
            val bonus = if (evidence.exact) 1.25f else 0f
            add(evidence.kind, 1.6f * evidence.similarity.coerceIn(0f, 1f) + bonus)
        }
        if (scores.isEmpty()) return DialogueContextSnapshot.UNKNOWN
        val winner = scores.maxByOrNull { it.value } ?: return DialogueContextSnapshot.UNKNOWN
        val total = scores.values.sum().coerceAtLeast(0.001f)
        val confidence = winner.value / total
        if (winner.value < 1.0f || confidence < 0.52f) {
            return DialogueContextSnapshot(
                DialogueContextKind.UNKNOWN, confidence,
                corpusEvidence.any { it.exact }, corpusEvidence.size
            )
        }
        return DialogueContextSnapshot(
            winner.key, confidence,
            corpusEvidence.any { it.exact }, corpusEvidence.size
        )
    }
}
