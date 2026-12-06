#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
python3 scripts/validate_package.py
bash -n scripts/bootstrap.sh scripts/build.sh scripts/push-github.sh scripts/check-ps5-wiring.sh
python3 -m py_compile scripts/prepare_upstream.py scripts/validate_package.py scripts/apply_live_audio_patch.py
if [[ -f third_party/chiaki-ng/CMakeLists.txt ]] && grep -Fq "PSLINK_LIVE_AUDIO_CAPTURE_V1" third_party/chiaki-ng/android/app/src/main/cpp/chiaki-jni.c 2>/dev/null; then
    bash scripts/check-ps5-wiring.sh
else
    echo "Chiaki source wiring checks deferred: run bash scripts/bootstrap.sh to prepare the pinned source and live-audio bridge first."
fi
printf '\nStatic source checks passed. A successful compile and a real PS5 device test are still required.\n'
