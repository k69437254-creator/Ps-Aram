# PS Link live game-audio dialogue model

- ASR runtime: `com.alphacephei:vosk-android:0.3.75@aar`.
- JNI binding: `net.java.dev.jna:jna:5.18.1@aar`.
- Speech model: `vosk-model-small-en-us-0.15` (English US, Apache-2.0).
- Download: `https://alphacephei.com/vosk/models/vosk-model-small-en-us-0.15.zip`.
- Expected archive size: `41,205,931` bytes.
- Expected SHA-256: `30f26242c4eb449f948e42cb302dd7a686cb29a3423a8367f99ff41780942498`.
- Input: signed PCM16 decoded from the active Chiaki game stream. The native callback only enqueues a bounded copy; speech processing happens on a worker thread.
- Processing: stereo-to-mono downmix, streaming resample to 16 kHz, Vosk final-utterance recognition, then ML Kit English-to-Arabic translation.
- Output: phone caption overlay, paired Android TV receiver, and authenticated phone-hosted browser/Roku caption receivers.

The model is downloaded on first use to app-private storage, hash-verified before extraction, and extracted with path-traversal and uncompressed-size limits. This feature does not record microphone audio. The project still requires an Android build and a real PS5 stream test before runtime support can be certified.
