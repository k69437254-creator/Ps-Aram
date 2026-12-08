/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const calls = [];
const keys = [];
const events = Object.create(null);
let sources = [
  { type: "HDMI", number: 2 },
  { type: "HDMI", number: 3 }
];
let exitCount = 0;
let saverState = null;

const appControl = {
  data: [{
    key: "PAYLOAD",
    value: [JSON.stringify({
      values: {
        server: "http://192.168.1.20:8765",
        pairCode: "123456",
        hdmi: 2
      }
    })]
  }]
};

const tizen = {
  tvinputdevice: {
    registerKey(key) { keys.push(key); }
  },
  systeminfo: {
    getPropertyValue(name, ok, fail) {
      calls.push(["property", name]);
      if (name === "VIDEOSOURCE") {
        ok({ connected: sources, disconnected: [] });
      } else if (name === "ETHERNET_NETWORK") {
        fail(new Error("Ethernet unavailable"));
      } else if (name === "WIFI_NETWORK") {
        ok({ ipAddress: "192.168.1.44" });
      } else {
        fail(new Error("Unexpected property"));
      }
    }
  },
  tvwindow: {
    setSource(source, ok) {
      calls.push(["setSource", source.number]);
      ok();
    },
    show(ok, fail, rect, type, layer) {
      calls.push(["show", rect, type, layer]);
      ok();
    },
    getSource() {
      return { type: "HDMI", number: 3 };
    }
  },
  application: {
    getCurrentApplication() {
      return {
        getRequestedAppControl() { return { appControl }; },
        exit() { exitCount++; }
      };
    }
  }
};

const webapis = {
  appcommon: {
    AppCommonScreenSaverState: { SCREEN_SAVER_OFF: 7 },
    setScreenSaver(value) { saverState = value; }
  }
};

const window = {
  addEventListener(name, callback) { events[name] = callback; }
};

const context = { window, tizen, webapis };
vm.createContext(context);
vm.runInContext(
  fs.readFileSync(path.join(__dirname, "../platform.js"), "utf8"),
  context,
  { filename: "tizen/platform.js" }
);

const platform = window.GAMETRANSLATOR_PLATFORM;
assert(platform);
assert.equal(platform.backKey, 10009);

platform.init();
assert(keys.includes("0"));
assert(keys.includes("ColorF0Red"));
assert.equal(saverState, 7);

const launch = platform.launchParams();
assert.equal(launch.server, "http://192.168.1.20:8765");
assert.equal(launch.pairCode, "123456");
assert.equal(launch.hdmi, 2);

let relaunched;
platform.onRelaunch(value => { relaunched = value; });
events.appcontrol();
assert.equal(relaunched.server, launch.server);

const statuses = [];
platform.showHdmi(2, {}, status => statuses.push(status));
assert.deepEqual(statuses, ["loading", "playing"]);
assert(calls.some(x => x[0] === "setSource" && x[1] === 2));
assert(calls.some(x =>
  x[0] === "show" && x[2] === "MAIN" && x[3] === "BEHIND"
));

const missing = [];
platform.showHdmi(4, {}, status => missing.push(status));
assert.deepEqual(missing, ["loading", "sourceError"]);

let port;
let label;
platform.findConsolePort((p, l) => { port = p; label = l; });
assert.equal(port, 3);
assert.equal(label, "HDMI 3");

sources = [{ type: "HDMI", number: 2 }];
platform.findConsolePort((p, l) => { port = p; label = l; });
assert.equal(port, 2);
assert.equal(label, "HDMI 2");

let ip;
platform.localAddress(value => { ip = value; });
assert.equal(ip, "192.168.1.44");
assert(calls.some(x => x[0] === "property" && x[1] === "ETHERNET_NETWORK"));
assert(calls.some(x => x[0] === "property" && x[1] === "WIFI_NETWORK"));

platform.exit();
assert.equal(exitCount, 1);

console.log("Tizen native HDMI, source detection, launch, network and lifecycle tests passed.");
