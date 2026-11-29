/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.resolve(__dirname, "../../..");

function read(relative) {
  return fs.readFileSync(path.join(root, relative), "utf8");
}

const server = read("mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt");
const service = read("mobile/src/main/java/com/pslink/mobile/capture/TvScreenStreamService.kt");
const gradle = read("mobile/build.gradle.kts");
const app = read("receivers/web/app.js");
const html = read("receivers/web/index.html");

const activity = read("mobile/src/main/java/com/pslink/mobile/TranslationActivity.kt");
const translationLayout = read("mobile/src/main/res/layout/activity_translation.xml");

assert.ok(activity.includes("PhoneReceiverServer.localWebReceiverUrl()"),
  "The phone UI must display the browser receiver URL, including its /tv path");
assert.ok(activity.includes("مستقبل المتصفح الموحد"),
  "The phone UI must describe the unified browser receiver");
assert.ok(activity.includes("متصفح التلفاز المتوافق"),
  "The phone UI must direct users to a compatible TV browser");
assert.ok(!activity.includes("متصفح Internet في تلفاز Samsung"),
  "The phone UI must not describe Samsung as the only browser target");
assert.ok(!activity.includes("أدخل العنوان والرمز في تطبيق PS Link على التلفاز"),
  "The Samsung browser route must not instruct users to open a TV app");
assert.ok(!activity.includes("استقبال Tizen / webOS من الهاتف"),
  "The Samsung browser route must not be mislabeled as Tizen/webOS");
assert.ok(translationLayout.includes("افتح رابط الهاتف في متصفح التلفاز المتوافق"),
  "The initial screen-stream status must explain the unified browser flow");
assert.ok(server.includes('"http://$it:${PsLinkProtocol.PORT}/tv"'),
  "The displayed browser URL must point to the phone-hosted /tv route");


for (const route of [
  'get("/tv")',
  'get("/tv/")',
  'get("/tv/app.css")',
  'get("/tv/app.js")',
  'get("/tv/pslink-client.js")',
  'get("/tv/media-player.js")',
  'get("/tv/receiver-capabilities.js")',
  'get("/tv/vendor/hls.min.js")',
  'get("/shared/pslink-spatial-captions.js")',
  'get("/shared/tv-remote.js")'
]) {
  assert.ok(server.includes(route), `Missing phone-hosted route: ${route}`);
}

assert.match(server, /private val localReceiverOrigin:\s*String\?\s*get\(\)\s*=\s*localIpv4Address\(\)/);
assert.match(server, /private fun isOriginAllowed\(origin: String\?\)/);
assert.match(server, /originAllowlist\.allows\(origin\)[\s\S]*origin == localReceiverOrigin/);
assert.match(server, /OriginAllowlist\([\s\S]*listOfNotNull\(localReceiverOrigin\)/);
assert.match(server, /localWebReceiver\s*:\s*Boolean/);
assert.match(server, /streamUrlMessage\(activeSession\.sessionId,\s*activeSession\.localWebReceiver\)/);
assert.match(server, /preferLocalOrigin\s*:\s*Boolean/);
assert.match(server, /fun localWebReceiverUrl\(\)/);

assert.match(gradle, /syncPsLinkTvReceiverAssets/);
assert.match(gradle, /assets\.srcDir\(pslinkTvReceiverAssets\)/);
assert.match(gradle, /from\("\.\.\/receivers\/web"\)/);
assert.match(gradle, /from\("\.\.\/receivers\/shared"\)/);
assert.match(gradle, /receiver-capabilities\.js/);
assert.match(service, /webReceiverAssets\s*=\s*loadWebReceiverAssets\(\)/);
assert.match(service, /"receiver-capabilities\.js"\s+to\s+"pslink-tv\/receiver-capabilities\.js"/);
assert.match(service, /assets\.open\(assetPath\)/);
assert.match(service, /PhoneReceiverServer\.localWebReceiverUrl\(\)/);

assert.match(app, /hostInput\.value\s*=\s*window\.location\.hostname/);
assert.match(html, /src="\.\.\/shared\/pslink-spatial-captions\.js"/);
assert.match(html, /src="\.\.\/shared\/tv-remote\.js"/);
assert.match(html, /src="receiver-capabilities\.js"/);

for (const asset of [
  "receivers/web/index.html",
  "receivers/web/app.css",
  "receivers/web/app.js",
  "receivers/web/pslink-client.js",
  "receivers/web/media-player.js",
  "receivers/web/receiver-capabilities.js",
  "receivers/web/vendor/hls.min.js",
  "receivers/shared/pslink-spatial-captions.js",
  "receivers/shared/tv-remote.js"
]) {
  assert.ok(fs.statSync(path.join(root, asset)).isFile(), `Missing receiver asset: ${asset}`);
}

console.log("PS Link Samsung phone-hosted browser receiver contract passed");
