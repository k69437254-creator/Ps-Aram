/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";

var assert = require("assert");
var capabilities = require("../web/receiver-capabilities.js");

var hisenseVidaa9 = "Mozilla/5.0 (X11; Linux armv7l) AppleWebKit/537.36 " +
  "(KHTML, like Gecko) Chrome/111.0.5563.146 Safari/537.36 " +
  "Model/VIDAA-MTK9603 VIDAA/9.0(Hisense;SmartTV;65E70LEVS;MTK9603/V0000.09.09R.P0930;UHD;65E7LE;)";
var toshibaVidaa = "Mozilla/5.0 (X11; Linux armv7l) AppleWebKit/537.36 " +
  "Chrome/111.0.5563.146 Safari/537.36 VIDAA/9.0(TOSHIBA;SmartTV;40V35RS;NT72690/V0000.09.01B.P0718;FHD;40V35RS;)";
var legacyHisense = "Mozilla/5.0 (Linux armv7l) AppleWebKit/537.36 " +
  "Chrome/77.0.3865.65 Safari/537.36 Model/Hisense-MSD6886";

assert.strictEqual(capabilities.detectPlatform(hisenseVidaa9).id, "vidaa-browser");
assert.strictEqual(capabilities.detectPlatform(hisenseVidaa9).label, "VIDAA browser");
assert.strictEqual(capabilities.detectPlatform(toshibaVidaa).id, "vidaa-browser");
assert.strictEqual(capabilities.detectPlatform(toshibaVidaa).label, "VIDAA browser");
assert.strictEqual(capabilities.detectPlatform(legacyHisense).id, "hisense-browser-unknown");
assert.strictEqual(capabilities.detectPlatform("Mozilla/5.0 Chrome/120 Safari/537.36").id, "generic-browser");
assert.strictEqual(capabilities.detectPlatform("Mozilla/5.0 Xbox; Edge/120").id, "xbox-edge");
assert.strictEqual(capabilities.detectPlatform("Mozilla/5.0 Tizen 6.0").id, "samsung-tizen-browser");
assert.strictEqual(capabilities.detectPlatform("Mozilla/5.0 webOS TV").id, "lg-webos-browser");

var report = capabilities.detect({
  document: {
    createElement: function () {
      return { canPlayType: function (type) {
        return type.indexOf("mpegurl") !== -1 || type.indexOf("mpegURL") !== -1 ? "maybe" : "";
      } };
    }
  },
  navigator: { userAgent: hisenseVidaa9 },
  location: { protocol: "http:", port: "8765", pathname: "/tv" },
  WebSocket: function FakeWebSocket() {},
  Hls: null,
  MediaSource: null
});
assert.strictEqual(report.platform, "vidaa-browser");
assert.strictEqual(report.phoneHosted, true);
assert.strictEqual(report.webSocket, true);
assert.strictEqual(report.nativeHls, true);
assert.strictEqual(report.canReceiveMedia, true);

console.log("PS Link VIDAA User-Agent and browser capability tests passed.");
console.log("Note: these tests do not verify VIDAA installation, HLS decoding, audio, remote keys, or physical-TV behavior.");
