package com.pslink.mobile

import android.graphics.Color
import android.os.Bundle
import android.view.Gravity
import android.view.View
import android.widget.Button
import android.widget.LinearLayout
import android.widget.TextView
import androidx.appcompat.app.AppCompatActivity
import com.xstreaming.nano.NanoRustBridge

class XboxNanoEngineProbeActivity : AppCompatActivity() {

    private var nativeBridge: NanoRustBridge? = null

    private fun dp(value: Int): Int =
        (value * resources.displayMetrics.density).toInt()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        window.statusBarColor = Color.rgb(7, 11, 20)
        window.navigationBarColor = Color.rgb(7, 11, 20)

        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            gravity = Gravity.CENTER_VERTICAL
            setPadding(dp(24), dp(24), dp(24), dp(24))
            setBackgroundColor(Color.rgb(7, 11, 20))
            layoutDirection = View.LAYOUT_DIRECTION_RTL
        }

        val title = TextView(this).apply {
            text = "اختبار محرك Xbox الداخلي"
            textSize = 23f
            setTextColor(Color.WHITE)
            gravity = Gravity.CENTER
        }

        root.addView(
            title,
            LinearLayout.LayoutParams(-1, -2).apply {
                bottomMargin = dp(20)
            }
        )

        val result = try {
            val bridge = NanoRustBridge()
            nativeBridge = bridge

            if (bridge.isNativeAvailable()) {
                "نجاح: تم تحميل libnano_rs.so وإنشاء JNI bridge وإرجاع handle صالح."
            } else {
                "فشل: لم يتم تحميل مكتبة Rust أو لم يُنشأ JNI handle صالح."
            }
        } catch (error: Throwable) {
            "فشل اختبار JNI:\n${error.javaClass.simpleName}: ${error.localizedMessage}"
        }

        val status = TextView(this).apply {
            text = result
            textSize = 16f
            setTextColor(
                if (result.startsWith("نجاح")) {
                    Color.rgb(105, 220, 145)
                } else {
                    Color.rgb(255, 150, 130)
                }
            )
            gravity = Gravity.CENTER
            setLineSpacing(dp(5).toFloat(), 1.0f)
        }

        root.addView(
            status,
            LinearLayout.LayoutParams(-1, -2).apply {
                bottomMargin = dp(22)
            }
        )

        val limitation = TextView(this).apply {
            text = "هذا الاختبار يفحص تحميل مكتبة Rust وواجهة JNI وإنشاء الكائن وتحريره فقط. تسجيل دخول Microsoft واكتشاف Xbox والاتصال والبث والتحكم ليست منفذة بهذا الاختبار."
            textSize = 14f
            setTextColor(Color.rgb(180, 192, 210))
            gravity = Gravity.CENTER
            setLineSpacing(dp(4).toFloat(), 1.0f)
        }

        root.addView(
            limitation,
            LinearLayout.LayoutParams(-1, -2).apply {
                bottomMargin = dp(24)
            }
        )

        val close = Button(this).apply {
            text = "إغلاق الاختبار"
            isAllCaps = false
            setOnClickListener { finish() }
        }

        root.addView(close, LinearLayout.LayoutParams(-1, dp(52)))
        setContentView(root)
    }

    override fun onDestroy() {
        try {
            nativeBridge?.release()
        } catch (error: Throwable) {
            android.util.Log.e("XboxNanoProbe", "JNI release failed", error)
        }

        nativeBridge = null
        super.onDestroy()
    }
}
