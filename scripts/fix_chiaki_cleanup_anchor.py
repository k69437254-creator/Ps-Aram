#!/usr/bin/env python3
from __future__ import annotations

import ast
import os
import stat
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

BRANCH = "feature/platform-completion-pack"
BASE_HEAD = "f9f2fd76d8bb18e9db774c45864d0c8780880c55"

TARGET_REL = "scripts/prepare_pslink_live_tv_streaming.py"
UPSTREAM_REL = "scripts/prepare_pslink_upstream.py"
FIX_REL = "scripts/fix_chiaki_cleanup_anchor.py"

TARGET = ROOT / TARGET_REL
UPSTREAM = ROOT / UPSTREAM_REL

# The upstream preparation script inserts this exact onDestroy sequence.
UPSTREAM_PATCH = (
    r'patch(stream, "\t\tsuper.onDestroy()\n\t\tcontrolsJob?.cancel()\n", '
    r'"\t\tpsLinkTranslator?.close()\n\t\tpsLinkTvClient?.close()\n'
    r'\t\tsuper.onDestroy()\n\t\tcontrolsJob?.cancel()\n", '
    r'"release PS Link stream tools")'
)

# Incorrect anchor: stop() was expected before it was actually inserted,
# and the TV-client line had only one tab instead of two.
BAD_OLD = (
    r'\t\tpsLinkTranslator?.close()\n'
    r'\t\tpsLinkTranslator?.stop()\n'
    r'\tpsLinkTvClient?.close()'
)

# Actual sequence produced by prepare_pslink_upstream.py.
GOOD_OLD = (
    r'\t\tpsLinkTranslator?.close()\n'
    r'\t\tpsLinkTvClient?.close()'
)

# Incorrect replacement also had the TV-client line mis-indented.
BAD_NEW = (
    r'\t\tpsLinkTranslator?.close()\n'
    r'\t\tpsLinkTranslator?.stop()\n'
    r'\t\tviewModel.session.encodedVideoSampleCallback = null\n'
    r'\t\tviewModel.session.decodedAudioSampleCallback = null\n'
    r'\tpsLinkTvClient?.close()'
)

# Correct cleanup sequence, with consistent indentation.
GOOD_NEW = (
    r'\t\tpsLinkTranslator?.close()\n'
    r'\t\tpsLinkTranslator?.stop()\n'
    r'\t\tviewModel.session.encodedVideoSampleCallback = null\n'
    r'\t\tviewModel.session.decodedAudioSampleCallback = null\n'
    r'\t\tpsLinkTvClient?.close()'
)


def git(*args: str, capture: bool = False) -> str:
    result = subprocess.run(
        ["git", *args],
        cwd=ROOT,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.PIPE if capture else None,
        check=False,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "").strip()
        raise SystemExit(f"Git command failed: git {' '.join(args)}\n{detail}")
    return result.stdout.strip() if capture else ""


def has_diff(*args: str) -> bool:
    result = subprocess.run(
        ["git", "diff", *args],
        cwd=ROOT,
        check=False,
    )
    if result.returncode not in (0, 1):
        raise SystemExit("Could not inspect Git diff safely.")
    return result.returncode == 1


def backup(path: Path) -> None:
    folder = ROOT / ".pslink-backups/chiaki-cleanup-anchor"
    folder.mkdir(parents=True, exist_ok=True)

    target = folder / f"{path.name}.{time.time_ns()}.before"
    target.write_bytes(path.read_bytes())


def atomic_write(path: Path, content: str) -> None:
    mode = stat.S_IMODE(path.stat().st_mode)
    temporary = path.with_name(path.name + ".pslink-fix-tmp")

    temporary.write_text(
        content,
        encoding="utf-8",
        newline="\n",
    )
    temporary.chmod(mode)
    os.replace(temporary, path)


def main() -> None:
    if git("rev-parse", "--abbrev-ref", "HEAD", capture=True) != BRANCH:
        raise SystemExit("Wrong branch. No branch switch will be performed.")

    local_head = git("rev-parse", "HEAD", capture=True)
    if local_head != BASE_HEAD:
        raise SystemExit(
            "Unexpected local HEAD. Refusing to patch an unverified base.\n"
            f"Expected: {BASE_HEAD}\nFound:    {local_head}"
        )

    if has_diff("--cached", "--quiet"):
        raise SystemExit("Staged changes already exist. Nothing was modified.")

    if has_diff("--quiet", "--", TARGET_REL):
        raise SystemExit(
            f"{TARGET_REL} already has local edits. "
            "Refusing to overwrite them."
        )

    remote = git(
        "ls-remote",
        "origin",
        f"refs/heads/{BRANCH}",
        capture=True,
    ).split()

    if not remote or remote[0] != BASE_HEAD:
        raise SystemExit(
            "Remote branch is not at the inspected base commit. "
            "Refusing to push over newer work."
        )

    if not TARGET.is_file() or not UPSTREAM.is_file():
        raise SystemExit("Required overlay source files are missing.")

    target_source = TARGET.read_text(encoding="utf-8")
    upstream_source = UPSTREAM.read_text(encoding="utf-8")

    if upstream_source.count(UPSTREAM_PATCH) != 1:
        raise SystemExit(
            "Upstream cleanup insertion differs from the inspected version."
        )

    if target_source.count(BAD_OLD) != 1:
        raise SystemExit(
            "Incorrect cleanup anchor was not found exactly once."
        )

    if target_source.count(BAD_NEW) != 1:
        raise SystemExit(
            "Incorrect cleanup replacement was not found exactly once."
        )

    updated = target_source.replace(BAD_OLD, GOOD_OLD, 1)
    updated = updated.replace(BAD_NEW, GOOD_NEW, 1)

    if updated.count(GOOD_OLD) != 1:
        raise SystemExit("Correct upstream cleanup anchor verification failed.")

    if updated.count(GOOD_NEW) != 1:
        raise SystemExit("Correct cleanup replacement verification failed.")

    required = (
        "psLinkTranslator?.stop()",
        "viewModel.session.encodedVideoSampleCallback = null",
        "viewModel.session.decodedAudioSampleCallback = null",
        "psLinkTvClient?.close()",
    )
    for token in required:
        if token not in updated:
            raise SystemExit(f"Missing required cleanup operation: {token}")

    # Validate Python syntax before touching the tracked file.
    ast.parse(updated, filename=str(TARGET))
    ast.parse(upstream_source, filename=str(UPSTREAM))

    backup(TARGET)
    atomic_write(TARGET, updated)

    # Re-parse the exact written file.
    ast.parse(TARGET.read_text(encoding="utf-8"), filename=str(TARGET))

    git("diff", "--check")

    targets = [TARGET_REL, FIX_REL]
    git("add", "--", *targets)

    staged = set(
        git("diff", "--cached", "--name-only", capture=True).splitlines()
    )
    expected = set(targets)

    if staged != expected:
        raise SystemExit(
            "Staged paths differ from the intended repair.\n"
            f"Expected: {sorted(expected)}\n"
            f"Found:    {sorted(staged)}"
        )

    git("diff", "--cached", "--check")

    git(
        "commit",
        "-m",
        "fix: align live TV cleanup anchor with upstream lifecycle",
    )

    new_head = git("rev-parse", "HEAD", capture=True)
    print(f"Commit created: {new_head}")

    git("push", "origin", BRANCH)

    remote_after = git(
        "ls-remote",
        "origin",
        f"refs/heads/{BRANCH}",
        capture=True,
    ).split()

    if not remote_after or remote_after[0] != new_head:
        raise SystemExit(
            "Push verification failed: local and remote HEAD differ."
        )

    print("SUCCESS: cleanup anchor repaired.")
    print("SUCCESS: Python syntax validation passed.")
    print("SUCCESS: only the two intended files were committed.")
    print("SUCCESS: remote branch HEAD matches local HEAD.")
    print(f"Commit: {new_head}")
    print(
        "Actions: "
        "https://github.com/k69437254-creator/Ps-Aram/actions"
    )


if __name__ == "__main__":
    main()
