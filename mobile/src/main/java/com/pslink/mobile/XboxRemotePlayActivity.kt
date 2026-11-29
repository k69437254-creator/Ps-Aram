// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.Intent
import android.content.res.Configuration
import android.graphics.drawable.GradientDrawable
import android.graphics.Canvas
import android.graphics.Color
import android.graphics.Paint
import android.graphics.Typeface
import android.net.Uri
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.Vibrator
import android.view.Gravity
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.SurfaceHolder
import android.view.SurfaceView
import android.view.View
import android.widget.ArrayAdapter
import android.widget.Button
import android.widget.FrameLayout
import android.widget.GridLayout
import android.widget.LinearLayout
import android.widget.Spinner
import android.widget.ScrollView
import android.widget.TextView
import android.widget.Toast
import androidx.appcompat.app.AppCompatActivity
import androidx.lifecycle.lifecycleScope
import com.xstreaming.nano.NanoRustBridge
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

@Suppress("DEPRECATION")
class XboxRemotePlayActivity : AppCompatActivity(), SurfaceHolder.Callback {
    private lateinit var auth: XboxAuthManager
    private lateinit var status: TextView
    private var lastStatusMessage: String = ""
    private lateinit var consoleSpinner: Spinner
    private lateinit var surfaceView: SurfaceView
    private var nativeBridge: NanoRustBridge? = null
    private var sessionTokens: XboxSessionTokens? = null
    private var consoles: List<XboxConsoleInfo> = emptyList()
    private var isSurfaceReady = false
    private var sessionStarted = false
    private val handler = Handler(Looper.getMainLooper())
    private val input = InputState()
    private val inputTicker = object : Runnable {
        override fun run() {
            if (sessionStarted) sendInputFrame()
            handler.postDelayed(this, 33L)
        }
    }
    private val statusTicker = object : Runnable {
        override fun run() {
            val bridge = nativeBridge
            if (sessionStarted && bridge != null) {
                val message = bridge.getSessionStatusText()
                val stage = bridge.getSessionStage()
                if (bridge.hasTerminalSessionError()) {
                    sessionStarted = false
                    try { bridge.stop() } catch (_: Exception) { }
                    setStatus("فشل اتصال Xbox [$stage]: $message")
                } else if (message.isNotBlank()) {
                    val fps = bridge.getWebRtcFps()
                    val rtt = bridge.getWebRtcRttMs()
                    val media = "فيديو ${bridge.getRenderedVideoFrameCount()} إطار • صوت ${bridge.getDecodedAudioBufferCount()} كتلة"
                    val stats = if (fps >= 0.0 || rtt >= 0.0) " • FPS ${if (fps >= 0.0) String.format("%.1f", fps) else "—"} • RTT ${if (rtt >= 0.0) String.format("%.0f", rtt) else "—"}ms" else ""
                    setStatus("[$stage] $message • $media$stats")
                }
            }
            handler.postDelayed(this, 1000L)
        }
    }

    private data class InputState(
        val buttons: MutableSet<String> = mutableSetOf(),
        var lx: Float = 0f, var ly: Float = 0f,
        var rx: Float = 0f, var ry: Float = 0f,
        var lt: Float = 0f, var rt: Float = 0f
    )

    private val dark = Color.rgb(7, 11, 20)
    private val panel = Color.rgb(17, 26, 42)
    private val white = Color.rgb(245, 248, 252)
    private val muted = Color.rgb(174, 188, 208)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        auth = XboxAuthManager(this)
        window.statusBarColor = dark
        window.navigationBarColor = dark
        window.decorView.systemUiVisibility = View.SYSTEM_UI_FLAG_LAYOUT_STABLE
        buildUi()
        nativeBridge = try { NanoRustBridge() } catch (error: Throwable) {
            setStatus("تعذر تهيئة محرك Xbox: ${error.javaClass.simpleName}")
            null
        }
        nativeBridge?.setRumbleListener { startDelay, duration, delay, repeat, weak, strong, _, _ ->
            runOnUiThread {
                try {
                    val vibrator = getSystemService(Vibrator::class.java)
                    val ms = duration.coerceIn(1, 500).toLong()
                    @Suppress("DEPRECATION")
                    vibrator?.vibrate(ms)
                } catch (_: Exception) { }
            }
        }
        handler.post(inputTicker)
        handler.post(statusTicker)
        val authCallback = intent.data
        if (authCallback != null) {
            handleAuthRedirect(authCallback)
        } else if (auth.hasSavedLogin()) {
            refreshSavedLogin()
        } else {
            setStatus("سجّل الدخول بحساب Microsoft لعرض أجهزة Xbox الخاصة بك.")
        }
        if (nativeBridge?.isNativeAvailable() != true) {
            setStatus("مكتبة Rust غير متاحة داخل هذا البناء. افحص اكتمال بناء libnano_rs.so أولًا.")
        }
    }

    private fun dp(value: Int): Int = (value * resources.displayMetrics.density).toInt()

    private fun buildUi() {
        val landscape = resources.configuration.orientation == Configuration.ORIENTATION_LANDSCAPE
        val root = LinearLayout(this).apply {
            orientation = if (landscape) LinearLayout.HORIZONTAL else LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_LTR
            setPadding(dp(10), dp(10), dp(10), dp(10))
            background = GradientDrawable(
                GradientDrawable.Orientation.TL_BR,
                intArrayOf(dark, Color.rgb(10, 18, 32))
            )
        }

        if (landscape) {
            val sidebarScroll = ScrollView(this).apply {
                isFillViewport = true
                clipToPadding = false
                setBackgroundColor(Color.TRANSPARENT)
            }
            val sidebar = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                layoutDirection = View.LAYOUT_DIRECTION_RTL
                setPadding(dp(4), dp(2), dp(10), dp(4))
            }
            sidebar.addView(buildHeader(), LinearLayout.LayoutParams(-1, -2))
            addActionRow(sidebar, "تسجيل Microsoft", false, { beginMicrosoftLogin() }, "اكتشاف Xbox", true, { discoverConsoles() })
            addActionRow(sidebar, "اتصال", true, { startRemotePlay() }, "إيقاف", false, { stopRemotePlay() })
            sidebar.addView(sectionLabel("الجهاز المستهدف"), LinearLayout.LayoutParams(-1, -2))
            consoleSpinner = createConsoleSpinner()
            sidebar.addView(consoleSpinner, LinearLayout.LayoutParams(-1, dp(48)).apply { topMargin = dp(6) })
            sidebar.addView(buildStatusPanel(), LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(12) })
            sidebarScroll.addView(sidebar)
            root.addView(sidebarScroll, LinearLayout.LayoutParams(dp(252), -1))

            val playArea = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                layoutDirection = View.LAYOUT_DIRECTION_LTR
                setPadding(dp(8), 0, dp(2), 0)
            }
            playArea.addView(videoHeader(), LinearLayout.LayoutParams(-1, dp(34)))
            surfaceView = createSurfaceView()
            playArea.addView(surfaceView, LinearLayout.LayoutParams(-1, 0, 1f).apply {
                topMargin = dp(3)
                bottomMargin = dp(6)
            })
            playArea.addView(buildControllerPanel(), LinearLayout.LayoutParams(-1, dp(207)))
            root.addView(playArea, LinearLayout.LayoutParams(0, -1, 1f))
        } else {
            val scroll = ScrollView(this).apply {
                isFillViewport = true
                clipToPadding = false
                setBackgroundColor(Color.TRANSPARENT)
            }
            val content = LinearLayout(this).apply {
                orientation = LinearLayout.VERTICAL
                layoutDirection = View.LAYOUT_DIRECTION_RTL
                setPadding(dp(4), dp(2), dp(4), dp(12))
            }
            content.addView(buildHeader(), LinearLayout.LayoutParams(-1, -2))
            addActionRow(content, "تسجيل Microsoft", false, { beginMicrosoftLogin() }, "اكتشاف Xbox", true, { discoverConsoles() })
            addActionRow(content, "اتصال", true, { startRemotePlay() }, "إيقاف", false, { stopRemotePlay() })
            content.addView(sectionLabel("الجهاز المستهدف"), LinearLayout.LayoutParams(-1, -2))
            consoleSpinner = createConsoleSpinner()
            content.addView(consoleSpinner, LinearLayout.LayoutParams(-1, dp(48)).apply { topMargin = dp(5) })
            content.addView(buildStatusPanel(), LinearLayout.LayoutParams(-1, -2).apply { topMargin = dp(10) })
            content.addView(videoHeader(), LinearLayout.LayoutParams(-1, dp(34)).apply { topMargin = dp(9) })
            surfaceView = createSurfaceView()
            content.addView(surfaceView, LinearLayout.LayoutParams(-1, dp(178)).apply {
                topMargin = dp(3)
                bottomMargin = dp(8)
            })
            content.addView(buildControllerPanel(), LinearLayout.LayoutParams(-1, -2))
            scroll.addView(content)
            root.addView(scroll, LinearLayout.LayoutParams(-1, -1))
        }
        setContentView(root)
    }

    private fun buildHeader(): View {
        val header = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(12), dp(8), dp(12), dp(12))
            background = roundedBackground(panel, Color.rgb(42, 61, 86), 18)
        }
        val eyebrow = TextView(this).apply {
            text = "PS MOBILE  /  XBOX"
            textSize = 10f
            letterSpacing = 0.14f
            setTextColor(Color.rgb(111, 190, 126))
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.START
        }
        val title = TextView(this).apply {
            text = "Xbox Remote Play"
            textSize = 22f
            setTextColor(white)
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.START
            setPadding(0, dp(3), 0, 0)
        }
        val subtitle = TextView(this).apply {
            text = "اتصل بجهازك والعب من هاتفك"
            textSize = 12f
            setTextColor(muted)
            gravity = Gravity.START
            setPadding(0, dp(3), 0, 0)
        }
        header.addView(eyebrow, LinearLayout.LayoutParams(-1, -2))
        header.addView(title, LinearLayout.LayoutParams(-1, -2))
        header.addView(subtitle, LinearLayout.LayoutParams(-1, -2))
        return header
    }

    private fun videoHeader(): View {
        return LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_LTR
            val heading = TextView(this@XboxRemotePlayActivity).apply {
                text = "بث اللعبة"
                textSize = 13f
                setTextColor(white)
                typeface = Typeface.DEFAULT_BOLD
            }
            val hint = TextView(this@XboxRemotePlayActivity).apply {
                text = "XBOX STREAM"
                textSize = 9f
                letterSpacing = 0.12f
                setTextColor(muted)
            }
            addView(heading, LinearLayout.LayoutParams(0, -2, 1f))
            addView(hint, LinearLayout.LayoutParams(-2, -2))
        }
    }

    private fun sectionLabel(value: String): View {
        return TextView(this).apply {
            text = value
            textSize = 12f
            setTextColor(muted)
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.START or Gravity.CENTER_VERTICAL
            setPadding(dp(3), dp(11), dp(3), dp(3))
        }
    }

    private fun createConsoleSpinner(): Spinner {
        val labels = if (consoles.isEmpty()) listOf("لم يتم العثور على Xbox بعد") else {
            consoles.map { if (it.state.isBlank()) it.name else it.name + " • " + it.state }
        }
        return Spinner(this).apply {
            adapter = ArrayAdapter(this@XboxRemotePlayActivity, android.R.layout.simple_spinner_item, labels).also {
                it.setDropDownViewResource(android.R.layout.simple_spinner_dropdown_item)
            }
            background = roundedBackground(panel, Color.rgb(48, 66, 91), 12)
            setPadding(dp(12), 0, dp(12), 0)
            if (consoles.isNotEmpty()) setSelection(0)
        }
    }

    private fun buildStatusPanel(): View {
        val card = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_RTL
            setPadding(dp(13), dp(11), dp(13), dp(12))
            background = roundedBackground(panel, Color.rgb(43, 61, 84), 15)
        }
        val heading = TextView(this).apply {
            text = "حالة الاتصال"
            textSize = 12f
            setTextColor(Color.rgb(111, 190, 126))
            typeface = Typeface.DEFAULT_BOLD
            gravity = Gravity.START
        }
        status = TextView(this).apply {
            text = lastStatusMessage.ifBlank { "سجّل الدخول بحساب Microsoft للبدء." }
            textSize = 12f
            setTextColor(muted)
            gravity = Gravity.START
            textDirection = View.TEXT_DIRECTION_RTL
            setLineSpacing(dp(3).toFloat(), 1.05f)
            setPadding(0, dp(5), 0, 0)
        }
        card.addView(heading, LinearLayout.LayoutParams(-1, -2))
        card.addView(status, LinearLayout.LayoutParams(-1, -2))
        return card
    }

    private fun createSurfaceView(): SurfaceView {
        return SurfaceView(this).apply {
            holder.addCallback(this@XboxRemotePlayActivity)
            setBackgroundColor(Color.BLACK)
            keepScreenOn = true
            isFocusable = true
            isFocusableInTouchMode = true
            contentDescription = "منطقة عرض بث لعبة Xbox"
        }
    }

    private fun addActionRow(
        parent: LinearLayout,
        firstLabel: String,
        firstPrimary: Boolean,
        firstAction: () -> Unit,
        secondLabel: String,
        secondPrimary: Boolean,
        secondAction: () -> Unit
    ) {
        val row = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            layoutDirection = View.LAYOUT_DIRECTION_LTR
            gravity = Gravity.CENTER
        }
        parent.addView(row, LinearLayout.LayoutParams(-1, dp(49)).apply { topMargin = dp(7) })
        addAction(row, firstLabel, firstPrimary, firstAction)
        addAction(row, secondLabel, secondPrimary, secondAction)
    }

    private fun addAction(parent: LinearLayout, label: String, primary: Boolean, action: () -> Unit) {
        val button = Button(this).apply {
            text = label
            isAllCaps = false
            textSize = 12f
            minimumHeight = 0
            minimumWidth = 0
            setPadding(dp(4), 0, dp(4), 0)
            setTextColor(white)
            background = roundedBackground(
                if (primary) Color.rgb(16, 124, 16) else Color.rgb(30, 43, 62),
                if (primary) Color.rgb(61, 164, 74) else Color.rgb(64, 82, 108),
                12
            )
            setOnClickListener { action() }
        }
        parent.addView(button, LinearLayout.LayoutParams(0, -1, 1f).apply {
            marginStart = dp(3)
            marginEnd = dp(3)
        })
    }

    private fun buildControllerPanel(): View {
        val panelView = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_LTR
            setPadding(dp(9), dp(7), dp(9), dp(7))
            background = roundedBackground(Color.rgb(14, 23, 38), Color.rgb(43, 61, 84), 16)
        }
        val titleRow = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER_VERTICAL
        }
        val title = TextView(this).apply {
            text = "وحدة التحكم"
            textSize = 12f
            setTextColor(white)
            typeface = Typeface.DEFAULT_BOLD
        }
        val layoutHint = TextView(this).apply {
            text = "XBOX CONTROLLER"
            textSize = 8f
            letterSpacing = 0.10f
            setTextColor(muted)
        }
        titleRow.addView(title, LinearLayout.LayoutParams(0, -2, 1f))
        titleRow.addView(layoutHint, LinearLayout.LayoutParams(-2, -2))
        panelView.addView(titleRow, LinearLayout.LayoutParams(-1, dp(19)))

        val systemButtons = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        addInputButton(systemButtons, "VIEW", "View", 29)
        addInputButton(systemButtons, "MENU", "Menu", 29)
        addInputButton(systemButtons, "XBOX", "Nexus", 29)
        panelView.addView(systemButtons, LinearLayout.LayoutParams(-1, dp(32)).apply { topMargin = dp(3) })

        val shoulderButtons = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        addTriggerButton(shoulderButtons, "LT", true)
        addInputButton(shoulderButtons, "LB", "LB", 29)
        addInputButton(shoulderButtons, "RB", "RB", 29)
        addTriggerButton(shoulderButtons, "RT", false)
        panelView.addView(shoulderButtons, LinearLayout.LayoutParams(-1, dp(32)).apply { topMargin = dp(3) })

        val zones = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutDirection = View.LAYOUT_DIRECTION_LTR
        }
        val leftZone = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutDirection = View.LAYOUT_DIRECTION_LTR
        }
        leftZone.addView(AnalogStick(this@XboxRemotePlayActivity, true), LinearLayout.LayoutParams(dp(75), dp(91)))
        leftZone.addView(createDpadGrid(), LinearLayout.LayoutParams(dp(84), dp(84)).apply { marginStart = dp(5) })

        val rightZone = LinearLayout(this).apply {
            orientation = LinearLayout.HORIZONTAL
            gravity = Gravity.CENTER
            layoutDirection = View.LAYOUT_DIRECTION_LTR
        }
        rightZone.addView(createAbxyGrid(), LinearLayout.LayoutParams(dp(84), dp(84)))
        rightZone.addView(AnalogStick(this@XboxRemotePlayActivity, false), LinearLayout.LayoutParams(dp(75), dp(91)).apply { marginStart = dp(5) })

        zones.addView(leftZone, LinearLayout.LayoutParams(0, dp(96), 1f))
        zones.addView(rightZone, LinearLayout.LayoutParams(0, dp(96), 1f))
        panelView.addView(zones, LinearLayout.LayoutParams(-1, dp(98)).apply { topMargin = dp(2) })
        return panelView
    }

    private fun roundedBackground(color: Int, stroke: Int, radius: Int): GradientDrawable {
        return GradientDrawable().apply {
            setColor(color)
            cornerRadius = dp(radius).toFloat()
            setStroke(dp(1), stroke)
        }
    }

    private fun addInputButton(parent: LinearLayout, label: String, key: String, height: Int) {
        val button = Button(this).apply {
            text = label
            isAllCaps = false
            textSize = 9f
            minimumHeight = 0
            minimumWidth = 0
            setPadding(dp(1), 0, dp(1), 0)
            setTextColor(white)
            background = roundedBackground(Color.rgb(30, 45, 66), Color.rgb(73, 94, 122), 9)
            contentDescription = label
            setOnTouchListener { _, event ->
                when (event.actionMasked) {
                    MotionEvent.ACTION_DOWN -> { input.buttons.add(key); true }
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { input.buttons.remove(key); true }
                    else -> true
                }
            }
        }
        parent.addView(button, LinearLayout.LayoutParams(0, dp(height), 1f).apply {
            marginStart = dp(3)
            marginEnd = dp(3)
        })
    }

    private fun addTriggerButton(parent: LinearLayout, label: String, left: Boolean) {
        val button = Button(this).apply {
            text = label
            isAllCaps = false
            textSize = 9f
            minimumHeight = 0
            minimumWidth = 0
            setPadding(dp(1), 0, dp(1), 0)
            setTextColor(white)
            background = roundedBackground(Color.rgb(30, 45, 66), Color.rgb(73, 94, 122), 9)
            setOnTouchListener { _, event ->
                when (event.actionMasked) {
                    MotionEvent.ACTION_DOWN, MotionEvent.ACTION_MOVE -> {
                        if (left) input.lt = 1f else input.rt = 1f
                        true
                    }
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                        if (left) input.lt = 0f else input.rt = 0f
                        true
                    }
                    else -> true
                }
            }
        }
        parent.addView(button, LinearLayout.LayoutParams(0, dp(29), 1f).apply {
            marginStart = dp(3)
            marginEnd = dp(3)
        })
    }

    private fun createDpadGrid(): GridLayout {
        return GridLayout(this).apply {
            rowCount = 3
            columnCount = 3
            alignmentMode = GridLayout.ALIGN_BOUNDS
            addDpadCell(this, "", 0, 0)
            addDpadCell(this, "↑", 0, 1, "DPadUp")
            addDpadCell(this, "", 0, 2)
            addDpadCell(this, "←", 1, 0, "DPadLeft")
            addDpadCell(this, "•", 1, 1)
            addDpadCell(this, "→", 1, 2, "DPadRight")
            addDpadCell(this, "", 2, 0)
            addDpadCell(this, "↓", 2, 1, "DPadDown")
            addDpadCell(this, "", 2, 2)
        }
    }

    private fun createAbxyGrid(): GridLayout {
        return GridLayout(this).apply {
            rowCount = 3
            columnCount = 3
            alignmentMode = GridLayout.ALIGN_BOUNDS
            addDpadCell(this, "", 0, 0)
            addDpadCell(this, "Y", 0, 1, "Y", Color.rgb(190, 145, 23))
            addDpadCell(this, "", 0, 2)
            addDpadCell(this, "X", 1, 0, "X", Color.rgb(32, 104, 184))
            addDpadCell(this, "", 1, 1)
            addDpadCell(this, "B", 1, 2, "B", Color.rgb(183, 48, 54))
            addDpadCell(this, "", 2, 0)
            addDpadCell(this, "A", 2, 1, "A", Color.rgb(32, 132, 69))
            addDpadCell(this, "", 2, 2)
        }
    }

    private fun addDpadCell(
        grid: GridLayout,
        label: String,
        row: Int,
        col: Int,
        key: String? = null,
        tint: Int = Color.rgb(35, 52, 76)
    ) {
        val cell: View = if (key != null) {
            Button(this).apply {
                text = label
                isAllCaps = false
                textSize = 12f
                minimumHeight = 0
                minimumWidth = 0
                setPadding(0, 0, 0, 0)
                setTextColor(white)
                background = roundedBackground(tint, Color.rgb(86, 108, 137), 8)
                setOnTouchListener { _, event ->
                    when (event.actionMasked) {
                        MotionEvent.ACTION_DOWN -> { input.buttons.add(key); true }
                        MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { input.buttons.remove(key); true }
                        else -> true
                    }
                }
            }
        } else if (label.isNotBlank()) {
            TextView(this).apply {
                text = label
                gravity = Gravity.CENTER
                textSize = 12f
                setTextColor(muted)
                background = roundedBackground(Color.rgb(22, 34, 52), Color.rgb(48, 66, 91), 20)
            }
        } else {
            View(this)
        }
        val params = GridLayout.LayoutParams(GridLayout.spec(row), GridLayout.spec(col)).apply {
            width = dp(26)
            height = dp(26)
            setMargins(dp(1), dp(1), dp(1), dp(1))
        }
        grid.addView(cell, params)
    }

    private inner class AnalogStick(context: android.content.Context, private val left: Boolean) : View(context) {
        private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        private var x = 0f
        private var y = 0f

        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val cx = width / 2f
            val cy = height / 2f
            val radius = minOf(width, height) * 0.39f
            paint.style = Paint.Style.FILL
            paint.color = Color.rgb(23, 36, 55)
            canvas.drawCircle(cx, cy, radius * 1.17f, paint)
            paint.style = Paint.Style.STROKE
            paint.strokeWidth = dp(2).toFloat()
            paint.color = 0xff8295ad.toInt()
            canvas.drawCircle(cx, cy, radius, paint)
            paint.style = Paint.Style.FILL
            paint.color = 0xff2b79d6.toInt()
            canvas.drawCircle(cx + x * radius, cy + y * radius, radius * 0.30f, paint)
        }

        override fun onTouchEvent(event: MotionEvent): Boolean {
            val cx = width / 2f
            val cy = height / 2f
            val radius = minOf(width, height) * 0.39f
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN, MotionEvent.ACTION_MOVE -> {
                    x = ((event.x - cx) / radius).coerceIn(-1f, 1f)
                    y = ((event.y - cy) / radius).coerceIn(-1f, 1f)
                    updateAxes()
                    invalidate()
                    return true
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    x = 0f
                    y = 0f
                    updateAxes()
                    invalidate()
                    return true
                }
            }
            return true
        }

        private fun updateAxes() {
            if (left) {
                input.lx = x
                input.ly = y
            } else {
                input.rx = x
                input.ry = y
            }
        }
    }

    private fun setStatus(message: String) {
        lastStatusMessage = message
        if (!::status.isInitialized) return
        runOnUiThread {
            if (::status.isInitialized) status.text = message
        }
    }

    private fun refreshSavedLogin() {
        lifecycleScope.launch {
            try {
                setStatus("تحديث رموز Microsoft وXbox…")
                sessionTokens = auth.restoreOrRefresh()
                setStatus("تم تحديث تسجيل الدخول. اضغط Discover Xbox لاكتشاف أجهزتك.")
            } catch (error: Exception) {
                sessionTokens = null
                setStatus("تعذر تحديث تسجيل الدخول: ${error.message ?: error.javaClass.simpleName}. أعد تسجيل الدخول.")
            }
        }
    }

    private fun beginMicrosoftLogin() {
        lifecycleScope.launch {
            try {
                setStatus("إنشاء جلسة Microsoft الآمنة…")
                val url = auth.beginMicrosoftLogin()
                startActivity(Intent(Intent.ACTION_VIEW, Uri.parse(url)))
                setStatus("أكمل تسجيل الدخول في صفحة Microsoft، ثم ارجع إلى PS Mobile.")
            } catch (error: Exception) {
                setStatus("فشل بدء تسجيل الدخول: ${error.message ?: error.javaClass.simpleName}")
            }
        }
    }

    private fun handleAuthRedirect(uri: Uri) {
        lifecycleScope.launch {
            try {
                setStatus("تم استلام عودة Microsoft. التحقق من الحالة وتبادل الرموز…")
                sessionTokens = auth.completeMicrosoftLogin(uri)
                setStatus("تم تسجيل الدخول. اضغط Discover Xbox.")
                discoverConsoles()
            } catch (error: Exception) {
                setStatus("تعذر إكمال تسجيل الدخول: ${error.message ?: error.javaClass.simpleName}")
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        intent.data?.let { handleAuthRedirect(it) }
    }

    private fun discoverConsoles() {
        val tokens = sessionTokens ?: run {
            setStatus("سجّل الدخول بحساب Microsoft أولًا.")
            return
        }
        lifecycleScope.launch {
            try {
                setStatus("البحث عن أجهزة Xbox المرتبطة بالحساب…")
                consoles = auth.discoverHomeConsoles(tokens)
                if (consoles.isEmpty()) {
                    consoleSpinner.adapter = ArrayAdapter(this@XboxRemotePlayActivity, android.R.layout.simple_spinner_dropdown_item, listOf("No Xbox found"))
                    setStatus("لم تُرجع خدمة Xbox أي جهاز منزلي. تحقق من الحساب، إعدادات Remote Features، واتصال الشبكة.")
                } else {
                    val labels = consoles.map { if (it.state.isBlank()) it.name else "${it.name} • ${it.state}" }
                    consoleSpinner.adapter = ArrayAdapter(this@XboxRemotePlayActivity, android.R.layout.simple_spinner_dropdown_item, labels)
                    setStatus("تم اكتشاف ${consoles.size} جهاز Xbox. اختر الجهاز ثم اضغط Connect.")
                }
            } catch (error: Exception) {
                setStatus("فشل اكتشاف Xbox: ${error.message ?: error.javaClass.simpleName}")
            }
        }
    }

    private fun startRemotePlay() {
        val tokens = sessionTokens ?: run { setStatus("تسجيل الدخول غير مكتمل."); return }
        if (consoles.isEmpty()) { setStatus("اكتشف أجهزة Xbox أولًا."); return }
        if (nativeBridge?.isNativeAvailable() != true) { setStatus("مكتبة nano_rs.so غير محمّلة؛ لن نبدأ جلسة وهمية."); return }
        if (!isSurfaceReady || !surfaceView.holder.surface.isValid) { setStatus("سطح الفيديو لم يصبح جاهزًا بعد. أعد المحاولة."); return }
        val selectedIndex = consoleSpinner.selectedItemPosition.coerceIn(0, consoles.lastIndex)
        val console = consoles[selectedIndex]
        try {
            nativeBridge?.updateStreamInfo(
                console.id,
                "home",
                "nano",
                tokens.baseUri,
                tokens.gsToken,
                tokens.webToken,
                1080,
                "en-US",
                "", "", "",
                false,
                false,
                true,
                true,
                true
            )
            nativeBridge?.bindSurface(surfaceView.holder.surface, surfaceView.width, surfaceView.height)
            nativeBridge?.start()
            sessionStarted = true
            surfaceView.requestFocus()
            setStatus("تم إرسال طلب جلسة Remote Play إلى Xbox: ${console.name}. ننتظر التفاوض والاتصال…")
        } catch (error: Exception) {
            sessionStarted = false
            setStatus("تعذر بدء جلسة Xbox: ${error.message ?: error.javaClass.simpleName}")
        }
    }

    private fun stopRemotePlay() {
        sessionStarted = false
        try { nativeBridge?.stop() } catch (_: Exception) { }
        input.buttons.clear(); input.lx = 0f; input.ly = 0f; input.rx = 0f; input.ry = 0f; input.lt = 0f; input.rt = 0f
        setStatus("تم إرسال طلب إيقاف جلسة Xbox.")
    }

    private fun pressed(name: String): Int = if (input.buttons.contains(name)) 1 else 0

    private fun sendInputFrame() {
        nativeBridge?.sendGamepadState(
            0,
            pressed("Nexus"), pressed("Menu"), pressed("View"),
            pressed("A"), pressed("B"), pressed("X"), pressed("Y"),
            pressed("DPadUp"), pressed("DPadDown"), pressed("DPadLeft"), pressed("DPadRight"),
            pressed("LB"), pressed("RB"), pressed("LeftThumb"), pressed("RightThumb"),
            input.lx, input.ly, input.rx, input.ry, input.lt, input.rt
        )
    }

    private fun mapKey(code: Int): String? = when (code) {
        KeyEvent.KEYCODE_BUTTON_A -> "A"
        KeyEvent.KEYCODE_BUTTON_B -> "B"
        KeyEvent.KEYCODE_BUTTON_X -> "X"
        KeyEvent.KEYCODE_BUTTON_Y -> "Y"
        KeyEvent.KEYCODE_BUTTON_L1 -> "LB"
        KeyEvent.KEYCODE_BUTTON_R1 -> "RB"
        KeyEvent.KEYCODE_BUTTON_START -> "Menu"
        KeyEvent.KEYCODE_BUTTON_MODE -> "Nexus"
        KeyEvent.KEYCODE_BUTTON_SELECT -> "View"
        KeyEvent.KEYCODE_BUTTON_THUMBL -> "LeftThumb"
        KeyEvent.KEYCODE_BUTTON_THUMBR -> "RightThumb"
        KeyEvent.KEYCODE_DPAD_UP -> "DPadUp"
        KeyEvent.KEYCODE_DPAD_DOWN -> "DPadDown"
        KeyEvent.KEYCODE_DPAD_LEFT -> "DPadLeft"
        KeyEvent.KEYCODE_DPAD_RIGHT -> "DPadRight"
        else -> null
    }

    override fun onKeyDown(keyCode: Int, event: KeyEvent): Boolean {
        val key = mapKey(keyCode)
        if (key != null) { input.buttons.add(key); sendInputFrame(); return true }
        return super.onKeyDown(keyCode, event)
    }

    override fun onKeyUp(keyCode: Int, event: KeyEvent): Boolean {
        val key = mapKey(keyCode)
        if (key != null) { input.buttons.remove(key); sendInputFrame(); return true }
        return super.onKeyUp(keyCode, event)
    }

    override fun onGenericMotionEvent(event: MotionEvent): Boolean {
        if ((event.source and android.view.InputDevice.SOURCE_JOYSTICK) == android.view.InputDevice.SOURCE_JOYSTICK && event.action == MotionEvent.ACTION_MOVE) {
            input.lx = event.getAxisValue(MotionEvent.AXIS_X).coerceIn(-1f, 1f)
            input.ly = event.getAxisValue(MotionEvent.AXIS_Y).coerceIn(-1f, 1f)
            input.rx = event.getAxisValue(MotionEvent.AXIS_Z).coerceIn(-1f, 1f)
            input.ry = event.getAxisValue(MotionEvent.AXIS_RZ).coerceIn(-1f, 1f)
            input.lt = event.getAxisValue(MotionEvent.AXIS_LTRIGGER).coerceIn(0f, 1f)
            input.rt = event.getAxisValue(MotionEvent.AXIS_RTRIGGER).coerceIn(0f, 1f)
            sendInputFrame()
            return true
        }
        return super.onGenericMotionEvent(event)
    }

    override fun onWindowFocusChanged(hasFocus: Boolean) {
        super.onWindowFocusChanged(hasFocus)
        if (!hasFocus) { input.buttons.clear(); input.lx = 0f; input.ly = 0f; input.rx = 0f; input.ry = 0f; input.lt = 0f; input.rt = 0f; sendInputFrame() }
    }

    override fun onConfigurationChanged(newConfig: Configuration) {
        super.onConfigurationChanged(newConfig)
        val previousStatus = lastStatusMessage
        buildUi()
        setStatus(previousStatus.ifBlank { "واجهة Xbox جاهزة." })
        surfaceView.post {
            if (surfaceView.holder.surface.isValid) {
                isSurfaceReady = true
                nativeBridge?.bindSurface(surfaceView.holder.surface, surfaceView.width, surfaceView.height)
            }
        }
    }

    override fun surfaceCreated(holder: SurfaceHolder) {
        isSurfaceReady = true
        nativeBridge?.bindSurface(holder.surface, surfaceView.width, surfaceView.height)
        setStatus("سطح عرض الفيديو جاهز.")
    }

    override fun surfaceChanged(holder: SurfaceHolder, format: Int, width: Int, height: Int) {
        isSurfaceReady = true
        nativeBridge?.bindSurface(holder.surface, width, height)
    }

    override fun surfaceDestroyed(holder: SurfaceHolder) {
        if (holder !== surfaceView.holder) return
        isSurfaceReady = false
        if (sessionStarted) {
            sessionStarted = false
            try { nativeBridge?.stop() } catch (_: Exception) { }
        }
        nativeBridge?.releaseSurface()
    }

    override fun onDestroy() {
        handler.removeCallbacks(inputTicker)
        handler.removeCallbacks(statusTicker)
        try { nativeBridge?.stop() } catch (_: Exception) { }
        try { nativeBridge?.releaseSurface() } catch (_: Exception) { }
        try { nativeBridge?.release() } catch (_: Exception) { }
        nativeBridge = null
        super.onDestroy()
    }
}
