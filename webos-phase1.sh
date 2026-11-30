#!/usr/bin/env bash

# PS Link webOS repair - controlled multi-part script
# No commit, push, branch changes, or deployment.

set +e

ROOT="/root/PS-Link-Copilot"
EXPECTED_BRANCH="feature/platform-completion-pack"
EXPECTED_HEAD="3a4ca42a93007a2d27854da0b4d39ca0b3041695"

cd "$ROOT" || exit 1

fail() {
    echo
    echo "STOP: $1"
    exit 1
}

echo "===== PS LINK WEBOS REPAIR: PREFLIGHT ====="

command -v git >/dev/null 2>&1 || fail "Git is unavailable."
command -v python3 >/dev/null 2>&1 || fail "Python 3 is unavailable."
command -v node >/dev/null 2>&1 || fail "Node.js is unavailable."

BRANCH="$(git branch --show-current)"
HEAD="$(git rev-parse HEAD 2>/dev/null)"

echo "Branch: $BRANCH"
echo "HEAD:   $HEAD"

[ "$BRANCH" = "$EXPECTED_BRANCH" ] ||
    fail "Unexpected branch. No files were modified."

[ "$HEAD" = "$EXPECTED_HEAD" ] ||
    fail "Unexpected HEAD. No files were modified."

git diff --quiet -- receivers/webos ||
    fail "Tracked webOS files have local modifications."

git diff --cached --quiet -- receivers/webos ||
    fail "Tracked webOS files have staged modifications."

for file in \
    receivers/webos/appinfo.json \
    receivers/webos/index.html \
    receivers/webos/app.js \
    receivers/webos/app.css \
    receivers/webos/media-player.js \
    receivers/webos/pslink-client.js \
    receivers/webos/tests/receiver.test.js
do
    [ -f "$file" ] || fail "Required file is missing: $file"
done

echo
echo "===== BASELINE VALIDATION ====="

python3 - <<'PY'
import json
from pathlib import Path

p = Path("receivers/webos/appinfo.json")
data = json.loads(p.read_text(encoding="utf-8"))

assert data.get("id") == "com.pslink.tvreceiver"
assert data.get("main") == "index.html"

for name in (
    "index.html",
    "app.js",
    "app.css",
    "media-player.js",
    "pslink-client.js",
):
    assert (Path("receivers/webos") / name).is_file(), name

print("webOS metadata JSON: valid")
print("Required receiver source files: present")
PY

[ "$?" -eq 0 ] || fail "Baseline validation failed."

STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
BACKUP=".pslink-backups/webos-phase1-$STAMP"

mkdir -p "$BACKUP" || fail "Cannot create backup directory."

cp -a receivers/webos "$BACKUP/" ||
    fail "Could not back up webOS source."

echo
echo "Backup created: $BACKUP"
echo "Preflight completed successfully."
echo "No source files have been modified yet."


echo

echo
echo "===== APPLY WEBOS METADATA, ICONS AND BACK HISTORY ====="

python3 - <<'PY'
import json
import math
import struct
import zlib
from pathlib import Path

root = Path("receivers/webos")
meta_path = root / "appinfo.json"
app_path = root / "app.js"

def replace_once(source, old, new, label):
    count = source.count(old)
    if count != 1:
        raise RuntimeError(
            f"{label}: expected exactly one anchor, found {count}"
        )
    return source.replace(old, new, 1)

# --------------------------------------------------
# Generate clean, anti-aliased PNG application icons.
# Pure Python standard library; no external packages.
# --------------------------------------------------

def make_icon(size, path):
    scale = 3
    n = size * scale
    high = bytearray(n * n * 4)

    def inside_triangle(x, y, a, b, c):
        def cross(p1, p2, px, py):
            return ((p2[0] - p1[0]) * (py - p1[1]) -
                    (p2[1] - p1[1]) * (px - p1[0]))
        d1 = cross(a, b, x, y)
        d2 = cross(b, c, x, y)
        d3 = cross(c, a, x, y)
        return not (
            (d1 < 0 or d2 < 0 or d3 < 0) and
            (d1 > 0 or d2 > 0 or d3 > 0)
        )

    def segment_distance(px, py, ax, ay, bx, by):
        dx, dy = bx - ax, by - ay
        length = dx * dx + dy * dy
        if not length:
            return math.hypot(px - ax, py - ay)
        t = max(0.0, min(1.0,
            ((px - ax) * dx + (py - ay) * dy) / length))
        return math.hypot(px - ax - t * dx, py - ay - t * dy)

    for y in range(n):
        for x in range(n):
            u = (x + 0.5) / n
            v = (y + 0.5) / n

            cx = min(max(u, 0.17), 0.83)
            cy = min(max(v, 0.17), 0.83)
            rounded = math.hypot(u - cx, v - cy) <= 0.17

            if not rounded:
                color = (9, 13, 22, 0)
            else:
                t = min(1.0, max(0.0, v))
                color = (
                    int(10 + 9 * t),
                    int(20 + 12 * t),
                    int(39 + 25 * t),
                    255
                )

                radius = math.hypot(u - 0.5, v - 0.5)

                # Cyan circular streaming ring.
                if abs(radius - 0.285) < 0.038:
                    color = (52, 207, 239, 255)

                # White play symbol.
                if inside_triangle(
                    u, v,
                    (0.435, 0.345),
                    (0.435, 0.655),
                    (0.685, 0.5)
                ):
                    color = (245, 250, 255, 255)

                # Small connection indicator.
                if math.hypot(u - 0.755, v - 0.255) < 0.043:
                    color = (104, 232, 255, 255)

            i = (y * n + x) * 4
            high[i:i + 4] = bytes(color)

    # 3x3 box downsampling for smooth edges.
    pixels = bytearray(size * size * 4)
    for y in range(size):
        for x in range(size):
            sums = [0, 0, 0, 0]
            for sy in range(scale):
                for sx in range(scale):
                    i = (((y * scale + sy) * n) +
                         (x * scale + sx)) * 4
                    for c in range(4):
                        sums[c] += high[i + c]
            j = (y * size + x) * 4
            pixels[j:j + 4] = bytes(
                (value + 4) // 9 for value in sums
            )

    def chunk(kind, data):
        return (
            struct.pack(">I", len(data)) + kind + data +
            struct.pack(">I", zlib.crc32(kind + data) & 0xffffffff)
        )

    raw = b"".join(
        b"\x00" + pixels[y * size * 4:(y + 1) * size * 4]
        for y in range(size)
    )

    png = (
        b"\x89PNG\r\n\x1a\n" +
        chunk(b"IHDR", struct.pack(">2I5B", size, size, 8, 6, 0, 0, 0)) +
        chunk(b"IDAT", zlib.compress(raw, 9)) +
        chunk(b"IEND", b"")
    )
    path.write_bytes(png)

make_icon(80, root / "icon.png")
make_icon(130, root / "largeicon.png")

# --------------------------------------------------
# Update webOS metadata.
# --------------------------------------------------

meta = json.loads(meta_path.read_text(encoding="utf-8"))
assert meta.get("id") == "com.pslink.tvreceiver"
assert meta.get("main") == "index.html"

meta["version"] = "1.0.1"
meta["icon"] = "icon.png"
meta["largeIcon"] = "largeicon.png"
meta["iconColor"] = "#090D16"

meta_path.write_text(
    json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
    encoding="utf-8"
)

# --------------------------------------------------
# Implement webOS Back using the official History API.
# --------------------------------------------------

app = app_path.read_text(encoding="utf-8")

app = replace_once(
    app,
    "  var receiver = null;\n",
    "  var receiver = null;\n  var connectionGeneration = 0;\n",
    "connection generation"
)

app = replace_once(
    app,
    "  var streamUrlReceived = false;\n",
    """  var streamUrlReceived = false;
  var backHistoryArmed = false;
  var previousHistoryState = null;
  var previousHistoryUrl = null;
""",
    "back history state"
)

history_functions = """  function armBackHistory() {
    if (backHistoryArmed || !window.history ||
        typeof window.history.pushState !== "function") return;

    var oldState = window.history.state;
    var oldUrl = window.location.href;

    try {
      window.history.pushState(
        { psLinkBackGuard: true },
        "",
        oldUrl
      );
      previousHistoryState = oldState;
      previousHistoryUrl = oldUrl;
      backHistoryArmed = true;
    } catch (ignore) {
      previousHistoryState = null;
      previousHistoryUrl = null;
    }
  }

  function releaseBackHistory() {
    if (!backHistoryArmed) return;

    var oldState = previousHistoryState;
    var oldUrl = previousHistoryUrl;

    backHistoryArmed = false;
    previousHistoryState = null;
    previousHistoryUrl = null;

    try {
      if (window.history &&
          typeof window.history.replaceState === "function") {
        window.history.replaceState(
          oldState,
          "",
          oldUrl || window.location.href
        );
      }
    } catch (ignore) {}
  }

"""

app = replace_once(
    app,
    "  function status(message, state) {\n",
    history_functions + "  function status(message, state) {\n",
    "history functions insertion"
)

app = replace_once(
    app,
    """  function disconnect() {
    var activeReceiver = receiver;
    receiver = null;

""",
    """  function disconnect() {
    var activeReceiver = receiver;
    connectionGeneration += 1;
    receiver = null;
    releaseBackHistory();

""",
    "disconnect history cleanup"
)

app = replace_once(
    app,
    """        onReady: function (ready) {
          setConnected(ready);
          if (!ready) resetPlayback();
        },
""",
    """        onReady: function (ready) {
          if (!receiver ||
              thisConnection !== connectionGeneration) return;

          setConnected(ready);

          if (ready) {
            armBackHistory();
          } else {
            connectionGeneration += 1;
            receiver = null;
            releaseBackHistory();
            resetPlayback();
          }
        },
""",
    "connection lifecycle callback"
)

# Give each receiver instance a generation token.
app = replace_once(
    app,
    """    try {
      receiver = new window.PSLinkReceiver({
""",
    """    try {
      var thisConnection = ++connectionGeneration;

      receiver = new window.PSLinkReceiver({
""",
    "receiver generation token"
)

old_keys = """  window.addEventListener("keydown", function (event) {
    if (event.key === "Escape" || event.keyCode === 27) {
      disconnect();
    }
  });
"""

new_keys = """  window.addEventListener("keydown", function (event) {
    if (event.key === "Escape" || event.keyCode === 27) {
      if (!receiver) return;
      if (typeof event.preventDefault === "function") {
        event.preventDefault();
      }
      disconnect();
    }
  });

  window.addEventListener("popstate", function () {
    if (!backHistoryArmed) return;

    // The browser has already consumed our history entry.
    backHistoryArmed = false;
    previousHistoryState = null;
    previousHistoryUrl = null;

    disconnect();
  });
"""

app = replace_once(
    app,
    old_keys,
    new_keys,
    "Escape and webOS Back handlers"
)

app_path.write_text(app, encoding="utf-8")

# --------------------------------------------------
# Add isolated behavioral tests; preserve existing tests.
# --------------------------------------------------

test_source = r'''/* SPDX-License-Identifier: AGPL-3.0-only */
"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const app = fs.readFileSync(
  path.join(__dirname, "../app.js"), "utf8"
);

const elements = new Map();
const windowListeners = {};
const initialState = { screen: "home" };

function element(id) {
  if (!elements.has(id)) {
    elements.set(id, {
      id,
      value: id === "host" ? "192.168.1.20" : "123456",
      disabled: false,
      hidden: false,
      textContent: "",
      listeners: {},
      addEventListener(name, callback) {
        this.listeners[name] = callback;
      },
      setAttribute() {},
      classList: {
        add() {},
        remove() {}
      }
    });
  }
  return elements.get(id);
}

const document = {
  body: {
    classList: {
      add() {},
      remove() {}
    }
  },
  getElementById: element
};

let pushCount = 0;
let replaceCount = 0;
let disconnectCount = 0;
let lastOptions = null;

const history = {
  state: initialState,
  pushState(state) {
    pushCount += 1;
    this.state = state;
  },
  replaceState(state) {
    replaceCount += 1;
    this.state = state;
  }
};

const window = {
  location: { href: "file:///index.html" },
  history,
  addEventListener(name, callback) {
    windowListeners[name] = callback;
  },
  PSLinkMediaPlayer: function () {
    return {
      start() {},
      stop() {}
    };
  },
  PSLinkReceiver: function (options) {
    lastOptions = options;
    this.connect = function () {};
    this.disconnect = function () {
      disconnectCount += 1;
    };
  }
};

vm.runInNewContext(app, { window, document });

function connect() {
  element("pairing-form").listeners.submit({
    preventDefault() {}
  });
  assert.equal(typeof lastOptions.onReady, "function");
  return lastOptions;
}

// A successful connection arms exactly one Back history entry.
const first = connect();
first.onReady(true);
first.onReady(true);

assert.equal(pushCount, 1);
assert.equal(history.state.psLinkBackGuard, true);

// Remote Back consumes the guard and disconnects exactly once.
history.state = initialState;
windowListeners.popstate({ state: initialState });

assert.equal(disconnectCount, 1);
assert.equal(element("disconnect").disabled, true);
assert.equal(replaceCount, 0);

windowListeners.popstate({ state: initialState });
assert.equal(disconnectCount, 1);

// Manual disconnect removes the guard without navigating backward.
const second = connect();
second.onReady(true);

assert.equal(pushCount, 2);
element("disconnect").listeners.click();

assert.equal(disconnectCount, 2);
assert.equal(replaceCount, 1);
assert.equal(history.state.screen, "home");

windowListeners.popstate({ state: initialState });
assert.equal(disconnectCount, 2);

// Connection loss restores the previous history state.
const third = connect();
third.onReady(true);
third.onReady(false);

assert.equal(replaceCount, 2);
assert.equal(element("connect").disabled, false);

// A stale ready callback must not re-arm the history guard.
third.onReady(true);
assert.equal(pushCount, 3);

// Escape remains a supported manual disconnect shortcut.
const fourth = connect();
fourth.onReady(true);

let prevented = false;
windowListeners.keydown({
  key: "Escape",
  keyCode: 27,
  preventDefault() {
    prevented = true;
  }
});

assert.equal(prevented, true);
assert.equal(disconnectCount, 3);
assert.equal(replaceCount, 3);

console.log("webOS Back history behavioral tests passed.");
console.log("webOS manual disconnect history tests passed.");
console.log("webOS stale connection callback tests passed.");
'''

test_path = root / "tests" / "back-button.test.js"
if test_path.exists():
    raise RuntimeError("Back-button test already exists; refusing to overwrite it.")
test_path.write_text(test_source, encoding="utf-8")

print("webOS metadata and icons updated.")
print("Back history handling added.")
print("Independent Back-button behavioral tests created.")
PY

[ "$?" -eq 0 ] || fail "Could not apply webOS source changes."

echo
echo "===== RUN WEBOS SOURCE VALIDATION ====="

python3 - <<'PY'
import json
import struct
from pathlib import Path

root = Path("receivers/webos")
meta = json.loads((root / "appinfo.json").read_text(encoding="utf-8"))

assert meta["id"] == "com.pslink.tvreceiver"
assert meta["icon"] == "icon.png"
assert meta["largeIcon"] == "largeicon.png"
assert meta["version"] == "1.0.1"

for name, expected in (("icon.png", 80), ("largeicon.png", 130)):
    data = (root / name).read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n", name
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (expected, expected), name

app = (root / "app.js").read_text(encoding="utf-8")
assert "window.addEventListener(\"popstate\"" in app
assert "history.pushState" in app
assert "history.replaceState" in app
assert "disableBackHistoryAPI" not in meta

print("webOS metadata JSON: valid")
print("80x80 and 130x130 PNG icons: valid")
print("webOS Back history contract: present")
PY

[ "$?" -eq 0 ] || fail "webOS metadata or icon validation failed."

node --check receivers/webos/app.js
[ "$?" -eq 0 ] || fail "webOS app.js syntax failed."

node --check receivers/webos/tests/back-button.test.js
[ "$?" -eq 0 ] || fail "Back-button test syntax failed."

node receivers/webos/tests/receiver.test.js
[ "$?" -eq 0 ] || fail "Existing webOS receiver tests failed."

node receivers/webos/tests/back-button.test.js
[ "$?" -eq 0 ] || fail "webOS Back-button behavioral tests failed."

git diff --check -- receivers/webos
[ "$?" -eq 0 ] || fail "webOS diff whitespace validation failed."

echo
echo "===== WEBOS PHASE 1 COMPLETED ====="
echo "Source changes and local tests completed."
echo "No commit, push, branch change, or deployment was performed."

\n