# PS Link browser TV receiver

This directory contains the browser receiver UI, PS Link v2 WebSocket client,
HLS.js 1.5.13 media adapter, and TV-browser controls.

## Samsung TV end-user path

The PS Link Android phone app bundles these files as generated Android assets
and serves them locally at `http://<phone-ip>:8765/tv` while screen streaming
is active. The page uses the same phone origin for its WebSocket and HLS media
requests. This avoids HTTPS mixed-content restrictions and removes the need
for public hosting, a TLS reverse proxy, WGT installation, or a Samsung
certificate on the user's TV.

Phone and TV must be on the same trusted local network. The phone's six-digit
pairing code is still required. The phone server's port 8765 must not be
exposed to the public Internet.

## Implementation

- `app.js`: pairing UI, connection lifecycle, subtitles and spatial captions.
- `pslink-client.js`: PS Link v2 WebSocket handshake, heartbeat, pairing and
  stream URL validation.
- `media-player.js`: HTML5 video playback with native-HLS and HLS.js paths.
- `vendor/hls.min.js`: bundled HLS.js 1.5.13.
- `../shared/pslink-spatial-captions.js`: spatial caption rendering.
- `../shared/tv-remote.js`: directional/Enter remote navigation; `app.js` also handles the VIDAA Back/Return key.

## Limitations and validation

The web receiver uses browser HTML5 video; it does not access Samsung Tizen
native APIs such as AVPlay. HLS playback depends on the model's browser media
capabilities. Automated tests and a successful WebSocket pairing do not prove
video/audio playback on a physical Samsung TV. Test the exact TV model and
firmware before advertising it as fully supported.

The standalone receiver source tests can be run from the repository root:

```bash
node receivers/web/tests/protocol.test.js
node receivers/web/tests/receiver.test.js
node receivers/web/tests/hls-integration.test.js
node receivers/web/tests/local-hosted-contract.test.js
```

<!-- PSLINK_UNIFIED_BROWSER_RECEIVER_V1 -->
## Unified browser-first TV path

The canonical end-user receiver is this directory and is hosted by PS Mobile at:

`http://<PHONE-IP>:8765/tv`

Use this same phone-hosted URL from Samsung Internet, the LG TV browser, Fire TV Silk,
Microsoft Edge on Xbox, a compatible browser installed on Android TV / Google TV, or the VIDAA browser/Hosted Web App on supported Hisense VIDAA TVs.
The TV and phone must be on the same trusted local network. Start screen streaming in
PS Mobile first, then open the URL and enter the six-digit pairing code shown by the phone.
The phone page auto-detects its local host, so the TV user does not need to type the phone IP.

`receiver-capabilities.js` reports the browser family and a preliminary WebSocket/HLS
capability check. The check is advisory, not a model certification. `media-player.js`
selects native HLS when the browser advertises it and otherwise attempts the bundled HLS.js
path when Media Source Extensions are supported. Codec support, audio, synchronization,
remote navigation and sustained playback still require testing on the exact device/firmware.

Roku remains a separate SceneGraph/BrightScript receiver because Roku devices do not expose
a general-purpose web browser. Existing Tizen AVPlay, webOS and Android TV native targets are
kept as optional compatibility/fallback implementations; this update does not delete them
or claim that browser playback has passed physical-device validation.
