# PS Link Xbox Edge receiver

This is a browser receiver prototype for Microsoft Edge on Xbox.
It is NOT a native Xbox application or a Microsoft Store package.

Requirements:
- A reachable PS Link phone on the same local network.
- The phone receiver server running on TCP port 8765.
- A valid six-digit pairing code.
- A browser environment that permits the WebSocket connection.

Important:
- The current phone endpoint uses plain ws:// and http://.
- A page hosted over HTTPS may block these insecure connections.
- Production hosting requires a trusted HTTPS/WSS reverse proxy.
- HLS carries H.264 and may carry AAC if Android Playback Capture is allowed
  by the source app; real PS5 game audio and Xbox audio playback are not
  established by this prototype.
- Physical Xbox Edge testing is required.

<!-- PSLINK_XBOX_EDGE_DOCS_V1 -->
# PS Link Xbox Edge receiver

## Scope

This is a browser-based receiver intended to run in Microsoft Edge on Xbox.
It is not a native Xbox application and has not been verified on physical
Xbox hardware by the automated tests in this repository.

## Connection requirements

The phone receiver uses port `8765` and exposes:

- WebSocket protocol endpoint: `/subtitle`
- HLS media endpoint: `/hls/*`

When the receiver page is served over HTTPS, its WebSocket connection must
use WSS. The browser must trust the TLS certificate presented by the host.

For a secure deployment, configure a reverse proxy to forward both
`/subtitle` (including WebSocket upgrades) and `/hls/*` to the phone
receiver on port `8765`.

Example templates are in `deploy/`:

- `deploy/Caddyfile.example`
- `deploy/env.example`

These are templates only. They do not configure DNS, certificates,
firewall rules, or a deployed server.

## Media limitations

The current HLS path carries H.264 and can optionally mux AAC from Android
Playback Capture. This does not establish captured PS5 game audio, Xbox Edge
audio playback, or verified audio/video synchronization.

## Testing

Run the simulated receiver tests from the repository root:

```bash
node receivers/xbox-edge/tests/receiver.test.js
```

These tests exercise source-level behavior with simulated inputs. They do
not prove network deployment, browser compatibility, or physical Xbox
operation.

## Device validation still required

- Verify that Xbox Edge trusts the deployment certificate.
- Pair with the phone receiver on the same intended network path.
- Verify live WebSocket connection and subtitle delivery.
- Verify HLS playback through the reverse proxy.
- Test reconnect behavior and a sustained session.
- Record device model, browser version, network conditions and test results.
<!-- /PSLINK_XBOX_EDGE_DOCS_V1 -->

<!-- PSLINK_UNIFIED_BROWSER_RECEIVER_V1 -->
## Recommended browser-first path

For normal end-user use on Xbox Edge, first try the single receiver hosted by
PS Mobile: `http://<PHONE-IP>:8765/tv`. Start screen streaming on the phone, keep both
devices on the same trusted local network, open this URL in the device browser, and
enter the phone's six-digit pairing code. No PS-Link TV package is required when the
browser passes the HLS/WebSocket capability check.

This directory's platform-specific implementation is retained as an optional native /
development fallback. It is not required for the shared browser path and must not be
removed until physical-device acceptance proves the shared path covers its media,
remote-control and long-session requirements.
