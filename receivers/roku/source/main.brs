sub Main()
    configText = ReadAsciiFile("pkg:/source/receiver-config.json")
    config = ParseJson(configText)

    phoneHost = ""
    pairingCode = ""
    if config <> invalid then
        if config.phoneHost <> invalid then phoneHost = config.phoneHost.ToStr()
        if config.pairingCode <> invalid then pairingCode = config.pairingCode.ToStr()
    end if

    ' Registry values are per-channel encrypted persistent settings on Roku.
    settings = CreateObject("roRegistrySection", "PSLinkSettings")
    if settings <> invalid then
        if settings.Exists("phoneHost") then phoneHost = settings.Read("phoneHost")
        if settings.Exists("pairingCode") then pairingCode = settings.Read("pairingCode")
    end if

    screen = CreateObject("roSGScreen")
    port = CreateObject("roMessagePort")
    screen.SetMessagePort(port)

    scene = screen.CreateScene("MainScene")
    if scene = invalid then
        print "PS Link: failed to create MainScene"
        return
    end if

    scene.phoneHost = phoneHost
    scene.pairingCode = pairingCode
    screen.Show()
    scene.callFunc("startPairing")

    while true
        msg = Wait(0, port)
        if msg <> invalid
            if Type(msg) = "roSGScreenEvent"
                if msg.IsScreenClosed() then return
            end if
        end if
    end while
end sub
