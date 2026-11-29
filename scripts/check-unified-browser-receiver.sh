#!/usr/bin/env bash
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
command -v node >/dev/null 2>&1 || { echo "ERROR: node is required" >&2; exit 1; }
command -v python3 >/dev/null 2>&1 || { echo "ERROR: python3 is required" >&2; exit 1; }

echo "===== UNIFIED BROWSER JAVASCRIPT SYNTAX ====="
node --check receivers/web/receiver-capabilities.js
node --check receivers/web/app.js
node --check receivers/web/pslink-client.js
node --check receivers/web/media-player.js

echo "===== EXISTING BROWSER RECEIVER TESTS ====="
node receivers/web/tests/protocol.test.js
node receivers/web/tests/receiver.test.js
node receivers/web/tests/hls-integration.test.js
node receivers/web/tests/local-hosted-contract.test.js

echo "===== UNIFIED BROWSER CAPABILITY TESTS ====="
node receivers/web/tests/capabilities.test.js
node receivers/web/tests/unified-browser-contract.test.js

echo "===== PLATFORM MATRIX JSON ====="
python3 -m json.tool platforms/browser-receiver-matrix.json >/dev/null

echo "===== PATCH WHITESPACE VALIDATION ====="
git diff --check

echo "PASS: unified browser receiver source contracts and automated tests. Physical TV validation is still required."
