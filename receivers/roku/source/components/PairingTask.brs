sub init()
    m.top.functionName = "run"
end sub

sub run()
    host = m.top.host
    code = m.top.code

    if host = invalid or code = invalid then
        m.top.error = "بيانات الهاتف أو رمز الاقتران غير موجودة"
        return
    end if

    if host = "" or not isSixDigitCode(code) then
        m.top.error = "تحقق من عنوان IP ورمز الاقتران"
        return
    end if

    secure = Left(LCase(host), 6) = "wss://"
    wsUrl = ""
    if secure then
        authority = secureProxyAuthority(host)
        if authority = invalid then
            m.top.error = "عنوان WSS يجب أن يكون أصلًا موثوقًا بلا مسار إضافي"
            return
        end if
        wsUrl = "wss://" + authority + "/subtitle"
    else
        if Instr(1, host, "://") > 0 or Instr(1, host, "/") > 0 or Instr(1, host, "?") > 0 or Instr(1, host, "#") > 0 then
            m.top.error = "أدخل مضيف LAN أو عنوان WSS موثوقًا"
            return
        end if
        wsUrl = "ws://" + host + ":8765/subtitle"
    end if

    retryCount = 0
    maxRetries = 5
    backoffMs = 3000

    while m.top.state = "run" and retryCount < maxRetries
        ws = CreateObject("roWebSocket")
        msgPort = CreateObject("roMessagePort")
        ws.SetMessagePort(msgPort)

        if secure then
            if not ws.SetCertificatesFile("common:/certs/ca-bundle.crt") then
                m.top.error = "تعذر تهيئة مخزن شهادات TLS في Roku"
                return
            end if
        end if

        if not ws.SetUrl(wsUrl) then
            m.top.error = "عنوان WebSocket للهاتف غير صالح"
            return
        end if

        if not ws.Open(10000) then
            ws.Close()
            retryCount = retryCount + 1
            if retryCount < maxRetries
                sleep(backoffMs)
                backoffMs = backoffMs * 2
                if backoffMs > 12000 then backoffMs = 12000
            end if
            continue
        end if

        deviceInfo = CreateObject("roDeviceInfo")
        receiverSessionId = "roku-" + deviceInfo.GetChannelClientId() + "-" + StrI(Rnd(2147483647), 10)
        authMsg = FormatJson({
            v: 2,
            kind: "auth",
            code: code,
            client: "PS Link Roku",
            sessionId: receiverSessionId
        })
        ws.Send(authMsg)

        responseStart = roTimespan()
        responseStart.mark()
        gotReady = false
        while m.top.state = "run" and responseStart.TotalSeconds() < 10
            msg = wait(200, msgPort)
            if type(msg) = "roWebSocketEvent"
                eventType = msg.GetType()
                if eventType = 5
                    info = msg.GetInfo()
                    if info <> invalid and info.Text <> invalid
                        response = ParseJson(info.Text)
                        if response <> invalid and response.v = 2
                            if response.kind = "ready"
                                if response.sessionId <> invalid and response.sessionId = receiverSessionId
                                    gotReady = true
                                end if
                            else if response.kind = "stream_url" and gotReady
                                if response.sessionId <> invalid and response.sessionId = receiverSessionId
                                    url = response.url
                                    if isValidStreamUrl(url)
                                        m.top.url = url
                                        ws.Close()
                                        return
                                    end if
                                    m.top.error = "الهاتف أعاد رابط بث غير صالح"
                                    ws.Close()
                                    return
                                end if
                            else if response.kind = "error"
                                m.top.error = response.message
                                ws.Close()
                                return
                            end if
                        end if
                    end if
                else if eventType = 2 or eventType = 3
                    exit while
                end if
            end if
        end while

        ws.Close()
        retryCount = retryCount + 1
        if retryCount < maxRetries and m.top.state = "run"
            sleep(backoffMs)
            backoffMs = backoffMs * 2
            if backoffMs > 12000 then backoffMs = 12000
        end if
    end while

    if m.top.state = "run" and m.top.error = invalid
        m.top.error = "تعذر الحصول على رابط بث HLS من الهاتف"
    end if
end sub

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

function isSixDigitCode(code as Dynamic) as Boolean
    if code = invalid or Len(code) <> 6 then return false

    for i = 1 to 6
        if Instr(1, "0123456789", Mid(code, i, 1)) = 0 then return false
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
