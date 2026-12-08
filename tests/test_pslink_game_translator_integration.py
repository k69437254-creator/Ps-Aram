#!/usr/bin/env python3
"""Source contracts for the GameTranslator v1.8.50 Arabic pack + HDMI TV integration."""
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]

def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")

class GameTranslatorIntegrationContracts(unittest.TestCase):
    def test_original_arabic_pack_engine_and_server_are_retained(self):
        store = read("mobile/src/main/java/com/pslink/mobile/gamepacks/PackStore.kt")
        trans = read("mobile/src/main/java/com/pslink/mobile/gamepacks/PackTranslation.kt")
        for marker in (
            'DEFAULT_URL = "https://gametranslator-packs.gametranslator-pool.workers.dev"',
            'REFRESH_INTERVAL_MS = 7L * 24 * 60 * 60 * 1000',
            'MessageDigest.getInstance("SHA-256")',
            'language.lowercase()',
            'MAX_PACK_BYTES = 256L * 1024L * 1024L',
            'Channel',
        ):
            if marker == "Channel":
                continue
            self.assertIn(marker, store)
        self.assertIn('it.lang.lowercase() == language.lowercase()', store)
        self.assertIn('language = PackTranslation.packLanguage("en", "ar") ?: "ar"', read("mobile/src/main/java/com/pslink/mobile/gamepacks/GameTranslationPackManager.kt"))
        self.assertIn('sourceLanguage == "en" && targetLanguage == "ar"', trans)
        self.assertIn('val PACK_LANGUAGES = setOf("ar")', trans)

    def test_downloaded_arabic_packs_enforce_entry_and_content_limits(self):
        packs = read("mobile/src/main/java/com/pslink/mobile/gamepacks/GamePacks.kt")
        parser = read("mobile/src/main/java/com/pslink/mobile/gamepacks/PackJson.kt")

        self.assertIn("MAX_PACK_ENTRIES = 750_000", packs)
        self.assertIn("MAX_LINE_CHARS = 2_000", packs)
        self.assertIn("text.length !in 2..MAX_LINE_CHARS", packs)
        self.assertIn("MIN_ARABIC_TARGET_RATIO = 0.60", packs)
        self.assertIn("ARABIC_SCRIPT = Regex(", packs)
        self.assertIn("recordCount >= MAX_PACK_ENTRIES", packs)
        self.assertIn("entryRows + segmentRows", packs)
        self.assertIn("arabicRatio < MIN_ARABIC_TARGET_RATIO", packs)
        self.assertIn("Most target lines do not contain Arabic script", packs)

        # Root-level maps must be streamed, not retained as a giant Pair list.
        self.assertIn("onRootEntry", parser)
        self.assertNotIn("rootStrings", parser)

    def test_game_detection_pins_only_the_active_ps5_game_and_uses_gate_as_fallback(self):
        manager = read("mobile/src/main/java/com/pslink/mobile/gamepacks/GameTranslationPackManager.kt")
        status = read("mobile/src/main/java/com/pslink/mobile/gamepacks/Ps5Status.kt")
        gate = read("mobile/src/main/java/com/pslink/mobile/gamepacks/PackGate.kt")
        self.assertIn('Ps5Status.query(host, 1_500)', manager)
        self.assertIn('library.findByGameName(game.name)', manager)
        self.assertIn('library.detected = packId', manager)
        self.assertIn('gate.filter(source, match)', manager)
        self.assertIn('running-app-titleid', status)
        self.assertIn('running-app-name', status)
        self.assertIn('LINES_TO_OPEN = 3', gate)
        self.assertIn('WINDOW_MS = 5 * 60 * 1000L', gate)

    def test_shared_game_pack_is_used_by_ocr_and_audio_not_asr(self):
        live = read("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt")
        audio = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        asr = read("mobile/src/main/java/com/pslink/mobile/GoogleMlKitStreamingAsr.kt")
        self.assertIn('PSLINK_GAME_TRANSLATOR_ARABIC_PACK_LOOKUP_V1', live)
        self.assertIn('gameTranslationPackManager.lookupArabic(original)', live)
        self.assertIn('consoleHost =', read("scripts/prepare_pslink_upstream.py"))
        self.assertIn('GameTranslationPackManager.get(appContext)', audio)
        self.assertIn('gameTranslationPackManager.lookupArabic(request.text)', audio)
        self.assertLess(
            audio.index('GameDialogueLexicon.contextualOverride'),
            audio.index('gameTranslationPackManager.lookupArabic(request.text)')
        )
        self.assertLess(
            audio.index('gameTranslationPackManager.lookupArabic(request.text)'),
            audio.index('translator.translate(request.text)')
        )
        self.assertNotIn('GameTranslationPackManager', asr)
        self.assertNotIn('gameTranslationPackStore', live)

    def test_gta6_release_pack_is_bundled_and_hash_verified(self):
        import gzip
        import hashlib

        manager = read("mobile/src/main/java/com/pslink/mobile/gamepacks/GameTranslationPackManager.kt")
        asset = ROOT / "mobile/src/main/assets/gamepacks/gta6.json.gz"
        self.assertIn('context.assets.open("gamepacks/gta6.json.gz")', manager)
        self.assertIn('bundled = { listOf("gta6.json.gz" to bundledPackLoader) }', manager)
        self.assertIn('bundledHashes = { setOf(bundledPackSha256) }', manager)
        self.assertTrue(asset.is_file(), "GTA VI bundled pack asset is missing")
        self.assertEqual(asset.stat().st_size, 14_708_142)
        self.assertEqual(
            hashlib.sha256(asset.read_bytes()).hexdigest(),
            "28b4f5633fe54bde65085dacecae89211ae67769b5a7885b33fb6910474190be",
        )
        with gzip.open(asset, "rb") as stream:
            self.assertTrue(stream.read(len(b'{"format":1,"id":"gta6","title":"Grand Theft Auto VI","entries":{'))
                            .startswith(b'{"format":1,"id":"gta6","title":"Grand Theft Auto VI","entries":{'))

    def test_automatic_ui_replaces_manual_file_import(self):
        hub = read("mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt")
        self.assertIn('PSLINK_GAMETRANSLATOR_AUTO_PACK_LIBRARY_V1', hub)
        self.assertIn('refreshAsync(force = false)', hub)
        self.assertNotIn('OpenMultipleDocuments', hub)
        self.assertNotIn('استيراد حزم الألعاب العربية', hub)

    def test_tv_bridge_authenticates_with_pairing_code_then_random_sse_token(self):
        server = read("mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt")
        for marker in ('PSLINK_GAMETRANSLATOR_HDMI_SSE_BRIDGE_V1', 'get("/hello")', 'post("/events-token")',
                       'get("/events")', 'PairingCode.normalize(it.optString("code"))',
                       'Channel<String>(Channel.CONFLATED)', 'clientIp', 'expiresAtMs',
                       'publishGameTranslatorOcrCaptions'):
            self.assertIn(marker, server)
        self.assertIn('12L * 60L * 60L * 1000L', server)
        self.assertIn('lastGameTranslatorSseTimestampNs', server)
        self.assertIn('4_000_000_000L', server)
        self.assertIn('gameTranslatorTokens.size >= MAX_SESSIONS', server)
        sse_method = server.split('private fun publishGameTranslatorOcrCaptions', 1)[1].split('private fun monotonicMillis', 1)[0]
        self.assertNotIn('timestampNs")', sse_method)
        self.assertIn('publishGameTranslatorOcrCaptions(lines, timestampNs)', read("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt"))

    def test_ocr_and_hls_hold_independent_phone_server_leases(self):
        server = read("mobile/src/main/java/com/pslink/mobile/capture/PhoneReceiverServer.kt")
        live = read("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt")
        hls = read("mobile/src/main/java/com/pslink/mobile/capture/TvScreenStreamService.kt")
        self.assertIn('fun acquireOcr(', server)
        self.assertIn('fun acquireHls(', server)
        self.assertIn('serverOwners', server)
        self.assertIn('acquireOcr(context, gameTranslatorReceiverOwner, code)', live)
        self.assertIn('PhoneReceiverServer.release(gameTranslatorReceiverOwner)', live)
        self.assertIn('PhoneReceiverServer.release("hls")', hls)
        self.assertNotIn('phoneReceiverServer?.stop()', hls)

    def test_tizen_and_webos_use_released_game_translator_hdmi_platform_adapters(self):
        tizen = read("receivers/tizen/platform.js")
        webos = read("receivers/webos/platform.js")
        self.assertIn('tizen.tvwindow', tizen)
        self.assertIn('BEHIND', tizen)
        self.assertIn('PalmServiceBridge', webos)
        self.assertIn('ext://hdmi', webos)
        test = read("receivers/platform-tests/platform-app.test.js")
        self.assertIn('/events-token', test)
        self.assertIn('platform-app.test.js', read(".github/workflows/tv-native-web-receivers.yml"))

    def test_media_audit_tracks_current_tizen_and_webos_assets(self):
        audit = read("scripts-04-media-callpath-audit.sh")
        inventory = audit.split("exact_paths = [", 1)[1].split("\\n]", 1)[0]

        for path in (
            "receivers/tizen/config.js",
            "receivers/tizen/i18n.js",
            "receivers/tizen/platform.js",
            "receivers/webos/config.js",
            "receivers/webos/i18n.js",
            "receivers/webos/platform.js",
        ):
            self.assertIn(f'"{path}"', inventory)

        for path in (
            "receivers/tizen/pslink-client.js",
            "receivers/tizen/media-player.js",
            "receivers/webos/pslink-client.js",
            "receivers/webos/media-player.js",
        ):
            self.assertNotIn(f'"{path}"', inventory)

    def test_production_package_lists_match_original_released_assets(self):
        build = read("scripts/build_tizen_wgt.sh")
        for name in ('config.xml index.html app.js config.js i18n.js platform.js style.css', 'largeIcon.png panel-icon.png', 'LICENSE-GameTranslator-AGPL-3.0.txt NOTICE-GameTranslator.txt'):
            self.assertIn(name, build)
        webos = read(".github/workflows/webos.yml")
        for name in ('appinfo.json', 'largeIcon.png', 'platform.js', 'style.css', 'LICENSE-GameTranslator-AGPL-3.0.txt', 'NOTICE-GameTranslator.txt'):
            self.assertIn(name, webos)
        self.assertIn('requiredACG', read("receivers/webos/appinfo.json"))

if __name__ == "__main__":
    unittest.main(verbosity=2)
