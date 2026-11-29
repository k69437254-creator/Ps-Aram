# Xbox Remote Play integration — implementation candidate

This change imports the Android `NanoRustBridge` implementation from the pinned
`Geocld/XStreaming` commit `7fc4e41b5c3e6d08f4bb032820d461c6699e6adc` and removes
its optional `GameRecorder` callbacks because PS Mobile does not include that
upstream recorder class.

It adds a native Android XAL flow using Microsoft OAuth authorization-code + PKCE,
Android Keystore P-256 request signing, encrypted token persistence, Xbox Sisu/XSTS
and xHome token acquisition, home-console discovery, a `SurfaceView` session screen,
MediaCodec H.264 decoding, AudioTrack Opus playback, and touchscreen/physical
controller input forwarding through the Rust WebRTC data channel.

## Validation status

The included `scripts/check-xbox-remote-play.sh` checks source contracts only. It
does not prove successful Gradle compilation, Rust compilation, Microsoft login,
console discovery, WebRTC negotiation, media playback or hardware-controller input.
Those require the CI build plus manual testing with a real Microsoft account and
Xbox console. The integration targets arm64-v8a because the current Rust build task
only builds `aarch64-linux-android`.

## Security

OAuth refresh tokens are encrypted with an AES-GCM key held by Android Keystore;
the XAL P-256 signing key is also held by Android Keystore. Tokens and signatures
must never be logged. The OAuth callback is state-checked before code exchange.

## Licensing notice

The native engine is AGPL-3.0. The imported Android bridge is taken from the same
AGPL-3.0 upstream repository. Review the licence obligations and source-code
distribution requirements before distributing PS Mobile binaries, especially
commercial builds. This document is not legal advice.

## Required hardware validation

1. Sign in with a Microsoft account and verify the OAuth state callback.
2. Refresh credentials after app restart and verify token rotation.
3. Discover the user's Xbox home console while both devices are online.
4. Start/stop a session and verify H.264 video plus Opus audio.
5. Verify A/B/X/Y, menu/view, D-pad, bumpers, triggers and both sticks on a real game.
6. Test network loss, expired tokens, console asleep/offline, Surface recreation and
   app background/foreground transitions.

Do not advertise end-to-end Xbox Remote Play as verified until these tests pass.
