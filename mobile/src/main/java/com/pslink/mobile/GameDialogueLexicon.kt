// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import java.text.Normalizer
import java.util.Locale

/**
 * Small, deterministic vocabulary for common American game-dialogue expressions.
 * This does not train or modify Google's speech/translation models. Exact phrase
 * overrides are deliberately conservative; unmatched speech remains Google ML Kit output.
 */
internal object GameDialogueLexicon {
    private val phraseTranslations = mapOf(
        "you got beef with me" to "عندك مشكلة معي؟",
        "you got a problem with me" to "هل لديك مشكلة معي؟",
        "what's your problem" to "ما مشكلتك؟",
        "whats your problem" to "ما مشكلتك؟",
        "you gotta be kidding me" to "لا بد أنك تمزح معي!",
        "you have got to be kidding me" to "لا بد أنك تمزح معي!",
        "are you kidding me" to "هل تمزح معي؟",
        "what the hell" to "ما هذا بحق الجحيم؟",
        "what the fuck" to "ما هذا بحق الجحيم؟",
        "who the hell are you" to "من تكون بحق الجحيم؟",
        "get off my back" to "كف عن مضايقتي!",
        "get out of my face" to "ابتعد عن وجهي!",
        "back the hell off" to "ابتعد عني حالًا!",
        "back off" to "ابتعد عني!",
        "cut the crap" to "كف عن هذا الهراء!",
        "stop messing with me" to "كف عن العبث معي!",
        "don't mess with me" to "لا تعبث معي!",
        "dont mess with me" to "لا تعبث معي!",
        "you messed with the wrong guy" to "لقد عبثت مع الشخص الخطأ.",
        "you messed with the wrong woman" to "لقد عبثت مع المرأة الخطأ.",
        "my bad" to "خطئي، أعتذر.",
        "no way" to "مستحيل!",
        "no shit" to "لا تقل لي!",
        "bullshit" to "هراء محض!",
        "that's bullshit" to "هذا هراء محض!",
        "thats bullshit" to "هذا هراء محض!",
        "you're full of shit" to "أنت تكذب كذبًا صريحًا.",
        "youre full of shit" to "أنت تكذب كذبًا صريحًا.",
        "piece of shit" to "يا حقير!",
        "you piece of shit" to "أيها الحقير!",
        "son of a bitch" to "ابن العاهرة!",
        "motherfucker" to "يا ابن العاهرة!",
        "fuck off" to "تبًا لك، ابتعد عني!",
        "shut the fuck up" to "أغلق فمك اللعين!",
        "get the fuck out" to "اخرج من هنا بحق الجحيم!",
        "what a dumbass" to "يا لك من أحمق!",
        "you dumbass" to "أيها الأحمق!",
        "you asshole" to "أيها الوغد!",
        "asshole" to "وغد!",
        "damn it" to "تبًا!",
        "god damn it" to "اللعنة!",
        "for fuck's sake" to "بحق الجحيم!",
        "for fucks sake" to "بحق الجحيم!",
        "what a mess" to "يا لها من فوضى!",
        "that's messed up" to "هذا أمر شائن.",
        "thats messed up" to "هذا أمر شائن.",
        "that was sick" to "كان ذلك مذهلًا!",
        "that is sick" to "هذا مذهل!",
        "that's sick" to "هذا مذهل!",
        "thats sick" to "هذا مذهل!",
        "badass" to "رائع ومثير للإعجاب.",
        "chill out" to "اهدأ!",
        "calm your ass down" to "اهدأ فورًا!",
        "I'm out" to "أنا راحل.",
        "im out" to "أنا راحل.",
        "I'm in" to "أنا موافق، سأشارك.",
        "im in" to "أنا موافق، سأشارك.",
        "I'm down" to "أنا موافق.",
        "im down" to "أنا موافق.",
        "leave me alone" to "اتركني وشأني!",
        "keep your mouth shut" to "أبقِ فمك مغلقًا!",
        "you wish" to "تمنَّ ذلك كما تشاء!",
        "dream on" to "واصل أحلامك!",
        "get real" to "كف عن الأوهام!",
        "give me a break" to "ارحمني، كفى!",
        "what's going on" to "ما الذي يجري؟",
        "whats going on" to "ما الذي يجري؟",
        "we're screwed" to "لقد وقعنا في ورطة كبيرة.",
        "were screwed" to "لقد وقعنا في ورطة كبيرة.",
        "you're dead" to "انتهى أمرك!",
        "youre dead" to "انتهى أمرك!"
    )

    /** Short hints for SpeechRecognizer implementations that honor EXTRA_BIASING_STRINGS. */
    val recognitionBiasingStrings: ArrayList<String> = arrayListOf(
        "GTA", "GTA six", "Grand Theft Auto", "Vice City", "Leonida", "Los Santos",
        "Rockstar", "PlayStation", "PS5", "Remote Play", "Lucia", "Jason",
        "Franklin", "Michael", "Trevor", "Chop", "Lamar", "Ballas", "Vagos",
        "Grove Street", "mission", "wanted level", "getaway driver", "cop", "cops",
        "you got beef with me", "what the hell", "what the fuck", "bullshit",
        "son of a bitch", "motherfucker", "fuck off", "get off my back", "badass",
        "chill out", "my bad", "no shit", "piece of shit", "shut the fuck up"
    )

    fun normalize(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFKC)
        .lowercase(Locale.US)
        .replace('’', '\'')
        .replace(Regex("[^\\p{L}\\p{N}\\s']"), " ")
        .replace(Regex("\\s+"), " ")
        .trim()

    /**
     * Returns an Arabic override only for an exact, reviewed phrase or a narrow
     * context-sensitive single-word case. Null means: keep Google's translation.
     */
    fun contextualOverride(source: String, previousDialogue: List<String>): String? {
        val normalized = normalize(source)
        phraseTranslations[normalized]?.let { return it }

        if (normalized == "sick") {
            val context = previousDialogue.takeLast(3).joinToString(" ") { normalize(it) }
            val positiveContext = listOf(
                "that was", "that is", "that's", "nice shot", "nice move", "good move",
                "that looked", "incredible", "awesome", "great job"
            ).any(context::contains)
            if (positiveContext) return "مذهل!"
        }

        if (normalized == "cold") {
            val context = previousDialogue.takeLast(3).joinToString(" ") { normalize(it) }
            val skillContext = listOf("shot", "move", "driving", "aim", "that was").any(context::contains)
            if (skillContext) return "بارع إلى حد مخيف!"
        }

        return null
    }
}
