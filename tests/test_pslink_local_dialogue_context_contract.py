#!/usr/bin/env python3
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]


def read(path: str) -> str:
    return (ROOT / path).read_text(encoding="utf-8")


class LocalDialogueContextContracts(unittest.TestCase):
    def test_corpus_is_user_imported_and_never_bundled(self):
        store = read("mobile/src/main/java/com/pslink/mobile/LocalDialogueCorpusStore.kt")
        hub = read("mobile/src/main/java/com/pslink/mobile/PlatformHubActivity.kt")
        self.assertIn("openInputStream(uri)", store)
        self.assertIn("SQLiteOpenHelper", store)
        self.assertIn("CREATE VIRTUAL TABLE", store)
        self.assertIn("ActivityResultContracts.OpenDocument", hub)
        self.assertNotIn("english_dialogues.txt", hub)
        self.assertNotIn("english_dialogues.txt", store)

    def test_unverified_tail_is_quarantined_from_context_search(self):
        store = read("mobile/src/main/java/com/pslink/mobile/LocalDialogueCorpusStore.kt")
        self.assertIn("QUARANTINE_TAIL_FRACTION", store)
        self.assertIn("UNVERIFIED_TAIL_MARKERS", store)
        self.assertIn("door number three", store)
        self.assertIn("quarantined = 0", store)

    def test_context_index_is_called_before_google_translation(self):
        pipeline = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        store = read("mobile/src/main/java/com/pslink/mobile/LocalDialogueCorpusStore.kt")
        self.assertIn("dialogueCorpusStore.lookupContext", pipeline)
        self.assertIn("GameDialogueLexicon.contextualOverride", pipeline)
        self.assertIn("SQLiteOpenHelper", store)
        self.assertLess(
            pipeline.index("dialogueCorpusStore.lookupContext"),
            pipeline.index("translator.translate(request.text)")
        )

    def test_only_context_metadata_flows_from_corpus_and_google_stays_primary(self):
        pipeline = read("mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt")
        self.assertIn("DialogueContextSnapshot.UNKNOWN", pipeline)
        self.assertIn("translator.translate(request.text)", pipeline)
        self.assertNotIn("redactProfanity", pipeline)
        self.assertNotIn("censorProfanity", pipeline)


if __name__ == "__main__":
    unittest.main(verbosity=2)
