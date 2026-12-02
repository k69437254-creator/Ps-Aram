# PS Link live game-audio dialogue model

- ASR runtime: `com.alphacephei:vosk-android:0.3.75@aar`.
- JNI binding: `net.java.dev.jna:jna:5.18.1@aar`.
- Speech model: `vosk-model-small-en-us-0.15` (English US, Apache-2.0).
- Download: `https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip`.
- Expected archive size: `41,205,931` bytes.
- Expected SHA-256: `30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498`.
- Input: signed PCM16 decoded from the active Chiaki game stream. The native callback only enqueues a bounded copy; speech processing happens on a worker thread.
- Processing: stereo-to-mono downmix, band-limited streaming resample to 16 kHz (anti-alias low-pass FIR), Vosk final speech segments coalesced across a short quiet window with boundary-overlap de-duplication, then one ML Kit English-to-Arabic translation per completed phrase. Unstable partial hypotheses are not shown.
- Output: phone caption overlay, paired Android TV receiver, and authenticated phone-hosted browser/Roku caption receivers.

The Vosk model is downloaded on first use to app-private storage, hash-verified before extraction, checked for its complete acoustic/configuration/graph/i-vector file set, and installed under a process-wide lock using a staging-directory promotion. Model downloads may use any active internet connection (Wi-Fi or mobile data); the Vosk archive is about 40 MB. Extraction has path-traversal, entry-count, and uncompressed-size limits. This feature does not record microphone audio. The project still requires an Android build and a real PS5 stream test before runtime support can be certified.
