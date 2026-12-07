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
        "youre dead" to "انتهى أمرك!",
        "get out of my face" to "ابتعد عن وجهي!",
        "back the hell off" to "ابتعد عني حالًا!",
        "cut the crap" to "كف عن هذا الهراء!",
        "you messed with the wrong guy" to "لقد عبثت مع الشخص الخطأ.",
        "you messed with the wrong woman" to "لقد عبثت مع المرأة الخطأ.",
        "no way" to "مستحيل!",
        "no shit" to "لا تقل لي!",
        "that's bullshit" to "هذا هراء محض!",
        "thats bullshit" to "هذا هراء محض!",
        "you're full of shit" to "أنت تكذب كذبًا صريحًا.",
        "youre full of shit" to "أنت تكذب كذبًا صريحًا.",
        "you piece of shit" to "أيها الحقير!",
        "motherfucker" to "يا ابن العاهرة!",
        "shut the fuck up" to "أغلق فمك اللعين!",
        "get the fuck out" to "اخرج من هنا بحق الجحيم!",
        "what a dumbass" to "يا لك من أحمق!",
        "you dumbass" to "أيها الأحمق!",
        "you asshole" to "أيها الوغد!",
        "for fuck's sake" to "بحق الجحيم!",
        "chill out" to "اهدأ!",
        "leave me alone" to "اتركني وشأني!",
        "give me a break" to "ارحمني، كفى!",
        "what's going on" to "ما الذي يجري؟",
        "whats going on" to "ما الذي يجري؟",
        "we're screwed" to "لقد وقعنا في ورطة كبيرة.",
        "were screwed" to "لقد وقعنا في ورطة كبيرة.",
        "we're in deep shit" to "نحن في ورطة كبيرة جدًا.",
        "were in deep shit" to "نحن في ورطة كبيرة جدًا.",
        "on the run" to "هارب من الشرطة.",
        "lay low" to "اختبئ وابقَ بعيدًا عن الأنظار.",
        "five-oh" to "الشرطة.",
        "the feds" to "الشرطة الفيدرالية.",
        "we got company" to "لدينا زوار غير مرغوب فيهم.",
        "it's a setup" to "إنه كمين!",
        "its a setup" to "إنه كمين!",
        "heads up" to "انتبه!",
        "watch your back" to "احذر على نفسك.",
        "cover me" to "غطِّ عليّ!",
        "i got your back" to "سأساندك.",
        "get in the car" to "اركب السيارة!",
        "floor it" to "اضغط دواسة الوقود إلى أقصى حد!",
        "step on it" to "زد السرعة!",
        "let's bounce" to "هيا نغادر.",
        "lets bounce" to "هيا نغادر.",
        "you blew it" to "لقد أفسدت الأمر!",
        "you screwed up" to "لقد أخطأت بشدة!",
        "you wish" to "تمنَّ ذلك كما تشاء!",
        "dream on" to "واصل أحلامك!",
        "that's wild" to "هذا جنوني!",
        "thats wild" to "هذا جنوني!",
        "that's fire" to "هذا رائع!",
        "thats fire" to "هذا رائع!",
        "get lost" to "اغرب عن وجهي!",
        "beat it" to "انصرف من هنا!",
        "don't push it" to "لا تتمادَ!",
        "dont push it" to "لا تتمادَ!",
        "knock it off" to "توقف عن هذا!",
        "watch out" to "احذر!",
        "we're good" to "كل شيء على ما يرام بيننا.",
        "were good" to "كل شيء على ما يرام بيننا.",
        "bring it on" to "هات ما عندك!",
        "get your act together" to "رتّب أمورك!",
        "you're toast" to "انتهى أمرك!",
        "youre toast" to "انتهى أمرك!",
    )

    fun normalize(text: String): String = Normalizer.normalize(text, Normalizer.Form.NFKC)
        .lowercase(Locale.US)
        .replace('’', '\'')
        .replace(Regex("[^\\p{L}\\p{N}\\s']"), " ")
        .replace(Regex("\\s+"), " ")
        .trim()

    private val normalizedPhraseTranslations = phraseTranslations.entries.associate { normalize(it.key) to it.value }

    /**
     * Returns an Arabic override only for an exact, reviewed phrase or a narrow
     * context-sensitive single-word case. Null means: keep Google's translation.
     */
    fun contextualOverride(
        source: String,
        previousDialogue: List<String>,
        corpusContext: DialogueContextSnapshot? = null
    ): String? {
        val normalized = normalize(source)
        normalizedPhraseTranslations[normalized]?.let { return it }

        // Disambiguate short commands only when independent context is sufficiently strong.
        if (normalized == "get down" || normalized == "just get down") {
            if (corpusContext?.supports(
                    DialogueContextKind.THREAT_COMMAND,
                    DialogueContextKind.POLICE_RADIO
                ) == true) return "انبطح على الأرض!"
        }
        if (normalized == "drop it" || normalized == "drop the gun" || normalized == "drop the weapon") {
            if (corpusContext?.supports(DialogueContextKind.THREAT_COMMAND) == true) {
                return "ارمِ السلاح!"
            }
        }
        if (normalized == "hands up") return "ارفع إيديك!"
        if (normalized == "stop resisting") return "بطل مقاومة!"
        if (normalized == "stop your vehicle") return "وقف السيارة حالًا!"

        if (normalized == "sick") {
            val context = previousDialogue.takeLast(3).joinToString(" ") { normalize(it) }
            val positiveContext = listOf(
                "that was", "that is", "that's", "nice shot", "nice move", "good move",
                "that looked", "incredible", "awesome", "great job"
            ).any(context::contains)
            if (positiveContext) return "مذهل!"
        }

        val context = previousDialogue.takeLast(5).joinToString(" ") { normalize(it) }
        if (normalized == "cold") {
            val skillContext = listOf("shot", "move", "driving", "aim", "that was", "clean").any(context::contains)
            if (skillContext) return "بارع إلى حد مخيف!"
        }
        if (normalized == "heat") {
            val policeContext = listOf("cops", "police", "feds", "wanted", "running").any(context::contains)
            if (policeContext) return "ملاحقة الشرطة / الضغط الأمني."
        }
        if (normalized == "piece") {
            val weaponContext = listOf("gun", "carry", "shoot", "ammo", "holster").any(context::contains)
            if (weaponContext) return "مسدس."
        }

        return null
    }
}
