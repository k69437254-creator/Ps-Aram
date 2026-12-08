// SPDX-License-Identifier: AGPL-3.0-only
// CouchSubs'tan uyarlandı: CouchSubs (Copyright (C) 2026 Sinan Yorulmaz), AGPL-3.0, yazarının izniyle.
// Kaynak: couchsubs-android/app/src/main/java/com/couchsubs/mobile/packs/PackStore.kt
package com.pslink.mobile.gamepacks

import org.json.JSONException
import org.json.JSONObject
import java.io.File
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.security.MessageDigest

/** Sunucudaki bir paket (GET /v1/packs). */
/** [lang]: paketin çeviri dili; sunucu yazmadıysa Türkçe (Arabic packs must explicitly advertise lang=ar). */
data class RemotePack(val id: String, val title: String, val version: Long, val sha256: String, val size: Long, val entries: Int,
                      val lang: String = "tr")

/** Paket indirilemedi; [status] HTTP kodu (429: sınır aşıldı), ağ hatasında null. */
class PackDownloadException(val status: Int?, message: String) : IOException(message)

/** Paket sunucusu (gerçeği [HttpPackServer]; testlerde sahtesi). */
interface PackServer {
    fun list(): List<RemotePack>
    fun download(id: String): ByteArray
    /** Sunucunun kimliği (adresi). Değişirse (uygulama başka bir paket sunucusuna geçti) yenileme haftayı beklemez. */
    val identity: String get() = ""
}

/**
 * Sunucudaki yeni ve güncellenen oyun paketleri (ücretsiz, hesapsız): sunucudan indirilir, SHA-256 ile doğrulanıp
 * uygulamanın klasöründe saklanır, haftada bir yenilenir. Sürümü değişmeyen paket yeniden indirilmez; sunucudan kalkan
 * paket silinir. Bozuk ya da yarım dosya hiçbir zaman yüklenmez (önce geçici dosyaya yazılır, doğrulanınca yerine
 * konur). Uygulamayla gelen paketlerle aynı kimlikteki indirilmiş paket onların yerine geçer (bkz. GamePackLibrary).
 *
 * [bundledHashes]: uygulamayla gelen paket dosyalarının SHA-256'ları (küçük harf hex). Sunucudaki paket bunlardan
 * biriyle aynıysa indirilmez (uygulamada zaten var); yalnız gerekince ve yenileme başına bir kez hesaplanır.
 */
class PackStore(
    private val directory: File,
    private val server: PackServer,
    private val clock: () -> Long = System::currentTimeMillis,
    private val bundledHashes: () -> Set<String> = { emptySet() },
    /** Bu deponun dili (PackTranslation.packLanguage); sunucudaki başka dillerin paketleri bu depoya inmez. */
    val language: String = LANGUAGE,
) {
    companion object {
        const val REFRESH_INTERVAL_MS = 7L * 24 * 60 * 60 * 1000
        /**
         * Paketlerin kullanıldığı tek dil (PackTranslation.applies: İngilizce → Arapça). Sunucudaki başka dillerin paketleri
         * indirilmez ve elde olanları sildirmez.
         */
        const val LANGUAGE = "ar"

        /** Sunucu listesinden bu uygulamanın kullandığı dilin paketleri. */
        private val SAFE_PACK_ID = Regex("^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$")
        private val SHA256_HEX = Regex("^[0-9a-fA-F]{64}$")
        const val MAX_PACK_BYTES = 256L * 1024L * 1024L

        fun usable(packs: List<RemotePack>, language: String = LANGUAGE): List<RemotePack> =
            packs.filter {
                it.lang.lowercase() == language.lowercase() &&
                    SAFE_PACK_ID.matches(it.id) && SHA256_HEX.matches(it.sha256) &&
                    it.size in 1..MAX_PACK_BYTES && it.entries > 0 && it.version >= 0L
            }
        /** GameTranslator'ın paket sunucusu (server/packs). */
        const val DEFAULT_URL = "https://gametranslator-packs.gametranslator-pool.workers.dev"
        private const val MANIFEST = "packs.state"

        fun sha256(data: ByteArray): String =
            MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it.toInt() and 0xff) }

        /** Paket adından oyunun adı: "Grand Theft Auto VI (ek satırlar)" ile "Grand Theft Auto VI" aynı oyundur. */
        fun gameName(title: String): String {
            var name = title.trim().lowercase()
            for (suffix in listOf(" (ek satırlar)", " (extra lines)")) if (name.endsWith(suffix)) name = name.dropLast(suffix.length)
            return name
        }
    }

    /**
     * [bundled]: sunucudaki sürüm uygulamayla gelenle aynı; dosyası yok. [legacy]: önceki paket sunucusundan inmiş; şimdiki
     * sunucu aynı oyunun paketini sunana kadar cihazda kalır, listede yok diye silinmez.
     */
    data class Local(val id: String, val title: String, val version: Long, val sha256: String, val bundled: Boolean = false,
                     val legacy: Boolean = false)

    /** Yenilemenin sonucu: indirilen ve silinen paketler; [skipped] true ise süresi gelmediği için bakılmadı. */
    data class Refresh(val downloaded: List<String> = emptyList(), val removed: List<String> = emptyList(), val skipped: Boolean = false)

    private val lock = Any()

    /** Klasör (GamePackLibrary'nin kullanıcı klasörü olarak verilir). */
    val folder: File get() = directory

    /** Doğrulanmış, yüklenmeye hazır paket dosyaları. */
    fun files(): List<File> = synchronized(lock) {
        manifest().packs.filter { !it.bundled }.mapNotNull { local -> packFile(local.id).takeIf { it.isFile } }
    }

    fun installed(): List<Local> = synchronized(lock) { manifest().packs.filter { !it.bundled } }

    val lastCheck: Long get() = synchronized(lock) { manifest().checked }

    /** Elde paket var ama son yenileme başka bir sunucudandı (uygulama yeni paket sunucusuna geçti, henüz bakılmadı). */
    val serverChanged: Boolean get() = synchronized(lock) { manifest().let { it.packs.isNotEmpty() && it.source != server.identity } }

    /**
     * Önceki paket sunucusundan inmiş, şimdiki sunucuda karşılığı olmayan paketler. Kütüphanede en düşük önceliktedir
     * (bkz. GamePackLibrary lowPriority).
     */
    fun legacyIds(): Set<String> = synchronized(lock) { manifest().packs.filter { it.legacy && !it.bundled }.map { it.id }.toSet() }

    /**
     * Süresi geldiyse (ya da [force]) sunucuya bakar ve değişen paketleri indirir (bloklar). Liste alınamazsa elde
     * olanlar kalır; inemeyen paket bir sonraki açılışta yeniden denenir.
     */
    fun refresh(force: Boolean = false): Refresh = synchronized(lock) {
        val stored = manifest()
        val checked = stored.checked
        // Başka bir sunucudan gelindiyse (uygulama güncellendi, adres değişti) hemen bakılır; oradan inen paketler önceki
        // sunucunun paketleri sayılır.
        val switched = stored.source != server.identity
        val current = if (switched) stored.packs.map { if (it.bundled) it else it.copy(legacy = true) } else stored.packs
        if (!force && !switched && current.isNotEmpty() && clock() - checked < REFRESH_INTERVAL_MS) return Refresh(skipped = true)
        val remote = usable(server.list(), language)
        // Boş liste sunucu tarafında bir sorundur: hiçbir paket silinmez, bir sonraki açılışta yeniden denenir.
        if (remote.isEmpty()) throw PackDownloadException(null, "empty list")
        directory.mkdirs()
        val kept = mutableListOf<Local>()
        val downloaded = mutableListOf<String>()
        var bundled: Set<String>? = null
        for (pack in remote) {
            val existing = current.firstOrNull { it.id == pack.id }
            val file = packFile(pack.id)
            if (existing != null && existing.bundled && existing.version == pack.version && existing.sha256.equals(pack.sha256, ignoreCase = true)) {
                kept.add(existing)
                continue
            }
            if (existing != null && !existing.bundled && existing.version == pack.version && existing.sha256.equals(pack.sha256, ignoreCase = true) &&
                file.isFile && sha256(file.readBytes()).equals(pack.sha256, ignoreCase = true)
            ) {
                kept.add(existing.copy(legacy = false))
                continue
            }
            // Uygulamayla gelen paketin aynısı indirilmez.
            val inApp = bundled ?: runCatching { bundledHashes() }.getOrDefault(emptySet()).also { bundled = it }
            if (pack.sha256.lowercase() in inApp) {
                file.delete()
                kept.add(Local(pack.id, pack.title, pack.version, pack.sha256.lowercase(), bundled = true))
                continue
            }
            val data = try {
                server.download(pack.id)
            } catch (error: PackDownloadException) {
                // Bu paket şimdi inmedi: eski sürümü (ya da önceki sunucunun paketi) kalır, sonraki açılışta yeniden denenir.
                keepOld(existing, file, kept)
                continue
            }
            if (data.size.toLong() != pack.size || !sha256(data).equals(pack.sha256, ignoreCase = true)) {
                keepOld(existing, file, kept)
                continue
            }
            val temporary = File(directory, "${pack.id}.download")
            temporary.writeBytes(data)
            if (!temporary.renameTo(file)) {
                file.delete()
                if (!temporary.renameTo(file)) throw IOException("cannot store ${pack.id}")
            }
            kept.add(Local(pack.id, pack.title, pack.version, pack.sha256.lowercase()))
            downloaded.add(pack.id)
        }
        // Önceki sunucudan inen paketler: şimdiki sunucu aynı oyunun bir paketini sunuyorsa (ek satır paketleri dahil)
        // kaldırılır; sunmuyorsa cihazda kalır.
        val servedGames = remote.map { gameName(it.title) }.toSet()
        val replacedLegacy = current.filter { local ->
            local.legacy && !local.bundled && remote.none { it.id == local.id } && gameName(local.title) in servedGames
        }.map { it.id }
        current.filter { local -> local.legacy && remote.none { it.id == local.id } && local.id !in replacedLegacy && packFile(local.id).isFile }
            .forEach { kept.add(it) }
        val removed = current.filter { local -> !local.bundled && !local.legacy && remote.none { it.id == local.id } }.map { it.id } +
            replacedLegacy
        removed.forEach { packFile(it).delete() }
        // Bir paket inemediyse (sürüm -1, ya da önceki sunucunun paketi yerinde kaldıysa) bir sonraki açılışta yeniden
        // denensin diye kontrol süresi dolmuş sayılır.
        val retry = kept.any { it.version == -1L } || kept.any { local -> local.legacy && remote.any { it.id == local.id } }
        writeManifest(if (retry) clock() - REFRESH_INTERVAL_MS else clock(), kept, server.identity)
        Refresh(downloaded, removed)
    }

    private fun keepOld(existing: Local?, file: File, kept: MutableList<Local>) {
        if (existing != null && !existing.bundled && file.isFile) kept.add(if (existing.legacy) existing else existing.copy(version = -1))
    }

    /** "İndirilen paketleri sil". */
    fun clear() = synchronized(lock) { directory.listFiles()?.forEach { it.delete() } }

    private fun packFile(id: String) = File(directory, "$id.json.gz")

    private data class Manifest(val checked: Long, val packs: List<Local>, val source: String)

    private fun manifest(): Manifest {
        val file = File(directory, MANIFEST)
        if (!file.isFile) return Manifest(0L, emptyList(), "")
        return try {
            val json = JSONObject(file.readText())
            val packs = json.optJSONArray("packs")
            val list = (0 until (packs?.length() ?: 0)).mapNotNull { packs!!.optJSONObject(it) }.map {
                Local(it.getString("id"), it.optString("title", it.getString("id")), it.optLong("version"), it.optString("sha256"),
                    it.optBoolean("bundled", false), it.optBoolean("legacy", false))
            }
            // Eski kayıtlarda "source" yoktur (o zamanki tek sunucu): boş dize, bugünkü sunucudan farklı sayılır.
            Manifest(json.optLong("checked"), list, json.optString("source", ""))
        } catch (error: JSONException) {
            Manifest(0L, emptyList(), "")
        }
    }

    private fun writeManifest(checked: Long, packs: List<Local>, source: String) {
        val json = JSONObject().put("checked", checked).put("source", source).put("packs", org.json.JSONArray(packs.map {
            JSONObject().put("id", it.id).put("title", it.title).put("version", it.version).put("sha256", it.sha256).put("bundled", it.bundled)
                .put("legacy", it.legacy)
        }))
        val temporary = File(directory, "$MANIFEST.tmp")
        temporary.writeText(json.toString())
        if (!temporary.renameTo(File(directory, MANIFEST))) {
            File(directory, MANIFEST).delete()
            temporary.renameTo(File(directory, MANIFEST))
        }
    }
}

/** Paket sunucusu: GET /v1/packs (liste), GET /v1/packs/{id} (gzip'li paket). */
class HttpPackServer(private val baseUrl: String) : PackServer {
    override val identity: String get() = baseUrl

    override fun list(): List<RemotePack> {
        val body = String(request("$baseUrl/v1/packs", 1024L * 1024L), Charsets.UTF_8)
        val packs = JSONObject(body).optJSONArray("packs") ?: return emptyList()
        return (0 until packs.length()).mapNotNull { index ->
            val item = packs.optJSONObject(index) ?: return@mapNotNull null
            runCatching {
                RemotePack(item.getString("id"), item.optString("title"), item.optLong("version"), item.getString("sha256"),
                    item.optLong("size"), item.optInt("entries"), item.optString("lang").ifEmpty { "tr" })
            }.getOrNull()
        }
    }

    override fun download(id: String): ByteArray {
        require(Regex("^[A-Za-z0-9][A-Za-z0-9._-]{0,119}$").matches(id)) { "invalid pack id" }
        return request("$baseUrl/v1/packs/$id", PackStore.MAX_PACK_BYTES)
    }

    private fun request(url: String, maxBytes: Long = 1024L * 1024L): ByteArray {
        require(baseUrl.startsWith("https://")) { "pack server must use HTTPS" }
        val connection = URL(url).openConnection() as HttpURLConnection
        try {
            connection.connectTimeout = 15_000
            connection.readTimeout = 60_000
            // The upstream worker may redirect downloads to an object store; follow HTTPS redirects.
            val status = connection.responseCode
            if (!connection.url.protocol.equals("https", ignoreCase = true)) {
                throw PackDownloadException(status, "insecure redirect rejected")
            }
            if (status !in 200..299) throw PackDownloadException(status, "HTTP $status")
            val declared = connection.contentLengthLong
            if (declared > maxBytes) throw PackDownloadException(status, "response too large")
            return connection.inputStream.use { input ->
                val output = java.io.ByteArrayOutputStream(minOf(declared.coerceAtLeast(0L), 64L * 1024L).toInt())
                val buffer = ByteArray(16 * 1024)
                var total = 0L
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    total += count
                    if (total > maxBytes) throw PackDownloadException(status, "response too large")
                    output.write(buffer, 0, count)
                }
                output.toByteArray()
            }
        } catch (error: PackDownloadException) {
            throw error
        } catch (error: IOException) {
            throw PackDownloadException(null, error.message ?: "network")
        } finally {
            connection.disconnect()
        }
    }
}
