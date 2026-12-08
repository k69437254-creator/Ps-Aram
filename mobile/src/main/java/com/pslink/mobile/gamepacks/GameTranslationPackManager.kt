// SPDX-License-Identifier: AGPL-3.0-only
// Adapted from GameTranslator v1.8.50 / CouchSubs; see docs/GAMETRANSLATOR_NOTICE.txt and license.
package com.pslink.mobile.gamepacks

import android.content.Context
import java.io.File
import java.util.concurrent.CopyOnWriteArrayList
import java.util.concurrent.atomic.AtomicBoolean

/**
 * PS-Link adapter around the GameTranslator v1.8.50 Arabic pack engine.
 * The original pack format, hashing, streaming JSON parser, fuzzy signatures, weekly updater,
 * SHA-256 validation and conservative PackGate are retained. This adapter only binds them to
 * PS-Link's English OCR -> Arabic text path and PS5 running-game status.
 */
class GameTranslationPackManager private constructor(context: Context) {
    // PSLINK_GAME_TRANSLATOR_V1850_ARABIC_MANAGER_V1
    companion object {
        @Volatile private var instance: GameTranslationPackManager? = null
        fun get(context: Context): GameTranslationPackManager =
            instance ?: synchronized(this) {
                instance ?: GameTranslationPackManager(context.applicationContext).also { instance = it }
            }
    }

    private val directory = File(context.filesDir, "pslink-game-translator-packs/ar")
    // The GTA VI pack is bundled as a verified gzip asset; its bytes are shared by
    // GamePackLibrary and PackStore's bundled-hash check to avoid a duplicate download.
    private val bundledPackLoader: () -> ByteArray = {
        context.assets.open("gamepacks/gta6.json.gz").use { it.readBytes() }
    }
    private val bundledPackSha256: String by lazy(LazyThreadSafetyMode.SYNCHRONIZED) {
        PackStore.sha256(bundledPackLoader())
    }
    private val store = PackStore(
        directory = directory,
        server = HttpPackServer(PackStore.DEFAULT_URL),
        bundledHashes = { setOf(bundledPackSha256) },
        language = PackTranslation.packLanguage("en", "ar") ?: "ar"
    )
    private val library = GamePackLibrary(
        bundled = { listOf("gta6.json.gz" to bundledPackLoader) },
        userDirectory = directory,
        lowPriority = { store.legacyIds() }
    )
    private val refreshing = AtomicBoolean(false)
    private val completionCallbacks = CopyOnWriteArrayList<(String) -> Unit>()
    @Volatile private var lastStatus = "سيتم تنزيل مكتبة الحزم العربية تلقائيًا عند توفر اتصال بالإنترنت."
    @Volatile private var loaded = false
    @Volatile private var consoleHost: String? = null
    @Volatile private var ps5Target = false
    @Volatile private var activeTitleId: String? = null
    @Volatile private var activeGameName: String? = null
    @Volatile private var consecutiveStatusMisses = 0
    @Volatile private var gate = PackGate()

    init {
        refreshAsync(force = false)
    }

    @Synchronized
    fun setConsoleTarget(host: String?, isPs5: Boolean) {
        val cleanHost = host?.trim()?.takeIf { it.isNotEmpty() }
        if (consoleHost != cleanHost || ps5Target != isPs5) {
            consoleHost = cleanHost
            ps5Target = isPs5
            activeTitleId = null
            activeGameName = null
            consecutiveStatusMisses = 0
            library.detected = null
            gate = PackGate()
        }
    }

    /** Weekly automatic manifest refresh; downloaded gzip files are SHA-256 checked by the upstream PackStore. */
    fun refreshAsync(force: Boolean = false, onComplete: ((String) -> Unit)? = null) {
        onComplete?.let(completionCallbacks::add)
        if (!refreshing.compareAndSet(false, true)) return
        Thread({
            setStatus("جارٍ التحقق من فهرس حزم الألعاب العربية…")
            try {
                val result = runCatching { store.refresh(force = force) }
                // A network failure must not discard valid packs already stored locally.
                synchronized(this@GameTranslationPackManager) {
                    library.reload()
                    library.warmUp()
                    loaded = true
                    activeGameName?.let { name ->
                        library.detected = library.findByGameName(name)
                    }
                }
                val infos = runCatching { library.infos }.getOrDefault(emptyList())
                val installed = runCatching { store.installed().size }.getOrDefault(0)
                val status = if (result.isSuccess) {
                    val refresh = result.getOrThrow()
                    buildString {
                        append("مكتبة الحزم العربية جاهزة: ${infos.size} لعبة و${infos.sumOf { it.entries }} عبارة. ")
                        append("تم تنزيل ${refresh.downloaded.size} حزمة جديدة.")
                        if (refresh.skipped) append(" الفهرس محدّث؛ موعد المراجعة التالية خلال سبعة أيام.")
                    }
                } else if (result.exceptionOrNull() is PackDownloadException &&
                    result.exceptionOrNull()?.message == "empty list") {
                    "لم يعرض فهرس GameTranslator حزمًا عربية منشورة حاليًا؛ ستبقى الحزم المحلية محفوظة ويستمر ML Kit حتى نشر حزم lang=ar."
                } else {
                    "تعذر تحديث الخادم الآن؛ ستُستخدم الحزم المحفوظة (${infos.size} لعبة، $installed حزمة) وتُعاد المحاولة لاحقًا."
                }
                publishStatus(status)
            } catch (error: Exception) {
                val status = "تعذر تجهيز مكتبة الحزم: ${error.message ?: "خطأ غير معروف"}. ستُعاد المحاولة تلقائيًا."
                publishStatus(status)
            } finally {
                refreshing.set(false)
                // Close the race where another caller registered a callback as this refresh completed.
                if (completionCallbacks.isNotEmpty()) refreshAsync(force = false)
            }
        }, "PSLink-GameTranslator-Pack-Refresh").apply {
            isDaemon = true
            start()
        }
    }

    fun statusText(): String = lastStatus

    private fun setStatus(value: String) {
        lastStatus = value
    }

    private fun publishStatus(value: String) {
        lastStatus = value
        val callbacks = completionCallbacks.toList()
        completionCallbacks.removeAll(callbacks.toSet())
        callbacks.forEach { callback -> runCatching { callback(value) } }
    }

    /**
     * Poll the PS5's own discovery endpoint, which exposes running-app-titleid/name.
     * If native metadata is unavailable, GameTranslator's conservative 3-long-lines PackGate is used.
     */
    @Synchronized
    fun updateActiveGame() {
        if (!ps5Target) return
        val host = consoleHost ?: return
        val info = Ps5Status.query(host, 1_500)
        if (info?.game != null) {
            val game = info.game
            val changed = activeTitleId != game.titleId
            activeTitleId = game.titleId
            activeGameName = game.name
            consecutiveStatusMisses = 0
            val packId = if (loaded) library.findByGameName(game.name) else null
            library.detected = packId
            if (changed) gate = PackGate()
        } else {
            consecutiveStatusMisses++
            // Do not keep pinning a previous game's pack after repeated unanswered PS5 status queries.
            if (consecutiveStatusMisses >= 3 && activeTitleId != null) {
                activeTitleId = null
                activeGameName = null
                library.detected = null
                gate = PackGate()
            }
        }
    }

    /** Exact, segment, sentence and fuzzy lookup from the original engine. English OCR only. */
    @Synchronized
    fun lookupArabic(source: String): String? {
        if (PackTranslation.packLanguage("en", "ar") != "ar") return null
        if (!loaded) {
            // The library can still load cached packs while the network refresh is running.
            runCatching { library.warmUp(); loaded = true }
        }
        if (!loaded) return null
        val match = runCatching { PackTranslation.match(library, source) }.getOrNull() ?: return null
        if (library.gameKnown) return match.text
        return gate.filter(source, match)?.text
    }

    fun activeGameLabel(): String? = activeGameName
    fun activePackId(): String? = library.searchScope
}
