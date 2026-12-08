// SPDX-License-Identifier: AGPL-3.0-only
// GameTranslator TV uygulaması (webOS ve Tizen ortak).
// HDMI girişini tam ekran gösterir, üstüne GameTranslator uygulamasından gelen altyazıyı basar.
// TV'ye özgü işler platform.js'tedir. Eski TV tarayıcıları için ES5 ile yazıldı.
(function () {
  'use strict';

  // TV uygulamasının sürümü: appinfo.json, tv-tizen/config.xml ve tv-android/app/build.gradle ile aynı tutulur.
  var APP_VERSION = '1.0.16';
  var t = window.t;
  var config = window.GAMETRANSLATOR_CONFIG || window.GAMETRANSLATOR_CONFIG || {};
  var platform = window.GAMETRANSLATOR_PLATFORM || window.GAMETRANSLATOR_PLATFORM;
  var KEY = { RED: 403, GREEN: 404, BLUE: 406, LEFT: 37, UP: 38, RIGHT: 39, DOWN: 40, OK: 13, BACK: platform.backKey };

  var server = null;
  var eventSource = null;
  var pairingCode = '';
  var connectGeneration = 0;
  var tokenRefreshTimer = null;
  // Kumandayla seçilen port kayıtlıysa o kullanılır, yoksa PS5 otomatik aranır.
  var savedPort = Number(load('hdmi'));
  var hdmiPort = savedPort || 1;

  var bottomPercent = 7;
  // Çevirinin yeri: oyundaki İngilizce altyazının üstünü örterek (cover), üstünde (above), altında (below)
  // ya da sabit yükseklikte (fixed). Yeri bildirmeyen eski GameTranslator sürümlerinde sabit kalır.
  var PLACEMENTS = { cover: 1, above: 1, below: 1, fixed: 1 };
  var placement = 'fixed';
  // Gösterilen satırın oyundaki İngilizce altyazının yeri (ekrana oranla), bilinmiyorsa null.
  var currentBox = null;
  // Oyunun altyazısının gerçek yeri (örtme yerleşiminde çeviri buraya sığdırılır), ayarlardaki yazı boyu ve
  // yazının şu an sığdırılmış olup olmadığı.
  var currentSource = null;
  var baseFontSize = 0;
  var fitted = false;
  // Oyunun altyazısının satır yüksekliği (ekran yüksekliğine oranla); bilinmiyorsa 0.
  var currentLine = 0;
  var coverBackground = '';
  // Konuşmacı adının rengi; boşsa ad ayrı renkte yazılmaz.
  var speakerColor = '';

  // Önceki satır bu süreden kısa göründüyse okunamamış olabilir; yeni satırın üstünde bir süre daha kalır.
  var PREVIOUS_HOLD_MS = 2500;
  var shownAt = 0;
  var previousTimer = null;

  var hideTimer = null;
  var panelTimer = null;

  // Bilgisayarın "temizle" olayı satırı bundan erken kaldırmaz: oyundaki satır çeviri gelirken kalkmışsa yazı TV'de
  // bir an görünüp kayboluyordu. Süre, bilgisayarın okuma süresi kuralıyla aynıdır; üst sınırı daha kısadır.
  var HOLD_MAX_MS = 5000;
  var holdUntil = 0;
  // Bağlantı bir an koptuğunda yazı silinmez; ancak bu süre içinde geri gelmezse silinir.
  var DROP_HIDE_MS = 6000;
  var dropTimer = null;

  // Panelde görünen tanı bilgisi: "yazı TV'ye gelmiyor" bildirimlerinde sebebi buradan okuruz.
  var diag = { subtitles: 0, clears: 0, drops: 0, backgrounded: 0, lastHide: '-', place: '-', error: '' };

  function $(id) { return document.getElementById(id); }

  function renderDiag() {
    var el = $('st-diag');
    if (!el) return;
    el.textContent = 'sub ' + diag.subtitles + ' · clear ' + diag.clears + ' · drop ' + diag.drops +
      ' · bg ' + diag.backgrounded + ' · hide ' + diag.lastHide + ' · ' + diag.place +
      (window.__screenSaverStatus ? ' · saver ' + window.__screenSaverStatus : '') +
      (fontStatus ? ' · ' + fontStatus : '') +
      (diag.error ? ' · err ' + diag.error : '');
  }

  function noteError(message) {
    diag.error = String(message).slice(0, 120);
    renderDiag();
  }

  window.onerror = function (message, source, line) {
    noteError(message + ' @' + line);
    return false;
  };

  document.addEventListener('visibilitychange', function () {
    if (document.hidden) diag.backgrounded++;
    renderDiag();
  });

  function load(key) {
    try { return window.localStorage.getItem('gametranslator.' + key) || window.localStorage.getItem('gametranslator.' + key); } catch (e) { return null; }
  }

  function save(key, value) {
    try { window.localStorage.setItem('gametranslator.' + key, String(value)); } catch (e) {}
  }

  function setStatus(id, text, cls) {
    var el = $(id);
    el.textContent = text;
    el.className = cls || '';
  }

  // --- Başlatma parametreleri ---

  function parseParams(raw) {
    if (!raw) return {};
    if (typeof raw === 'object') return raw;
    try {
      return JSON.parse(raw) || {};
    } catch (e) {
      try {
        var unescaped = raw.replace(/\\"/g, '"');
        return JSON.parse(unescaped) || {};
      } catch (e2) {
        var m = /"server"\s*:\s*"([^"]+)"/.exec(raw) || /server[:=]\s*(\S+)/.exec(raw);
        if (m) return { server: m[1] };
        return {};
      }
    }
  }

  // Parametrelerdeki sunucu ve HDMI tercihini uygular; sunucu değiştiyse yeniden bağlanır.
  function applyParams(params) {
    if (params.hdmi >= 1 && params.hdmi <= 4) {
      hdmiPort = Number(params.hdmi);
      save('hdmi', hdmiPort);
      showHdmi(hdmiPort);
    }
    if (params.pairCode) setPairingCode(params.pairCode);
    if (params.server && params.server !== server) {
      save('server', params.server);
      connect(params.server);
    }
  }

  // --- HDMI görüntüsü ---

  function showHdmi(port) {
    setStatus('st-hdmi', String(port));
    var statuses = {
      loading: ['loading', 'muted'],
      ready: ['videoReady', 'ok'],
      playing: ['playing', 'ok'],
      inputError: ['inputError', 'bad'],
      sourceError: ['sourceError', 'bad']
    };
    platform.showHdmi(port, $('video-host'), function (kind) {
      setStatus('st-video', t(statuses[kind][0]), statuses[kind][1]);
    });
  }

  function autoSelectConsole(onNotFound) {
    platform.findConsolePort(function (port, label) {
      if (!port) return onNotFound && onNotFound();
      if (port !== hdmiPort) {
        hdmiPort = port;
        showHdmi(port);
      }
      setStatus('st-hdmi', port + ' — ' + label + ' (' + t('auto') + ')');
    });
  }

  // --- Altyazı ---

  // Kutunun sayıları geçerli mi (0–1 arası, sağ soldan, alt üstten büyük).
  function validBox(box) {
    if (!box || typeof box !== 'object') return null;
    var left = Number(box.left), top = Number(box.top), right = Number(box.right), bottom = Number(box.bottom);
    if (isNaN(left) || isNaN(top) || isNaN(right) || isNaN(bottom)) return null;
    left = Math.max(0, Math.min(0.98, left));
    right = Math.max(left + 0.01, Math.min(1.0, right));
    top = Math.max(0, Math.min(0.98, top));
    bottom = Math.max(top + 0.01, Math.min(1.0, bottom));
    return { left: left, top: top, right: right, bottom: bottom };
  }

  // paragraphs: görev paneli gibi başlık ve maddeli yazılar satır satır, sola yaslı gösterilir.
  function showSubtitle(text, duration, box, paragraphs, source, line) {
    // source: oyunun altyazısının gerçek yeri (örtme yerleşiminde çeviri tam bu alana sığdırılır).
    currentSource = paragraphs ? null : validBox(source);
    currentLine = typeof line === 'number' && line > 0 ? line : 0;
    // Önceki satır artık ayrıca gösterilmez: iki kutu üst üste binmiş gibi görünüyor, aynı cümlenin iki okunuşu
    // da ikinci çeviri gibi duruyordu. Yeni satır eskisinin yerine geçer.
    hidePrevious();
    shownAt = Date.now();
    holdUntil = shownAt + Math.min(HOLD_MAX_MS, 2000 + text.length * 60);
    currentBox = validBox(box);
    setSubtitleText($('subtitle-text'), text, paragraphs);
    $('subtitle-text').style.whiteSpace = paragraphs ? 'pre-line' : '';
    // Maddeli yazılar satır başına yaslanır: soldan sağa dillerde sola, sağdan sola dillerde sağa
    $('subtitle-text').style.textAlign = paragraphs ? (isRtl(text) ? 'right' : 'left') : '';
    $('subtitle').className = '';
    layout();
    setStatus('st-last', text.length > 40 ? text.slice(0, 40) + '…' : text);
    notePlace();
    clearTimeout(hideTimer);
    // Geçersiz ya da çok kısa süre yazıyı gösterir göstermez kaldırmasın.
    var ms = duration > 0 ? Math.max(1000, duration) : Math.min(8000, 2000 + text.length * 60);
    hideTimer = setTimeout(function () { hideSubtitle('timer'); }, ms);
  }

  // Konuşmacı adları ("MARKOS: …", cümle ortasında başlayan ikinci konuşmacı dahil) ayarlarda açıksa ayrı renkte
  // yazılır. Ad büyük harfle başlayan en çok üç sözcüktür ve satır başında ya da bir cümlenin bitiminde durur.
  var SPEAKER = /(^|[.!?…”"]\s+|\n)([A-ZÇĞİÖŞÜÂÎÛ][^\s:.!?]*(?: [A-ZÇĞİÖŞÜÂÎÛ][^\s:.!?]*){0,2}):(?=\s)/g;
  // Metin sağdan sola mı okunur (Arapça, Farsça, İbranice): harflerin çoğunluğuna bakılır; satır "MARKOS:" gibi Latin bir
  // adla başlasa da Arapça söz sağdan sola dizilir. Bilgisayardaki Languages.IsRtlText ve ikinci ekran sayfasıyla aynı kural.
  function isRtl(text) {
    var rtl = (text.match(/[֐-ࣿיִ-﷿ﹰ-﻿]/g) || []).length;
    if (!rtl) return false;
    var letters = (text.match(/[A-Za-zÀ-ɏͰ-ԯ぀-ヿ一-鿿가-힯]/g) || []).length;
    return rtl >= letters;
  }

  // Her konuşmacının kendi rengi (bilgisayar speakerColors listesini gönderir; eski sürüm yalnız speakerColor gönderir).
  // Renk ilk görülme sırasıyla verilir, aynı ad hep aynı renkte kalır; renkler biterse en uzun süredir konuşmayanınki alınır.
  var speakerColors = [], speakerMap = {}, speakerRecent = [];
  function setSpeakerColors(list) {
    list = list || [];
    if (list.join(',') === speakerColors.join(',')) return;
    speakerColors = list;
    speakerMap = {};
    speakerRecent = [];
  }
  function colorForSpeaker(name) {
    if (!speakerColors.length) return speakerColor;
    var key = String(name).toUpperCase();
    var at = speakerRecent.indexOf(key);
    if (at >= 0) speakerRecent.splice(at, 1);
    else {
      var used = {}, free = null, k, i;
      for (k in speakerMap) used[speakerMap[k]] = true;
      for (i = 0; i < speakerColors.length; i++) if (!used[speakerColors[i]]) { free = speakerColors[i]; break; }
      if (free === null) { var oldest = speakerRecent.shift(); free = speakerMap[oldest]; delete speakerMap[oldest]; }
      speakerMap[key] = free;
    }
    speakerRecent.push(key);
    return speakerMap[key];
  }

  // --- Kumanda tuşları ---
  // Bilgisayar tuş simgesini görüntüden tanıyıp metne koyar ("Tırmanmak için ✕ basılı tut", "R2"); TV bunları
  // PlayStation tuşu gibi çizer: yüz tuşları kendi renginde dairede, omuz tuşları yuvarlak köşeli kutuda.
  // Xbox: Ⓐ Ⓑ Ⓧ Ⓨ koyu dairede kendi renginde harf; LB / RT / LS gibi tuşlar L1 gibi kutuda; ⧉ (View) ve ☰ (Menu)
  // koyu dairede çizilir. Sözcük sınırı büyük-küçük harfe duyarlıdır: "BLT", "LBS", "lb", "Alt" tuş sayılmaz.
  var BUTTON = /(✕|×|✖|○|◯|△|□|✜|▦|⧉|☰|[↑↓←→]|[Ⓐ-Ⓩ]|\b(?:L[123]|R[123]|[LR][BTS]|OPTIONS|TOUCHPAD)\b)/g;
  var FACE = { '✕': 'cross', '×': 'cross', '✖': 'cross', '○': 'circle', '◯': 'circle', '△': 'triangle', '□': 'square' };
  var XBOX = { 'Ⓐ': 'a', 'Ⓑ': 'b', 'Ⓧ': 'x', 'Ⓨ': 'y' };

  function buttonIcon(token) {
    var icon = document.createElement('span');
    var face = FACE[token];
    if (face) {
      icon.className = 'btn btn-face btn-' + face;
      // ○ ve □ yazı tipinde dairenin içinde çok küçük kalıyor: CSS ile çizilir (style.css .btn-circle::after).
      icon.textContent = { cross: '✕', circle: '', triangle: '△', square: '' }[face];
    } else if (XBOX[token]) {
      icon.className = 'btn btn-face btn-xbox btn-xbox-' + XBOX[token];
      icon.textContent = XBOX[token].toUpperCase();
    } else if (token === '⧉' || token === '☰') {
      // View ve Menu işaretleri her yazı tipinde yok: CSS ile çizilir (.btn-view, .btn-menu).
      icon.className = 'btn btn-face btn-xbox ' + (token === '⧉' ? 'btn-view' : 'btn-menu');
      icon.textContent = '';
    } else if (/^[LR](?:[123]|[BTS])$/.test(token)) {
      icon.className = 'btn btn-shoulder';
      icon.textContent = token;
    } else if (token === 'OPTIONS' || token === 'TOUCHPAD') {
      icon.className = 'btn btn-wide';
      icon.textContent = token === 'OPTIONS' ? 'OPTIONS' : '▦';
    } else {
      // Yön tuşu, dokunmatik yüzey, harita işareti
      icon.className = 'btn btn-face btn-plain';
      icon.textContent = token;
    }
    return icon;
  }

  // Metni tuş simgeleriyle birlikte ekler (yalnız textContent ve öğe kullanılır; metin HTML olarak yorumlanmaz).
  function appendWithButtons(el, text) {
    var last = 0, match;
    BUTTON.lastIndex = 0;
    while ((match = BUTTON.exec(text)) !== null) {
      if (match.index > last) el.appendChild(document.createTextNode(text.slice(last, match.index)));
      el.appendChild(buttonIcon(match[0]));
      last = BUTTON.lastIndex;
    }
    if (last < text.length) el.appendChild(document.createTextNode(text.slice(last)));
  }

  function setTextWithButtons(el, text) {
    el.textContent = '';
    appendWithButtons(el, text);
  }

  // Ek alanda oyunun renkli yazdığı sözcük aynı renkte gösterilir: bilgisayar onu "⁅#rrggbb|metin⁆" diye işaretler.
  var COLORED = /⁅(#[0-9a-fA-F]{6})\|([^⁆]*)⁆/g;
  function setColoredText(el, text) {
    el.textContent = '';
    var last = 0, match;
    COLORED.lastIndex = 0;
    while ((match = COLORED.exec(text)) !== null) {
      if (match.index > last) appendWithButtons(el, text.slice(last, match.index));
      var part = document.createElement('span');
      part.style.color = match[1];
      appendWithButtons(part, match[2]);
      el.appendChild(part);
      last = COLORED.lastIndex;
    }
    if (last < text.length) appendWithButtons(el, text.slice(last));
  }

  function setSubtitleText(el, text, paragraphs) {
    el.dir = isRtl(text) ? 'rtl' : 'ltr';
    if (!speakerColor || paragraphs) {
      setTextWithButtons(el, text);
      return;
    }
    el.textContent = '';
    var last = 0, match;
    SPEAKER.lastIndex = 0;
    while ((match = SPEAKER.exec(text)) !== null) {
      var nameStart = match.index + match[1].length;
      if (nameStart > last) appendWithButtons(el, text.slice(last, nameStart));
      var name = document.createElement('span');
      name.style.color = colorForSpeaker(match[2]);
      name.textContent = match[2] + ':';
      el.appendChild(name);
      last = SPEAKER.lastIndex;
    }
    if (last < text.length) appendWithButtons(el, text.slice(last));
  }

  // Yazının ekrandaki gerçek yeri ve görünürlüğü (tanı için).
  function notePlace() {
    var el = $('subtitle-text');
    var rect = el.getBoundingClientRect();
    var height = document.documentElement.clientHeight || window.innerHeight || 0;
    diag.place = 'y ' + Math.round(rect.top) + '-' + Math.round(rect.bottom) + '/' + height + ' ' +
      window.getComputedStyle($('subtitle')).visibility + ' f' + window.getComputedStyle(el).fontSize;
    renderDiag();
  }

  // reason: yazıyı neyin kaldırdığı; panelde görünen süreyle birlikte sebebi gösterir.
  function hideSubtitle(reason) {
    clearTimeout(hideTimer);
    if ($('subtitle').className !== 'hidden') {
      diag.lastHide = (reason || '?') + ' ' + (Date.now() - shownAt) + 'ms';
      renderDiag();
    }
    $('subtitle').className = 'hidden';
    $('subtitle-cover').className = 'hidden';
    hidePrevious();
  }

  // Bilgisayardan gelen "temizle": yazı okunacak kadar görünmediyse kalan süre dolunca kaldırılır.
  function onClear() {
    diag.clears++;
    renderDiag();
    var left = holdUntil - Date.now();
    if (left <= 0 || $('subtitle').className === 'hidden') return hideSubtitle('clear');
    clearTimeout(hideTimer);
    hideTimer = setTimeout(function () { hideSubtitle('clear-held'); }, left);
  }

  function showPrevious(text) {
    setTextWithButtons($('subtitle-prev-text'), text);
    $('subtitle-prev').className = '';
    clearTimeout(previousTimer);
    previousTimer = setTimeout(hidePrevious, PREVIOUS_HOLD_MS);
  }

  function hidePrevious() {
    clearTimeout(previousTimer);
    $('subtitle-prev').className = 'hidden';
  }

  // --- Ekranı çevir ---
  // Bilgisayar ekranın tamamını okuyup her yazı grubunun çevirisini yeriyle gönderir. Her çeviri kendi İngilizce
  // yazısını örter; yazı boyu o yazının satır yüksekliğinden seçilir, Türkçe uzun gelirse sığana kadar küçülür.

  var screenTimer = null;
  var SCREEN_PAD = 0.004;
  var SCREEN_MIN_FONT = 14;

  function showScreen(items, duration) {
    var host = $('screen');
    // "Ekran çevriliyor…" yazısı sonuçların üstünde kalmasın.
    hideSubtitle('screen');
    host.innerHTML = '';
    host.className = '';
    var width = window.innerWidth || 1920;
    var height = window.innerHeight || 1080;
    for (var i = 0; i < (items || []).length; i++) {
      var item = items[i];
      var box = validBox(item && item.box);
      if (!box || !item.text) continue;
      var el = document.createElement('div');
      el.className = item.paragraphs === true ? 'item paragraphs' : 'item';
      setTextWithButtons(el, item.text);
      var left = Math.max(0, box.left - SCREEN_PAD);
      var top = Math.max(0, box.top - SCREEN_PAD);
      var boxHeight = (box.bottom - box.top + 2 * SCREEN_PAD) * height;
      el.style.left = (left * 100) + '%';
      el.style.top = (top * 100) + '%';
      el.style.width = Math.max(80, (Math.min(1, box.right + SCREEN_PAD) - left) * width) + 'px';
      el.style.minHeight = Math.round(boxHeight) + 'px';
      var line = typeof item.line === 'number' && item.line > 0 ? item.line * height : box.bottom * height - box.top * height;
      var size = Math.max(SCREEN_MIN_FONT, Math.min(96, Math.round(line * 0.95)));
      el.style.fontSize = size + 'px';
      host.appendChild(el);
      // Türkçe çoğu zaman İngilizceden uzundur: kutu biraz uzayabilir, daha fazlası için yazı küçülür.
      var limit = Math.max(boxHeight * 1.5, line * 2.6);
      while (el.scrollHeight > limit && size > SCREEN_MIN_FONT) {
        size -= 2;
        el.style.fontSize = size + 'px';
      }
    }
    clearTimeout(screenTimer);
    screenTimer = setTimeout(hideScreen, duration || 20000);
  }

  function hideScreen() {
    clearTimeout(screenTimer);
    $('screen').className = 'hidden';
    $('screen').innerHTML = '';
  }

  // --- Ek alanlar ---
  // Bilgisayar altyazının yanında ekranın başka yazılarını da (görev yazısı, ipucu kutusu, telefon mesajı) sürekli okur ve
  // her alanın çevirisini "region" olayıyla gönderir: {id, text, box, line}. Çeviri İngilizce yazının tam üstünü örter;
  // altyazının yazı tipi, rengi ve kalınlığıyla yazılır, Türkçe uzun gelirse sığana kadar küçülür. Zemini altyazınınkinden
  // bir ton açık gridir. Boş "text" o alanın kutusunu, "region-clear" hepsini kaldırır. Ana altyazıya dokunulmaz.

  var regionBoxes = {};
  // Ek alan görünümü (bilgisayardaki Okuma Alanı ayarları): zemin koyuluğu (0–100), yazı boyu (%), yazı rengi ("" altyazınınki).
  var regionBackground = 100, regionScale = 100, regionColor = '';
  var REGION_PAD = 0.004;
  var REGION_MIN_FONT = 14;
  var REGION_MAX_FONT = 56;

  function showRegion(data) {
    var id = data && typeof data.id === 'string' ? data.id : '';
    if (!id) return;
    var box = validBox(data.box);
    if (!data.text || !box) return hideRegion(id);
    var el = regionBoxes[id];
    if (!el) {
      el = document.createElement('div');
      el.className = 'region';
      $('regions').appendChild(el);
      regionBoxes[id] = el;
    }
    $('regions').className = '';
    var width = window.innerWidth || 1920;
    var height = window.innerHeight || 1080;
    // Altyazının görünüşü: yazı tipi, renk, kalınlık (Ayarlar'daki Altyazı Görünümü).
    var subtitle = $('subtitle-text');
    el.style.fontFamily = subtitle.style.fontFamily || '';
    el.style.color = regionColor || subtitle.style.color || '#fff';
    el.style.background = 'rgba(28, 28, 32, ' + (regionBackground / 100).toFixed(2) + ')';
    // Saydam zeminde yazı oyunun üstünde de okunsun diye gölge güçlenir.
    el.style.textShadow = regionBackground < 70 ? '0 1px 3px #000, 0 0 6px rgba(0, 0, 0, 0.9)' : '';
    el.style.fontWeight = subtitle.style.fontWeight || '600';
    setColoredText(el, data.text);
    el.dir = isRtl(data.text) ? 'rtl' : 'ltr';
    // Ortalı yazı (alttaki görev satırı) ortalı, köşedeki yazı sola yaslı kalır.
    var center = (box.left + box.right) / 2;
    el.style.textAlign = Math.abs(center - 0.5) < 0.12 ? 'center' : (el.dir === 'rtl' ? 'right' : 'left');
    var left = Math.max(0, box.left - REGION_PAD);
    var top = Math.max(0, box.top - REGION_PAD);
    var boxWidth = (Math.min(1, box.right + REGION_PAD) - left) * width;
    var boxHeight = (Math.min(1, box.bottom + REGION_PAD) - top) * height;
    var line = typeof data.line === 'number' && data.line > 0 ? data.line * height : boxHeight;
    var size = Math.max(REGION_MIN_FONT, Math.min(REGION_MAX_FONT * 1.5, Math.round(line * 0.95 * regionScale / 100)));
    el.style.top = (top * 100) + '%';
    el.style.minHeight = Math.round(boxHeight) + 'px';
    // Oyundaki yazı tek satırsa çeviri de tek satır kalır (görev yazısı, tuş çubuğu): alt satıra geçmez; kutu en çok
    // %35 genişler (ortalı yazı iki yana, sağdaki yazı sola doğru), o da yetmezse yazı küçülür.
    var single = data.text.indexOf('\n') < 0 && (box.bottom - box.top) * height < line * 1.6;
    var boxLeft = left * width;
    if (single) {
      var grown = Math.min(width - 4, boxWidth * 1.35);
      var start = Math.abs(center - 0.5) < 0.12 ? boxLeft - (grown - boxWidth) / 2
        : center > 0.5 ? boxLeft - (grown - boxWidth) : boxLeft;
      start = Math.max(2, Math.min(width - grown - 2, start));
      el.style.whiteSpace = 'nowrap';
      el.style.left = (start / width * 100) + '%';
      el.style.width = Math.round(grown) + 'px';
      el.style.fontSize = size + 'px';
      while (el.scrollWidth > el.clientWidth + 1 && size > REGION_MIN_FONT) {
        size -= 1;
        el.style.fontSize = size + 'px';
      }
      return;
    }
    el.style.whiteSpace = '';
    el.style.left = (left * 100) + '%';
    el.style.width = Math.max(60, Math.round(boxWidth)) + 'px';
    el.style.fontSize = size + 'px';
    // Çok satırlı yazı: Türkçe çoğu zaman İngilizceden uzundur; kutu biraz uzayabilir, daha fazlası için yazı küçülür.
    var limit = Math.max(boxHeight * 1.35, line * 2.4);
    while (el.scrollHeight > limit && size > REGION_MIN_FONT) {
      size -= 2;
      el.style.fontSize = size + 'px';
    }
  }

  function hideRegion(id) {
    var el = regionBoxes[id];
    if (!el) return;
    delete regionBoxes[id];
    $('regions').removeChild(el);
  }

  function hideRegions() {
    for (var id in regionBoxes) {
      if (Object.prototype.hasOwnProperty.call(regionBoxes, id)) $('regions').removeChild(regionBoxes[id]);
    }
    regionBoxes = {};
    $('regions').className = 'hidden';
  }

  // Konum hem GameTranslator uygulamasından hem kumandanın oklarıyla ayarlanır. Kumandayla
  // seçilen konum, uygulamadaki ayar değişene kadar korunur (son değiştiren geçerlidir).
  function setBottom(percent) {
    bottomPercent = Math.max(0, Math.min(85, percent));
    layout();
  }

  // Katman modu (Android TV; CouchSubs #473): HDMI'yı uygulama değil TV'nin kendi giriş ekranı çizer ve resmi çoğu TV'de
  // kenar taşmasıyla (overscan) %5'e kadar büyütür. İngilizce satırın yeri bilgisayarın gördüğü karedeki yeridir; ekranda
  // daha geniş ve kenara doğru kaymış durur. Örtü kareye göre çizilince İngilizce satırdan dar kalıyor, yazı yanlardan
  // görünüyordu. Katmanda kutu ekran ortasına göre büyütülür ve örtüye biraz ek pay verilir; uygulama içinde değişmez.
  var OVERLAY_ZOOM = 1.05;
  var OVERLAY_PAD = 0.01;

  function isOverlay() {
    return !!(document.body && document.body.classList && document.body.classList.contains('overlay'));
  }

  // Karedeki kutunun ekrandaki yeri: katmanda ekran ortasına göre büyütülmüş, uygulama içinde aynı.
  function screenBox(box, overlay) {
    if (!box || !overlay) return box;
    function at(value) { return Math.max(0, Math.min(1, 0.5 + (value - 0.5) * OVERLAY_ZOOM)); }
    return { left: at(box.left), top: at(box.top), right: at(box.right), bottom: at(box.bottom) };
  }

  // Altyazıyı seçilen yerleşime göre konumlar. İngilizce altyazının yeri bilinmiyorsa sabit yükseklik kullanılır.
  function layout() {
    var el = $('subtitle');
    var cover = $('subtitle-cover');
    var overlay = isOverlay();
    var box = placement === 'fixed' || !currentBox ? null : screenBox(currentBox, overlay);

    el.style.left = '4%';
    el.style.right = '4%';
    el.style.top = 'auto';
    el.style.bottom = Math.max(2, Math.min(88, bottomPercent)) + '%';
    el.style.transform = 'none';
    el.style.webkitTransform = 'none';
    cover.className = 'hidden';
    unfit();

    // Altyazı yokken veya kutu tanımlı değilken örtü tek başına kalmasın
    if (!box || el.className === 'hidden') return;

    var mode = placement;
    // Ekranın kenarında yer yoksa öbür yana geçilir.
    if (mode === 'below' && box.bottom > 0.88) mode = 'above';
    if (mode === 'above' && box.top < 0.12) mode = 'below';

    if (mode === 'cover' && currentSource) {
      fitToSource(el, cover, screenBox(currentSource, overlay));
    } else if (mode === 'cover') {
      // İngilizce altyazının tam üstünü örten koyu zemin
      var padX = 0.02 + (overlay ? OVERLAY_PAD : 0); // Yatayda %2 pay (katmanda %3)
      var padY = 0.015 + (overlay ? OVERLAY_PAD : 0); // Dikeyde %1.5 pay (katmanda %2.5)
      var cLeft = Math.max(0.01, box.left - padX);
      var cTop = Math.max(0.01, box.top - padY);
      var cRight = Math.min(0.99, box.right + padX);
      var cBottom = Math.min(0.99, box.bottom + padY);

      cover.style.left = (cLeft * 100).toFixed(2) + '%';
      cover.style.top = (cTop * 100).toFixed(2) + '%';
      cover.style.width = ((cRight - cLeft) * 100).toFixed(2) + '%';
      cover.style.height = ((cBottom - cTop) * 100).toFixed(2) + '%';
      cover.className = '';

      // Türkçe çeviri bu örtünün tam ortasına dikeyde oturur
      var centerBottom = (1.0 - (box.top + box.bottom) / 2.0) * 100.0;
      el.style.top = 'auto';
      el.style.bottom = Math.max(2, Math.min(92, centerBottom)).toFixed(2) + '%';
      el.style.transform = 'translateY(50%)';
      el.style.webkitTransform = 'translateY(50%)';
    } else if (mode === 'above') {
      // İngilizce yazının hemen üstünde (İngilizce yazıyı kapatmaz)
      cover.className = 'hidden';
      var aboveBottom = (1.0 - box.top) * 100.0 + 1.5;
      el.style.top = 'auto';
      el.style.bottom = Math.max(5, Math.min(94, aboveBottom)).toFixed(2) + '%';
      el.style.transform = 'none';
      el.style.webkitTransform = 'none';
    } else if (mode === 'below') {
      // İngilizce yazının hemen altında
      cover.className = 'hidden';
      var belowTop = box.bottom * 100.0 + 1.5;
      el.style.bottom = 'auto';
      el.style.top = Math.max(5, Math.min(94, belowTop)).toFixed(2) + '%';
      el.style.transform = 'none';
      el.style.webkitTransform = 'none';
    }
  }

  // Çeviriyi oyunun altyazısının kapladığı alana sığdırır: aynı genişlikte sarılır, yazı boyu alana sığan en büyük
  // boydur (ayarlardaki boyun 0,6–1,6 katı arasında). Böylece çeviri oyunun altyazısıyla aynı yerde, aynı satır
  // düzeninde ve hemen hemen aynı boyda durur; zemin tek parçadır. En küçük boyda da sığmıyorsa zemin yazıya göre büyür.
  function fitToSource(el, cover, box) {
    // Katmanda örtüye ek pay (TV resmi hiç büyütmese de büyütülmüş kutu ile bu pay İngilizce satırı kaplar).
    var extra = isOverlay() ? OVERLAY_PAD : 0;
    var padX = 0.008 + extra, padY = 0.006 + extra;
    var left = Math.max(0, box.left - padX), right = Math.min(1, box.right + padX);
    var top = Math.max(0, box.top - padY), bottom = Math.min(1, box.bottom + padY);
    // Çok dar altyazıda (tek sözcük) çeviri en az bu kadar yer bulur.
    var minWidth = 0.16;
    if (right - left < minWidth) {
      var center = (left + right) / 2;
      left = Math.max(0, center - minWidth / 2);
      right = Math.min(1, center + minWidth / 2);
    }
    // Zemin önce oyunun altyazısının yerine konur; ölçüler ondan alınır (yüzde ve piksel karışmasın).
    var place = function (l, t, r, b) {
      cover.style.left = (l * 100).toFixed(3) + '%';
      cover.style.top = (t * 100).toFixed(3) + '%';
      cover.style.width = ((r - l) * 100).toFixed(3) + '%';
      cover.style.height = ((b - t) * 100).toFixed(3) + '%';
    };
    place(left, top, right, bottom);
    // Oyunun altyazısı alttan hiç görünmesin: zemin tam opaktır.
    if (!fitted) coverBackground = cover.style.background;
    cover.style.background = 'rgb(10, 10, 12)';
    cover.className = '';
    var area = cover.getBoundingClientRect();
    var perX = area.width / (right - left), perY = area.height / (bottom - top);

    var text = $('subtitle-text');
    el.style.left = (left * 100).toFixed(3) + '%';
    el.style.right = ((1 - right) * 100).toFixed(3) + '%';
    el.style.bottom = 'auto';
    el.style.top = (((top + bottom) / 2) * 100).toFixed(3) + '%';
    el.style.transform = 'translateY(-50%)';
    el.style.webkitTransform = 'translateY(-50%)';
    text.style.padding = '0 6px';
    text.style.lineHeight = '1.2';

    // En büyük boy oyunun altyazısının boyudur (satır yüksekliği biliniyorsa); bilinmiyorsa ayarlardaki boy.
    var base = baseFontSize || 46;
    var low = Math.max(16, Math.round(base * 0.55));
    var high = currentLine > 0 ? Math.round(currentLine * perY * 1.05) : Math.round(base * 1.15);
    high = Math.max(low, Math.min(Math.round(base * 1.6), high));
    var fits = function (size) {
      text.style.fontSize = size + 'px';
      var rect = text.getBoundingClientRect();
      return rect.width <= area.width + 1 && rect.height <= area.height + 1;
    };
    var best = low;
    if (fits(high)) best = high;
    else if (fits(low)) {
      var a = low, b = high;
      while (b - a > 1) {
        var mid = Math.floor((a + b) / 2);
        if (fits(mid)) a = mid; else b = mid;
      }
      best = a;
    }
    text.style.fontSize = best + 'px';

    // Yazı en küçük boyda da taşıyorsa zemin onu da içine alacak kadar büyür (tek parça kalır).
    var rect = text.getBoundingClientRect();
    var growTop = Math.max(0, area.top - rect.top + 2) / perY, growBottom = Math.max(0, rect.bottom - area.bottom + 2) / perY;
    var growLeft = Math.max(0, area.left - rect.left + 2) / perX, growRight = Math.max(0, rect.right - area.right + 2) / perX;
    if (growTop || growBottom || growLeft || growRight)
      place(Math.max(0, left - growLeft), Math.max(0, top - growTop), Math.min(1, right + growRight), Math.min(1, bottom + growBottom));
    fitted = true;
  }

  // Sığdırma yerleşiminden çıkınca yazının ayarlardaki boyu ve boşlukları geri gelir.
  function unfit() {
    if (!fitted) return;
    fitted = false;
    var text = $('subtitle-text');
    $('subtitle-cover').style.background = coverBackground;
    text.style.padding = '';
    text.style.lineHeight = '';
    if (baseFontSize) text.style.fontSize = baseFontSize + 'px';
  }

  // Bazı TV'lerde sabit konumun ekran dışına taşmasını engeller.
  function keepOnScreen(el, cover) {
    if (placement === 'fixed') {
      bottomPercent = Math.max(2, Math.min(85, bottomPercent));
      el.style.bottom = bottomPercent + '%';
    }
  }

  function applyStyle(style) {
    if (typeof style.regionBackground === 'number') regionBackground = Math.max(0, Math.min(100, style.regionBackground));
    if (typeof style.regionScale === 'number') regionScale = Math.max(70, Math.min(150, style.regionScale));
    if (typeof style.regionColor === 'string') regionColor = /^#[0-9A-Fa-f]{6}$/.test(style.regionColor) ? style.regionColor : '';
    if (style.fontSize) {
      baseFontSize = style.fontSize;
      $('subtitle-text').style.fontSize = style.fontSize + 'px';
      $('subtitle-prev-text').style.fontSize = Math.round(style.fontSize * 0.8) + 'px';
    }
    if (style.color) {
      $('subtitle-text').style.color = style.color;
      $('subtitle-prev-text').style.color = style.color;
    }
    if (PLACEMENTS[style.placement]) placement = style.placement;
    if (typeof style.speakerColor === 'string') speakerColor = style.speakerColor;
    setSpeakerColors(speakerColor && style.speakerColors instanceof Array ? style.speakerColors : []);
    if (typeof style.background === 'number') {
      var alpha = Math.max(0, Math.min(100, style.background)) / 100;
      $('subtitle-text').style.background = 'rgba(0, 0, 0, ' + alpha + ')';
      $('subtitle-prev-text').style.background = 'rgba(0, 0, 0, ' + (alpha * 0.83).toFixed(2) + ')';
      var coverEl = $('subtitle-cover');
      // Örtü İngilizce altyazıyı tamamen kapatmalı: %92 koyulukta beyaz yazı soluk da olsa seçiliyordu.
      if (coverEl) coverEl.style.background = 'rgb(10, 10, 12)';
    }
    if (typeof style.bold === 'boolean') {
      $('subtitle-text').style.fontWeight = style.bold ? '700' : '600';
      $('subtitle-prev-text').style.fontWeight = style.bold ? '700' : '600';
    }
    if (style.bottomPercent >= 0) {
      bottomPercent = Math.max(0, Math.min(92, Number(style.bottomPercent)));
    }
    if (typeof style.fontFamily === 'string') applyFont(style.fontFamily, style.fontUrl);
    layout();
  }

  // Altyazı fontu: bilgisayar kurulu fontun dosyasını fontUrl'den verir; dosya yoksa ad denenir, o da yoksa standart yazı.
  var fontKey = '';
  var standardFont = null;
  function applyFont(family, url) {
    var key = family + '|' + (url || '');
    if (key === fontKey) return;
    fontKey = key;
    var text = $('subtitle-text');
    var prev = $('subtitle-prev-text');
    if (standardFont === null) standardFont = window.getComputedStyle(text).fontFamily || 'sans-serif';
    var tag = document.getElementById('subtitle-font-face');
    if (!tag) {
      tag = document.createElement('style');
      tag.id = 'subtitle-font-face';
      document.head.appendChild(tag);
    }
    var name = '';
    if (url && server) {
      name = 'GTFont' + url.replace(/[^a-z0-9]/gi, '');
      var source = "url('" + server + url + "')";
      // Samsung (Tizen) varsayılan güvenlik politikası sayfaya eklenen <style> kuralını uygulamıyor (style-src 'self'):
      // font bu yüzden TV'de hiç değişmiyordu. FontFace bu kurala takılmaz; yoksa eski yola dönülür.
      if (window.FontFace && document.fonts && document.fonts.add) {
        tag.textContent = '';
        loadFont(name, source);
      } else {
        tag.textContent = "@font-face { font-family: '" + name + "'; src: " + source + "; font-weight: 100 900; }";
      }
    } else {
      tag.textContent = '';
      name = family.replace(/['"\\]/g, '');
    }
    var value = name ? "'" + name + "', " + standardFont : '';
    text.style.fontFamily = value;
    prev.style.fontFamily = value;
  }

  // Font indirilip sayfaya eklenir; inince yazı yeniden yerleştirilir (genişliği değişir). Hata tanı satırında görünür.
  function loadFont(name, source) {
    var face;
    try {
      face = new FontFace(name, source, { weight: '100 900' });
    } catch (err) {
      // Eski tarayıcılar kalınlık aralığını tanımaz
      try { face = new FontFace(name, source); } catch (err2) { noteError('font: ' + err2.message); return; }
    }
    face.load().then(function (loaded) {
      document.fonts.add(loaded);
      fontStatus = 'font ok';
      layout();
    }, function (err) {
      fontStatus = 'font hata';
      noteError('font: ' + (err && err.message ? err.message : err));
    });
  }
  var fontStatus = '';

  function nudgeSubtitle(step) {
    // Yer oyundaki altyazıya bağlıysa kumandayla taşınmaz.
    if (placement !== 'fixed') return;
    setBottom(bottomPercent + step);
    save('bottom', bottomPercent);
    // Nereye gittiği görülsün diye yazı yoksa örnek gösterilir.
    if ($('subtitle').className === 'hidden') showSubtitle(t('positionPreview'), 2500);
  }

  // --- Sunucu bağlantısı (Server-Sent Events) ---

  function onEvent(name, handler) {
    eventSource.addEventListener(name, function (e) {
      var data;
      try {
        data = JSON.parse(e.data);
      } catch (err) {
        noteError(name + ': bad json');
        return;
      }
      try {
        handler(data);
      } catch (err) {
        noteError(name + ': ' + err.message);
      }
    });
  }

  function normalizePairingCode(value) {
    var digits = String(value == null ? '' : value)
      .replace(/[٠-٩۰-۹]/g, function (ch) {
        var code = ch.charCodeAt(0);
        return String(code >= 0x06F0 ? code - 0x06F0 : code - 0x0660);
      })
      .replace(/[\s-]/g, '');
    return /^[0-9]{6}$/.test(digits) ? digits : null;
  }

  function setPairingCode(value) {
    pairingCode = normalizePairingCode(value) || '';
    save('psLinkPairCode', pairingCode);
    var field = $('pslink-code');
    if (field) field.value = pairingCode;
    return !!pairingCode;
  }

  // Exchange the six-digit PS-Link pairing code for a random, short-lived SSE token.
  // The code is sent in a POST body (never in an URL); EventSource only receives the token.
  function requestSseToken(address, done) {
    var request = new XMLHttpRequest();
    var finished = false;
    function finish(error, token, expiresInSeconds) {
      if (finished) return;
      finished = true;
      done(error, token, expiresInSeconds);
    }
    request.open('POST', address + '/events-token', true);
    request.timeout = 10000;
    request.setRequestHeader('Content-Type', 'application/json');
    request.onload = function () {
      if (request.status !== 200) return finish(t('pairingRejected') + ' (' + request.status + ')');
      try {
        var result = JSON.parse(request.responseText || '{}');
        if (!result.token || !/^[a-f0-9]{64}$/.test(result.token)) return finish(t('invalidToken'));
        finish(null, result.token, Number(result.expiresInSeconds) || 43200);
      } catch (e) { finish(t('invalidToken')); }
    };
    request.onerror = function () { finish(t('cannotReach')); };
    request.ontimeout = function () { finish(t('pairingTimeout')); };
    try { request.send(JSON.stringify({ code: pairingCode })); } catch (e) { finish(t('pairingSendFailed')); }
  }

  function connect(address) {
    if (demoRunning()) stopDemo();
    connectGeneration++;
    clearTimeout(tokenRefreshTimer);
    tokenRefreshTimer = null;
    if (eventSource) { eventSource.close(); eventSource = null; }
    if (address !== server) {
      failures = 0;
      serverActive = false;
    }
    lastSubtitleAt = Date.now();
    server = address;
    save('server', address);
    $('waiting').className = 'hidden';
    setStatus('st-server', address);
    if (!window.EventSource) {
      setStatus('st-conn', t('noEventSource'), 'bad');
      return;
    }
    if (!pairingCode) {
      setStatus('st-conn', t('pairCodeRequired'), 'bad');
      showPanel(true);
      var field = $('pslink-code');
      if (field) field.focus();
      return;
    }

    var generation = connectGeneration;
    setStatus('st-conn', t('authenticating'), 'muted');
    requestSseToken(address, function (error, token, expiresInSeconds) {
      if (generation !== connectGeneration) return;
      if (error || !token) {
        setStatus('st-conn', error || t('pairingFailed'), 'bad');
        showPanel(true);
        return;
      }
      eventSource = new EventSource(address + '/events?token=' + encodeURIComponent(token));
      // The phone's SSE token expires after 12h. Renew before expiry without asking for the code again.
      var safeTtl = Math.max(900, Number(expiresInSeconds) || 43200);
      var refreshDelay = Math.max(60000, (safeTtl - 600) * 1000);
      tokenRefreshTimer = setTimeout(function () {
        if (generation === connectGeneration && server === address) {
          setStatus('st-conn', t('tokenRefreshing'), 'muted');
          connect(address);
        }
      }, refreshDelay);
      eventSource.onopen = function () {
        if (generation !== connectGeneration) return;
        failures = 0;
        cancelScan();
        watchIdle();
        clearTimeout(dropTimer);
        dropTimer = null;
        setStatus('st-conn', t('connected'), 'ok');
      };
      eventSource.onerror = function () {
        if (generation !== connectGeneration) return;
        // A brief drop does not immediately clear the subtitle; EventSource retries this token.
        diag.drops++;
        renderDiag();
        if (dropTimer === null) {
          dropTimer = setTimeout(function () {
            dropTimer = null;
            hideSubtitle('drop');
            hideScreen();
          }, DROP_HIDE_MS);
        }
        setStatus('st-conn', t('reconnecting'), 'bad');
        noteFailure();
      };
      onEvent('subtitle', function (data) {
        diag.subtitles++;
        lastSubtitleAt = Date.now();
        renderDiag();
        if (data.text) showSubtitle(data.text, data.duration, data.box, data.paragraphs === true, data.source, data.line);
      });
      onEvent('clear', onClear);
      // The PS-Link bridge is caption-only. Original HDMI selection and overlay events remain intact.
      onEvent('screen', function (data) { showScreen(data.items, data.duration); });
      onEvent('screen-clear', hideScreen);
      onEvent('region', showRegion);
      onEvent('region-clear', hideRegions);
      onEvent('style', applyStyle);
      onEvent('speech', function (data) { if (data.url) playSpeech(server + data.url); });
      onEvent('speech-stop', stopSpeech);
    });
  }

  // --- Türkçe dublaj ---
  // Bilgisayar her cümleyi seslendirip adresini gönderir; TV oyunun sesiyle birlikte çalar. Bilgisayar sıradakini
  // bu ses bitince gönderir; yine de üst üste gelirse eskisi kesilir.

  var speech = null;

  function playSpeech(url) {
    stopSpeech();
    try {
      speech = new Audio(url);
      var played = speech.play();
      if (played && played.catch) played.catch(function () { speech = null; });
    } catch (e) {
      speech = null;
    }
  }

  function stopSpeech() {
    if (!speech) return;
    try { speech.pause(); } catch (e) { /* yok */ }
    speech = null;
  }

  // --- Bilgisayarı ağda bulma ---
  // Bilgisayar TV uygulamasını açamıyorsa adres gelmez; kayıtlı adres de eskiyebilir (bilgisayarın IP'si değişti).
  // Uygulama o zaman ağı tarar: TV'nin kendi ağını (adresini söyleyebiliyorsa) ve kayıtlı adresin ağını. Kayıtlı adres
  // art arda FAILS_BEFORE_SCAN kez yanıt vermezse tarama kısa süre içinde başlar (CouchSubs aff58ea). LG webOS'ta
  // platform.localAddress yoktu; tarama hiç başlamıyor, TV eski adreste sonsuza dek bekliyordu.

  var SERVER_PORT = 8765;
  var SCAN_PARALLEL = 24;
  var SCAN_TIMEOUT_MS = 1200;
  var SCAN_PAUSE_MS = 30000;
  var SCAN_SOON_MS = 3000;
  var FAILS_BEFORE_SCAN = 3;
  var scanTimer = null;
  var scanDue = 0;
  var scanning = false;
  var failures = 0;
  // Ağda birden çok GameTranslator olabilir (bilgisayardaki uygulama açık dururken telefonla çeviri): TV ilk bulduğuna
  // bağlanıp altyazısız kalıyordu. Sunucu /hello yanıtında "active" (çeviri çalışıyor) bildirir; bağlı sunucu çeviri
  // yapmıyor ve bir süredir altyazı gelmiyorsa ağ yeniden taranır, çeviri yapan başka sunucuya geçilir.
  var IDLE_RESCAN_MS = 30000;
  var serverActive = false;
  var lastSubtitleAt = 0;
  var idleTimer = null;

  function isOpen() { return !!eventSource && eventSource.readyState === 1; }

  function watchIdle() {
    if (idleTimer !== null) return;
    idleTimer = setInterval(function () {
      if (!isOpen() || scanning || Date.now() - lastSubtitleAt < IDLE_RESCAN_MS) return;
      var current = server;
      probe(current, function (ok, active) {
        if (current !== server) return;
        serverActive = ok && active;
        if (!serverActive && isOpen()) scanForServer();
      });
    }, IDLE_RESCAN_MS);
  }

  // Bekleyen tarama daha erken başlayacaksa korunur; EventSource birkaç saniyede bir yeniden denediği için sayaç
  // baştan kurulursa tarama hiç başlamazdı.
  function scheduleScan(delay) {
    if (scanning) return;
    if (delay === undefined) delay = SCAN_PAUSE_MS;
    var due = Date.now() + delay;
    if (scanTimer !== null && scanDue <= due) return;
    clearTimeout(scanTimer);
    scanDue = due;
    scanTimer = setTimeout(function () {
      scanTimer = null;
      scanForServer();
    }, delay);
  }

  function cancelScan() {
    clearTimeout(scanTimer);
    scanTimer = null;
  }

  // Bağlantı hatası: kayıtlı adres art arda birkaç kez yanıt vermediyse ağ hemen taranır, yoksa bir süre beklenir.
  function noteFailure() {
    failures++;
    scheduleScan(failures >= FAILS_BEFORE_SCAN ? SCAN_SOON_MS : SCAN_PAUSE_MS);
  }

  function subnetOf(address) {
    var match = /^(?:https?:\/\/)?(\d+\.\d+\.\d+)\.\d+(?::\d+)?\/?$/.exec(address || '');
    // Bağlı olmayan ağ arabirimi 0.0.0.0 bildirir; kendi kendine atanmış (169.254) ve yerel (127) adresler de taranmaz.
    if (!match || /^(0\.0\.0|127\.|169\.254\.)/.test(match[1] + '.')) return null;
    return match[1];
  }

  // Taranacak ağlar: TV'nin kendi ağı, sonra kayıtlı adresin ağı (aynıysa bir kez); ikisi de yoksa 192.168.1.
  function scanSubnets(done) {
    var fromServer = subnetOf(server || load('server'));
    function finish(ip) {
      var list = [];
      var own = subnetOf(ip);
      if (own) list.push(own);
      if (fromServer && fromServer !== own) list.push(fromServer);
      if (!list.length) list.push('192.168.1');
      done(list);
    }
    if (!platform.localAddress) return finish(null);
    var answered = false;
    function once(ip) {
      if (answered) return;
      answered = true;
      finish(ip);
    }
    // Adresi soran servis yanıt vermezse tarama kayıtlı adresin ağıyla sürer.
    setTimeout(function () { once(null); }, 3000);
    try {
      platform.localAddress(once);
    } catch (e) {
      once(null);
    }
  }

  function probe(address, done) {
    var request = new XMLHttpRequest();
    var finished = false;
    function finish(ok, active) {
      if (finished) return;
      finished = true;
      done(ok, ok && active === true);
    }
    request.onload = function () {
      var body = (request.responseText || '').toLowerCase();
      finish(request.status === 200 && (body.indexOf('gametranslator') >= 0 || body.indexOf('gametrans') >= 0 || body.indexOf('couchsubs') >= 0 || body.indexOf('ps-link') >= 0),
        /"active"\s*:\s*true/.test(body));
    };
    request.onerror = function () { finish(false); };
    request.ontimeout = function () { finish(false); };
    try {
      request.open('GET', address + '/hello');
      request.timeout = SCAN_TIMEOUT_MS;
      request.send();
    } catch (e) {
      finish(false);
    }
  }

  function scanForServer() {
    if (scanning) return;
    cancelScan();
    scanning = true;
    scanSubnets(function (subnets) {
      var addresses = [];
      for (var s = 0; s < subnets.length; s++) {
        for (var host = 1; host <= 254; host++) addresses.push('http://' + subnets[s] + '.' + host + ':' + SERVER_PORT);
      }
      var next = 0, pending = 0, found = false, fallback = null;
      function use(address, active) {
        // Bulunan adres kaydedilir: TV bir sonraki açılışta eski adrese takılmasın.
        save('server', address);
        // Aynı bilgisayarsa EventSource kendisi yeniden bağlanır; kapanıp vazgeçtiyse (CLOSED) yeniden kurulur.
        if (address !== server || (eventSource && eventSource.readyState === 2)) connect(address);
        serverActive = active;
      }
      function pump() {
        while (!found && pending < SCAN_PARALLEL && next < addresses.length) {
          pending++;
          tryAddress(addresses[next++]);
        }
        if (!found && !pending && next >= addresses.length) {
          scanning = false;
          // Çeviri yapan yok: bağlı değilsek bulunan (bekleyen) sunucuya bağlanılır; o da yoksa bir süre sonra yeniden.
          if (fallback && !isOpen()) use(fallback, false);
          else if (!isOpen()) scheduleScan();
        }
      }
      function tryAddress(address) {
        probe(address, function (ok, active) {
          pending--;
          if (found) return;
          if (!ok) return pump();
          // Çeviri yapmayan sunucu (ör. açık duran bilgisayar uygulaması) yedekte bekler; tarama çeviri yapanı arar.
          if (!active) {
            if (!fallback || address === server) fallback = address;
            return pump();
          }
          found = true;
          scanning = false;
          use(address, true);
        });
      }
      pump();
    });
  }

  // --- Demo ---
  // Mağaza incelemesi ve ilk kez açanlar için: PS5 ve bilgisayar olmadan örnek altyazılar gösterilir.

  var DEMO_LINES = [
    'Buraya ayıracak vaktimiz yok.',
    'MİRA: Kapı daha fazla dayanmayacak!',
    'Yakın dur. İlerideki yol tehlikeli.',
    'Bekle! Sen de kimsin?',
    'Bu iş henüz bitmedi.'
  ];
  var DEMO_LINE_MS = 3200;
  var DEMO_GAP_MS = 700;
  var demoTimer = null;
  var demoIndex = 0;

  function demoRunning() { return demoTimer !== null; }

  function nextDemoLine() {
    showSubtitle(DEMO_LINES[demoIndex], DEMO_LINE_MS);
    demoIndex = (demoIndex + 1) % DEMO_LINES.length;
    demoTimer = setTimeout(nextDemoLine, DEMO_LINE_MS + DEMO_GAP_MS);
  }

  function startDemo() {
    if (demoRunning()) return;
    hidePanel();
    $('waiting').className = 'hidden';
    $('demo-badge').className = '';
    demoIndex = 0;
    nextDemoLine();
  }

  function stopDemo() {
    clearTimeout(demoTimer);
    demoTimer = null;
    hideSubtitle('demo');
    $('demo-badge').className = 'hidden';
    // Uygulamaya bağlı değilse bekleme ekranına dönülür.
    if (!server) $('waiting').className = '';
  }

  // Geri tuşu: önce demo ya da panel kapanır; giriş ekranında TV'nin ana ekranına dönülür.
  function goBack() {
    if (demoRunning()) return stopDemo();
    if ($('panel').className !== 'hidden') return hidePanel();
    platform.exit();
  }

  // --- Panel ve kumanda ---

  // "1–4: HDMI girişi · 0: …" satırını tuş başına bir satıra böler; tuş adı vurgu renginde.
  function formatKeys() {
    var el = $('keys');
    var parts = el.textContent.split(' · ');
    el.innerHTML = '';
    for (var i = 0; i < parts.length; i++) {
      var colon = parts[i].indexOf(':');
      var row = document.createElement('div');
      row.className = 'key';
      var key = document.createElement('b');
      key.textContent = colon > 0 ? parts[i].slice(0, colon) : '';
      row.appendChild(key);
      row.appendChild(document.createTextNode(colon > 0 ? parts[i].slice(colon + 1).trim() : parts[i]));
      el.appendChild(row);
    }
  }

  // Panel açıkken bekleme kutusu kapanır: ikisi üst üste binince yazılar okunmuyor.
  function showPanel(autoHide) {
    $('waiting').className = 'hidden';
    $('panel').className = '';
    clearTimeout(panelTimer);
    if (autoHide) panelTimer = setTimeout(hidePanel, 8000);
  }

  function hidePanel() {
    $('panel').className = 'hidden';
    if (!server && !demoRunning()) $('waiting').className = '';
  }

  function togglePanel() {
    if ($('panel').className === 'hidden') showPanel(false); else hidePanel();
  }

  // Sayı tuşu olmayan kumandalar için: panel açıkken sol ve sağ HDMI girişini değiştirir.
  function stepHdmi(step) {
    hdmiPort = (hdmiPort + step + 3) % 4 + 1;
    save('hdmi', hdmiPort);
    showHdmi(hdmiPort);
    showPanel(true);
  }

  document.addEventListener('keydown', function (e) {
    var code = e.keyCode;
    if (code === 48) { // 0: elle seçimi unut, konsolu yeniden ara
      save('hdmi', '');
      autoSelectConsole(function () {
        setStatus('st-hdmi', hdmiPort + ' (' + t('consoleNotFound') + ')', 'bad');
      });
      showPanel(true);
    } else if (code >= 49 && code <= 52) { // 1–4
      hdmiPort = code - 48;
      save('hdmi', hdmiPort);
      showHdmi(hdmiPort);
      showPanel(true);
    } else if (code === KEY.RED) {
      showSubtitle(t('localTest'), 4000);
    } else if (code === KEY.GREEN) {
      togglePanel();
    } else if (code === KEY.BLUE) {
      if (demoRunning()) stopDemo(); else startDemo();
    } else if (code === KEY.OK && $('waiting').className !== 'hidden') {
      startDemo();
    } else if (code === KEY.OK && !demoRunning()) {
      togglePanel();
    } else if ((code === KEY.LEFT || code === KEY.RIGHT) && $('panel').className !== 'hidden') {
      stepHdmi(code === KEY.RIGHT ? 1 : -1);
    } else if (code === KEY.BACK) {
      goBack();
      e.preventDefault();
    } else if (code === KEY.UP || code === KEY.DOWN) {
      nudgeSubtitle(code === KEY.UP ? 3 : -3);
      e.preventDefault();
    }
  });

  // Uygulama zaten açıkken yeniden başlatılırsa (ör. GameTranslator onu öne getirdiğinde) parametreler burada gelir.
  platform.onRelaunch(function (raw) { applyParams(parseParams(raw)); });

  platform.init();
  pairingCode = normalizePairingCode(load('psLinkPairCode')) || '';
  if ($('pslink-code')) $('pslink-code').value = pairingCode;
  if ($('pslink-connect')) $('pslink-connect').addEventListener('click', function () {
    if (!setPairingCode($('pslink-code').value)) {
      setStatus('st-conn', t('pairCodeInvalid'), 'bad');
      $('pslink-code').focus();
      return;
    }
    if (server) connect(server); else scanForServer();
  });
  window.applyI18n();
  formatKeys();
  var savedBottom = load('bottom') || load('appBottom');
  if (savedBottom) setBottom(Number(savedBottom));
  showHdmi(hdmiPort);
  // Konsol bulunamazsa panel açık kalır: kullanıcı 1–4 (ya da sol/sağ) ile girişi seçer, seçim kaydedilir.
  if (!savedPort) autoSelectConsole(function () {
    setStatus('st-hdmi', hdmiPort + ' (' + t('consoleNotFound') + ')', 'bad');
    showPanel(true);
  });

  $('app-version').textContent = APP_VERSION;
  renderDiag();
  var initial = parseParams(platform.launchParams());
  var address = initial.server || load('server') || config.server;
  applyParams(initial);
  if (!server) {
    if (address) connect(address); else $('waiting').className = '';
  }
  if (!server) scanForServer();
  // Pairing panel remains visible on first launch until PS-Link pairing is completed.
  if (server) showPanel(true); else showPanel(false);
})();
