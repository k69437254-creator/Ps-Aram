#!/usr/bin/env python3
from __future__ import annotations

import ast
import os
import stat
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BRANCH = "feature/platform-completion-pack"
EXPECTED_HEAD = "68890ea819cba0b9924497786346961e088d821f"

ENCODER_REL = "mobile/src/main/java/com/pslink/mobile/capture/ChiakiPcmAacEncoder.kt"
TIMELINE_REL = "mobile/src/main/java/com/pslink/mobile/capture/PcmPresentationTimeline.kt"
TEST_REL = "mobile/src/test/java/com/pslink/mobile/capture/PcmPresentationTimelineTest.kt"
OVERLAY_REL = "scripts/prepare_pslink_live_tv_streaming.py"
SCRIPT_REL = "scripts/fix_chiaki_hls_audio_timestamps.py"

ENCODER = ROOT / ENCODER_REL
TIMELINE = ROOT / TIMELINE_REL
TEST = ROOT / TEST_REL
OVERLAY = ROOT / OVERLAY_REL

MARKER = "PSLINK_CHIAKI_PCM_CONTIGUOUS_PTS_V1"

OLD_FIELD = "    private var lastInputPtsUs = 0L"
NEW_FIELD = """    // PSLINK_CHIAKI_PCM_CONTIGUOUS_PTS_V1
    private val ptsTimeline = PcmPresentationTimeline(sampleRate, channels)"""

OLD_BLOCK = """        val ptsUs = (ptsNs / 1000L).coerceAtLeast(lastInputPtsUs)
        lastInputPtsUs = ptsUs
        if (!queue.offer(PcmChunk(pcm16.copyOf(), ptsUs))) {"""

NEW_BLOCK = """        // Anchor once to Android's monotonic clock, then advance by PCM duration.
        // This prevents JNI callback-arrival jitter from bunching audio timestamps.
        val ptsUs = ptsTimeline.timestampFor(ptsNs, pcm16.size)
        if (!queue.offer(PcmChunk(pcm16.copyOf(), ptsUs))) {"""


TIMELINE_SOURCE = """// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile.capture

/**
 * Continuous PCM presentation clock.
 * The first chunk shares Android's monotonic clock domain with video.
 * Later chunks advance by their actual PCM sample-frame duration.
 * Fractional microseconds are retained to prevent long-term drift.
 */
internal class PcmPresentationTimeline(
    private val sampleRate: Int,
    private val channels: Int
) {
    private var nextPtsUs: Long? = null
    private var durationRemainder = 0L

    init {
        require(sampleRate > 0)
        require(channels in 1..2)
    }

    @Synchronized
    fun timestampFor(monotonicPtsNs: Long, pcmByteCount: Int): Long {
        require(monotonicPtsNs > 0L)
        require(pcmByteCount > 0 && pcmByteCount % (channels * 2) == 0) {
            "PCM byte count must contain complete 16-bit sample frames"
        }

        val ptsUs = nextPtsUs ?: (monotonicPtsNs / 1_000L)
        val frameCount = pcmByteCount.toLong() / (channels.toLong() * 2L)
        val numerator = frameCount * 1_000_000L + durationRemainder
        val durationUs = numerator / sampleRate

        durationRemainder = numerator % sampleRate
        nextPtsUs = Math.addExact(ptsUs, durationUs)
        return ptsUs
    }
}
"""


TEST_SOURCE = """// SPDX-License-Identifier: AGPL-3.0-only
package com.pslink.mobile.capture

import org.junit.Assert.assertEquals
import org.junit.Test

class PcmPresentationTimelineTest {
    @Test
    fun advancesByPcmDurationInsteadOfCallbackArrival() {
        val timeline = PcmPresentationTimeline(48_000, 2)

        assertEquals(10_000_000L, timeline.timestampFor(10_000_000_000L, 3_840))
        assertEquals(10_020_000L, timeline.timestampFor(10_025_000_000L, 3_840))
        assertEquals(10_040_000L, timeline.timestampFor(10_026_000_000L, 1_920))
    }

    @Test
    fun carriesFractionalMicrosecondsAcrossChunks() {
        val timeline = PcmPresentationTimeline(44_100, 1)

        assertEquals(1_000_000L, timeline.timestampFor(1_000_000_000L, 2))
        assertEquals(1_000_022L, timeline.timestampFor(1_010_000_000L, 2))
        assertEquals(1_000_045L, timeline.timestampFor(1_020_000_000L, 2))
        assertEquals(1_000_068L, timeline.timestampFor(1_030_000_000L, 2))
    }

    @Test
    fun avoidsLongTermRoundingDriftAt44100Hz() {
        val timeline = PcmPresentationTimeline(44_100, 1)
        repeat(44_100) {
            timeline.timestampFor(2_000_000_000L, 2)
        }
        assertEquals(3_000_000L, timeline.timestampFor(2_000_000_000L, 2))
    }
}
"""


def git(*args: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        check=True,
    )
    return result.stdout.strip() if capture else ""


def backup(path: Path) -> None:
    if not path.is_file():
        return
    folder = ROOT / ".pslink-backups/chiaki-audio-pts"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"{path.name}.{time.time_ns()}.before"
    target.write_bytes(path.read_bytes())


def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = stat.S_IMODE(path.stat().st_mode) if path.exists() else 0o644
    temporary = path.with_name(path.name + ".pslink-tmp")
    temporary.write_text(content, encoding="utf-8", newline="\n")
    temporary.chmod(mode)
    os.replace(temporary, path)


def patch_encoder() -> None:
    if not ENCODER.is_file():
        raise SystemExit(f"Missing encoder: {ENCODER}")

    source = ENCODER.read_text(encoding="utf-8")

    if MARKER in source:
        if not TIMELINE.is_file() or not TEST.is_file():
            raise SystemExit("Partial PCM timestamp repair detected.")
        return

    if source.count(OLD_FIELD) != 1 or source.count(OLD_BLOCK) != 1:
        raise SystemExit("Chiaki AAC source anchors do not match exactly.")

    if TIMELINE.exists() or TEST.exists():
        raise SystemExit("Refusing to overwrite an existing timeline or test.")

    updated = source.replace(OLD_FIELD, NEW_FIELD, 1)
    updated = updated.replace(OLD_BLOCK, NEW_BLOCK, 1)

    backup(ENCODER)
    atomic_write(TIMELINE, TIMELINE_SOURCE)
    atomic_write(TEST, TEST_SOURCE)
    atomic_write(ENCODER, updated)


def patch_overlay_cleanup() -> None:
    source = OVERLAY.read_text(encoding="utf-8")

    old = r'"\t\tpsLinkTranslator?.close()\n\t\tpsLinkTvClient?.close()"'
    new = r'"\t\tpsLinkTranslator?.close()\n\t\tpsLinkTranslator?.stop()\n\t\tviewModel.session.encodedVideoSampleCallback = null\n\t\tviewModel.session.decodedAudioSampleCallback = null\n\tpsLinkTvClient?.close()"'

    if new in source:
        return
    if source.count(old) != 1:
        raise SystemExit("StreamActivity cleanup anchor mismatch.")

    backup(OVERLAY)
    updated = source.replace(old, new, 1)
    ast.parse(updated, filename=str(OVERLAY))
    atomic_write(OVERLAY, updated)
def main() -> None:
    if git("rev-parse", "--abbrev-ref", "HEAD", capture=True) != BRANCH:
        raise SystemExit("Wrong branch. No branch switch will be performed.")

    if git("rev-parse", "HEAD", capture=True) != EXPECTED_HEAD:
        raise SystemExit("Local HEAD changed. Refusing to commit on an unexpected base.")

    if subprocess.run(
        ["git", "diff", "--cached", "--quiet"], cwd=ROOT
    ).returncode != 0:
        raise SystemExit("There are already staged changes. Nothing was committed.")

    remote = git(
        "ls-remote", "origin", f"refs/heads/{BRANCH}", capture=True
    ).split()

    if not remote or remote[0] != EXPECTED_HEAD:
        raise SystemExit("Remote branch changed. Refusing to overwrite it.")

    patch_encoder()
    patch_overlay_cleanup()

    git("diff", "--check")

    targets = [
        ENCODER_REL,
        TIMELINE_REL,
        TEST_REL,
        OVERLAY_REL,
        SCRIPT_REL,
    ]
    git("add", "--", *targets)

    staged = set(git("diff", "--cached", "--name-only", capture=True).splitlines())
    expected = set(targets)

    if staged != expected:
        raise SystemExit(
            "Staged paths differ from the intended repair. "
            f"Expected: {sorted(expected)}; got: {sorted(staged)}"
        )

    git("diff", "--cached", "--check")

    git(
        "commit",
        "-m",
        "fix: keep Chiaki HLS audio timestamps sample-contiguous",
    )
    git("push", "origin", BRANCH)

    local_head = git("rev-parse", "HEAD", capture=True)
    remote_after = git(
        "ls-remote", "origin", f"refs/heads/{BRANCH}", capture=True
    ).split()

    if not remote_after or remote_after[0] != local_head:
        raise SystemExit("Push verification failed: remote and local HEAD differ.")

    print("تم رفع الإصلاح والتحقق من تطابق رأس الفرع.")
    print(f"Commit: {local_head}")
    print("GitHub Actions:")
    print("https://github.com/k69437254-creator/Ps-Aram/actions")


if __name__ == "__main__":
    main()
