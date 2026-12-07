#!/usr/bin/env python3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GENERATOR = ROOT / "scripts/prepare_pslink_live_tv_streaming.py"
PIPELINE = ROOT / "mobile/src/main/java/com/pslink/mobile/LiveAudioDialogueTranslator.kt"
NATIVE_JNI = (
    ROOT
    / "third_party/chiaki-ng/android/app/src/main/cpp/chiaki-jni.c"
)

for required_path in (GENERATOR, PIPELINE, NATIVE_JNI):
    if not required_path.is_file():
        raise SystemExit(f"Required audio pipeline source is missing: {required_path}")

generator = GENERATOR.read_text(encoding="utf-8")
pipeline = PIPELINE.read_text(encoding="utf-8")
native = NATIVE_JNI.read_text(encoding="utf-8")

# The generator intentionally retains the upstream stereo-only condition as
# an exact migration anchor. It is data used by src.replace(), not live C code.
required_generator = (
    'if "PSLINK_NATIVE_AUDIO_CALLBACK_BOUNDS_V1" not in src:',
    "old_guard = (",
    "if(rate < 8000 || rate > 192000 || channels < 1 || channels > 2)",
    'new_guard = """',
    "/* PSLINK_NATIVE_AUDIO_CALLBACK_BOUNDS_V1 */",
    "if(channels < 1 || channels > 8)",
    "if(rate < 8000 || rate > 96000)",
    "samples_count % channels != 0",
    "const size_t pcm_bytes = samples_count * sizeof(int16_t);",
    "pcm_bytes % ((size_t)channels * sizeof(int16_t)) != 0",
    "jsize length = (jsize)pcm_bytes;",
    "src = src.replace(old_guard, new_guard, 1)",
)
missing = [token for token in required_generator if token not in generator]
if missing:
    raise SystemExit(
        "Native audio generator contract is incomplete:\n" + "\n".join(missing)
    )

# Verify the generated Chiaki JNI source, not the generator's migration anchor.
required_native = (
    "/* PSLINK_NATIVE_AUDIO_CALLBACK_BOUNDS_V1 */",
    "if(channels < 1 || channels > 8)",
    "if(rate < 8000 || rate > 96000)",
    "samples_count > (size_t)(256 * 1024) / sizeof(int16_t)",
    "samples_count % channels != 0",
    "const size_t pcm_bytes = samples_count * sizeof(int16_t);",
    "pcm_bytes == 0 || pcm_bytes > (size_t)(256 * 1024)",
    "pcm_bytes % ((size_t)channels * sizeof(int16_t)) != 0",
    "jsize length = (jsize)pcm_bytes;",
    "NewByteArray(env, length)",
)
missing = [token for token in required_native if token not in native]
if missing:
    raise SystemExit(
        "Generated Chiaki JNI callback does not satisfy PCM bounds:\n"
        + "\n".join(missing)
    )

# These obsolete guards must not exist in the generated JNI source. The
# stereo-only text in the generator's old_guard migration anchor is expected.
obsolete_native = (
    "channels < 1 || channels > 2",
    "rate != 96000",
    "rate != 88200",
    "rate != 64000",
    "rate != 48000",
    "rate != 44100",
    "rate != 32000",
    "rate != 24000",
    "rate != 22050",
    "rate != 16000",
    "rate != 12000",
    "rate != 11025",
    "rate != 8000",
    "rate != 7350",
)
regressed = [token for token in obsolete_native if token in native]
if regressed:
    raise SystemExit(
        "Obsolete native audio guard exists in generated chiaki-jni.c:\n"
        + "\n".join(regressed)
    )

required_pipeline = (
    "MAX_SUPPORTED_PCM_CHANNELS = 8",
    "sampleRate !in 8_000..96_000",
    "channels !in 1..8",
    "sum.toDouble() / channels",
)
missing = [token for token in required_pipeline if token not in pipeline]
if missing:
    raise SystemExit(
        "Native/Kotlin PCM format contract mismatch:\n" + "\n".join(missing)
    )

print("Native PCM generator migration anchor: PASS")
print("Generated Chiaki JNI PCM bounds: PASS")
print("Kotlin PCM format/downmix contract: PASS")
