/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const root = path.resolve(__dirname, "..");
const app = fs.readFileSync(path.join(root, "app.js"), "utf8");
const platform = fs.readFileSync(path.join(root, "platform.js"), "utf8");

assert.match(platform, /backKey:\s*461/);
assert.match(platform, /webOSRelaunch/);
assert.match(app, /code\s*===\s*KEY\.BACK/);
assert.match(app, /goBack\(\)/);
assert.match(app, /e\.preventDefault\(\)/);
assert.match(app, /platform\.onRelaunch/);
assert.doesNotMatch(app, /PSLinkReceiver|PSLinkMediaPlayer/);

console.log("webOS remote Back and relaunch contracts passed.");
