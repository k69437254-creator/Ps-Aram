/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.resolve(__dirname, "../..");

function read(p) { return fs.readFileSync(path.join(root, p), "utf8"); }
function required(p) { assert(fs.statSync(path.join(root, p)).size > 0, "missing/empty " + p); }

const tizen = ["config.xml", "index.html", "app.js", "config.js", "i18n.js", "platform.js", "style.css", "icon.png", "largeIcon.png", "panel-icon.png"];
const webos = ["appinfo.json", "index.html", "app.js", "config.js", "i18n.js", "platform.js", "style.css", "icon.png", "largeIcon.png"];
for (const f of tizen) required("receivers/tizen/" + f);
for (const f of webos) required("receivers/webos/" + f);

const ta = read("receivers/tizen/app.js");
const wa = read("receivers/webos/app.js");
for (const [platform, app] of [["tizen", ta], ["webos", wa]]) {
  assert(app.includes("requestSseToken"), platform + " must exchange a pairing token");
  assert(app.includes("/events-token"), platform + " missing token exchange endpoint");
  assert(app.includes("/events?token="), platform + " missing tokenized EventSource URL");
  assert(app.includes("SERVER_PORT = 8765"), platform + " must probe the PS-Link service port");
  assert(app.includes("ps-link"), platform + " scanner must recognize PS-Link");
  assert(app.includes("normalizePairingCode"), platform + " pairing code validation missing");
  assert(app.includes("request.setRequestHeader('Content-Type', 'application/json')"), platform + " pairing code must be sent as JSON body");
  assert(app.includes("tokenRefreshTimer"), platform + " must renew its SSE token before expiry");
  assert(app.includes("if (server) showPanel(true); else showPanel(false);"), platform + " must expose pairing UI on first launch");
  assert(!app.includes("8787"), platform + " must not use legacy GameTranslator port");
}
assert.equal(ta.replace("1.0.16", "1.0.X"), wa.replace("1.0.15", "1.0.X"), "Tizen/webOS shared GameTranslator overlay source must remain aligned");

for (const platform of ["tizen", "webos"]) {
  const locale = read("receivers/" + platform + "/i18n.js");
  assert(locale.includes("ar:"), platform + " Arabic locale missing");
  required("receivers/" + platform + "/LICENSE-GameTranslator-AGPL-3.0.txt");
  required("receivers/" + platform + "/NOTICE-GameTranslator.txt");
}

const tizenPlatform = read("receivers/tizen/platform.js");
const webosPlatform = read("receivers/webos/platform.js");
assert(tizenPlatform.includes("tizen.tvwindow"), "Samsung must retain native Tizen HDMI behind-window API");
assert(webosPlatform.includes("PalmServiceBridge"), "LG must retain native webOS HDMI input bridge");
assert(tizenPlatform.includes("BEHIND"), "Samsung HDMI must remain behind the app overlay");
assert(webosPlatform.includes("ext://hdmi"), "LG must retain its physical HDMI source selection");
assert.equal(webosPlatform.split("localAddress: function (callback)").length - 1, 1);
assert.equal(tizenPlatform.split("localAddress: function (callback)").length - 1, 1);

const thtml = read("receivers/tizen/index.html");
const whtml = read("receivers/webos/index.html");
for (const [platform, html] of [["tizen", thtml], ["webos", whtml]]) {
  assert(html.includes('id="pslink-code"'), platform + " pair code field missing");
  assert(html.includes('id="pslink-connect"'), platform + " pair button missing");
  for (const asset of ["config.js", "platform.js", "i18n.js", "app.js"]) {
    assert(html.includes('src="' + asset + '"'), platform + " missing script " + asset);
  }
  assert(html.includes('href="style.css"'), platform + " missing original style sheet");
}

const tizenManifest = read("receivers/tizen/config.xml");
assert(tizenManifest.includes('package="PsLinkTv01"'));
assert(tizenManifest.includes('required_version="3.0"'));
const webosManifest = JSON.parse(read("receivers/webos/appinfo.json"));
assert.equal(webosManifest.id, "com.pslink.tvreceiver");
assert.equal(webosManifest.type, "web");
assert.equal(webosManifest.main, "index.html");
assert(Array.isArray(webosManifest.requiredACG));
assert(webosManifest.version && webosManifest.version !== "1.0.14");

const server = read("mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt");
for (const marker of ["get(\"/hello\")", "post(\"/events-token\")", "get(\"/events\")", "GAME_TRANSLATOR_TOKEN_TTL_MS", "publishGameTranslatorOcrCaptions"]) {
  assert(server.includes(marker), "PhoneReceiverServer missing " + marker);
}
assert(server.includes("PairingCode.normalize(it.optString(\"code\"))"));
assert(server.includes("Channel<String>(Channel.CONFLATED)"));
assert(server.includes("gameTranslatorTokens.size >= MAX_SESSIONS"));
assert(server.includes("fun acquireOcr("));
assert(server.includes("fun acquireHls("));
assert(server.includes("serverOwners"));

console.log("PS-Link Samsung Tizen / LG webOS HDMI overlay assets and authenticated SSE bridge checks passed.");
console.log("These source-contract checks do not replace physical Samsung/LG HDMI input validation.");
