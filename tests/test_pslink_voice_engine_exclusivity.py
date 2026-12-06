#!/usr/bin/env python3
"""Source contract for exclusive PS Link translation engines and one TV session."""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELPER_PATH = ROOT / "scripts/prepare_pslink_voice_engine_coordinator.py"
spec = importlib.util.spec_from_file_location("pslink_voice_engine_coordinator", HELPER_PATH)
if spec is None or spec.loader is None:
    raise RuntimeError("Cannot load the voice-engine coordinator helper")
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)

SOURCE = (
    "class StreamActivity {\n"
    "\tprivate var voiceTvClient: TvSubtitleClient? = null\n"
    "\tprivate var voiceTvReady = false\n"
    "\tprivate fun setupPsLinkFeatures() {\n"
    "\t\tpsLinkTvClient = TvSubtitleClient { status, connected ->\n"
    "\t\t\trunOnUiThread {\n"
    "\t\t\t\tif(!connected && !psLinkTranslator?.isEnabled.orFalse()) binding.psLinkCaptionText.text = status\n"
    "\t\t\t}\n"
    "\t\t}\n"
    "\t}\n"
    "\tprivate fun startLiveDialogueTranslation()\n"
    "\t{\n"
    "\t\tvoiceTvClient = TvSubtitleClient { status, connected ->\n"
    "\t\t\trunOnUiThread { voiceTvReady = connected }\n"
    "\t\t}\n"
    "\t\tvoiceCaptionController = VoiceCaptionController(this, voiceTvClient!!, {}, {})\n"
    "\t\tif(voiceTvReady) voiceCaptionController?.start()\n"
    "\t}\n"
    "\tprivate fun reconnect()\n"
    "\t{\n"
    "\t}\n"
    "\tprivate fun startPsLinkLiveTranslation(language: String)\n"
    "\t{\n"
    "\t\tpsLinkTranslator?.start(language)\n"
    "\t}\n"
    "\tprivate fun togglePsLinkAudioDialogueTranslation()\n"
    "\t{\n"
    "\t\tval engine = psLinkAudioDialogueTranslator ?: return\n"
    "\t\tif(engine.isRunning) { engine.stop() } else {\n"
    "\t\t\tengine.start()\n"
    "\t\t\tbinding.psLinkAudioTranslateButton.text = \"إيقاف الصوت\"\n"
    "\t\t}\n"
    "\t}\n"
    "\tprivate fun applyPsLinkTranslationMode(requestedMode: String)\n"
    "\t{\n"
    "\t\tif (mode == \"audio\") {\n"
    "\t\t\tif (!audioEngine.isRunning) audioEngine.start()\n"
    "\t\t}\n"
    "\t}\n"
    "\t\tbinding.liveDialogueTranslationSwitch.setOnCheckedChangeListener { _, enabled ->\n"
    "\t\t\tif(enabled) requestLiveDialogueTranslation() else voiceCaptionController?.stop()\n"
    "\t\t}\n"
    "\toverride fun onDestroy() {\n"
    "\t\tvoiceTvClient?.close()\n"
    "\t\tvoiceTvClient = null\n"
    "\t}\n"
    "\tprivate fun stateChanged(state: StreamState)\n"
    "}\n"
)

patched = helper.patch_stream_activity(SOURCE)
assert "private fun stopPsLinkVoiceCaptionForLegacyMode()" in patched
assert "if(psLinkAudioDialogueTranslator?.isRunning == true)" in patched
assert "stopPsLinkVoiceCaptionForLegacyMode()\n\t\tpsLinkTranslator?.start(language)" in patched
assert "stopPsLinkVoiceCaptionForLegacyMode()\n\t\t\tengine.start()" in patched
assert "stopPsLinkVoiceCaptionForLegacyMode()\n\t\tif (mode == \"audio\")" in patched
assert "val wasVoiceTvReady = voiceTvReady" in patched
assert "!wasVoiceTvReady && connected && binding.liveDialogueTranslationSwitch.isChecked" in patched
assert "VoiceCaptionController(\n\t\t\t\tthis,\n\t\t\t\ttvClient," in patched
assert "voiceTvClient" not in patched
assert patched.count("TvSubtitleClient {") == 1
assert patched.index("psLinkAudioDialogueTranslator?.stop()") < patched.index("requestLiveDialogueTranslation()")
assert helper.patch_stream_activity(patched) == patched
print("PS Link voice/audio-dialogue/OCR exclusivity and shared TV-session test passed.")
