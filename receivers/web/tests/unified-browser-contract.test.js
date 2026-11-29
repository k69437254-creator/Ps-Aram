/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const root = path.resolve(__dirname, "../../..");
function read(rel) { return fs.readFileSync(path.join(root, rel), "utf8"); }

const html = read("receivers/web/index.html");
const app = read("receivers/web/app.js");
const server = read("mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt");
const service = read("mobile/src/main/java/com/pslink/mobile/capture/TvScreenStreamService.kt");
const gradle = read("mobile/build.gradle.kts");
const phoneUi = read("mobile/src/main/java/com/pslink/mobile/TranslationActivity.kt");
const layout = read("mobile/src/main/res/layout/activity_translation.xml");
const matrix = JSON.parse(read("platforms/browser-receiver-matrix.json"));

assert.match(html, /receiver-capabilities\.js/);
assert.match(html, /\.\.\/shared\/tv-remote\.js/);
assert.match(html, /compatibility-summary/);
assert.match(app, /PSLinkReceiverCapabilities\.detect/);
assert.match(app, /canReceiveMedia/);
assert.match(server, /get\("\/tv\/receiver-capabilities\.js"\)/);
assert.match(service, /"receiver-capabilities\.js"\s+to\s+"pslink-tv\/receiver-capabilities\.js"/);
assert.match(gradle, /receiver-capabilities\.js/);
assert.match(phoneUi, /مستقبل المتصفح الموحد/);
assert.match(phoneUi, /متصفح التلفاز المتوافق/);
assert.match(layout, /متصفح التلفاز المتوافق/);
assert.equal(matrix.canonicalBrowserReceiver, "receivers/web");
assert.equal(matrix.phoneHostedUrl, "http://<PHONE-IP>:8765/tv");
for (const id of ["samsung-tv", "lg-webos-tv", "fire-tv", "android-tv", "google-tv", "xbox-tv"]) {
  const target = matrix.platforms.find(item => item.id === id);
  assert.ok(target, "missing browser target: " + id);
  assert.ok(target.receiver === "receivers/web", "target must use canonical browser receiver: " + id);
  assert.notEqual(target.delivery, "native-exception");
}
const roku = matrix.platforms.find(item => item.id === "roku");
assert.equal(roku.delivery, "native-exception");
assert.equal(roku.receiver, "receivers/roku");
for (const legacy of ["receivers/tizen", "receivers/webos", "receivers/xbox-edge"]) {
  assert.ok(fs.existsSync(path.join(root, legacy)), "legacy adapter must be retained: " + legacy);
}
const unifiedDocs = read("docs/UNIFIED_BROWSER_RECEIVER_AR.md");
assert.ok(
  unifiedDocs.startsWith("# مستقبل PS-Link الموحد للمتصفحات"),
  "unified browser receiver documentation must be present"
);
assert.ok(
  unifiedDocs.includes("receivers/web/"),
  "documentation must identify the canonical browser receiver"
);
assert.match(unifiedDocs, /Roku/);
console.log("PS Link unified browser receiver contract passed");
