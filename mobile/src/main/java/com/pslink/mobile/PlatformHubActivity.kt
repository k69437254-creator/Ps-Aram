// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.Intent
import android.graphics.Color
import android.graphics.Typeface
import android.graphics.drawable.GradientDrawable
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity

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
    private val warning = Color.rgb(255, 190, 105)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.statusBarColor = bg
        window.navigationBarColor = bg

        when (intent.getStringExtra(EXTRA_PLATFORM)) {
            PLAYSTATION -> playStationPage()
            XBOX -> xboxPage()
            else -> homePage()
        }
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

    private fun homePage() {
        val root = page()
        text(root, "PS Mobile", 30f, white, true)
        text(root, "اختر منصة اللعب", 16f, muted, false, 6)

        info(
            root,
            "مرحبًا بك",
            "اختر PlayStation للاتصال بأجهزة PS4 وPS5، أو Xbox لعرض وظيفة استقبال المتصفح المتاحة وحدودها."
        )

        button(root, "PlayStation  —  فتح صفحة المنصة", true) {
            openPage(PLAYSTATION)
        }

        button(root, "Xbox  —  فتح صفحة المنصة", true) {
            openPage(XBOX)
        }

        info(
            root,
            "ملاحظة",
            "PS Mobile تطبيق الهاتف. لا يتطلب تثبيت تطبيق PS Mobile على جهاز PlayStation أو Xbox."
        )
    }

    private fun openPage(platform: String) {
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

        info(
            root,
            "وظيفة التطبيق",
            "يستخدم PS Mobile محرك Chiaki-NG المدمج للاتصال بأجهزة PlayStation عبر Remote Play. لا يحتاج PS4 أو PS5 إلى تثبيت تطبيق مستقل."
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

        button(root, "فتح محرك PlayStation - Chiaki-NG", true) {
            openChiaki()
        }

        info(
            root,
            "أسئلة شائعة",
            "هل أحتاج تطبيقًا على PS5؟ لا.\n\n" +
            "هل هذا القسم مخصص لـ Xbox؟ لا، هذا القسم مخصص لـ PlayStation."
        )

        info(
            root,
            "حالة التحقق",
            "وجود المحرك في المصدر لا يثبت نجاح جلسة حقيقية. يلزم اختبار الاتصال والبث على جهاز PS4 أو PS5 فعلي."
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

        button(root, "فحص تحميل محرك Xbox الداخلي") {
            startActivity(Intent(this, XboxNanoEngineProbeActivity::class.java))
        }

        info(
            root,
            "حالة تكامل Xbox Remote Play",
            "أضيف مسار تسجيل Microsoft واكتشاف أجهزة Xbox وجسر بث Rust والصوت والصورة والتحكم. يحتاج التشغيل الفعلي إلى بناء المكتبة وتثبيت التطبيق واختباره على جهاز Xbox حقيقي.",
            warning
        )

        info(
            root,
            "حدود مستقبل Edge",
            "المستقبل موجود في المصدر ويستخدم صفحة /tv وخدمة اقتران محلية. لكن تشغيله على جهاز Xbox فعلي لم يُختبر بعد، لذلك لا نعلن اكتمال دعمه."
        )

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
