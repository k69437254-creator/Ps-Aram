// SPDX-License-Identifier: AGPL-3.0-only
// PS Link TV localization: Arabic, Turkish and English.
(function () {
  'use strict';
  var TEXTS = {
    ar: {
      waiting: 'شغّل جلسة اللعب على PS5 في PS-Link، ثم أدخل رمز الاقتران الظاهر في الهاتف.',
      waitingHint: 'سيعثر التطبيق على الهاتف ويعرض الترجمة العربية فوق صورة HDMI.',
      panelTitle: 'PS Link TV', hdmi: 'مدخل HDMI', lastSubtitle: 'آخر ترجمة',
      diagnostics: 'التشخيص', server: 'الهاتف', connection: 'الاتصال',
      pairingCode: 'رمز الاقتران', connect: 'اتصال', pairCodeRequired: 'أدخل رمز الاقتران المكوّن من ستة أرقام.',
      pairCodeInvalid: 'رمز الاقتران يجب أن يتكون من ستة أرقام.',
      authenticating: 'جارٍ التحقق من رمز الاقتران مع الهاتف…',
      pairingRejected: 'رفض الهاتف رمز الاقتران', invalidToken: 'استجابة الاقتران غير صالحة',
      pairingFailed: 'تعذر إكمال الاقتران', cannotReach: 'تعذر الوصول إلى خدمة PS-Link على الهاتف',
      pairingTimeout: 'انتهت مهلة الاقتران', pairingSendFailed: 'تعذر إرسال طلب الاقتران',
      tokenRefreshing: 'جارٍ تحديث اتصال PS-Link…',
      loading: '(جارٍ التحميل)', videoReady: '(وصلت الصورة)', playing: '(قيد العرض)',
      inputError: '(خطأ: تعذر فتح المدخل)', sourceError: '(خطأ: مصدر الصورة غير مدعوم)',
      auto: 'تلقائي', consoleNotFound: 'لم يُعثر على جهاز الألعاب',
      noEventSource: 'هذا التلفاز لا يدعم استقبال الأحداث EventSource',
      connecting: 'جارٍ الاتصال…', connected: 'متصل', reconnecting: 'انقطع الاتصال؛ تجري إعادة المحاولة…',
      none: '—',
      keys: 'موافق: هذه اللوحة · ◀▶: تغيير مدخل HDMI واللوحة مفتوحة · 1–4: اختيار HDMI · 0: البحث عن الجهاز تلقائيًا · ▲▼: تحريك الترجمة · الأحمر: اختبار الترجمة · الأزرق: عرض تجريبي · الأخضر: هذه اللوحة',
      localTest: 'اختبار: هل يظهر هذا النص فوق صورة اللعبة؟',
      positionPreview: 'ستظهر الترجمة هنا', demoButton: 'مشاهدة العرض التجريبي', demoBadge: 'تجريبي',
      demoHint: 'مثال: تظهر ترجمة اللعبة الإنجليزية بالعربية هنا. اضغط رجوع للخروج.'
    },
    tr: {
      waiting: 'Telefonunuzda PS5 oyun oturumunu PS-Link ile başlatın ve eşleştirme kodunu girin.',
      waitingHint: 'Uygulama telefonu bulur ve Arapça altyazıları HDMI görüntüsünün üzerinde gösterir.',
      panelTitle: 'PS Link TV', hdmi: 'HDMI girişi', lastSubtitle: 'Son altyazı',
      diagnostics: 'Tanı', server: 'Telefon', connection: 'Bağlantı',
      pairingCode: 'Eşleştirme kodu', connect: 'Bağlan', pairCodeRequired: 'Altı haneli eşleştirme kodunu girin.',
      pairCodeInvalid: 'Eşleştirme kodu altı rakamdan oluşmalıdır.',
      authenticating: 'PS-Link eşleştirme kodu doğrulanıyor…', pairingRejected: 'Telefon eşleştirme kodunu reddetti',
      invalidToken: 'Geçersiz eşleştirme yanıtı', pairingFailed: 'Eşleştirme tamamlanamadı',
      cannotReach: 'PS-Link telefon hizmetine ulaşılamıyor', pairingTimeout: 'Eşleştirme zaman aşımına uğradı',
      pairingSendFailed: 'Eşleştirme isteği gönderilemedi', tokenRefreshing: 'PS-Link bağlantısı yenileniyor…',
      loading: '(yükleniyor)', videoReady: '(görüntü geldi)', playing: '(oynatılıyor)',
      inputError: '(hata: giriş açılamadı)', sourceError: '(hata: kaynak desteklenmiyor)',
      auto: 'otomatik', consoleNotFound: 'konsol bulunamadı',
      noEventSource: 'Bu TV desteklenmiyor (EventSource yok)', connecting: 'bağlanıyor…',
      connected: 'bağlı', reconnecting: 'bağlantı yok, yeniden deneniyor…', none: '—',
      keys: 'Tamam: bu panel · ◀▶: HDMI girişi · 1–4: HDMI girişi · 0: konsolu otomatik bul · ▲▼: altyazıyı taşı · Kırmızı: test · Mavi: demo · Yeşil: panel',
      localTest: 'Test: bu yazı oyunun üstünde görünüyor mu?', positionPreview: 'Altyazı burada görünecek',
      demoButton: 'Demoyu izle', demoBadge: 'DEMO', demoHint: 'Örnek altyazı. Çıkmak için Geri.'
    },
    en: {
      waiting: 'Start the PS5 game session in PS-Link, then enter the pairing code shown on the phone.',
      waitingHint: 'This app finds the phone and displays Arabic captions over the HDMI picture.',
      panelTitle: 'PS Link TV', hdmi: 'HDMI input', lastSubtitle: 'Last subtitle',
      diagnostics: 'Diagnostics', server: 'Phone', connection: 'Connection',
      pairingCode: 'Pairing code', connect: 'Connect', pairCodeRequired: 'Enter the six-digit pairing code.',
      pairCodeInvalid: 'The pairing code must contain six digits.', authenticating: 'Verifying the PS-Link pairing code…',
      pairingRejected: 'Phone rejected the pairing code', invalidToken: 'Invalid pairing response',
      pairingFailed: 'Pairing could not be completed', cannotReach: 'Cannot reach the PS-Link service on the phone',
      pairingTimeout: 'Pairing timed out', pairingSendFailed: 'Could not send the pairing request',
      tokenRefreshing: 'Refreshing PS-Link connection…', loading: '(loading)', videoReady: '(picture received)',
      playing: '(playing)', inputError: '(error: input could not be opened)',
      sourceError: '(error: source not supported)', auto: 'automatic', consoleNotFound: 'console not found',
      noEventSource: 'This TV is not supported (no EventSource)', connecting: 'connecting…',
      connected: 'connected', reconnecting: 'disconnected, retrying…', none: '—',
      keys: 'OK: this panel · ◀▶: HDMI input · 1–4: HDMI input · 0: find console automatically · ▲▼: move subtitles · Red: test · Blue: demo · Green: panel',
      localTest: 'Test: is this text shown over the game?', positionPreview: 'Subtitles will appear here',
      demoButton: 'Watch demo', demoBadge: 'DEMO', demoHint: 'Example subtitle. Press Back to exit.'
    }
  };
  var language = (navigator.language || 'en').toLowerCase();
  var lang = language.indexOf('ar') === 0 ? 'ar' : (language.indexOf('tr') === 0 ? 'tr' : 'en');
  window.t = function (key) { return (TEXTS[lang] && TEXTS[lang][key]) || TEXTS.en[key] || key; };
  window.applyI18n = function () {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
    var nodes = document.querySelectorAll('[data-i18n]');
    for (var i = 0; i < nodes.length; i++) nodes[i].textContent = window.t(nodes[i].getAttribute('data-i18n'));
    var attrs = document.querySelectorAll('[data-i18n-placeholder]');
    for (var j = 0; j < attrs.length; j++) attrs[j].setAttribute('placeholder', window.t(attrs[j].getAttribute('data-i18n-placeholder')));
    var labels = document.querySelectorAll('[data-i18n-aria-label]');
    for (var k = 0; k < labels.length; k++) labels[k].setAttribute('aria-label', window.t(labels[k].getAttribute('data-i18n-aria-label')));
  };
})();
