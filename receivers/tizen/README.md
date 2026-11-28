# PS Link for Samsung Tizen TV

## Implemented receiver features

- PS Link v2 WebSocket pairing using the receiver IP address and a six-digit pairing code.
- Shared PS Link transport client.
- Arabic subtitle and caption rendering.
- Samsung AVPlay integration for HLS playlist URLs received from the paired phone.
- Playback controls and playback-state feedback.
- Handling for WebSocket disconnection, AVPlay errors, buffering and stream completion.
- Samsung TV remote navigation using directional keys and Enter.
- Samsung Back key handling without disconnecting an idle receiver.
- Spatial caption positioning when incoming caption lines provide normalized coordinates.

Automatic device discovery is not implemented. The receiver currently relies on
manual connection and pairing.

## Video, audio and HLS

The Android phone application contains the HLS publisher. It packages H.264
video and AAC-LC audio into MPEG-TS segments and publishes an HLS playlist.
The Tizen receiver obtains the playlist URL through the PS Link pairing
session and passes it to Samsung AVPlay.

The phone-side implementation includes an AAC-LC ADTS framing path and
transport-stream signaling. Automated tests cover transport-stream structure,
AAC signaling and framing. These tests do not establish perceptual audio
quality, successful playback on every TV model, or verified audio/video
synchronization on physical Samsung hardware.

The receiver does not decode raw media packets itself.

## Captions

Spatial captions are mapped onto the available video content rectangle using
normalized line coordinates. If spatial rendering is unavailable or invalid,
caption text is shown in the regular subtitle panel instead.

The receiver does not currently establish calibrated game-specific geometry
or guarantee frame-accurate caption synchronization with the video.

## Remaining integration and device validation

- WGT packaging and signing.
- Installation and launch validation on supported Samsung Tizen TVs.
- Physical-device validation of pairing, reconnection, HLS video and audio,
  subtitle delivery, spatial caption placement, remote navigation and
  long-session stability.

Source-level checks and simulated tests do not prove that a signed application
works on physical television hardware. A valid Samsung certificate profile
and the appropriate signing setup are required for installable packages.
