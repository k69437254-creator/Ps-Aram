#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class GameTranslationPackContracts(unittest.TestCase):
    def test_private_arabic_pack_store_is_bounded_and_offline(self):
        store = read("mobile/src/main/java/com/pslink/mobile/GameTranslationPackStore.kt")
        self.assertIn("PSLINK_GAME_TRANSLATION_PACK_STORE_V1", store)
        self.assertIn('private const val TARGET_LANGUAGE = "ar"', store)
        self.assertIn("MAX_PACK_ENTRIES = 750_000", store)
        self.assertIn("CREATE VIRTUAL TABLE game_pack_fts USING fts4", store)
        self.assertIn("game_pack_fts MATCH ?", store)
        self.assertIn("db.beginTransaction()", store)
        self.assertIn("db.setTransactionSuccessful()", store)
        self.assertIn("assumeArabicTarget", store)
        self.assertIn('"tr", "tur", "turkish" -> "tr"', store)
        self.assertIn("MAX_PACK_BYTES = 128L * 1024L * 1024L", store)
        self.assertIn("MIN_ARABIC_TARGET_RATIO = 0.60", store)
        self.assertIn("Most target lines do not contain Arabic script", store)
        self.assertNotIn("OkHttpClient", store)
        self.assertNotIn("HttpUrl", store)
        self.assertNotIn("https://", store)

    def test_ocr_uses_pack_before_existing_mlkit_fallback(self):
        translator = read("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt")
        marker = "PSLINK_OCR_GAME_PACK_LOOKUP_V1"
        self.assertIn(marker, translator)
        ocr_marker = "val captions = resolveCaptionLines(detected) { original ->"
        self.assertEqual(
            translator.count(ocr_marker),
            2,
            "Expected separate Arabic identity and foreign-language OCR branches"
        )
        ocr_section = translator.rsplit(ocr_marker, 1)[1]
        ocr_section = ocr_section.split("publishCaptionGeometry(captions, samplePtsNs)", 1)[0]
        self.assertIn("gameTranslationPackStore.lookupArabicTranslation(original, activeLanguage.code)", ocr_section)
        self.assertIn("translator.translate(original).awaitResult().trim()", ocr_section)
        self.assertLess(
            ocr_section.index("gameTranslationPackStore.lookupArabicTranslation"),
            ocr_section.index("translator.translate(original)")
        )
        self.assertIn("PhoneReceiverServer.publishCaptionsToReceivers(lines, timestampNs)", translator)
        self.assertIn("tvClient?.sendCaptions(lines, timestampNs, sessionId)", translator)

    def test_audio_dialogue_path_remains_independent(self):
        audio = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        corpus = read("mobile/src/main/java/com/pslink/mobile/LocalDialogueCorpusStore.kt")
        self.assertNotIn("GameTranslationPackStore", audio)
        self.assertNotIn("GameTranslationPackStore", corpus)
        self.assertIn("LocalDialogueCorpusStore", read("mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt"))

    def test_pack_library_is_distinct_and_requires_arabic_confirmation(self):
        hub = read("mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt")
        self.assertIn("PSLINK_GAME_PACK_LIBRARY_UI_V1", hub)
        self.assertIn("OpenMultipleDocuments", hub)
        self.assertIn("أؤكد أن ترجمات الحزم عربية", hub)
        self.assertIn("GameTranslationPackStore(applicationContext)", hub)
        self.assertIn("refreshGamePackLibraryStatus()", hub)
        self.assertIn("store.libraryStats()", hub)
        self.assertIn('"en", "tr", "ja", "zh", "ko"', hub)
        self.assertIn('Language("التركية", TranslateLanguage.TURKISH, Script.LATIN)', read("mobile/src/main/java/com/pslink/mobile/LiveGameTranslator.kt"))

    def test_samsung_and_lg_receivers_keep_existing_caption_transport(self):
        for platform in ("tizen", "webos"):
            client = read(f"receivers/{platform}/pslink-client.js")
            app = read(f"receivers/{platform}/app.js")
            self.assertIn("var PROTOCOL_VERSION = 2", client)
            self.assertIn('message.kind === "captions"', client)
            self.assertIn("onCaptions", client)
            self.assertIn("PSLinkSpatialCaptions.render(message, target)", app)

    def test_source_gates_include_the_new_contract(self):
        gate = read("scripts/check-source.sh")
        self.assertIn("tests/test_pslink_game_translation_pack_contract.py", gate)


if __name__ == "__main__":
    unittest.main(verbosity=2)
