// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.ContentResolver
import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.database.sqlite.SQLiteStatement
import android.net.Uri
import android.provider.OpenableColumns
import android.util.JsonReader
import android.util.JsonToken
import java.io.BufferedReader
import java.io.Closeable
import java.io.FilterInputStream
import java.io.IOException
import java.io.InputStream
import java.io.InputStreamReader
import java.util.Locale

/**
 * PSLINK_GAME_TRANSLATION_PACK_STORE_V1
 *
 * A private, on-device index for bilingual game-text packs. It is deliberately
 * separate from LocalDialogueCorpusStore, which remains the audio-dialogue
 * context corpus. OCR can use these reviewed source -> Arabic pairs before the
 * existing Google ML Kit translation fallback.
 *
 * Supported inputs:
 * - JSON / JSON GamePack envelopes with common source/translation field aliases;
 * - TXT / TSV rows separated by TAB, "=>", or " | ";
 * - bilingual SRT blocks containing exactly one source and one Arabic line.
 *
 * No game dialogue is bundled in the APK and no pack data is uploaded.
 */
internal class GameTranslationPackStore(context: Context) : Closeable {
    data class ImportReport(
        val gameTitle: String,
        val sourceLanguage: String,
        val importedEntries: Int,
        val duplicateEntries: Int,
        val packId: String
    )

    data class LibraryStats(val packs: Int, val entries: Int)

    private val appContext = context.applicationContext
    private val helper = PackDatabaseHelper(appContext)
    @Volatile private var closed = false

    @Synchronized
    @Throws(IOException::class)
    fun importFromUri(
        uri: Uri,
        defaultSourceLanguage: String,
        assumeArabicTarget: Boolean,
        onProgress: (processed: Int) -> Unit = {}
    ): ImportReport {
        check(!closed) { "Game translation pack store is closed" }
        val selectedSource = normalizeLanguageCode(defaultSourceLanguage)
            ?: throw IOException("Unsupported source language: $defaultSourceLanguage")
        val displayName = queryDisplayName(appContext.contentResolver, uri)
        val fallbackTitle = displayName.substringBeforeLast('.', displayName).ifBlank { "Game pack" }
        val fallbackGameId = slug(fallbackTitle)
        val packId = "$fallbackGameId-$selectedSource-ar"
        val db = helper.writableDatabase
        var imported = 0
        var duplicates = 0
        var gameTitle = fallbackTitle
        var sourceLanguage = selectedSource
        var targetLanguage: String? = null
        var explicitArabicTargetSeen = false
        var targetRows = 0
        var arabicTargetRows = 0

        db.beginTransaction()
        try {
            // Remove the previous revision inside this transaction. If parsing or
            // validation fails, SQLite rolls back and the previous pack remains intact.
            db.execSQL(
                "DELETE FROM game_pack_fts WHERE rowid IN " +
                    "(SELECT _id FROM game_translation_lines WHERE pack_id = ?)",
                arrayOf(packId)
            )
            db.delete("game_translation_lines", "pack_id = ?", arrayOf(packId))
            db.delete("game_translation_packs", "pack_id = ?", arrayOf(packId))

            val insertLine = db.compileStatement(
                "INSERT OR IGNORE INTO game_translation_lines(pack_id, normalized_source, source_text, translation_text) " +
                    "VALUES(?, ?, ?, ?)"
            )
            val insertFts = db.compileStatement(
                "INSERT INTO game_pack_fts(rowid, normalized_source) VALUES(?, ?)"
            )
            try {
                fun addEntry(sourceRaw: String, targetRaw: String) {
                    val source = sourceRaw.trim()
                    val target = targetRaw.trim()
                    if (source.length !in 2..MAX_LINE_CHARS || target.length !in 2..MAX_LINE_CHARS) return
                    val normalized = GamePackTextMatcher.normalize(source)
                    if (normalized.length < 2) return
                    targetRows += 1
                    if (ARABIC_SCRIPT.containsMatchIn(target)) arabicTargetRows += 1

                    insertLine.clearBindings()
                    insertLine.bindString(1, packId)
                    insertLine.bindString(2, normalized)
                    insertLine.bindString(3, source)
                    insertLine.bindString(4, target)
                    val rowId = insertLine.executeInsert()
                    if (rowId <= 0L) {
                        val existing = db.rawQuery(
                            "SELECT translation_text FROM game_translation_lines " +
                                "WHERE pack_id = ? AND normalized_source = ? LIMIT 1",
                            arrayOf(packId, normalized)
                        )
                        existing.use { cursor ->
                            if (!cursor.moveToFirst()) throw IOException("Could not insert or verify a duplicate pack entry")
                            val oldTarget = cursor.getString(0)
                            if (oldTarget != target) {
                                throw IOException(
                                    "The pack contains conflicting Arabic translations for the same source line: " +
                                        source.take(90)
                                )
                            }
                        }
                        duplicates += 1
                        return
                    }
                    if (imported >= MAX_PACK_ENTRIES) {
                        throw IOException("Pack exceeds the safe limit of $MAX_PACK_ENTRIES entries")
                    }
                    insertFts.clearBindings()
                    insertFts.bindLong(1, rowId)
                    insertFts.bindString(2, normalized)
                    insertFts.executeInsert()
                    imported += 1
                    if (imported % PROGRESS_INTERVAL == 0) onProgress(imported)
                }

                val stream = appContext.contentResolver.openInputStream(uri)
                    ?: throw IOException("Android could not open the selected game pack")
                LimitedPackInputStream(stream, MAX_PACK_BYTES).use { input ->
                    val buffered = input.buffered()
                    buffered.mark(3)
                    val bom1 = buffered.read()
                    val bom2 = buffered.read()
                    val bom3 = buffered.read()
                    if (!(bom1 == 0xEF && bom2 == 0xBB && bom3 == 0xBF)) buffered.reset()
                    buffered.mark(4096)
                    var first = buffered.read()
                    while (first >= 0 && (first == 0x20 || first == 0x09 || first == 0x0A || first == 0x0D)) {
                        first = buffered.read()
                    }
                    buffered.reset()
                    if (first == '{'.code || first == '['.code) {
                        InputStreamReader(buffered, Charsets.UTF_8).use { reader ->
                            val meta = JsonPackReader(
                                reader = reader,
                                defaultGameTitle = fallbackTitle,
                                defaultSourceLanguage = selectedSource,
                                onEntry = ::addEntry
                            ).read()
                            if (meta.gameTitle.isNotBlank()) gameTitle = meta.gameTitle
                            if (meta.sourceLanguage != null) {
                                sourceLanguage = normalizeLanguageCode(meta.sourceLanguage)
                                    ?: throw IOException("Unsupported pack source language: ${meta.sourceLanguage}")
                            }
                            targetLanguage = meta.targetLanguage
                            explicitArabicTargetSeen = meta.explicitArabicTargetSeen
                        }
                    } else {
                        InputStreamReader(buffered, Charsets.UTF_8).buffered().use { reader ->
                            val ext = displayName.substringAfterLast('.', "").lowercase(Locale.ROOT)
                            if (ext == "srt") {
                                parseBilingualSrt(reader, ::addEntry)
                            } else {
                                parseDelimitedText(reader, ::addEntry)
                            }
                        }
                    }
                }
            } finally {
                insertLine.close()
                insertFts.close()
            }

            if (imported == 0) {
                throw IOException(
                    "No bilingual source/Arabic entries were found. Use JSON with source + translation fields, " +
                        "tab-separated TXT/TSV, or bilingual SRT blocks."
                )
            }
            val arabicRatio = arabicTargetRows.toDouble() / targetRows.coerceAtLeast(1).toDouble()
            if (arabicRatio < MIN_ARABIC_TARGET_RATIO) {
                throw IOException(
                    "Most target lines do not contain Arabic script. This library only accepts Arabic translations; " +
                        "the selected file may be a Turkish or other-language pack."
                )
            }
            if (sourceLanguage != selectedSource) {
                throw IOException(
                    "Pack source language is $sourceLanguage but the selected language is $selectedSource. " +
                        "Choose the matching source language and import again."
                )
            }
            targetLanguage?.let { declaredTarget ->
                if (normalizeLanguageCode(declaredTarget) != TARGET_LANGUAGE) {
                    throw IOException("This library accepts Arabic target packs only; found target language $declaredTarget")
                }
            }
            if (targetLanguage == null && !explicitArabicTargetSeen && !assumeArabicTarget) {
                throw IOException("Pack target language is not declared. Confirm that all translation values are Arabic.")
            }

            val pack = db.compileStatement(
                "INSERT OR REPLACE INTO game_translation_packs " +
                    "(pack_id, game_title, source_language, target_language, entry_count, imported_at) " +
                    "VALUES(?, ?, ?, ?, ?, ?)"
            )
            try {
                pack.bindString(1, packId)
                pack.bindString(2, gameTitle.take(MAX_TITLE_CHARS))
                pack.bindString(3, sourceLanguage)
                pack.bindString(4, TARGET_LANGUAGE)
                pack.bindLong(5, imported.toLong())
                pack.bindLong(6, System.currentTimeMillis())
                pack.executeInsert()
            } finally {
                pack.close()
            }
            db.setTransactionSuccessful()
        } finally {
            db.endTransaction()
        }

        onProgress(imported)
        return ImportReport(gameTitle, sourceLanguage, imported, duplicates, packId)
    }

    /**
     * Exact matches are preferred. Fuzzy matching is intentionally strict and
     * disabled for short fragments; ambiguous matches fall back to ML Kit.
     */
    fun lookupArabicTranslation(sourceText: String, sourceLanguage: String): String? {
        if (closed) return null
        val normalized = GamePackTextMatcher.normalize(sourceText)
        if (normalized.isBlank()) return null
        val language = normalizeLanguageCode(sourceLanguage) ?: return null
        val db = helper.readableDatabase

        val exactTranslations = LinkedHashSet<String>()
        val exact = db.rawQuery(
            "SELECT DISTINCT l.translation_text FROM game_translation_lines l " +
                "JOIN game_translation_packs p ON p.pack_id = l.pack_id " +
                "WHERE l.normalized_source = ? AND p.source_language = ? AND p.target_language = ? LIMIT ?",
            arrayOf(normalized, language, TARGET_LANGUAGE, MAX_EXACT_TRANSLATIONS.toString())
        )
        exact.use { cursor ->
            while (cursor.moveToNext()) exactTranslations.add(cursor.getString(0).trim())
        }
        if (exactTranslations.size == 1) return exactTranslations.first()
        if (exactTranslations.size > 1) return null

        val tokens = normalized.split(' ')
            .filter { it.length >= 3 && it !in STOP_WORDS }
            .distinct()
            .take(MAX_FUZZY_QUERY_TOKENS)
        if (normalized.length < MIN_FUZZY_QUERY_CHARS || tokens.size < MIN_FUZZY_QUERY_TOKENS) return null
        val matchExpression = tokens.joinToString(" OR ") { "\"${it.replace("\"", "\"\"")}\"" }
        val candidates = ArrayList<Pair<String, String>>(MAX_FUZZY_CANDIDATES)
        val fuzzy = db.rawQuery(
            "SELECT l.normalized_source, l.translation_text FROM game_pack_fts " +
                "JOIN game_translation_lines l ON l._id = game_pack_fts.rowid " +
                "JOIN game_translation_packs p ON p.pack_id = l.pack_id " +
                "WHERE game_pack_fts MATCH ? AND p.source_language = ? AND p.target_language = ? " +
                "LIMIT ?",
            arrayOf(matchExpression, language, TARGET_LANGUAGE, MAX_FUZZY_CANDIDATES.toString())
        )
        fuzzy.use { cursor ->
            while (cursor.moveToNext()) {
                candidates.add(cursor.getString(0) to cursor.getString(1).trim())
            }
        }
        if (candidates.isEmpty()) return null

        val ranked = candidates.map { (candidate, translated) ->
            Triple(GamePackTextMatcher.similarity(normalized, candidate), translated, candidate)
        }.sortedByDescending { it.first }
        val best = ranked.firstOrNull() ?: return null
        if (best.first < GamePackTextMatcher.MIN_ACCEPTED_SIMILARITY) return null

        // Multiple source candidates with different target text are unsafe unless
        // one candidate is clearly ahead of every competing translation.
        val competing = ranked.firstOrNull { it.second != best.second }
        if (competing != null && best.first - competing.first < FUZZY_TRANSLATION_MARGIN) return null
        return best.second.takeIf { it.isNotBlank() }
    }

    fun libraryStats(): LibraryStats {
        if (closed) return LibraryStats(0, 0)
        val db = helper.readableDatabase
        val packs = db.rawQuery("SELECT COUNT(*) FROM game_translation_packs", null).use { c ->
            if (c.moveToFirst()) c.getInt(0) else 0
        }
        val entries = db.rawQuery("SELECT COUNT(*) FROM game_translation_lines", null).use { c ->
            if (c.moveToFirst()) c.getInt(0) else 0
        }
        return LibraryStats(packs, entries)
    }

    @Synchronized
    override fun close() {
        if (!closed) {
            closed = true
            helper.close()
        }
    }

    private fun parseDelimitedText(reader: BufferedReader, onEntry: (String, String) -> Unit) {
        reader.forEachLine { raw ->
            val line = raw.trim().removePrefix("\uFEFF")
            if (line.isBlank() || line.startsWith("#")) return@forEachLine
            val delimiter = when {
                line.contains('\t') -> "\t"
                line.contains("=>") -> "=>"
                line.contains(" | ") -> " | "
                line.contains('|') -> "|"
                else -> null
            } ?: return@forEachLine
            val splitAt = line.indexOf(delimiter)
            if (splitAt <= 0) return@forEachLine
            val source = line.substring(0, splitAt).trim()
            val target = line.substring(splitAt + delimiter.length).trim()
            if (source.isNotBlank() && target.isNotBlank()) onEntry(source, target)
        }
    }

    private fun parseBilingualSrt(reader: BufferedReader, onEntry: (String, String) -> Unit) {
        val block = ArrayList<String>(4)
        fun flush() {
            if (block.isEmpty()) return
            val textLines = block.filterNot { it.trim().matches(Regex("\\d+")) }
                .filterNot { it.contains("-->") }
                .map { it.trim() }
                .filter(String::isNotBlank)
            // This is a PS-Link bilingual SRT convention: source line followed
            // by its Arabic translation in the same cue. Single-language SRT is
            // not treated as a translation pair.
            if (textLines.size == 2) onEntry(textLines[0], textLines[1])
            block.clear()
        }
        reader.forEachLine { line ->
            if (line.isBlank()) flush() else block.add(line)
        }
        flush()
    }

    private class JsonPackReader(
        reader: java.io.Reader,
        private val defaultGameTitle: String,
        private val defaultSourceLanguage: String,
        private val onEntry: (String, String) -> Unit
    ) {
        data class Metadata(
            val gameTitle: String,
            val sourceLanguage: String?,
            val targetLanguage: String?,
            val explicitArabicTargetSeen: Boolean
        )

        private val json = JsonReader(reader).apply { isLenient = true }
        private var gameTitle = defaultGameTitle
        private var sourceLanguage: String? = null
        private var targetLanguage: String? = null
        private var explicitArabicTargetSeen = false

        fun read(): Metadata {
            when (json.peek()) {
                JsonToken.BEGIN_OBJECT -> readRootObject()
                JsonToken.BEGIN_ARRAY -> readEntryArray()
                else -> throw IOException("JSON pack root must be an object or array")
            }
            return Metadata(gameTitle, sourceLanguage, targetLanguage, explicitArabicTargetSeen)
        }

        private fun readRootObject() {
            json.beginObject()
            while (json.hasNext()) {
                val key = json.nextName()
                when (key.key()) {
                    "entries", "lines", "subtitles", "items", "data", "patches", "dialogues", "dialogue", "translations" -> {
                        when (json.peek()) {
                            JsonToken.BEGIN_ARRAY -> readEntryArray()
                            JsonToken.BEGIN_OBJECT -> readEntryMap()
                            else -> json.skipValue()
                        }
                    }
                    "game", "metadata", "manifest" -> {
                        when (json.peek()) {
                            JsonToken.STRING -> gameTitle = json.nextString().ifBlank { gameTitle }
                            JsonToken.BEGIN_OBJECT -> readMetadataObject()
                            else -> json.skipValue()
                        }
                    }
                    "gameid", "game_id", "slug" -> readScalar() // Keep the human-readable title separate from the pack identifier.
                    "gametitle", "game_title", "game_name", "gamename", "title", "name" -> {
                        if (json.peek() == JsonToken.STRING) gameTitle = json.nextString().ifBlank { gameTitle }
                        else json.skipValue()
                    }
                    "sourcelanguage", "source_language", "sourcelang", "source_lang", "fromlanguage", "from" -> {
                        sourceLanguage = readScalar().ifBlank { sourceLanguage.orEmpty() }.ifBlank { null }
                    }
                    "targetlanguage", "target_language", "targetlang", "target_lang", "tolanguage", "to" -> {
                        targetLanguage = readScalar().ifBlank { targetLanguage.orEmpty() }.ifBlank { null }
                    }
                    "language", "lang", "locale" -> recordLanguage(readScalar())
                    else -> json.skipValue()
                }
            }
            json.endObject()
        }

        private fun recordLanguage(raw: String) {
            val base = raw.trim().lowercase(Locale.ROOT).substringBefore('-')
            when (base) {
                "en", "eng", "english", "tr", "tur", "turkish", "ja", "jp", "jpn", "japanese",
                "zh", "chi", "zho", "chinese", "ko", "kor", "korean" -> sourceLanguage = raw
                "ar", "ara", "arabic" -> targetLanguage = raw
                else -> targetLanguage = raw // Unknown targets are rejected by the Arabic-only guard.
            }
        }

        private fun readMetadataObject() {
            json.beginObject()
            while (json.hasNext()) {
                when (val key = json.nextName().key()) {
                    "title", "name", "gametitle", "game_title", "game_name" -> gameTitle = readScalar().ifBlank { gameTitle }
                    "id", "gameid", "game_id", "slug" -> readScalar() // Identifier is represented by the file name in the local index.
                    "sourcelanguage", "source_language", "sourcelang", "source_lang", "from" -> {
                        sourceLanguage = readScalar().ifBlank { sourceLanguage.orEmpty() }.ifBlank { null }
                    }
                    "targetlanguage", "target_language", "targetlang", "target_lang", "to" -> {
                        targetLanguage = readScalar().ifBlank { targetLanguage.orEmpty() }.ifBlank { null }
                    }
                    "language", "lang", "locale" -> recordLanguage(readScalar())
                    else -> json.skipValue()
                }
            }
            json.endObject()
        }

        private fun readEntryArray() {
            json.beginArray()
            while (json.hasNext()) {
                when (json.peek()) {
                    JsonToken.BEGIN_OBJECT -> readEntryObject()
                    JsonToken.BEGIN_ARRAY -> readEntryPair()
                    else -> json.skipValue()
                }
            }
            json.endArray()
        }

        private fun readEntryMap() {
            json.beginObject()
            while (json.hasNext()) {
                val source = json.nextName()
                when (json.peek()) {
                    JsonToken.STRING, JsonToken.NUMBER -> onEntry(source, readScalar())
                    JsonToken.BEGIN_OBJECT -> {
                        var arabic = ""
                        json.beginObject()
                        while (json.hasNext()) {
                            val key = json.nextName().key()
                            if (key in ARABIC_TARGET_KEYS || key in GENERIC_TARGET_KEYS) {
                                arabic = readScalar()
                                if (key in ARABIC_TARGET_KEYS) explicitArabicTargetSeen = true
                            } else json.skipValue()
                        }
                        json.endObject()
                        if (arabic.isNotBlank()) onEntry(source, arabic)
                    }
                    else -> json.skipValue()
                }
            }
            json.endObject()
        }

        private fun readEntryPair() {
            json.beginArray()
            val values = ArrayList<String>(2)
            while (json.hasNext() && values.size < 3) {
                when (json.peek()) {
                    JsonToken.STRING, JsonToken.NUMBER -> values.add(readScalar())
                    else -> json.skipValue()
                }
            }
            while (json.hasNext()) json.skipValue()
            json.endArray()
            if (values.size >= 2) onEntry(values[0], values[1])
        }

        private fun readEntryObject() {
            var source = ""
            var translation = ""
            json.beginObject()
            while (json.hasNext()) {
                val key = json.nextName().key()
                when {
                    key in SOURCE_KEYS -> source = readScalar()
                    key in ARABIC_TARGET_KEYS -> {
                        explicitArabicTargetSeen = true
                        translation = readScalarOrArabicObject()
                    }
                    key in GENERIC_TARGET_KEYS -> translation = readScalarOrArabicObject()
                    else -> json.skipValue()
                }
            }
            json.endObject()
            if (source.isNotBlank() && translation.isNotBlank()) onEntry(source, translation)
        }

        private fun readScalarOrArabicObject(): String {
            return when (json.peek()) {
                JsonToken.STRING, JsonToken.NUMBER -> readScalar()
                JsonToken.BEGIN_OBJECT -> {
                    var result = ""
                    json.beginObject()
                    while (json.hasNext()) {
                        val key = json.nextName().key()
                        if (key in ARABIC_TARGET_KEYS || key in setOf("text", "value")) {
                            result = readScalar()
                            if (key in ARABIC_TARGET_KEYS) explicitArabicTargetSeen = true
                        } else json.skipValue()
                    }
                    json.endObject()
                    result
                }
                else -> {
                    json.skipValue()
                    ""
                }
            }
        }

        private fun readScalar(): String = when (json.peek()) {
            JsonToken.STRING, JsonToken.NUMBER -> json.nextString()
            JsonToken.NULL -> { json.nextNull(); "" }
            else -> { json.skipValue(); "" }
        }

        private fun String.key(): String = lowercase(Locale.ROOT)
            .replace(Regex("[^a-z0-9_]"), "")

        companion object {
            private val SOURCE_KEYS = setOf(
                "source", "original", "originaltext", "sourcetext", "english", "en",
                "source_line", "source_text", "original_text", "original_line", "originalline", "english_text", "tr", "turkish",
                "dialogue", "dialog", "line", "text"
            )
            private val ARABIC_TARGET_KEYS = setOf(
                "ar", "arabic", "arabictext", "translation_ar", "ar_translation", "translated_ar",
                "arabic_translation"
            )
            private val GENERIC_TARGET_KEYS = setOf(
                "translation", "translated", "target", "targettext", "translatedtext",
                "target_text", "translated_text", "translatedline", "output", "localized", "result", "value"
            )
        }
    }

    private fun queryDisplayName(resolver: ContentResolver, uri: Uri): String {
        val cursor = runCatching {
            resolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)
        }.getOrNull()
        cursor?.use {
            if (it.moveToFirst()) {
                val index = it.getColumnIndex(OpenableColumns.DISPLAY_NAME)
                if (index >= 0) it.getString(index)?.takeIf(String::isNotBlank)?.let { name -> return name }
            }
        }
        return uri.lastPathSegment?.substringAfterLast('/')?.takeIf(String::isNotBlank) ?: "game-pack.json"
    }

    private fun normalizeLanguageCode(raw: String): String? {
        val value = raw.trim().lowercase(Locale.ROOT).replace('_', '-')
        val base = value.substringBefore('-')
        return when (base) {
            "en", "eng", "english" -> "en"
            "tr", "tur", "turkish" -> "tr"
            "ja", "jp", "jpn", "japanese" -> "ja"
            "zh", "chi", "zho", "chinese" -> "zh"
            "ko", "kor", "korean" -> "ko"
            "ar", "ara", "arabic" -> "ar"
            else -> null
        }
    }

    private fun slug(value: String): String = value.lowercase(Locale.ROOT)
        .replace(Regex("[^\\p{L}\\p{N}]+"), "-")
        .trim('-')
        .take(64)
        .ifBlank { "game-pack" }

    private class LimitedPackInputStream(
        input: InputStream,
        private val maximumBytes: Long
    ) : FilterInputStream(input) {
        private var bytesRead = 0L

        override fun read(): Int {
            val value = super.read()
            if (value >= 0) account(1)
            return value
        }

        override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
            val count = super.read(buffer, offset, length)
            if (count > 0) account(count)
            return count
        }

        private fun account(count: Int) {
            bytesRead += count.toLong()
            if (bytesRead > maximumBytes) {
                throw IOException("Game pack exceeds the safe import limit of ${maximumBytes / (1024L * 1024L)} MiB")
            }
        }
    }

    private class PackDatabaseHelper(context: Context) :
        SQLiteOpenHelper(context, DATABASE_NAME, null, DATABASE_VERSION) {
        override fun onCreate(db: SQLiteDatabase) {
            db.execSQL(
                "CREATE TABLE game_translation_packs (" +
                    "pack_id TEXT PRIMARY KEY NOT NULL, " +
                    "game_title TEXT NOT NULL, " +
                    "source_language TEXT NOT NULL, " +
                    "target_language TEXT NOT NULL, " +
                    "entry_count INTEGER NOT NULL, imported_at INTEGER NOT NULL)"
            )
            db.execSQL(
                "CREATE TABLE game_translation_lines (" +
                    "_id INTEGER PRIMARY KEY AUTOINCREMENT, " +
                    "pack_id TEXT NOT NULL, normalized_source TEXT NOT NULL, " +
                    "source_text TEXT NOT NULL, translation_text TEXT NOT NULL, " +
                    "UNIQUE(pack_id, normalized_source))"
            )
            db.execSQL("CREATE INDEX idx_game_pack_source ON game_translation_lines(normalized_source)")
            db.execSQL("CREATE INDEX idx_game_pack_language ON game_translation_packs(source_language, target_language)")
            db.execSQL("CREATE VIRTUAL TABLE game_pack_fts USING fts4(normalized_source, tokenize=unicode61)")
        }

        override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
            if (oldVersion < newVersion) {
                db.execSQL("DROP TABLE IF EXISTS game_pack_fts")
                db.execSQL("DROP TABLE IF EXISTS game_translation_lines")
                db.execSQL("DROP TABLE IF EXISTS game_translation_packs")
                onCreate(db)
            }
        }
    }

    companion object {
        private const val DATABASE_NAME = "pslink_game_translation_packs.db"
        private const val DATABASE_VERSION = 1
        private const val TARGET_LANGUAGE = "ar"
        private const val MAX_LINE_CHARS = 2_000
        private const val MAX_PACK_BYTES = 128L * 1024L * 1024L
        private const val MIN_ARABIC_TARGET_RATIO = 0.60
        private val ARABIC_SCRIPT = Regex("[\\u0600-\\u06FF]")
        private const val MAX_TITLE_CHARS = 120
        private const val MAX_PACK_ENTRIES = 750_000
        private const val PROGRESS_INTERVAL = 10_000
        private const val MAX_EXACT_TRANSLATIONS = 16
        private const val MAX_FUZZY_CANDIDATES = 80
        private const val MAX_FUZZY_QUERY_TOKENS = 6
        private const val MIN_FUZZY_QUERY_CHARS = 14
        private const val MIN_FUZZY_QUERY_TOKENS = 3
        private const val FUZZY_TRANSLATION_MARGIN = 0.08
        private val STOP_WORDS = setOf(
            "the", "and", "for", "you", "your", "are", "was", "were", "this", "that",
            "with", "from", "what", "when", "where", "have", "has", "had", "its", "out", "into"
        )
    }
}
