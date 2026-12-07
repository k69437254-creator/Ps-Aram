// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.app.AlertDialog
import android.content.Intent
import android.net.Uri
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ProgressBar
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.activity.result.contract.ActivityResultContracts
import java.util.concurrent.atomic.AtomicBoolean

class PlatformHubActivity : AppCompatActivity() {

    companion object {
        const val EXTRA_PLATFORM = "com.pslink.mobile.extra.PLATFORM"
        const val PLAYSTATION = "playstation"
        const val XBOX = "xbox"
        private const val CHIAKI =
            "com.metallic.chiaki.main.MainActivity"
    }

    private val bg = Color.rgb(7, 11, 20)
    private val surface = Color.rgb(16, 24, 39)
    private val blue = Color.rgb(22, 119, 255)
    private val white = Color.rgb(244, 247, 252)
    private val muted = Color.rgb(174, 187, 205)

    private var refreshHomeOnResume = false
    private var audioModelPreloader: LiveAudioDialogueTranslator? = null
    private var audioModelStatusView: TextView? = null
    private var audioModelProgressView: ProgressBar? = null
    private var audioModelRetryButton: Button? = null
    private var audioModelsReady = false
    private var audioPreloadNeedsRetry = true
    private var audioModelProgressPercent = 0
    private var audioModelProgressIndeterminate = true
    private var lastAudioModelStatus = "سيبدأ تجهيز محرك الترجمة الصوتية تلقائيًا عند فتح التطبيق."
    private var dialogueCorpusStatusView: TextView? = null
    private val dialogueCorpusImporting = AtomicBoolean(false)
    private var gamePackStatusView: TextView? = null
    private val gamePackImporting = AtomicBoolean(false)
    private val openGameTranslationPacks = registerForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isNotEmpty()) chooseGamePackSourceLanguage(uris)
    }
    private val openDialogueCorpus = registerForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri != null) importDialogueCorpus(uri)
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = bg
        window.navigationBarColor = bg

        when (intent.getStringExtra(EXTRA_PLATFORM)) {
            PLAYSTATION -> {
                startAudioModelPreparation()
                playStationPage()
            }
            XBOX -> xboxPage()
            else -> {
                homePage()
                startAudioModelPreparation()
            }
        }
    }

    override fun onResume() {
        super.onResume()
        if (intent.getStringExtra(EXTRA_PLATFORM).isNullOrBlank() && refreshHomeOnResume) {
            refreshHomeOnResume = false
            homePage()
        }
        if (intent.getStringExtra(EXTRA_PLATFORM) != XBOX &&
            !audioModelsReady && audioPreloadNeedsRetry) startAudioModelPreparation()
    }

    override fun onDestroy() {
        audioModelPreloader?.close()
        audioModelPreloader = null
        super.onDestroy()
    }

    private fun dp(v: Int): Int =
        (v * resources.displayMetrics.density).toInt()

    private fun page(): LinearLayout {
        val scroll = ScrollView(this).apply {
            isFillViewport = true
            setBackgroundColor(bg)
        }
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(20), dp(20), dp(20), dp(32))
        }
        scroll.addView(root)
        setContentView(scroll)
        return root
    }

    private fun cardBackground(color: Int = surface): GradientDrawable =
        GradientDrawable().apply {
            setColor(color)
            cornerRadius = dp(18).toFloat()
            setStroke(dp(1), Color.rgb(43, 58, 82))
        }

    private fun text(
        parent: LinearLayout,
        value: String,
        size: Float = 15f,
        color: Int = white,
        bold: Boolean = false,
        top: Int = 0
    ) {
        val view = TextView(this).apply {
            text = value
            textSize = size
            setTextColor(color)
            gravity = Gravity.START
            textDirection = View.TEXT_DIRECTION_RTL
            typeface = Typeface.create(
                "sans-serif",
                if (bold) Typeface.BOLD else Typeface.NORMAL
            )
            setLineSpacing(dp(4).toFloat(), 1.04f)
        }
        parent.addView(
            view,
            LinearLayout.LayoutParams(-1, -2).apply {
                topMargin = dp(top)
            }
        )
    }

    private fun button(
        parent: LinearLayout,
        value: String,
        primary: Boolean = false,
        action: () -> Unit
    ) {
        val view = Button(this).apply {
            text = value
            isAllCaps = false
            textSize = 14f
            setTextColor(if (primary) Color.WHITE else white)
            background = cardBackground(if (primary) blue else surface)
            setOnClickListener { action() }
        }
        parent.addView(
            view,
            LinearLayout.LayoutParams(-1, dp(54)).apply {
                topMargin = dp(12)
            }
        )
    }

    private fun info(
        parent: LinearLayout,
        heading: String,
        body: String,
        color: Int = white
    ) {
        val box = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(16), dp(15), dp(16), dp(16))
            background = cardBackground()
        }
        parent.addView(
            box,
            LinearLayout.LayoutParams(-1, -2).apply {
                topMargin = dp(14)
            }
        )
        text(box, heading, 17f, color, true)
        text(box, body, 14f, muted, false, 8)
    }

    private fun back(parent: LinearLayout) {
        button(parent, "العودة إلى المنصات") {
            finish()
        }
    }

    // PS-LINK HOME EXPERIENCE UPDATE v1
    private fun homePage() {
        val root = page()
        text(root, "PS MOBILE  /  CONTROL CENTER", 11f, blue, true)
        text(root, "\u0645\u0631\u0643\u0632 \u0627\u0644\u062a\u062d\u0643\u0645", 29f, white, true, 8)
        text(root, "\u0645\u0646\u0635\u0629 \u0648\u0627\u062d\u062f\u0629 \u0644\u0644\u0648\u0635\u0648\u0644 \u0625\u0644\u0649 \u0623\u062f\u0648\u0627\u062a \u0627\u0644\u0644\u0639\u0628 \u0648\u0627\u0644\u062a\u0631\u062c\u0645\u0629 \u0648\u0627\u0644\u0628\u062b.", 14f, muted, false, 5)

        info(
            root,
            "\u0645\u0631\u062d\u0628\u064b\u0627 \u0628\u0643 \u0641\u064a PS Mobile",
            "\u0627\u062e\u062a\u0631 \u0627\u0644\u0645\u0646\u0635\u0629 \u0627\u0644\u062a\u064a \u062a\u0631\u064a\u062f \u0627\u0633\u062a\u062e\u062f\u0627\u0645\u0647\u0627. \u062a\u062e\u062a\u0644\u0641 \u0627\u0644\u0648\u0638\u0627\u0626\u0641 \u0627\u0644\u0645\u062a\u0627\u062d\u0629 \u0628\u062d\u0633\u0628 \u0625\u0645\u0643\u0627\u0646\u0627\u062a \u0627\u0644\u062c\u0647\u0627\u0632 \u0648\u0627\u0644\u0645\u0646\u0635\u0629."
        )

        // PSLINK_AUDIO_MODEL_PRELOAD_V1
        addAudioModelPreparationCard(root)
        // PSLINK_GAME_PACK_LIBRARY_UI_V1: text-game packs are independent of audio context packs.
        addGameTranslationPackCard(root)

        platformCard(
            root,
            PLAYSTATION,
            "PS",
            "PlayStation",
            "\u0623\u062c\u0647\u0632\u0629 PS4 \u0648PS5  |  Remote Play",
            "\u0627\u0644\u0627\u062a\u0635\u0627\u0644 \u0628\u0623\u062c\u0647\u0632\u0629 PlayStation \u0639\u0628\u0631 \u0645\u062d\u0631\u0643 Chiaki-NG \u0627\u0644\u0645\u062f\u0645\u062c.",
            blue
        )
        platformCard(
            root,
            XBOX,
            "XBOX",
            "Xbox",
            "Xbox Remote Play  |  Browser Receiver",
            "\u0645\u0633\u062a\u0642\u0628\u0644 \u0628\u062b \u0634\u0627\u0634\u0629 \u0627\u0644\u0647\u0627\u062a\u0641 \u0639\u0628\u0631 \u0645\u062a\u0635\u0641\u062d \u0645\u062a\u0648\u0627\u0641\u0642\u060c \u0628\u0627\u0644\u0625\u0636\u0627\u0641\u0629 \u0625\u0644\u0649 \u0645\u0633\u0627\u0631 Xbox Remote Play.",
            Color.rgb(78, 190, 130)
        )

        val prefs = uiPreferences()
        val lastPlatform = prefs.getString("last_platform", "").orEmpty()
        if (prefs.getBoolean("remember_last_platform", true) &&
            (lastPlatform == PLAYSTATION || lastPlatform == XBOX)
        ) {
            val lastLabel = if (lastPlatform == PLAYSTATION) "PlayStation" else "Xbox"
            button(root, "\u0645\u062a\u0627\u0628\u0639\u0629 \u0622\u062e\u0631 \u0645\u0646\u0635\u0629 \u0645\u0633\u062a\u062e\u062f\u0645\u0629: $lastLabel", true) {
                openPage(lastPlatform)
            }
        }

        info(
            root,
            "\u0645\u0631\u0643\u0632 \u0627\u0644\u062a\u0631\u062c\u0645\u0629 \u0648\u0627\u0644\u0628\u062b",
            "\u0627\u0633\u062a\u062e\u0631\u0627\u062c \u0627\u0644\u0646\u0635 \u0645\u0646 \u0644\u0642\u0637\u0629 \u0634\u0627\u0634\u0629\u060c \u0648\u062a\u0631\u062c\u0645\u062a\u0647 \u0639\u0644\u0649 \u0627\u0644\u062c\u0647\u0627\u0632\u060c \u0623\u0648 \u0628\u062b \u0634\u0627\u0634\u0629 \u0627\u0644\u0647\u0627\u062a\u0641 \u0625\u0644\u0649 \u0645\u0633\u062a\u0642\u0628\u0644 \u0645\u062a\u0648\u0627\u0641\u0642."
        )
        button(root, "\u0641\u062a\u062d \u0645\u0631\u0643\u0632 \u0627\u0644\u062a\u0631\u062c\u0645\u0629 \u0648\u0627\u0644\u0628\u062b", false) {
            startActivity(Intent(this, TranslationActivity::class.java))
        }
        // PSLINK_HOME_TRANSLATION_MODE_ENTRY_V1
        button(root, "اختيار طريقة الترجمة (OCR / صوت اللعبة)", false) {
            showTranslationModeSettings()
        }
        button(root, "\u062f\u0644\u064a\u0644 \u0627\u0644\u0627\u0633\u062a\u062e\u062f\u0627\u0645", false) {
            showSetupGuide()
        }
        button(root, "\u0625\u0639\u062f\u0627\u062f\u0627\u062a \u0627\u0644\u062a\u062c\u0631\u0628\u0629", false) {
            showUiSettings()
        }

        info(
            root,
            "\u062a\u0648\u0627\u0641\u0642 \u0627\u0644\u0645\u0646\u0635\u0627\u062a",
            "\u062a\u062e\u062a\u0644\u0641 \u0627\u0644\u0645\u064a\u0632\u0627\u062a \u0648\u0627\u0644\u062e\u0635\u0627\u0626\u0635 \u0627\u0644\u0645\u062f\u0639\u0648\u0645\u0629 \u0645\u0646 \u0645\u0646\u0635\u0629 \u0625\u0644\u0649 \u0623\u062e\u0631\u0649 \u0628\u062d\u0633\u0628 \u0625\u0645\u0643\u0627\u0646\u0627\u062a \u0627\u0644\u062c\u0647\u0627\u0632 \u0648\u0627\u0644\u0646\u0638\u0627\u0645 \u0648\u0637\u0631\u0642 \u0627\u0644\u0627\u062a\u0635\u0627\u0644 \u0627\u0644\u0645\u062a\u0627\u062d\u0629. \u0644\u0630\u0644\u0643 \u0642\u062f \u062a\u062a\u0648\u0641\u0631 \u0628\u0639\u0636 \u0627\u0644\u0648\u0638\u0627\u0626\u0641 \u0639\u0644\u0649 \u0645\u0646\u0635\u0627\u062a \u0645\u062d\u062f\u062f\u0629 \u062f\u0648\u0646 \u063a\u064a\u0631\u0647\u0627\u060c \u0648\u0646\u0633\u0639\u0649 \u0625\u0644\u0649 \u062a\u0642\u062f\u064a\u0645 \u0623\u0641\u0636\u0644 \u062a\u062c\u0631\u0628\u0629 \u0645\u0645\u0643\u0646\u0629 \u0644\u0643\u0644 \u0645\u0646\u0635\u0629."
        )
    }

    // PSLINK_AUDIO_MODEL_PRELOAD_V1: persistent, user-visible model setup state.
    private fun addAudioModelPreparationCard(root: LinearLayout) {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(16), dp(15), dp(16), dp(16))
            background = cardBackground()
        }
        root.addView(card, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(14) })
        text(card, "تجهيز محركات الترجمة الصوتية", 18f, white, true)
        text(
            card,
            "يُجهّز التطبيق نموذج فهم صوت اللعبة ونموذج الترجمة العربية مرة واحدة. تابع الحالة هنا؛ لن يعيد تنزيل الملفات بعد اكتمالها.",
            13f, muted, false, 7
        )
        audioModelStatusView = TextView(this).apply {
            text = lastAudioModelStatus
            textSize = 13f
            setTextColor(white)
            textDirection = View.TEXT_DIRECTION_RTL
            gravity = Gravity.START
            setLineSpacing(dp(3).toFloat(), 1.03f)
        }
        card.addView(audioModelStatusView, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12) })
        audioModelProgressView = ProgressBar(
            this, null, android.R.attr.progressBarStyleHorizontal
        ).apply {
            max = 100
            progress = audioModelProgressPercent
            isIndeterminate = audioModelProgressIndeterminate
        }
        card.addView(audioModelProgressView, LinearLayout.LayoutParams(-1, dp(8)).apply { topMargin = dp(10) })
        audioModelRetryButton = Button(this).apply {
            text = if (audioModelsReady) "اكتمل التجهيز" else "إعادة المحاولة"
            isAllCaps = false
            isEnabled = !audioModelsReady && audioPreloadNeedsRetry
            setTextColor(white)
            background = cardBackground(blue)
            setOnClickListener { startAudioModelPreparation() }
        }
        card.addView(audioModelRetryButton, LinearLayout.LayoutParams(-1, dp(50)).apply { topMargin = dp(10) })
        text(card, "قاموس سياق الحوارات", 17f, white, true, 15)
        text(
            card,
            "استورد ملف الحوارات مرة واحدة. سيُفهرس داخل مساحة التطبيق الخاصة، ولن يُرفق مع APK أو يُرسل إلى خوادم الترجمة.",
            13f, muted, false, 5
        )
        dialogueCorpusStatusView = TextView(this).apply {
            text = "لم يُستورد ملف سياق بعد."
            textSize = 13f
            setTextColor(muted)
            textDirection = View.TEXT_DIRECTION_RTL
            gravity = Gravity.START
        }
        card.addView(dialogueCorpusStatusView, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(8) })
        button(card, "استيراد ملف الحوارات (.txt)", true) {
            openDialogueCorpus.launch(arrayOf("text/plain", "text/*"))
        }
    }

    // PSLINK_GAME_PACK_LIBRARY_UI_V1
    private fun addGameTranslationPackCard(root: LinearLayout) {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(16), dp(15), dp(16), dp(16))
            background = cardBackground()
        }
        root.addView(card, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(14) })
        text(card, "مكتبة حزم ترجمة الألعاب", 18f, white, true)
        text(
            card,
            "استورد حزمًا ثنائية اللغة لكل لعبة. سيبحث OCR في النص المستخرج عن ترجمة عربية جاهزة أولًا، ثم يستخدم محرك ML Kit الحالي عند عدم وجود تطابق آمن. هذه المكتبة مستقلة تمامًا عن ترجمة صوت اللعبة.",
            13f, muted, false, 7
        )
        gamePackStatusView = TextView(this).apply {
            text = "لم تُستورد حزم ألعاب بعد. تُحفظ الحزم داخل مساحة التطبيق الخاصة."
            textSize = 13f
            setTextColor(white)
            textDirection = View.TEXT_DIRECTION_RTL
            gravity = Gravity.START
            setLineSpacing(dp(3).toFloat(), 1.03f)
        }
        card.addView(gamePackStatusView, LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(10) })
        button(card, "استيراد حزم الألعاب العربية", true) {
            openGameTranslationPacks.launch(arrayOf("*/*"))
        }
        refreshGamePackLibraryStatus()
    }

    private fun refreshGamePackLibraryStatus() {
        val statusView = gamePackStatusView ?: return
        Thread({
            val store = GameTranslationPackStore(applicationContext)
            val stats = try {
                runCatching { store.libraryStats() }.getOrNull()
            } finally {
                store.close()
            }
            runOnUiThread {
                if (gamePackStatusView === statusView && !isFinishing && !isDestroyed &&
                    !gamePackImporting.get()) {
                    statusView.text = when {
                        stats == null -> "تعذر قراءة مكتبة حزم الألعاب المحفوظة."
                        stats.entries == 0 -> "لم تُستورد حزم ألعاب بعد. تُحفظ الحزم داخل مساحة التطبيق الخاصة."
                        else -> "المكتبة المحفوظة: ${stats.packs} حزمة و${stats.entries} عبارة ثنائية اللغة."
                    }
                }
            }
        }, "PSLink-Game-Pack-Stats").apply {
            isDaemon = true
            start()
        }
    }

    private fun chooseGamePackSourceLanguage(uris: List<Uri>) {
        val labels = arrayOf("الإنجليزية", "التركية", "اليابانية", "الصينية", "الكورية")
        val codes = arrayOf("en", "tr", "ja", "zh", "ko")
        AlertDialog.Builder(this)
            .setTitle("لغة النص الأصلي في الحزم")
            .setItems(labels) { _, selected ->
                AlertDialog.Builder(this)
                    .setTitle("تأكيد لغة الترجمة")
                    .setMessage(
                        "سيُضاف محتوى الملفات إلى مكتبة الترجمة العربية. أؤكد أن ترجمات الحزم عربية وليست تركية أو بلغة أخرى. سيرفض التطبيق أي ملف يعلن صراحةً أن لغة هدفه ليست العربية."
                    )
                    .setPositiveButton("أؤكد أن ترجمات الحزم عربية") { _, _ ->
                        importGameTranslationPacks(uris, codes[selected])
                    }
                    .setNegativeButton("إلغاء", null)
                    .show()
            }
            .setNegativeButton("إلغاء", null)
            .show()
    }

    private fun importGameTranslationPacks(uris: List<Uri>, sourceLanguage: String) {
        if (!gamePackImporting.compareAndSet(false, true)) return
        gamePackStatusView?.text = "جارٍ فحص الحزم وبناء فهرس محلي آمن…"
        Thread({
            val store = GameTranslationPackStore(applicationContext)
            val importedReports = ArrayList<GameTranslationPackStore.ImportReport>()
            val errors = ArrayList<String>()
            try {
                uris.forEachIndexed { index, uri ->
                    try {
                        val report = store.importFromUri(uri, sourceLanguage, assumeArabicTarget = true) { processed ->
                            runOnUiThread {
                                gamePackStatusView?.text = "جارٍ فهرسة الحزمة ${index + 1} من ${uris.size}: $processed عبارة…"
                            }
                        }
                        importedReports.add(report)
                    } catch (error: Exception) {
                        val label = uri.lastPathSegment?.substringAfterLast('/') ?: "ملف ${index + 1}"
                        errors.add("$label: ${error.localizedMessage ?: "ملف غير صالح"}")
                    }
                    val completed = index + 1
                    runOnUiThread {
                        gamePackStatusView?.text = "جارٍ استيراد الملفات: $completed من ${uris.size}…"
                    }
                }
                val stats = store.libraryStats()
                runOnUiThread {
                    val summary = buildString {
                        append("المكتبة الآن: ${stats.packs} حزمة و${stats.entries} عبارة ثنائية اللغة. ")
                        append("نجح استيراد ${importedReports.size} ملفًا.")
                        if (importedReports.isNotEmpty()) {
                            append("\n")
                            append(importedReports.take(5).joinToString("، ") { "${it.gameTitle}: ${it.importedEntries}" })
                        }
                        if (errors.isNotEmpty()) {
                            append("\nتعذر استيراد ${errors.size} ملفًا: ")
                            append(errors.take(3).joinToString("؛ "))
                        }
                    }
                    gamePackStatusView?.text = summary
                    Toast.makeText(
                        this,
                        if (importedReports.isNotEmpty()) "اكتمل استيراد حزم ترجمة الألعاب" else "لم تُستورد أي حزمة",
                        Toast.LENGTH_LONG
                    ).show()
                }
            } catch (error: Exception) {
                runOnUiThread {
                    gamePackStatusView?.text = "تعذر إكمال فهرسة الحزم: ${error.localizedMessage ?: "خطأ غير معروف"}"
                }
            } finally {
                try {
                    store.close()
                } finally {
                    gamePackImporting.set(false)
                }
            }
        }, "PSLink-Game-Translation-Pack-Import").apply {
            isDaemon = true
            start()
        }
    }

    private fun importDialogueCorpus(uri: Uri) {
        if (!dialogueCorpusImporting.compareAndSet(false, true)) return
        dialogueCorpusStatusView?.text = "جارٍ قراءة الملف وبناء الفهرس المحلي…"
        Thread({
            val store = LocalDialogueCorpusStore(applicationContext)
            try {
                val report = store.importFromUri(uri) { processed, total ->
                    if (processed == total || processed % 50_000 == 0) {
                        runOnUiThread {
                            dialogueCorpusStatusView?.text = "جارٍ الفهرسة: $processed من $total سطرًا…"
                        }
                    }
                }
                runOnUiThread {
                    dialogueCorpusStatusView?.text =
                        "اكتملت الفهرسة: ${report.indexedUniquePhrases} عبارة فريدة، " +
                        "${report.duplicateRows} تكرارًا، وعُزل ${report.quarantinedRows} سطرًا " +
                        "من مقطع متأخر غير محسوم المصدر. القاعدة محلية على هذا الجهاز."
                    Toast.makeText(this, "اكتمل استيراد قاموس السياق", Toast.LENGTH_LONG).show()
                }
            } catch (error: Exception) {
                runOnUiThread {
                    dialogueCorpusStatusView?.text =
                        "تعذر استيراد الملف: ${error.localizedMessage ?: "خطأ غير معروف"}"
                }
            } finally {
                store.close()
                dialogueCorpusImporting.set(false)
            }
        }, "PSLink-Dialogue-Corpus-Import").apply {
            isDaemon = true
            start()
        }
    }

    private fun startAudioModelPreparation() {
        if (audioModelsReady || intent.getStringExtra(EXTRA_PLATFORM) == XBOX) return
        audioPreloadNeedsRetry = false
        audioModelRetryButton?.isEnabled = false
        lastAudioModelStatus = "جارٍ فحص ملفات محركات الترجمة الصوتية…"
        audioModelStatusView?.text = lastAudioModelStatus
        audioModelProgressIndeterminate = true
        audioModelProgressView?.isIndeterminate = true

        val preloader = audioModelPreloader ?: LiveAudioDialogueTranslator(
            this,
            null,
            {},
            { message -> runOnUiThread { updateAudioModelPreparationStatus(message) } }
        ).also { audioModelPreloader = it }

        preloader.prepareAssets { success ->
            if (isFinishing || isDestroyed) return@prepareAssets
            audioModelsReady = success
            audioPreloadNeedsRetry = !success
            if (success) {
                updateAudioModelPreparationStatus("اكتمل تجهيز محركي الترجمة الصوتية. يمكنك بدء اللعب واختيار الترجمة الصوتية.")
                audioModelRetryButton?.apply {
                    text = "اكتمل التجهيز"
                    isEnabled = false
                }
            } else {
                audioModelRetryButton?.apply {
                    text = "إعادة المحاولة"
                    isEnabled = true
                }
            }
        }
    }

    private fun updateAudioModelPreparationStatus(message: String) {
        lastAudioModelStatus = message
        audioModelStatusView?.text = message
        val percent = Regex("([0-9]{1,3})%").find(message)?.groupValues?.get(1)?.toIntOrNull()
        if (percent != null) {
            audioModelProgressPercent = percent.coerceIn(0, 100)
            audioModelProgressIndeterminate = false
        } else if (message.contains("ML Kit") || message.contains("فحص") ||
            message.contains("التحقق") || message.contains("تثبيت")) {
            audioModelProgressIndeterminate = true
        } else if (message.contains("Wi-Fi") || message.contains("تعذر")) {
            audioModelProgressPercent = 0
            audioModelProgressIndeterminate = false
        } else if (message.contains("اكتمل")) {
            audioModelProgressPercent = 100
            audioModelProgressIndeterminate = false
        }
        audioModelProgressView?.apply {
            isIndeterminate = audioModelProgressIndeterminate
            progress = audioModelProgressPercent
        }
        if (message.contains("Wi-Fi") || message.contains("تعذر")) {
            audioPreloadNeedsRetry = true
            audioModelRetryButton?.apply {
                text = "إعادة المحاولة"
                isEnabled = true
            }
        }
    }

    private fun platformCard(
        parent: LinearLayout,
        platform: String,
        mark: String,
        heading: String,
        subtitle: String,
        description: String,
        accent: Int
    ) {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(18), dp(17), dp(18), dp(17))
            background = GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                intArrayOf(Color.rgb(23, 37, 60), Color.rgb(11, 18, 31))
            ).apply {
                cornerRadius = dp(21).toFloat()
                setStroke(dp(1), accent)
            }
            isClickable = true
            isFocusable = true
            contentDescription = "$heading. $subtitle."
            setOnClickListener { openPage(platform) }
        }

        text(card, mark, 13f, accent, true)
        text(card, heading, 23f, white, true, 6)
        text(card, subtitle, 12f, accent, true, 4)
        text(card, description, 14f, muted, false, 9)
        text(card, "\u0627\u0633\u062a\u0643\u0634\u0627\u0641 \u0627\u0644\u0645\u0646\u0635\u0629  >", 13f, white, true, 11)

        parent.addView(
            card,
            LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(14) }
        )
        card.alpha = 0f
        card.translationY = dp(7).toFloat()
        card.animate().alpha(1f).translationY(0f).setDuration(220L).start()
    }

    private fun uiPreferences() =
        getSharedPreferences("pslink_ui_preferences", MODE_PRIVATE)

    private fun rememberLastPlatform(platform: String) {
        val prefs = uiPreferences()
        if (prefs.getBoolean("remember_last_platform", true)) {
            prefs.edit()
                .putString("last_platform", platform)
                .putLong("last_platform_at", System.currentTimeMillis())
                .apply()
        }
    }

    private fun showUiSettings() {
        val prefs = uiPreferences()
        val remember = prefs.getBoolean("remember_last_platform", true)
        val choices = arrayOf(
            "\u062a\u0630\u0643\u0651\u0631 \u0622\u062e\u0631 \u0645\u0646\u0635\u0629 \u0627\u0633\u062a\u062e\u062f\u0645\u062a\u0647\u0627",
            "\u0639\u062f\u0645 \u062a\u0630\u0643\u0651\u0631 \u0622\u062e\u0631 \u0645\u0646\u0635\u0629"
        )
        AlertDialog.Builder(this)
            .setTitle("\u0625\u0639\u062f\u0627\u062f\u0627\u062a \u0627\u0644\u062a\u062c\u0631\u0628\u0629")
            .setMessage("\u064a\u0645\u0643\u0646 \u0644\u0640 PS Mobile \u062a\u0630\u0643\u0651\u0631 \u0622\u062e\u0631 \u0645\u0646\u0635\u0629 \u0641\u062a\u062d\u062a\u0647\u0627 \u0644\u062a\u0633\u0647\u064a\u0644 \u0627\u0644\u0639\u0648\u062f\u0629 \u0625\u0644\u064a\u0647\u0627.")
            .setSingleChoiceItems(choices, if (remember) 0 else 1) { dialog, which ->
                val enabled = which == 0
                prefs.edit().putBoolean("remember_last_platform", enabled).apply()
                if (!enabled) {
                    prefs.edit()
                        .remove("last_platform")
                        .remove("last_platform_at")
                        .apply()
                }
                dialog.dismiss()
                Toast.makeText(
                    this,
                    if (enabled) "\u062a\u0645 \u062a\u0641\u0639\u064a\u0644 \u062a\u0630\u0643\u0651\u0631 \u0622\u062e\u0631 \u0645\u0646\u0635\u0629"
                    else "\u062a\u0645 \u0625\u064a\u0642\u0627\u0641 \u062a\u0630\u0643\u0651\u0631 \u0622\u062e\u0631 \u0645\u0646\u0635\u0629",
                    Toast.LENGTH_SHORT
                ).show()
            }
            .setNeutralButton("طريقة الترجمة") { _, _ -> showTranslationModeSettings() }
            .setNegativeButton("\u0625\u063a\u0644\u0627\u0642", null)
            .show()
    }

    // PSLINK_TRANSLATION_MODE_SETTINGS_V1
    private fun showTranslationModeSettings() {
        // PSLINK_TRANSLATION_MODE_SHARED_PREFS_FIX_V1
        // Match the exact preference file read by Chiaki StreamActivity.
        val prefs = getSharedPreferences("pslink_live", MODE_PRIVATE)
        if (!prefs.contains("translation_mode")) {
            val legacyMode = uiPreferences().getString("translation_mode", null)
            if (!legacyMode.isNullOrBlank()) {
                prefs.edit().putString("translation_mode",
                    if (legacyMode.equals("audio", ignoreCase = true)) "audio" else "ocr"
                ).apply()
            }
        }
        val current = prefs.getString("translation_mode", "ocr").orEmpty()
        val choices = arrayOf(
            "ترجمة النصوص من الشاشة (OCR) — الطريقة القديمة",
            "ترجمة الحوارات من صوت اللعبة — فورية"
        )
        AlertDialog.Builder(this)
            .setTitle("طريقة الترجمة الافتراضية")
            .setMessage("سيُشغّل الاختيار تلقائيًا عند بدء جلسة لعب جديدة. يمكنك تغييره متى شئت من إعدادات التجربة.")
            .setSingleChoiceItems(choices, if (current == "audio") 1 else 0) { dialog, which ->
                val mode = if (which == 1) "audio" else "ocr"
                prefs.edit().putString("translation_mode", mode).apply()
                dialog.dismiss()
                Toast.makeText(
                    this,
                    if (mode == "audio") "تم اعتماد ترجمة صوت اللعبة كطريقة افتراضية"
                    else "تم اعتماد ترجمة النصوص OCR كطريقة افتراضية",
                    Toast.LENGTH_LONG
                ).show()
            }
            .setNegativeButton("إغلاق", null)
            .show()
    }

    private fun showSetupGuide() {
        val titles = arrayOf(
            "\u0625\u0639\u062f\u0627\u062f PlayStation PS4 / PS5",
            "\u0627\u0633\u062a\u062e\u062f\u0627\u0645 Xbox Remote Play",
            "\u0628\u062b \u0634\u0627\u0634\u0629 \u0627\u0644\u0647\u0627\u062a\u0641 \u0625\u0644\u0649 \u0627\u0644\u062a\u0644\u0641\u0627\u0632 \u0623\u0648 \u0627\u0644\u0645\u062a\u0635\u0641\u062d",
            "\u062a\u0631\u062c\u0645\u0629 \u0646\u0635\u0648\u0635 \u0627\u0644\u0623\u0644\u0639\u0627\u0628"
        )
        val details = arrayOf(
            "\u0627\u0641\u062a\u062d \u0625\u0639\u062f\u0627\u062f\u0627\u062a PS4 \u0623\u0648 PS5 \u0648\u0641\u0639\u0651\u0644 \u0627\u0644\u0644\u0639\u0628 \u0639\u0646 \u0628\u064f\u0639\u062f. \u0639\u0646\u062f \u0627\u0644\u062a\u0633\u062c\u064a\u0644 \u0627\u0644\u064a\u062f\u0648\u064a\u060c \u0627\u0633\u062a\u062e\u062f\u0645 \u0631\u0645\u0632 \u0631\u0628\u0637 \u0627\u0644\u062c\u0647\u0627\u0632. \u062b\u0645 \u0627\u0641\u062a\u062d \u0635\u0641\u062d\u0629 PlayStation \u0648\u0627\u0636\u063a\u0637 \u0632\u0631 \u0627\u0644\u062f\u062e\u0648\u0644 \u0625\u0644\u0649 \u0627\u0644\u0645\u0646\u0635\u0629\u060c \u0648\u0627\u062a\u0628\u0639 \u062e\u0637\u0648\u0627\u062a \u0645\u062d\u0631\u0643 Chiaki-NG \u0644\u062a\u0633\u062c\u064a\u0644 \u0627\u0644\u062c\u0647\u0627\u0632 \u0648\u0628\u062f\u0621 \u0627\u0644\u062c\u0644\u0633\u0629.",
            "\u0627\u0641\u062a\u062d \u0635\u0641\u062d\u0629 Xbox \u0648\u0627\u0636\u063a\u0637 Xbox Remote Play. \u0633\u062c\u0651\u0644 \u0627\u0644\u062f\u062e\u0648\u0644 \u0628\u062d\u0633\u0627\u0628 Microsoft\u060c \u062b\u0645 \u0627\u0643\u062a\u0634\u0641 \u0623\u062c\u0647\u0632\u0629 Xbox \u0648\u0627\u062e\u062a\u0631 \u0627\u0644\u062c\u0647\u0627\u0632 \u0627\u0644\u0645\u0637\u0644\u0648\u0628 \u0648\u0627\u0636\u063a\u0637 Connect. \u062a\u0648\u0627\u0641\u0631 \u0627\u0644\u0627\u062a\u0635\u0627\u0644 \u064a\u0639\u062a\u0645\u062f \u0639\u0644\u0649 \u0627\u0644\u062c\u0647\u0627\u0632 \u0648\u0627\u0644\u062d\u0633\u0627\u0628 \u0648\u0627\u0644\u0634\u0628\u0643\u0629\u060c \u0648\u064a\u062c\u0628 \u0627\u062e\u062a\u0628\u0627\u0631 \u0627\u0644\u062c\u0644\u0633\u0629 \u0639\u0644\u0649 \u062c\u0647\u0627\u0632 \u0641\u0639\u0644\u064a.",
            "\u0635\u0650\u0644 \u0627\u0644\u0647\u0627\u062a\u0641 \u0648\u0627\u0644\u062c\u0647\u0627\u0632 \u0627\u0644\u0645\u0633\u062a\u0642\u0628\u0644 \u0628\u0627\u0644\u0634\u0628\u0643\u0629 \u0627\u0644\u0645\u062d\u0644\u064a\u0629 \u0646\u0641\u0633\u0647\u0627. \u0627\u0641\u062a\u062d \u0645\u0631\u0643\u0632 \u0627\u0644\u062a\u0631\u062c\u0645\u0629 \u0648\u0627\u0644\u0628\u062b\u060c \u0648\u0627\u0639\u0631\u0636 \u0631\u0627\u0628\u0637 \u0627\u0644\u0645\u0633\u062a\u0642\u0628\u0644 \u0648\u0631\u0645\u0632 \u0627\u0644\u0627\u0642\u062a\u0631\u0627\u0646. \u0627\u0628\u062f\u0623 \u0628\u062b \u0627\u0644\u0634\u0627\u0634\u0629 \u0648\u0648\u0627\u0641\u0642 \u0639\u0644\u0649 \u0625\u0630\u0646 Android\u060c \u062b\u0645 \u0627\u0641\u062a\u062d \u0627\u0644\u0631\u0627\u0628\u0637 \u0641\u064a \u0645\u062a\u0635\u0641\u062d \u0627\u0644\u062a\u0644\u0641\u0627\u0632 \u0627\u0644\u0645\u062a\u0648\u0627\u0641\u0642 \u0648\u0623\u062f\u062e\u0644 \u0631\u0645\u0632 \u0627\u0644\u0627\u0642\u062a\u0631\u0627\u0646.",
            "\u0627\u062e\u062a\u0631 \u0644\u0642\u0637\u0629 \u0634\u0627\u0634\u0629 \u0644\u0644\u0639\u0628\u0629 \u0645\u0646 \u0632\u0631 OCR\u060c \u0648\u062d\u062f\u062f \u0644\u063a\u0629 \u0627\u0644\u0646\u0635 \u0627\u0644\u0645\u0635\u062f\u0631. \u0646\u0632\u0651\u0644 \u062d\u0632\u0645\u0629 \u0627\u0644\u062a\u0631\u062c\u0645\u0629\u060c \u062b\u0645 \u0646\u0641\u0651\u0630 \u0627\u0644\u062a\u0631\u062c\u0645\u0629. \u064a\u0645\u0643\u0646 \u0625\u0631\u0633\u0627\u0644 \u0627\u0644\u0646\u0635 \u0627\u0644\u0645\u062a\u0631\u062c\u0645 \u0625\u0644\u0649 \u062a\u0644\u0641\u0627\u0632 \u0645\u0642\u062a\u0631\u0646. \u0647\u0630\u0627 \u0627\u0644\u0645\u0633\u0627\u0631 \u064a\u0639\u062a\u0645\u062f \u0639\u0644\u0649 \u0644\u0642\u0637\u0629 \u0627\u0644\u0634\u0627\u0634\u0629\u060c \u0648\u0644\u064a\u0633 \u0627\u0633\u062a\u062e\u0631\u0627\u062c \u0625\u0637\u0627\u0631\u0627\u062a \u0627\u0644\u0644\u0639\u0628 \u0645\u0628\u0627\u0634\u0631\u0629."
        )
        AlertDialog.Builder(this)
            .setTitle("\u062f\u0644\u064a\u0644 \u0627\u0644\u0627\u0633\u062a\u062e\u062f\u0627\u0645")
            .setItems(titles) { _, which ->
                if (which !in details.indices) return@setItems
                AlertDialog.Builder(this)
                    .setTitle(titles[which])
                    .setMessage(details[which])
                    .setPositiveButton("\u0641\u0647\u0645\u062a", null)
                    .show()
            }
            .setNegativeButton("\u0625\u063a\u0644\u0627\u0642", null)
            .show()
    }

    private fun openPage(platform: String) {
        if (platform != PLAYSTATION && platform != XBOX) {
            Toast.makeText(this, "\u0645\u0646\u0635\u0629 \u063a\u064a\u0631 \u0645\u0639\u0631\u0648\u0641\u0629", Toast.LENGTH_SHORT).show()
            return
        }
        if (intent.getStringExtra(EXTRA_PLATFORM).isNullOrBlank()) {
            refreshHomeOnResume = true
        }
        rememberLastPlatform(platform)
        startActivity(
            Intent(this, PlatformHubActivity::class.java)
                .putExtra(EXTRA_PLATFORM, platform)
        )
    }

    private fun playStationPage() {
        val root = page()
        back(root)
        text(root, "PlayStation", 28f, white, true, 18)
        text(root, "PS4  •  PS5  •  Remote Play", 14f, blue, true, 5)

        // PSLINK_AUDIO_PRELOAD_VISIBLE_ON_PLAYSTATION_PAGE_V1
        addAudioModelPreparationCard(root)
        // PSLINK_GAME_PACK_LIBRARY_UI_V1: text-game packs are independent of audio context packs.
        addGameTranslationPackCard(root)

        info(
            root,
            "وظيفة التطبيق",
            "هذا التطبيق مُخصّص بشكل أساسي لترجمة الألعاب عبر منصات متعددة، تشمل أجهزة PlayStation، بما فيها PS4 وPS5، وأجهزة Xbox بمختلف أجيالها وإصداراتها. وتختلف الميزات المتاحة وآلية استخدامها بحسب المنصة والجهاز المدعوم."
        )

        info(
            root,
            "إعداد PS5",
            "1. افتح الإعدادات ← النظام ← اللعب عن بُعد.\n" +
            "2. فعّل تمكين اللعب عن بُعد.\n" +
            "3. لتمكين الإيقاظ من وضع السكون، فعّل البقاء متصلًا بالإنترنت والسماح بتشغيل PS5 عبر الشبكة.\n" +
            "4. للتسجيل اليدوي، افتح ربط الجهاز للحصول على رمز الربط."
        )

        info(
            root,
            "إعداد PS4",
            "1. افتح الإعدادات ← إعدادات اتصال اللعب عن بُعد، وفعّل اللعب عن بُعد.\n" +
            "2. فعّل PS4 كجهاز رئيسي للحساب.\n" +
            "3. لتمكين الإيقاظ من وضع السكون، فعّل البقاء متصلًا بالإنترنت والسماح بتشغيل PS4 عبر الشبكة.\n" +
            "4. للتسجيل اليدوي، افتح إضافة جهاز للحصول على رمز الربط."
        )

        info(
            root,
            "طريقة الربط",
            "1. اتصل بشبكة الهاتف نفسها التي يتصل بها PlayStation عند الاكتشاف المحلي.\n" +
            "2. افتح محرك PlayStation أدناه.\n" +
            "3. انتظر اكتشاف الجهاز أو استخدم الإضافة اليدوية.\n" +
            "4. أكمل تسجيل الجهاز باستخدام بيانات PSN ورمز الربط.\n" +
            "5. اختر الجهاز المسجل لبدء جلسة Remote Play."
        )

        button(root, "الدخول إلى PlayStation", true) {
            openChiaki()
        }

        info(
            root,
            "أسئلة شائعة",
            "هل أحتاج تطبيقًا على PS5؟ لا.\n\n" +
            "هل هذا القسم مخصص لـ Xbox؟ لا، هذا القسم مخصص لـ PlayStation."
        )

    }

    private fun xboxPage() {
        val root = page()
        back(root)
        text(root, "Xbox", 28f, white, true, 18)
        text(root, "Microsoft Edge  •  Browser Receiver", 14f, blue, true, 5)

        info(
            root,
            "الوظيفة الموجودة",
            "يمكن استخدام الهاتف مصدرًا لبث الشاشة، وفتح مستقبل PS-Link من متصفح Microsoft Edge على Xbox."
        )

        info(
            root,
            "خطوات الاستقبال",
            "1. اتصل بالهاتف وXbox بشبكة Wi-Fi نفسها.\n" +
            "2. افتح أدوات البث من الزر أدناه.\n" +
            "3. اضغط بدء بث شاشة الهاتف ووافق على إذن Android.\n" +
            "4. سيظهر رابط الهاتف ورمز اقتران من ستة أرقام.\n" +
            "5. افتح Microsoft Edge على Xbox واكتب رابط الهاتف.\n" +
            "6. أدخل رمز الاقتران في صفحة المستقبل."
        )

        button(root, "فتح أدوات بث شاشة الهاتف", true) {
            openReceiverTools()
        }

        button(root, "Xbox Remote Play — تسجيل الدخول والاتصال", true) {
            startActivity(Intent(this, XboxRemotePlayActivity::class.java))
        }




        info(
            root,
            "أسئلة شائعة",
            "هل أحتاج إلى تثبيت تطبيق على Xbox؟ لا، المسار يستخدم Edge.\n\n" +
            "هل أشغّل ألعاب Xbox من الهاتف؟ لا، هذه الوظيفة غير منفذة.\n\n" +
            "هل تم إثبات تشغيل المستقبل على Xbox فعلي؟ لا، ما زال الاختبار مطلوبًا."
        )
    }

    private fun openChiaki() {
        try {
            startActivity(
                Intent().setClassName(packageName, CHIAKI)
            )
        } catch (e: Exception) {
            Toast.makeText(
                this,
                "تعذر فتح محرك PlayStation: ${e.localizedMessage}",
                Toast.LENGTH_LONG
            ).show()
        }
    }

    private fun openReceiverTools() {
        startActivity(Intent(this, TranslationActivity::class.java))
    }
}
