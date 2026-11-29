/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";
const assert = require("node:assert/strict");
const Capabilities = require("../receiver-capabilities.js");

function environment(userAgent, canPlay, webSocket, hlsSupported, location) {
  function FakeWebSocket() {}
  function FakeHls() {}
  FakeHls.isSupported = function () { return hlsSupported; };
  return Capabilities.detect({
    document: { createElement: function () { return { canPlayType: function () { return canPlay ? "maybe" : ""; } }; } },
    navigator: { userAgent: userAgent },
    location: location || { protocol: "http:", port: "8765", pathname: "/tv" },
    WebSocket: webSocket ? FakeWebSocket : undefined,
    Hls: FakeHls,
    MediaSource: { isTypeSupported: function () { return true; } }
  });
}

let result = environment("Mozilla/5.0 (Tizen 7.0) SamsungBrowser", true, true, false);
assert.equal(result.platform, "samsung-tizen-browser");
assert.equal(result.mediaEngine, "native-hls");
assert.equal(result.canReceiveMedia, true);
assert.equal(result.phoneHosted, true);

result = environment("Mozilla/5.0 (Xbox; Xbox One) Edge/120", false, true, true);
assert.equal(result.platform, "xbox-edge");
assert.equal(result.mediaEngine, "hls-js");
assert.equal(result.canReceiveMedia, true);

result = environment("Mozilla/5.0 (Web0S; Linux/SmartTV)", false, true, false);
assert.equal(result.platform, "lg-webos-browser");
assert.equal(result.canReceiveMedia, false);

result = environment("Mozilla/5.0 (Android 12; AFTMM) Silk/120", false, false, true);
assert.equal(result.platform, "fire-tv-browser");
assert.equal(result.webSocket, false);
assert.equal(result.canReceiveMedia, false);

result = environment("Mozilla/5.0 Chrome/120", false, true, false,
  { protocol: "https:", port: "443", pathname: "/tv" });
assert.equal(result.platform, "generic-browser");
assert.equal(result.webSocketProtocol, "wss");
assert.equal(result.phoneHosted, false);

console.log("PS Link unified browser capability tests passed");
