// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile

import android.content.Intent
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
        val root = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            layoutDirection = View.LAYOUT_DIRECTION_LTR
            setPadding(dp(10), dp(8), dp(10), dp(8))
            setBackgroundColor(dark)
        }
        val title = TextView(this).apply {
            text = "PS Mobile  •  Xbox Remote Play"
            textSize = 19f
            typeface = Typeface.DEFAULT_BOLD
            setTextColor(white)
            gravity = Gravity.CENTER
            setPadding(0, dp(4), 0, dp(8))
        }
        root.addView(title, LinearLayout.LayoutParams(-1, -2))

        val actions = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        addAction(actions, "Microsoft Login") { beginMicrosoftLogin() }
        addAction(actions, "Discover Xbox") { discoverConsoles() }
        addAction(actions, "Connect") { startRemotePlay() }
        addAction(actions, "Stop") { stopRemotePlay() }
        root.addView(actions, LinearLayout.LayoutParams(-1, dp(48)))

        consoleSpinner = Spinner(this).apply {
            adapter = ArrayAdapter(this@XboxRemotePlayActivity, android.R.layout.simple_spinner_dropdown_item, listOf("No Xbox discovered"))
            setBackgroundColor(panel)
        }
        root.addView(consoleSpinner, LinearLayout.LayoutParams(-1, dp(46)).apply { topMargin = dp(5) })

        status = TextView(this).apply {
            text = "Preparing Xbox Remote Play…"
            textSize = 13f
            setTextColor(muted)
            gravity = Gravity.CENTER
            setPadding(dp(6), dp(5), dp(6), dp(5))
        }
        root.addView(status, LinearLayout.LayoutParams(-1, -2))

        surfaceView = SurfaceView(this).apply {
            holder.addCallback(this@XboxRemotePlayActivity)
            setBackgroundColor(Color.BLACK)
            keepScreenOn = true
            isFocusable = true
            isFocusableInTouchMode = true
        }
        root.addView(surfaceView, LinearLayout.LayoutParams(-1, 0, 1f).apply {
            topMargin = dp(4); bottomMargin = dp(4)
        })

        val controlPanel = LinearLayout(this).apply {
            orientation = LinearLayout.VERTICAL
            setBackgroundColor(panel)
            setPadding(dp(6), dp(4), dp(6), dp(4))
        }
        val topButtons = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER }
        listOf("View", "Menu", "Nexus", "LB", "RB", "L3", "R3").forEach { name ->
            addTouchButton(topButtons, name, if (name == "L3") "LeftThumb" else if (name == "R3") "RightThumb" else name)
        }
        addTriggerButton(topButtons, "LT", true)
        addTriggerButton(topButtons, "RT", false)
        controlPanel.addView(topButtons, LinearLayout.LayoutParams(-1, dp(42)))

        val mainControls = LinearLayout(this).apply { orientation = LinearLayout.HORIZONTAL; gravity = Gravity.CENTER_VERTICAL }
        val dpad = GridLayout(this).apply { rowCount = 3; columnCount = 3; alignmentMode = GridLayout.ALIGN_BOUNDS }
        addDpadCell(dpad, "", 0, 0)
        addDpadCell(dpad, "↑", 0, 1, "DPadUp")
        addDpadCell(dpad, "", 0, 2)
        addDpadCell(dpad, "←", 1, 0, "DPadLeft")
        addDpadCell(dpad, "•", 1, 1)
        addDpadCell(dpad, "→", 1, 2, "DPadRight")
        addDpadCell(dpad, "", 2, 0)
        addDpadCell(dpad, "↓", 2, 1, "DPadDown")
        addDpadCell(dpad, "", 2, 2)
        mainControls.addView(dpad, LinearLayout.LayoutParams(dp(150), dp(132)))

        val abxy = GridLayout(this).apply { rowCount = 3; columnCount = 3; alignmentMode = GridLayout.ALIGN_BOUNDS }
        addDpadCell(abxy, "Y", 0, 1, "Y")
        addDpadCell(abxy, "X", 1, 0, "X")
        addDpadCell(abxy, "B", 1, 2, "B")
        addDpadCell(abxy, "A", 2, 1, "A")
        mainControls.addView(abxy, LinearLayout.LayoutParams(dp(142), dp(132)))
        mainControls.addView(AnalogStick(this, true), LinearLayout.LayoutParams(dp(94), dp(118)))
        mainControls.addView(AnalogStick(this, false), LinearLayout.LayoutParams(dp(94), dp(118)))
        controlPanel.addView(mainControls, LinearLayout.LayoutParams(-1, dp(136)))
        root.addView(controlPanel, LinearLayout.LayoutParams(-1, dp(190)))

        setContentView(root)
    }

    private fun addAction(parent: LinearLayout, label: String, action: () -> Unit) {
        val button = Button(this).apply {
            text = label
            isAllCaps = false
            textSize = 10f
            setTextColor(white)
            setPadding(dp(3), 0, dp(3), 0)
            setOnClickListener { action() }
        }
        parent.addView(button, LinearLayout.LayoutParams(0, -1, 1f).apply { marginStart = dp(2); marginEnd = dp(2) })
    }

    private fun addTouchButton(parent: LinearLayout, label: String, key: String) {
        val button = Button(this).apply {
            text = label
            isAllCaps = false
            textSize = 10f
            setTextColor(white)
            setPadding(dp(2), 0, dp(2), 0)
            setOnTouchListener { _, event ->
                when (event.actionMasked) {
                    MotionEvent.ACTION_DOWN -> { input.buttons.add(key); true }
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { input.buttons.remove(key); true }
                    else -> true
                }
            }
        }
        parent.addView(button, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginStart = dp(2); marginEnd = dp(2) })
    }

    private fun addTriggerButton(parent: LinearLayout, label: String, left: Boolean) {
        val button = Button(this).apply {
            text = label
            isAllCaps = false
            textSize = 10f
            setTextColor(white)
            setPadding(dp(2), 0, dp(2), 0)
            setOnTouchListener { _, event ->
                val value = if (event.actionMasked == MotionEvent.ACTION_DOWN) 1f else 0f
                if (event.actionMasked == MotionEvent.ACTION_DOWN || event.actionMasked == MotionEvent.ACTION_UP || event.actionMasked == MotionEvent.ACTION_CANCEL) {
                    if (left) input.lt = value else input.rt = value
                }
                true
            }
        }
        parent.addView(button, LinearLayout.LayoutParams(0, dp(40), 1f).apply { marginStart = dp(2); marginEnd = dp(2) })
    }

    private fun addDpadCell(grid: GridLayout, label: String, row: Int, col: Int, key: String? = null) {
        val button = Button(this).apply {
            text = label
            isAllCaps = false
            textSize = 13f
            setTextColor(white)
            setPadding(0, 0, 0, 0)
            if (key != null) setOnTouchListener { _, event ->
                when (event.actionMasked) {
                    MotionEvent.ACTION_DOWN -> { input.buttons.add(key); true }
                    MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> { input.buttons.remove(key); true }
                    else -> true
                }
            }
        }
        val params = GridLayout.LayoutParams(GridLayout.spec(row), GridLayout.spec(col)).apply {
            width = dp(44); height = dp(40); setMargins(dp(1), dp(1), dp(1), dp(1))
        }
        grid.addView(button, params)
    }

    private inner class AnalogStick(context: android.content.Context, private val left: Boolean) : View(context) {
        private val paint = Paint(Paint.ANTI_ALIAS_FLAG)
        private var x = 0f
        private var y = 0f
        override fun onDraw(canvas: Canvas) {
            super.onDraw(canvas)
            val cx = width / 2f; val cy = height / 2f
            val radius = minOf(width, height) * 0.39f
            paint.style = Paint.Style.STROKE; paint.strokeWidth = dp(2).toFloat(); paint.color = 0xff8295ad.toInt()
            canvas.drawCircle(cx, cy, radius, paint)
            paint.style = Paint.Style.FILL; paint.color = 0xff2b79d6.toInt()
            canvas.drawCircle(cx + x * radius, cy + y * radius, radius * 0.30f, paint)
        }
        override fun onTouchEvent(event: MotionEvent): Boolean {
            val cx = width / 2f; val cy = height / 2f
            val radius = minOf(width, height) * 0.39f
            when (event.actionMasked) {
                MotionEvent.ACTION_DOWN, MotionEvent.ACTION_MOVE -> {
                    x = ((event.x - cx) / radius).coerceIn(-1f, 1f)
                    y = ((event.y - cy) / radius).coerceIn(-1f, 1f)
                    updateAxes(); invalidate(); return true
                }
                MotionEvent.ACTION_UP, MotionEvent.ACTION_CANCEL -> {
                    x = 0f; y = 0f; updateAxes(); invalidate(); return true
                }
            }
            return true
        }
        private fun updateAxes() {
            if (left) { input.lx = x; input.ly = y } else { input.rx = x; input.ry = y }
        }
    }

    private fun setStatus(message: String) {
        if (!::status.isInitialized) return
        runOnUiThread { status.text = message }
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
