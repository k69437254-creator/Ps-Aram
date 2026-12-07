// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.Context
import android.database.sqlite.SQLiteDatabase
import android.database.sqlite.SQLiteOpenHelper
import android.net.Uri
import java.io.BufferedReader
import java.io.IOException
import java.io.InputStreamReader

/**
 * User-imported reference index. Source text stays inside app-private SQLite:
 * it is not packaged in the APK, uploaded, sent to Google, or committed to Git.
 */
internal class LocalDialogueCorpusStore(context: Context) {
    private val appContext = context.applicationContext
    private val helper = CorpusDbHelper(appContext)

    data class ImportReport(
        val sourceRows: Int,
        val indexedUniquePhrases: Int,
        val duplicateRows: Int,
        val quarantinedRows: Int,
        val skippedRows: Int
    )

    fun importFromUri(
        uri: Uri,
        onProgress: (processedRows: Int, totalRows: Int) -> Unit = { _, _ -> }
    ): ImportReport {
        val totalRows = countRows(uri)
        if (totalRows == 0) throw IOException("The selected dialogue file is empty.")

        val db = helper.writableDatabase
        var sourceRows = 0
        var indexedRows = 0
        var duplicateRows = 0
        var quarantinedRows = 0
        var skippedRows = 0
        var quarantineTail = false
        val quarantineThreshold = (totalRows * QUARANTINE_TAIL_FRACTION).toInt()

        db.beginTransaction()
        val insertLine = db.compileStatement(
            """
            INSERT OR IGNORE INTO dialogue_lines
                (normalized_text, source_text, context_kind, occurrence_count, source_line, quarantined)
            VALUES (?, ?, ?, 1, ?, ?)
            """.trimIndent()
        )
        val incrementDuplicate = db.compileStatement(
            "UPDATE dialogue_lines SET occurrence_count = occurrence_count + 1 WHERE normalized_text = ?"
        )
        val insertFts = db.compileStatement(
            "INSERT INTO dialogue_fts(rowid, normalized_text, phrase_id) VALUES (?, ?, ?)"
        )

        try {
            db.delete(FTS_TABLE, null, null)
            db.delete(LINES_TABLE, null, null)
            db.delete(META_TABLE, null, null)
            db.delete("sqlite_sequence", "name = ?", arrayOf(LINES_TABLE))

            openReader(uri).use { reader ->
                while (true) {
                    val raw = reader.readLine() ?: break
                    sourceRows += 1
                    val normalized = DialogueContextClassifier.normalize(raw)
                    if (normalized.isBlank()) {
                        skippedRows += 1
                        continue
                    }

                    if (!quarantineTail && sourceRows >= quarantineThreshold && isUnverifiedTailMarker(normalized)) {
                        quarantineTail = true
                    }

                    val quarantined = quarantineTail
                    if (quarantined) quarantinedRows += 1
                    val kind = DialogueContextClassifier.classify(normalized)

                    insertLine.clearBindings()
                    insertLine.bindString(1, normalized)
                    insertLine.bindString(2, raw.trim())
                    insertLine.bindString(3, kind.name)
                    insertLine.bindLong(4, sourceRows.toLong())
                    insertLine.bindLong(5, if (quarantined) 1L else 0L)
                    val rowId = insertLine.executeInsert()

                    if (rowId == -1L) {
                        duplicateRows += 1
                        incrementDuplicate.clearBindings()
                        incrementDuplicate.bindString(1, normalized)
                        incrementDuplicate.executeUpdateDelete()
                    } else if (!quarantined) {
                        insertFts.clearBindings()
                        insertFts.bindLong(1, rowId)
                        insertFts.bindString(2, normalized)
                        insertFts.bindString(3, rowId.toString())
                        insertFts.executeInsert()
                        indexedRows += 1
                    }

                    if (sourceRows % PROGRESS_INTERVAL_ROWS == 0) onProgress(sourceRows, totalRows)
                }
            }

            db.execSQL(
                "INSERT OR REPLACE INTO $META_TABLE(meta_key, meta_value) VALUES (?, ?)",
                arrayOf("source_rows", sourceRows.toString())
            )
            db.execSQL(
                "INSERT OR REPLACE INTO $META_TABLE(meta_key, meta_value) VALUES (?, ?)",
                arrayOf("indexed_unique_phrases", indexedRows.toString())
            )
            db.execSQL(
                "INSERT OR REPLACE INTO $META_TABLE(meta_key, meta_value) VALUES (?, ?)",
                arrayOf("quarantined_rows", quarantinedRows.toString())
            )
            db.setTransactionSuccessful()
        } finally {
            insertLine.close()
            incrementDuplicate.close()
            insertFts.close()
            db.endTransaction()
        }

        onProgress(sourceRows, totalRows)
        return ImportReport(sourceRows, indexedRows, duplicateRows, quarantinedRows, skippedRows)
    }

    fun lookupContext(source: String, previousDialogue: List<String>): DialogueContextSnapshot {
        val normalized = DialogueContextClassifier.normalize(source)
        if (normalized.isBlank()) return DialogueContextSnapshot.UNKNOWN

        val evidence = ArrayList<DialogueCorpusEvidence>(MAX_MATCHES)
        val db = helper.readableDatabase
        val exactCursor = db.rawQuery(
            """
            SELECT context_kind
            FROM $LINES_TABLE
            WHERE normalized_text = ? AND quarantined = 0
            LIMIT 1
            """.trimIndent(),
            arrayOf(normalized)
        )
        exactCursor.use {
            if (it.moveToFirst()) {
                val kind = runCatching { DialogueContextKind.valueOf(it.getString(0)) }
                    .getOrDefault(DialogueContextKind.UNKNOWN)
                evidence.add(DialogueCorpusEvidence(kind, 1f, true))
            }
        }

        val queryTokens = DialogueContextClassifier.tokens(normalized)
            .filterNot(STOP_WORDS::contains)
            .take(MAX_QUERY_TOKENS)
        if (queryTokens.isNotEmpty()) {
            val matchExpression = queryTokens.joinToString(" OR ") { token ->
                "\"${token.replace("\"", "\"\"")}\""
            }
            val candidates = db.rawQuery(
                """
                SELECT l.normalized_text, l.context_kind
                FROM $FTS_TABLE f
                JOIN $LINES_TABLE l ON l._id = CAST(f.phrase_id AS INTEGER)
                WHERE $FTS_TABLE MATCH ? AND l.quarantined = 0
                LIMIT ?
                """.trimIndent(),
                arrayOf(matchExpression, MAX_CANDIDATES.toString())
            )
            candidates.use { cursor ->
                val querySet = queryTokens.toSet()
                while (cursor.moveToNext() && evidence.size < MAX_MATCHES) {
                    val candidateTokens = DialogueContextClassifier.tokens(cursor.getString(0))
                    if (candidateTokens.isEmpty()) continue
                    val overlap = querySet.intersect(candidateTokens).size
                    val similarity = overlap.toFloat() / querySet.size.coerceAtLeast(1)
                    if (similarity < MIN_MATCH_SIMILARITY) continue
                    val kind = runCatching { DialogueContextKind.valueOf(cursor.getString(1)) }
                        .getOrDefault(DialogueContextKind.UNKNOWN)
                    evidence.add(DialogueCorpusEvidence(kind, similarity, false))
                }
            }
        }
        return DialogueContextClassifier.infer(source, previousDialogue, evidence)
    }

    fun indexedPhraseCount(): Int {
        val cursor = helper.readableDatabase.rawQuery(
            "SELECT COUNT(*) FROM $LINES_TABLE WHERE quarantined = 0", null
        )
        cursor.use { return if (it.moveToFirst()) it.getInt(0) else 0 }
    }

    fun close() = helper.close()

    private fun countRows(uri: Uri): Int {
        var count = 0
        openReader(uri).use { reader -> while (reader.readLine() != null) count += 1 }
        return count
    }

    private fun openReader(uri: Uri): BufferedReader {
        val stream = appContext.contentResolver.openInputStream(uri)
            ?: throw IOException("Android could not open the selected dialogue file.")
        return BufferedReader(InputStreamReader(stream, Charsets.UTF_8), READER_BUFFER_BYTES)
    }

    private fun isUnverifiedTailMarker(normalized: String): Boolean =
        UNVERIFIED_TAIL_MARKERS.any(normalized::contains)

    private class CorpusDbHelper(context: Context) :
        SQLiteOpenHelper(context, DATABASE_NAME, null, DATABASE_VERSION) {
        override fun onCreate(db: SQLiteDatabase) {
            db.execSQL(
                """
                CREATE TABLE $LINES_TABLE (
                    _id INTEGER PRIMARY KEY AUTOINCREMENT,
                    normalized_text TEXT NOT NULL UNIQUE,
                    source_text TEXT NOT NULL,
                    context_kind TEXT NOT NULL,
                    occurrence_count INTEGER NOT NULL DEFAULT 1,
                    source_line INTEGER NOT NULL,
                    quarantined INTEGER NOT NULL DEFAULT 0
                )
                """.trimIndent()
            )
            db.execSQL("CREATE INDEX idx_dialogue_lines_quarantined ON $LINES_TABLE(quarantined)")
            db.execSQL(
                """
                CREATE VIRTUAL TABLE $FTS_TABLE USING fts4(
                    normalized_text,
                    phrase_id,
                    notindexed=phrase_id,
                    tokenize=unicode61
                )
                """.trimIndent()
            )
            db.execSQL(
                """
                CREATE TABLE $META_TABLE (
                    meta_key TEXT PRIMARY KEY,
                    meta_value TEXT NOT NULL
                )
                """.trimIndent()
            )
        }

        override fun onUpgrade(db: SQLiteDatabase, oldVersion: Int, newVersion: Int) {
            if (oldVersion < newVersion) {
                db.execSQL("DROP TABLE IF EXISTS $FTS_TABLE")
                db.execSQL("DROP TABLE IF EXISTS $LINES_TABLE")
                db.execSQL("DROP TABLE IF EXISTS $META_TABLE")
                onCreate(db)
            }
        }
    }

    companion object {
        private const val DATABASE_NAME = "pslink_private_dialogue_context.db"
        private const val DATABASE_VERSION = 1
        private const val LINES_TABLE = "dialogue_lines"
        private const val FTS_TABLE = "dialogue_fts"
        private const val META_TABLE = "dialogue_corpus_meta"
        private const val READER_BUFFER_BYTES = 64 * 1024
        private const val PROGRESS_INTERVAL_ROWS = 10_000
        private const val QUARANTINE_TAIL_FRACTION = 0.90
        private const val MAX_QUERY_TOKENS = 8
        private const val MAX_CANDIDATES = 48
        private const val MAX_MATCHES = 8
        private const val MIN_MATCH_SIMILARITY = 0.34f
        private val STOP_WORDS = setOf(
            "the", "and", "for", "you", "your", "are", "was", "were",
            "this", "that", "with", "from", "what", "when", "where",
            "have", "has", "had", "its", "it's", "out", "into"
        )
        // A late-file section uses a distinct setting. Keep it locally but exclude it from search.
        private val UNVERIFIED_TAIL_MARKERS = listOf(
            "door number three", "lighthouse", "freedom city", "korax 66",
            "dominicorp", "captain hoffman", "temporal uplink", "chronos",
            "quantum decoherence"
        )
    }
}
