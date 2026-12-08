/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const bridges = [];
const documentEvents = Object.create(null);
const palmCalls = [];
let backCount = 0;

class PalmServiceBridge {
  constructor() {
    this.onservicecallback = null;
    this.calls = [];
    bridges.push(this);
  }

  call(uri, payload) {
    this.calls.push({ uri, payload });
    palmCalls.push({ uri, payload });
  }
}

const document = {
  addEventListener(name, callback) {
    documentEvents[name] = callback;
  },
  createElement(name) {
    return {
      tagName: name,
      children: [],
      listeners: Object.create(null),
      attributes: Object.create(null),
      appendChild(child) {
        this.children.push(child);
      },
      setAttribute(key, value) {
        this.attributes[key] = value;
      },
      addEventListener(event, callback) {
        this.listeners[event] = callback;
      }
    };
  }
};

const PalmSystem = {
  launchParams: JSON.stringify({
    server: "http://192.168.1.20:8765",
    pairCode: "123456",
    hdmi: 2
  }),
  platformBack() {
    backCount++;
  }
};

const window = { PalmSystem };
const fakeSetTimeout = (callback, delay) => ({ callback, delay });

const context = {
  window,
  document,
  PalmSystem,
  PalmServiceBridge,
  setTimeout: fakeSetTimeout
};

vm.createContext(context);
vm.runInContext(
  fs.readFileSync(path.join(__dirname, "../platform.js"), "utf8"),
  context,
  { filename: "webos/platform.js" }
);

const platform = window.GAMETRANSLATOR_PLATFORM;
assert(platform, "webOS platform adapter must be exported");
assert.equal(platform.backKey, 461);

platform.init();

assert.equal(bridges.length, 1);
assert(palmCalls.some(call =>
  call.uri === "luna://com.webos.service.tvpower/power/registerScreenSaverRequest"
));

bridges[0].onservicecallback(JSON.stringify({
  timestamp: 12345,
  returnValue: true
}));

assert(window.__screenSaverReply);
assert(palmCalls.some(call =>
  call.uri === "luna://com.webos.service.tvpower/power/responseScreenSaverRequest" &&
  JSON.parse(call.payload).ack === false
));

const launchRaw = platform.launchParams();
assert.equal(typeof launchRaw, "string");
const launch = JSON.parse(launchRaw);
assert.equal(launch.server, "http://192.168.1.20:8765");
assert.equal(launch.pairCode, "123456");
assert.equal(launch.hdmi, 2);

let relaunched = null;
platform.onRelaunch(value => { relaunched = value; });

assert.equal(typeof documentEvents.webOSRelaunch, "function");
documentEvents.webOSRelaunch({
  detail: { server: "http://192.168.1.21:8765" }
});
assert.equal(relaunched.server, "http://192.168.1.21:8765");

const host = {
  innerHTML: "old",
  children: [],
  appendChild(node) {
    this.children.push(node);
  }
};

const statuses = [];
platform.showHdmi(2, host, status => statuses.push(status));

assert.equal(host.innerHTML, "");
assert.deepEqual(statuses, ["loading"]);
assert.equal(host.children.length, 1);

const video = host.children[0];
assert.equal(video.autoplay, true);
assert.equal(video.children.length, 1);
assert.equal(video.children[0].attributes.type, "service/webos-external");
assert.equal(video.children[0].attributes.src, "ext://hdmi:2");

video.listeners.loadeddata();
video.listeners.playing();
assert.deepEqual(statuses, ["loading", "ready", "playing"]);

video.listeners.error();
assert.equal(statuses[3], "inputError");

let selectedPort = null;
let selectedLabel = null;

platform.findConsolePort((port, label) => {
  selectedPort = port;
  selectedLabel = label;
});

const inputBridge = bridges[bridges.length - 1];
assert.equal(
  inputBridge.calls[0].uri,
  "luna://com.webos.service.eim/getAllInputStatus"
);

inputBridge.onservicecallback(JSON.stringify({
  devices: [
    {
      id: "HDMI_1",
      port: 1,
      activate: false,
      label: "HDMI 1",
      spdSourceDeviceInfo: "OTHER"
    },
    {
      id: "HDMI_2",
      port: 2,
      activate: true,
      label: "PlayStation 5",
      spdSourceDeviceInfo: "GAME"
    }
  ]
}));

assert.equal(selectedPort, 2);
assert.equal(selectedLabel, "PlayStation 5");

let localIp = null;
platform.localAddress(ip => { localIp = ip; });

const networkBridge = bridges[bridges.length - 1];
assert.equal(
  networkBridge.calls[0].uri,
  "luna://com.webos.service.connectionmanager/getStatus"
);

networkBridge.onservicecallback(JSON.stringify({
  wired: { state: "disconnected", ipAddress: "" },
  wifi: { state: "connected", ipAddress: "192.168.1.55" }
}));

assert.equal(localIp, "192.168.1.55");

platform.exit();
assert.equal(backCount, 1);

console.log("webOS native HDMI, input detection, launch, screensaver and network tests passed.");
