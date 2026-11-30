/* SPDX-License-Identifier: AGPL-3.0-only */
/* PSLINK_UNIFIED_BROWSER_RECEIVER_V1 — advisory browser capability detection. */
(function (root) {
  "use strict";

  function detectPlatform(userAgent) {
    var ua = String(userAgent || "").toLowerCase();
    /* PSLINK_VIDAA_UA_DETECTION_V1 */
    if (ua.indexOf("vidaa/") !== -1 || /\bvidaa\b/.test(ua)) {
      return { id: "vidaa-browser", label: "VIDAA browser" };
    }
    if (ua.indexOf("hisense") !== -1) {
      return { id: "hisense-browser-unknown", label: "Hisense (OS unconfirmed)" };
    }
    if (ua.indexOf("xbox") !== -1) return { id: "xbox-edge", label: "Xbox / Microsoft Edge" };
    if (ua.indexOf("web0s") !== -1 || ua.indexOf("webos") !== -1) return { id: "lg-webos-browser", label: "LG webOS browser" };
    if (ua.indexOf("tizen") !== -1) return { id: "samsung-tizen-browser", label: "Samsung Tizen browser" };
    if (ua.indexOf("silk") !== -1 || /\baft[a-z0-9]+\b/.test(ua)) return { id: "fire-tv-browser", label: "Fire TV browser" };
    if (ua.indexOf("google tv") !== -1 || ua.indexOf("googletv") !== -1) return { id: "google-tv-browser", label: "Google TV browser" };
    if (ua.indexOf("android") !== -1 && /(android tv|\btv\b|leanback)/.test(ua)) return { id: "android-tv-browser", label: "Android TV browser" };
    if (ua.indexOf("android") !== -1) return { id: "android-browser", label: "Android browser" };
    return { id: "generic-browser", label: "متصفح ويب متوافق" };
  }

  function detect(options) {
    options = options || {};
    var doc = Object.prototype.hasOwnProperty.call(options, "document") ? options.document : root.document;
    var nav = options.navigator || root.navigator || {};
    var loc = Object.prototype.hasOwnProperty.call(options, "location") ? options.location : (root.location || {});
    var hls = Object.prototype.hasOwnProperty.call(options, "Hls") ? options.Hls : root.Hls;
    var ws = Object.prototype.hasOwnProperty.call(options, "WebSocket") ? options.WebSocket : root.WebSocket;
    var mediaSource = Object.prototype.hasOwnProperty.call(options, "MediaSource") ? options.MediaSource : root.MediaSource;
    var video = doc && typeof doc.createElement === "function" ? doc.createElement("video") : null;
    var nativeHls = false;
    var canPlayMp4 = false;

    if (video && typeof video.canPlayType === "function") {
      try {
        nativeHls = !!(video.canPlayType("application/vnd.apple.mpegurl") ||
          video.canPlayType("application/x-mpegURL"));
      } catch (ignore) {}
      try {
        canPlayMp4 = !!video.canPlayType('video/mp4; codecs="avc1.42E01E, mp4a.40.2"');
      } catch (ignore2) {}
    }

    var mse = !!(mediaSource && typeof mediaSource.isTypeSupported === "function");
    var hlsJs = false;
    if (hls && typeof hls.isSupported === "function") {
      try { hlsJs = hls.isSupported() === true; } catch (ignore3) { hlsJs = false; }
    }

    var platform = detectPlatform(nav.userAgent || "");
    var mediaEngine = nativeHls ? "native-hls" : (hlsJs ? "hls-js" : "unavailable");
    var protocol = loc.protocol === "https:" ? "wss" : "ws";
    var pathname = String(loc.pathname || "");
    var phoneHosted = String(loc.port || "") === "8765" && pathname.indexOf("/tv") === 0;
    var webSocket = typeof ws === "function";

    return {
      platform: platform.id,
      platformLabel: platform.label,
      webSocket: webSocket,
      nativeHls: nativeHls,
      mediaSource: mse,
      hlsJs: hlsJs,
      canPlayMp4: canPlayMp4,
      mediaEngine: mediaEngine,
      mediaEngineLabel: mediaEngine === "native-hls" ? "HLS أصلي في المتصفح" :
        (mediaEngine === "hls-js" ? "HLS.js عبر Media Source" : "لا يوجد مسار HLS معلن"),
      canReceiveMedia: webSocket && mediaEngine !== "unavailable",
      phoneHosted: phoneHosted,
      webSocketProtocol: protocol,
      securePage: loc.protocol === "https:"
    };
  }

  var api = { detect: detect, detectPlatform: detectPlatform };
  root.PSLinkReceiverCapabilities = api;
  if (typeof module !== "undefined" && module.exports) module.exports = api;
}(typeof window !== "undefined" ? window : (typeof global !== "undefined" ? global : this)));
