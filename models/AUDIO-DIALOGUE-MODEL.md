# PS Link live game-audio dialogue model

- ASR runtime: `ai.moonshine:moonshine-voice:0.1.6`.
- Speech model: Moonshine Medium Streaming, English (`MOONSHINE_MODEL_ARCH_MEDIUM_STREAMING`).
- ASR model source/cache: Moonshine `ModelSpec.stt("en", MOONSHINE_MODEL_ARCH_MEDIUM_STREAMING, false)` with `AssetDownloader` and `ModelCache` in app-private storage.
- Translation: Google ML Kit English-to-Arabic translation model, downloaded on first use and cached for offline use.
- Input: signed PCM16 decoded from the active Chiaki game stream. PS Link does not use the microphone for this path.
- Processing: bounded PCM queue, stereo-to-mono downmix, band-limited resampling to 16 kHz, Moonshine completed speech segments, sentence coalescing, then ML Kit English-to-Arabic translation.
- Output: Android phone caption overlay and paired TV/browser receiver caption paths.

The first run requires an internet connection to fetch both model sets. Later runs use the local model caches. Voice recognition quality depends on game mix, dialogue level, music/effects, accent, and whether the game audio stream actually contains dialogue. The video supplied with the repair request contains no audio stream, so it can confirm the on-screen mode/overlay state but cannot verify that dialogue audio reached the app.

The source-level tests verify callback wiring and rendering contracts. A completed Android build is not a substitute for a real PS5 dialogue test on the target phone.
