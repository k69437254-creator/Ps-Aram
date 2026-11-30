/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const root = path.resolve(__dirname, "..");
const hlsCode = fs.readFileSync(path.join(root, "vendor/hls.min.js"), "utf8");
const context = { console, URL, CustomEvent: function (type, options) { this.type = type; this.detail = options && options.detail; } };
context.window = context;
context.self = context;
const initialErrors = [];
context.dispatchEvent = function (event) {
  if (event && event.type === "pslink-media-error") initialErrors.push(event.detail);
};
vm.createContext(context);
vm.runInContext(hlsCode, context, { filename: "hls.min.js" });
assert.ok(context.Hls, "Bundled Hls.js must export Hls on the browser global");
assert.equal(typeof context.Hls.isSupported, "function");
assert.equal(context.Hls.version, "1.5.13");

// HLS.js itself is loaded and version-checked above. This double isolates the
// PS Link player adapter from browser MediaSource/SourceBuffer APIs unavailable in Node.
const bundledHls = context.Hls;
const instances = [];
function HlsAdapterDouble(options) {
  this.options = options; this.loaded = null; this.media = null;
  this.handlers = {}; this.destroyed = false; instances.push(this);
}
HlsAdapterDouble.version = bundledHls.version;
HlsAdapterDouble.isSupported = function () { return true; };
HlsAdapterDouble.Events = { MANIFEST_PARSED: "manifestParsed", ERROR: "error" };
let failAt = null;
HlsAdapterDouble.prototype.loadSource = function (url) {
  if (failAt === "loadSource") throw new Error("loadSource failure");
  this.loaded = url;
};
HlsAdapterDouble.prototype.attachMedia = function (media) {
  if (failAt === "attachMedia") throw new Error("attachMedia failure");
  this.media = media;
};
HlsAdapterDouble.prototype.on = function (name, callback) {
  if (failAt === "on") throw new Error("event registration failure");
  this.handlers[name] = callback;
};
HlsAdapterDouble.prototype.destroy = function () { this.destroyed = true; };
context.Hls = HlsAdapterDouble;
let nativeHlsAdvertised = false;
const video = {
  canPlayType: function () { return nativeHlsAdvertised ? "maybe" : ""; },
  errorListeners: [],
  addEventListener: function (name, callback) {
    if (name === "error") this.errorListeners.push(callback);
  },
  removeEventListener: function (name, callback) {
    if (name === "error") {
      this.errorListeners = this.errorListeners.filter(item => item !== callback);
    }
  },
  removeAttribute: function () {},
  pause: function () {}, load: function () {}, play: function () { return Promise.resolve(); }
};
context.document = { getElementById: function (id) { return id === "game-video" ? video : null; } };
vm.runInContext(fs.readFileSync(path.join(root, "media-player.js"), "utf8"), context, { filename: "media-player.js" });
assert.equal(typeof context.PSLinkMediaPlayer, "function");
const player = context.PSLinkMediaPlayer();
assert.throws(function () { player.start("not-a-url"); }, /غير صالح|invalid/i);
const validUrl = "http://example.com/stream.m3u8";
player.start(validUrl);
assert.ok(player.hls);
assert.equal(player.hls.loaded, validUrl);
assert.equal(player.hls.media, video);
const first = player.hls;
player.stop();
assert.equal(first.destroyed, true);
assert.equal(player.hls, null);
const secondPlayer = context.PSLinkMediaPlayer();
secondPlayer.start(validUrl);
const previous = secondPlayer.hls;
secondPlayer.start(validUrl);
assert.ok(secondPlayer.hls);
assert.notEqual(secondPlayer.hls, previous);
assert.equal(previous.destroyed, true);
secondPlayer.stop();

// A VIDAA-class browser may advertise native HLS and still fail to decode a
// particular H.264/AAC stream. The adapter must retry through HLS.js/MSE once.
nativeHlsAdvertised = true;
const nativeFallbackPlayer = context.PSLinkMediaPlayer();
nativeFallbackPlayer.start(validUrl);
assert.equal(nativeFallbackPlayer.mode, "native");
assert.equal(nativeFallbackPlayer.hls, null);
const nativeErrorHandler = video.errorListeners[video.errorListeners.length - 1];
nativeErrorHandler();
assert.equal(nativeFallbackPlayer.mode, "hlsjs");
assert.ok(nativeFallbackPlayer.hls, "native HLS failure must allocate HLS.js fallback");
assert.equal(nativeFallbackPlayer.hls.loaded, validUrl);
nativeFallbackPlayer.stop();
nativeHlsAdvertised = false;

// Partial HLS initialization failures must clean up all allocated resources.
for (const stage of ["loadSource", "attachMedia", "on"]) {
  failAt = stage;
  const failedPlayer = context.PSLinkMediaPlayer();
  const listenersBefore = video.errorListeners.length;
  const errorsBefore = initialErrors.length;

  failedPlayer.start(validUrl);

  assert.equal(failedPlayer.hls, null, stage + ": HLS reference cleared");
  assert.equal(failedPlayer.onError, null, stage + ": error callback cleared");
  assert.equal(video.errorListeners.length, listenersBefore,
    stage + ": video error listener removed");
  assert.equal(instances[instances.length - 1].destroyed, true,
    stage + ": partial HLS instance destroyed");
  assert.equal(initialErrors.length, errorsBefore + 1,
    stage + ": one media error emitted");
}

failAt = null;

// Verify NotAllowedError triggers muted autoplay fallback with warning event.
(async function verifyMutedFallback() {
  const warned = [];
  context.dispatchEvent = function (ev) {
    if (ev && ev.type === "pslink-media-warning") warned.push(ev.detail);
  };
  let attempts = 0;
  video.muted = false;
  video.play = function () {
    attempts += 1;
    if (attempts === 1) {
      const err = new Error("user gesture required");
      err.name = "NotAllowedError";
      return Promise.reject(err);
    }
    return Promise.resolve();
  };
  const fallbackPlayer = context.PSLinkMediaPlayer();
  fallbackPlayer.start(validUrl);
  fallbackPlayer.hls.handlers[context.Hls.Events.MANIFEST_PARSED]();
  await new Promise(resolve => setTimeout(resolve, 10));
  assert.equal(attempts, 2);
  assert.equal(video.muted, true);
  assert.equal(warned.length, 1);
  fallbackPlayer.stop();
  console.log("PS Link HLS.js/player adapter integration tests passed");
})().catch(err => {
  console.error(err);
  process.exitCode = 1;
});
