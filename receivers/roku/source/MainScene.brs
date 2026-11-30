sub init()
    m.status = m.top.findNode("status")
    m.player = m.top.findNode("player")
    m.player.observeField("state", "onPlayerState")

    m.setupActive = false
    m.restartWhenStopped = false

    m.task = CreateObject("roSGNode", "PairingTask")
    m.task.observeField("url", "onStreamUrl")
    m.task.observeField("error", "onPairingError")
    m.task.observeField("state", "onPairingTaskState")

    m.subtitleLabel = m.top.findNode("subtitle")
    m.subtitleTimer = m.top.findNode("subtitleTimer")

    m.subtitleTimer.observeField("fire", "onSubtitleTimeout")

    m.subtitleTask = CreateObject("roSGNode", "SubtitlePollTask")
    m.subtitleTask.observeField("subtitle", "onSubtitlePacket")
end sub

function startPairing()
    host = normalizePhoneHost(m.top.phoneHost)
    code = m.top.pairingCode

    if host = invalid or not isSixDigitCode(code) then
        if not m.setupActive then showConnectionSetup()
        return
    end if

    if host <> m.top.phoneHost then m.top.phoneHost = host

    if m.task.state = "run" then
        m.restartWhenStopped = true
        m.task.control = "STOP"
        m.status.text = "جارٍ إيقاف الاتصال السابق لتطبيق الإعدادات الجديدة..."
        return
    end if
    m.restartWhenStopped = false

    ' Stop any previous playback and subtitle polling before a new session.
    if m.player <> invalid then m.player.control = "stop"
    if m.subtitleTask <> invalid then m.subtitleTask.control = "STOP"
    if m.subtitleTimer <> invalid then m.subtitleTimer.control = "stop"
    if m.subtitleLabel <> invalid then m.subtitleLabel.text = ""

    ' Reset task outputs so a repeated URL/error can trigger field observers.
    m.task.url = ""
    m.task.error = ""

    m.status.text = "جارٍ طلب عنوان البث من الهاتف..."
    m.task.host = host
    m.task.code = code
    m.task.control = "RUN"
end function

sub onPairingTaskState()
    if m.restartWhenStopped and m.task.state <> "run" then
        m.restartWhenStopped = false
        startPairing()
    end if
end sub

sub onStreamUrl()
    url = rewriteSecureHlsUrl(m.task.url, m.top.phoneHost)
    if not isValidStreamUrl(url) then
        m.status.text = "رابط بث HLS غير صالح"
        return
    end if

    content = CreateObject("roSGNode", "ContentNode")
    content.url = url
    content.streamFormat = "hls"
    if Left(LCase(url), 8) = "https://"
        content.HttpCertificatesFile = "common:/certs/ca-bundle.crt"
    end if

    m.player.content = content
    m.player.control = "play"
    m.status.text = "تم استلام بث الفيديو"

    m.subtitleTask.host = m.top.phoneHost
    m.subtitleTask.code = m.top.pairingCode
    m.subtitleTask.control = "RUN"
end sub

sub onPairingError()
    if m.task.error <> invalid and m.task.error <> ""
        m.status.text = m.task.error
    end if
end sub

sub onPlayerState()
    if m.player = invalid then return

    state = m.player.state
    if state = "error"
        m.status.text = "حدث خطأ أثناء تشغيل الفيديو"
    else if state = "finished"
        m.status.text = "انتهى البث"
        if m.subtitleTimer <> invalid then m.subtitleTimer.control = "stop"
        if m.subtitleLabel <> invalid then m.subtitleLabel.text = ""
        if m.subtitleTask <> invalid then m.subtitleTask.control = "STOP"
    else if state = "playing"
        m.status.text = "البث يعمل"
    else if state = "buffering"
        m.status.text = "جارٍ تحميل البث..."
    end if
end sub


sub onSubtitlePacket()
    raw = m.subtitleTask.subtitle
    if raw = invalid or raw = "" then return

    parsed = ParseJson(raw)
    if parsed = invalid then return

    if parsed.clear = true
        m.subtitleTimer.control = "stop"
        m.subtitleLabel.text = ""
        return
    end if

    if parsed.translation = invalid then return

    translated = parsed.translation.ToStr()
    if translated = "" then return

    m.subtitleLabel.text = translated
    m.subtitleTimer.control = "stop"
    m.subtitleTimer.control = "start"
end sub

sub onSubtitleTimeout()
    m.subtitleLabel.text = ""
end sub

sub showConnectionSetup()
    if m.setupActive then return
    m.setupActive = true
    m.status.text = "أدخل عنوان الهاتف ورمز الاقتران. اضغط Options لاحقًا لتغيير الإعدادات."
    showPhoneHostDialog()
end sub

sub showPhoneHostDialog()
    m.hostDialog = CreateObject("roSGNode", "StandardKeyboardDialog")
    if m.hostDialog = invalid then
        m.setupActive = false
        m.status.text = "تعذر فتح لوحة إدخال عنوان الهاتف."
        return
    end if

    m.hostDialog.title = "عنوان هاتف PS Link"
    m.hostDialog.message = ["أدخل IP الهاتف مثل 192.168.1.20، أو رابط WSS موثوقًا. يمكن إدخال رابط الهاتف /tv كاملًا أيضًا."]
    m.hostDialog.keyboardDomain = "generic"
    m.hostDialog.text = m.top.phoneHost
    m.hostDialog.buttons = ["متابعة", "إلغاء"]
    m.hostDialog.observeFieldScoped("buttonSelected", "onPhoneHostDialogSelected")
    m.top.dialog = m.hostDialog
end sub

sub onPhoneHostDialogSelected()
    if m.hostDialog = invalid then return
    if m.hostDialog.buttonSelected <> 0 then
        m.setupActive = false
        m.status.text = "أُلغي الإعداد. اضغط Options لإعادة المحاولة."
        return
    end if

    host = normalizePhoneHost(m.hostDialog.text)
    if host = invalid then
        m.setupActive = false
        m.status.text = "عنوان الهاتف غير صالح. استخدم IP مثل 192.168.1.20 أو wss://host موثوقًا، ثم اضغط Options."
        return
    end if

    m.pendingPhoneHost = host
    showPairingCodeDialog()
end sub

sub showPairingCodeDialog()
    m.codeDialog = CreateObject("roSGNode", "StandardKeyboardDialog")
    if m.codeDialog = invalid then
        m.setupActive = false
        m.status.text = "تعذر فتح لوحة إدخال رمز الاقتران."
        return
    end if

    m.codeDialog.title = "رمز اقتران PS Link"
    m.codeDialog.message = ["أدخل الرمز المكوّن من ستة أرقام الظاهر على الهاتف."]
    m.codeDialog.keyboardDomain = "numeric"
    m.codeDialog.text = m.top.pairingCode
    m.codeDialog.buttons = ["حفظ والاتصال", "إلغاء"]
    m.codeDialog.observeFieldScoped("buttonSelected", "onPairingCodeDialogSelected")
    m.top.dialog = m.codeDialog
end sub

sub onPairingCodeDialogSelected()
    if m.codeDialog = invalid then return
    if m.codeDialog.buttonSelected <> 0 then
        m.setupActive = false
        m.status.text = "أُلغي الإعداد. اضغط Options لإعادة المحاولة."
        return
    end if

    code = m.codeDialog.text
    if not isSixDigitCode(code) then
        m.setupActive = false
        m.status.text = "رمز الاقتران يجب أن يتكون من ستة أرقام إنجليزية. اضغط Options لإعادة المحاولة."
        return
    end if

    settings = CreateObject("roRegistrySection", "PSLinkSettings")
    if settings = invalid then
        m.setupActive = false
        m.status.text = "تعذر إنشاء مساحة حفظ إعدادات Roku."
        return
    end if

    hostWriteOk = settings.Write("phoneHost", m.pendingPhoneHost)
    codeWriteOk = settings.Write("pairingCode", code)
    flushOk = settings.Flush()
    if not hostWriteOk or not codeWriteOk or not flushOk then
        m.setupActive = false
        m.status.text = "تعذر حفظ الإعدادات على جهاز Roku. تحقق من مساحة التخزين ثم أعد المحاولة."
        return
    end if

    m.top.phoneHost = m.pendingPhoneHost
    m.top.pairingCode = code
    m.setupActive = false
    m.status.text = "حُفظت الإعدادات على جهاز Roku. جارٍ الاتصال..."
    startPairing()
end sub

function normalizePhoneHost(input as Dynamic) as Dynamic
    if input = invalid then return invalid
    value = Trim(input.ToStr())
    if value = "" or Len(value) > 512 then return invalid

    ' Accept the phone's displayed local URL and convert it to the host used
    ' by the Roku receiver protocol (which appends port 8765 itself).
    if Left(LCase(value), 7) = "http://" then
        remainder = Mid(value, 8)
        pathStart = Instr(1, remainder, "/")
        if pathStart > 0 then
            path = Mid(remainder, pathStart)
            if path <> "/tv" and path <> "/" then return invalid
            authority = Left(remainder, pathStart - 1)
        else
            authority = remainder
        end if
        if Right(authority, 5) = ":8765" then
            authority = Left(authority, Len(authority) - 5)
        end if
        value = authority
    end if

    if Left(LCase(value), 6) = "wss://" then
        authority = secureProxyAuthority(value)
        if authority = invalid then return invalid
        return "wss://" + authority
    end if

    if Len(value) > 253 then return invalid
    if Instr(1, value, "://") > 0 or Instr(1, value, "/") > 0 or Instr(1, value, "?") > 0 or Instr(1, value, "#") > 0 or Instr(1, value, "@") > 0 or Instr(1, value, ":") > 0 then return invalid
    if Left(value, 1) = "." or Right(value, 1) = "." or Left(value, 1) = "-" or Right(value, 1) = "-" or Instr(1, value, "..") > 0 then return invalid

    allowed = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789.-"
    for i = 1 to Len(value)
        if Instr(1, allowed, Mid(value, i, 1)) = 0 then return invalid
    end for
    return value
end function

function onKeyEvent(key as String, press as Boolean) as Boolean
    if not press then return false

    if key = "Options" or key = "options" then
        showConnectionSetup()
        return true
    end if

    if key = "Back" or key = "back" then
        if m.task <> invalid then
            m.task.control = "STOP"
        end if
        if m.player <> invalid then
            m.player.control = "stop"
        end if
        if m.subtitleTask <> invalid then
            m.subtitleTask.control = "STOP"
        end if
        if m.subtitleTimer <> invalid then
            m.subtitleTimer.control = "stop"
        end if
        m.subtitleLabel.text = ""
        m.status.text = "تم إيقاف العرض"
        return true
    end if

    return false
end function

function rewriteSecureHlsUrl(url as Dynamic, phoneHost as Dynamic) as Dynamic
    authority = secureProxyAuthority(phoneHost)
    if authority = invalid then return url
    if url = invalid or Len(url) > 2048 then return invalid
    if Left(LCase(url), 7) <> "http://" then return invalid

    remainder = Mid(url, 8)
    pathStart = Instr(1, remainder, "/")
    if pathStart < 2 then return invalid
    path = Mid(remainder, pathStart)
    if Left(LCase(path), 5) <> "/hls/" then return invalid
    if Right(LCase(path), 10) <> "index.m3u8" then return invalid
    if Instr(1, path, "?") > 0 or Instr(1, path, "#") > 0 then return invalid

    return "https://" + authority + path
end function

function secureProxyAuthority(endpoint as Dynamic) as Dynamic
    if endpoint = invalid then return invalid
    value = endpoint.ToStr()
    if Right(value, 1) = "/" then value = Left(value, Len(value) - 1)
    if Left(LCase(value), 6) <> "wss://" then return invalid

    authority = Mid(value, 7)
    if authority = "" then return invalid
    if Instr(1, authority, "/") > 0 or Instr(1, authority, "?") > 0 or Instr(1, authority, "#") > 0 or Instr(1, authority, "@") > 0 or Instr(1, authority, " ") > 0 or Instr(1, authority, Chr(9)) > 0 then return invalid
    return authority
end function

' PSLINK_ROKU_SCENE_VALIDATION_V1
function isSixDigitCode(code as Dynamic) as Boolean
    if code = invalid then return false
    if Len(code) <> 6 then return false

    for i = 1 to 6
        if Instr(1, "0123456789", Mid(code, i, 1)) = 0 then
            return false
        end if
    end for

    return true
end function

function isValidStreamUrl(url as Dynamic) as Boolean
    if url = invalid or Len(url) < 20 or Len(url) > 2048 then return false

    lowerUrl = LCase(url)
    if Instr(1, url, " ") > 0 or Instr(1, url, Chr(9)) > 0 then return false
    if Instr(1, url, "@") > 0 or Instr(1, url, "?") > 0 or Instr(1, url, "#") > 0 then return false

    schemeLength = 0
    if Left(lowerUrl, 8) = "https://" then
        schemeLength = 8
    else if Left(lowerUrl, 7) = "http://" then
        schemeLength = 7
    else
        return false
    end if

    remainder = Mid(url, schemeLength + 1)
    pathStart = Instr(1, remainder, "/")
    if pathStart < 2 then return false
    authority = Left(remainder, pathStart - 1)
    if authority = "" then return false

    path = Mid(remainder, pathStart)
    lowerPath = LCase(path)
    if Left(lowerPath, 5) <> "/hls/" then return false
    if Right(lowerPath, 10) <> "index.m3u8" then return false
    return true
end function
