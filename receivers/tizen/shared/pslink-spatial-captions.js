/* PSLINK_SPATIAL_CAPTIONS_V1 + PSLINK_AUDIO_TEXT_ONLY_CAPTION_V1 */
(function (root) {
  "use strict";

  function clamp(value, min, max) {
    value = Number(value);
    if (!isFinite(value)) return min;
    return Math.max(min, Math.min(max, value));
  }

  function computeContentRect(box, sourceWidth, sourceHeight) {
    var left = Number(box.left) || 0;
    var top = Number(box.top) || 0;
    var width = Number(box.width) || 0;
    var height = Number(box.height) || 0;

    sourceWidth = Number(sourceWidth) || 1920;
    sourceHeight = Number(sourceHeight) || 1080;

    if (width <= 0 || height <= 0 ||
        sourceWidth <= 0 || sourceHeight <= 0) return null;

    /* object-fit: contain geometry */
    var scale = Math.min(width / sourceWidth, height / sourceHeight);
    var contentWidth = sourceWidth * scale;
    var contentHeight = sourceHeight * scale;

    return {
      left: left + (width - contentWidth) / 2,
      top: top + (height - contentHeight) / 2,
      width: contentWidth,
      height: contentHeight
    };
  }

  function mapLine(line, rect) {
    if (!line || !rect) return null;

    var text = String(line.text || line.translation || line.source || "");
    if (!text.trim()) return null;

    var left = clamp(line.left, 0, 1);
    var top = clamp(line.top, 0, 1);
    var right = clamp(line.right, 0, 1);
    var bottom = clamp(line.bottom, 0, 1);

    if (right <= left || bottom <= top) return null;

    return {
      text: text.slice(0, 1000),
      left: rect.left + left * rect.width,
      top: rect.top + top * rect.height,
      width: (right - left) * rect.width,
      height: (bottom - top) * rect.height,
      sourceType: line.sourceType === "audio" ? "audio" : "ocr",
      direction: line.direction === "ltr" ? "ltr" : "rtl"
    };
  }


  // PSLINK_SPATIAL_CAPTION_FIT_V1: expand around source glyphs so Arabic is readable without drifting away.
  function fitCaptionBox(mapped, rect, baseFontSize) {
    if (!mapped || !rect || rect.width <= 0 || rect.height <= 0) return null;
    var fontSize = clamp(baseFontSize || 24, 14, 36);
    var maxWidth = Math.max(24, rect.width * 0.92);
    var maxHeight = Math.max(32, rect.height * 0.22);
    var desiredWidth = String(mapped.text || "").length * fontSize * 0.56 + 26;
    var width = clamp(Math.max(mapped.width + 18, desiredWidth), Math.min(112, maxWidth), maxWidth);
    var estimatedLines = clamp(Math.ceil(desiredWidth / Math.max(1, width - 20)), 1, 3);
    var height = clamp(Math.max(mapped.height + 14, fontSize * 1.28 * estimatedLines + 14),
      Math.min(42, maxHeight), maxHeight);
    var centerX = mapped.left + mapped.width / 2;
    var centerY = mapped.top + mapped.height / 2;
    var minLeft = rect.left + 3;
    var maxLeft = rect.left + rect.width - width - 3;
    var minTop = rect.top + 3;
    var maxTop = rect.top + rect.height - height - 3;
    return {
      left: clamp(centerX - width / 2, minLeft, Math.max(minLeft, maxLeft)),
      top: clamp(centerY - height / 2, minTop, Math.max(minTop, maxTop)),
      width: width,
      height: height,
      fontSize: fontSize
    };
  }

  function clear() {
    if (typeof document === "undefined") return;
    var old = document.getElementById("pslink-spatial-overlay");
    if (old && old.parentNode) {
      old.style.transition = "opacity 180ms ease, transform 180ms ease";
      old.style.opacity = "0";
      old.style.transform = "translateY(10px)";
      var staleLayer = old;
      setTimeout(function () { if (staleLayer.parentNode) staleLayer.parentNode.removeChild(staleLayer); }, 190);
    }
  }

  function render(message, target) {
    if (typeof document === "undefined") return false;

    var lines = message && Array.isArray(message.lines)
      ? message.lines.slice(0, 8) : [];

    clear();
    if (!lines.length || !target ||
        typeof target.getBoundingClientRect !== "function") return false;

    var box = target.getBoundingClientRect();
    var sourceWidth = target.videoWidth || target.naturalWidth ||
      Number(target.getAttribute && target.getAttribute("data-video-width")) || 1920;
    var sourceHeight = target.videoHeight || target.naturalHeight ||
      Number(target.getAttribute && target.getAttribute("data-video-height")) || 1080;

    var rect = computeContentRect(box, sourceWidth, sourceHeight);
    if (!rect) return false;

    var layer = document.createElement("div");
    layer.id = "pslink-spatial-overlay";
    layer.setAttribute("aria-live", "off");
    layer.style.position = "fixed";
    layer.style.left = "0";
    layer.style.top = "0";
    layer.style.width = "100vw";
    layer.style.height = "100vh";
    layer.style.overflow = "hidden";
    layer.style.pointerEvents = "none";
    layer.style.zIndex = "2147483000";

    lines.forEach(function (line) {
      var mapped = mapLine(line, rect);
      if (!mapped) return;
      var audioCaption = mapped.sourceType === "audio";
      var fitted = audioCaption ? {
        left: rect.left + rect.width * 0.04,
        top: rect.top + rect.height * 0.82,
        width: rect.width * 0.92,
        height: Math.min(rect.height * 0.16, 108),
        // PSLINK_AUDIO_CAPTION_FONT_REDUCTION_V1
        fontSize: clamp(rect.height * 0.024, 15, 26)
      } : fitCaptionBox(mapped, rect, clamp(rect.width * 0.020, 16, 36));
      if (!fitted) return;

      var item = document.createElement("div");
      item.className = audioCaption ? "pslink-caption-box pslink-caption-audio" : "pslink-caption-box";
      item.textContent = mapped.text;
      item.setAttribute("dir", mapped.direction);
      item.style.position = "absolute";
      item.style.left = fitted.left + "px";
      item.style.top = fitted.top + "px";
      item.style.width = fitted.width + "px";
      item.style.height = fitted.height + "px";
      item.style.boxSizing = "border-box";
      item.style.display = "flex";
      item.style.alignItems = "center";
      item.style.justifyContent = "center";
      item.style.padding = audioCaption ? "0" : "2px 7px";
      item.style.overflow = "hidden";
      item.style.textAlign = "center";
      item.style.fontSize = fitted.fontSize + "px";
      item.style.fontWeight = audioCaption ? "600" : "700";
      if (audioCaption) item.style.fontFamily = "Noto Naskh Arabic, Noto Sans Arabic, Geeza Pro, sans-serif";
      item.style.lineHeight = "1.22";
      item.style.overflowWrap = "anywhere";
      item.style.color = "#fff";
      item.style.background = audioCaption ? "transparent" : "rgba(0,0,0,.84)";
      item.style.border = audioCaption ? "0" : "1px solid rgba(255,255,255,.3)";
      item.style.borderRadius = audioCaption ? "0" : "5px";
      item.style.textShadow = audioCaption ? "0 2px 4px rgba(0,0,0,.98), 0 0 10px rgba(0,0,0,.72)" : "0 1px 2px #000";
      item.style.unicodeBidi = "plaintext";
      if (audioCaption) {
        item.style.opacity = "0";
        item.style.transform = "translateY(14px)";
        item.style.transition = "opacity 210ms cubic-bezier(.2,.8,.2,1), transform 210ms cubic-bezier(.2,.8,.2,1)";
      }
      layer.appendChild(item);
      if (audioCaption) setTimeout(function () { item.style.opacity = "1"; item.style.transform = "translateY(0)"; }, 0);
    });

    if (!layer.childNodes.length) return false;
    document.body.appendChild(layer);
    return true;
  }

  var api = {
    render: render,
    clear: clear,
    computeContentRect: computeContentRect,
    mapLine: mapLine,
    fitCaptionBox: fitCaptionBox
  };

  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
  root.PSLinkSpatialCaptions = api;
}(typeof window !== "undefined" ? window : this));
