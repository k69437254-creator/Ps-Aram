# Xbox Nano native engine probe

## Imported upstream component

- Project: Geocld/XStreaming
- Repository: https://github.com/Geocld/XStreaming
- Pinned commit: `7fc4e41b5c3e6d08f4bb032820d461c6699e6adc`
- Imported component: `nano-rs`
- License: AGPL-3.0; upstream license is retained with the source.

## What this probe tests

1. Packaging `libnano_rs.so` for Android `arm64-v8a`.
2. Loading the native Rust library.
3. Resolving the upstream JNI create function.
4. Creating a native bridge handle.
5. Releasing the native bridge handle.

The diagnostic Activity is internal (`exported=false`).

## What this does not implement

This probe does not implement Microsoft authentication, secure Xbox token
storage, console discovery, pairing, session negotiation, WebRTC signaling,
video/audio playback, controller forwarding, or a real Xbox Remote Play
session.

A successful CI build proves compilation and packaging only.
A successful on-device probe proves native loading and bridge creation only.
Neither proves a working Xbox streaming session.

## Build target

The initial native build targets `aarch64-linux-android` and packages the
result as `arm64-v8a`.

## Next implementation gate

After the native probe builds and passes on a real Android device, the next
stages are Microsoft sign-in, Xbox discovery and pairing, session lifecycle,
media rendering/audio, and gamepad forwarding. These require separate
functional tests against a real Xbox console.
