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

for (const route of [
  'get("/tv")',
  'get("/tv/")',
  'get("/tv/app.css")',
  'get("/tv/app.js")',
  'get("/tv/pslink-client.js")',
  'get("/tv/media-player.js")',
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
assert.match(service, /webReceiverAssets\s*=\s*loadWebReceiverAssets\(\)/);
assert.match(service, /assets\.open\(assetPath\)/);
assert.match(service, /PhoneReceiverServer\.localWebReceiverUrl\(\)/);

assert.match(app, /hostInput\.value\s*=\s*window\.location\.hostname/);
assert.match(html, /src="\.\.\/shared\/pslink-spatial-captions\.js"/);
assert.match(html, /src="\.\.\/shared\/tv-remote\.js"/);

for (const asset of [
  "receivers/web/index.html",
  "receivers/web/app.css",
  "receivers/web/app.js",
  "receivers/web/pslink-client.js",
  "receivers/web/media-player.js",
  "receivers/web/vendor/hls.min.js",
  "receivers/shared/pslink-spatial-captions.js",
  "receivers/shared/tv-remote.js"
]) {
  assert.ok(fs.statSync(path.join(root, asset)).isFile(), `Missing receiver asset: ${asset}`);
}

console.log("PS Link Samsung phone-hosted browser receiver contract passed");
