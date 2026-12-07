#!/usr/bin/env python3
from pathlib import Path

root = Path(__file__).resolve().parents[3]
pair = (root / "receivers/roku/source/components/PairingTask.brs").read_text()
poll = (root / "receivers/roku/source/components/SubtitlePollTask.brs").read_text()
scene = (root / "receivers/roku/source/MainScene.brs").read_text()

# WSS pairing and trusted Roku CA bundle.
assert 'secure = Left(LCase(host), 6) = "wss://"' in pair
assert 'wsUrl = "wss://" + authority + "/subtitle"' in pair
assert 'ws.SetCertificatesFile("common:/certs/ca-bundle.crt")' in pair
assert 'ws.SetUrl(wsUrl)' in pair
assert 'wsUrl = "ws://" + host + ":8765/subtitle"' in pair
assert 'ws.SetUrl("ws://" + host + ":8765/subtitle")' not in pair
assert 'ws.Open(10000)' in pair and 'ws.Send(authMsg)' in pair

# HTTPS subtitle polling, certificate setup, and legacy HTTP mode.
assert 'requestUrl = "https://" + authority + "/receiver/roku/subtitle"' in poll
assert 'transfer.SetCertificatesFile("common:/certs/ca-bundle.crt")' in poll
assert 'requestUrl = "http://" + host + ":8765/receiver/roku/subtitle"' in poll
assert 'transfer.SetUrl(requestUrl)' in poll
assert 'secureProxyAuthority(host)' in poll
assert "latestSequence = parsed.latestSequence" in poll
assert "oldestSequence = parsed.oldestSequence" in poll
assert "latestSequence < cursor" in poll
assert "cursor = oldestSequence - 1" in poll
assert "cursor = latestSequence" in poll

# HLS authority rewriting must preserve only a validated /hls/.../index.m3u8 path.
assert 'rewriteSecureHlsUrl(m.task.url, m.top.phoneHost)' in scene
assert 'content.HttpCertificatesFile = "common:/certs/ca-bundle.crt"' in scene
assert 'return "https://" + authority + path' in scene
assert 'Left(LCase(path), 5) <> "/hls/"' in scene
assert 'Right(LCase(path), 10) <> "index.m3u8"' in scene
assert 'Instr(1, path, "?") > 0 or Instr(1, path, "#") > 0' in scene
assert 'content.streamFormat = "hls"' in scene
assert 'm.subtitleTask.control = "RUN"' in scene
assert 'if parsed.clear = true' in scene

# All proxy config parsers reject path/query/fragment/user-info.
for source in (pair, poll, scene):
    assert 'Instr(1, authority, "?") > 0' in source
    assert 'Instr(1, authority, "@") > 0' in source


# Scene playback lifecycle and fresh pairing-session cleanup.
assert 'm.player.observeField("state", "onPlayerState")' in scene
assert 'sub onPlayerState()' in scene
assert 'state = "error"' in scene
assert 'state = "finished"' in scene
assert 'state = "playing"' in scene
assert 'state = "buffering"' in scene
assert 'm.subtitleTask.control = "STOP"' in scene
assert 'm.task.url = ""' in scene
assert 'm.task.error = ""' in scene


# Task.control is write-only; task execution must be inspected through state.
assert 'if m.task.state = "run" then' in scene
assert 'm.restartWhenStopped = true' in scene
assert 'if m.task.control = "RUN" then return' not in scene

assert pair.count('m.top.state = "run"') == 4
assert 'm.top.control = "RUN" and' not in pair
assert 'm.top.control = "RUN"' not in pair

assert 'while m.top.state = "run"' in poll
assert 'while m.top.control = "RUN"' not in poll

# Keep control writes as the actual start/stop commands.
assert 'm.task.control = "RUN"' in scene
assert 'm.task.control = "STOP"' in scene
assert 'm.subtitleTask.control = "RUN"' in scene
assert 'm.subtitleTask.control = "STOP"' in scene


# Back navigation must stop the subtitle timer as well as polling and playback.
back_start = scene.index("function onKeyEvent")
back_end = scene.index("end function", back_start)
back_handler = scene[back_start:back_end]
assert 'm.subtitleTask.control = "STOP"' in back_handler
assert 'm.subtitleTimer.control = "stop"' in back_handler
assert 'm.player.control = "stop"' in back_handler

print("PASS: Roku secure-proxy and legacy-LAN source-contract checks.")

# Runtime pairing setup must not depend on editing a packaged JSON file.
main_source = (root / "receivers/roku/source/main.brs").read_text()
assert 'roRegistrySection", "PSLinkSettings"' in main_source
assert 'scene.callFunc("startPairing")' in main_source
for marker in (
    'if config.phoneHost <> invalid then phoneHost = config.phoneHost.ToStr()',
    'if config.pairingCode <> invalid then pairingCode = config.pairingCode.ToStr()',
    'if settings.Exists("phoneHost") then phoneHost = settings.Read("phoneHost")',
    'if settings.Exists("pairingCode") then pairingCode = settings.Read("pairingCode")',
    'scene.phoneHost = phoneHost',
    'scene.pairingCode = pairingCode',
):
    assert marker in main_source, f"Roku main pairing data flow missing: {marker}"

scene = (root / "receivers/roku/source/MainScene.brs").read_text()
assert "function startPairing()" in scene
assert "sub startPairing()" not in scene

validator = (root / "scripts/validate_roku_package.py").read_text()
assert 'scene.phoneHost = phoneHost' in validator
assert 'scene.pairingCode = pairingCode' in validator
assert 'scene.phoneHost = config.phoneHost' not in validator
assert 'scene.callFunc("startPairing")' in validator
assert '<function name="startPairing" />' in validator
assert 'm.task.host = host' in validator
assert 'm.task.code = code' in validator
assert 'function startPairing()' in validator
assert 'sub startPairing()' not in validator
assert 'm.top.observeField("phoneHost", "startPairing")' not in validator
assert '<function name="startPairing" />' in (root / "receivers/roku/source/MainScene.xml").read_text()
assert 'StandardKeyboardDialog' in scene
assert 'keyboardDomain = "numeric"' in scene
assert 'hostWriteOk = settings.Write("phoneHost", m.pendingPhoneHost)' in scene
assert 'codeWriteOk = settings.Write("pairingCode", code)' in scene
assert 'if not hostWriteOk or not codeWriteOk or not flushOk then' in scene
assert 'settings.Flush()' in scene
assert 'function normalizePhoneHost(input as Dynamic)' in scene
assert 'if key = "Options" or key = "options" then' in scene
assert 'm.task.observeField("state", "onPairingTaskState")' in scene

# Both task and scene reject non-HLS paths, query strings and fragments.
for source in (pair, scene):
    assert 'Left(lowerPath, 5) <> "/hls/"' in source
    assert 'Right(lowerPath, 10) <> "index.m3u8"' in source
    assert 'Instr(1, url, "?") > 0' in source
    assert 'Instr(1, url, "#") > 0' in source

print("PASS: Roku runtime setup, persistent pairing and strict HLS source contracts.")
