/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";

var assert = require("assert");
var fs = require("fs");
var path = require("path");
var capabilities = require("../web/receiver-capabilities.js");
var repositoryRoot = path.resolve(__dirname, "../..");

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

var browserApp = fs.readFileSync(path.join(repositoryRoot, "receivers/web/app.js"), "utf8");
assert.ok(browserApp.indexOf('receiverCapabilities.platform !== "vidaa-browser"') !== -1,
  "VIDAA Back handling must be scoped to the detected VIDAA browser");
assert.ok(browserApp.indexOf("keyCode === 8") !== -1,
  "VIDAA VK_BACK_SPACE (keyCode 8) must be handled");
assert.ok(browserApp.indexOf("isEditableTarget(document.activeElement)") !== -1,
  "VIDAA Back must not close the hosted app while a form control is focused");
assert.ok(browserApp.indexOf("window.close()") !== -1,
  "VIDAA hosted-app Back handling must close the hosted window");

var browserMatrix = JSON.parse(fs.readFileSync(
  path.join(repositoryRoot, "platforms/browser-receiver-matrix.json"), "utf8"));
var vidaaBrowserTarget = browserMatrix.platforms.filter(function (item) {
  return item.id === "hisense-vidaa";
})[0];
assert.ok(vidaaBrowserTarget, "VIDAA must be present in the browser delivery matrix");
assert.strictEqual(vidaaBrowserTarget.delivery, "browser");
assert.strictEqual(vidaaBrowserTarget.receiver, "receivers/web");

var targetMatrix = JSON.parse(fs.readFileSync(
  path.join(repositoryRoot, "platforms/targets.json"), "utf8"));
var vidaaTarget = targetMatrix.targets.filter(function (item) {
  return item.id === "hisense-vidaa";
})[0];
assert.ok(vidaaTarget, "VIDAA must be present in the platform target list");
assert.strictEqual(vidaaTarget.state, "compatibility-pending",
  "source tests must not promote VIDAA to fully supported");

console.log("PS Link VIDAA User-Agent, capability, and remote-Back contract tests passed.");
console.log("Note: these tests do not verify VIDAA installation, HLS decoding, audio, remote keys, or physical-TV behavior.");

// PSLINK_VIDAA_SPATIAL_CAPTION_FIT_V1
var spatialCaptions = require("../shared/pslink-spatial-captions.js");
var sampleRect = { left: 0, top: 0, width: 1280, height: 720 };
var fittedDialogue = spatialCaptions.fitCaptionBox({
  text: "هذه ترجمة عربية أطول من النص الإنجليزي الأصلي",
  left: 500, top: 600, width: 180, height: 28
}, sampleRect, 28);
assert.ok(fittedDialogue, "VIDAA must create an adaptive spatial Arabic caption box");
assert.ok(fittedDialogue.width > 180, "Arabic caption box must expand beyond the English source glyph width");
assert.ok(fittedDialogue.height >= 42, "Arabic caption box must have readable height");
assert.ok(fittedDialogue.left >= sampleRect.left, "Caption must remain inside the visible video frame");
assert.ok(fittedDialogue.top >= sampleRect.top, "Caption must remain inside the visible video frame");
assert.ok(fittedDialogue.left + fittedDialogue.width <= sampleRect.width, "Caption must not overflow the video frame");
assert.ok(fittedDialogue.top + fittedDialogue.height <= sampleRect.height, "Caption must not overflow the video frame");
