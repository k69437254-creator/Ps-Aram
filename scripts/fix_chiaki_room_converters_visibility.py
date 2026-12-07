#!/usr/bin/env python3
"""Expose Chiaki Room converters to KSP-generated DAO implementation files."""
from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile

CONVERTERS_DECLARATION = re.compile(
    r"(?m)^([ \t]*)(private[ \t]+)?class[ \t]+Converters\b"
)


def transform_source(source: str) -> str:
    """Remove file-private visibility from the single Room converter class.

    Room/KSP emits DAO implementation sources in separate Kotlin files. A
    top-level `private` class is file-scoped and cannot be referenced there.
    The public default visibility is required by those generated sources.
    """
    matches = list(CONVERTERS_DECLARATION.finditer(source))
    if len(matches) != 1:
        raise RuntimeError(
            "Expected exactly one top-level Converters class; "
            f"found {len(matches)}. Refusing a fuzzy edit."
        )
    if source.count("@TypeConverters(Converters::class)") != 1:
        raise RuntimeError(
            "Expected exactly one AppDatabase @TypeConverters(Converters::class) anchor."
        )

    match = matches[0]
    if match.group(2) is None:
        return source

    updated = source[:match.start(2)] + source[match.end(2):]
    if len(list(CONVERTERS_DECLARATION.finditer(updated))) != 1:
        raise RuntimeError("Converters declaration verification failed after visibility fix.")
    if re.search(r"(?m)^[ \t]*private[ \t]+class[ \t]+Converters\b", updated):
        raise RuntimeError("Converters is still file-private after the visibility fix.")
    return updated


def patch_app_database_converters(path: Path) -> bool:
    """Patch AppDatabase.kt atomically; return True only when bytes changed."""
    if not path.is_file():
        raise RuntimeError(f"Pinned Chiaki Room database source is missing: {path}")
    original = path.read_text(encoding="utf-8")
    updated = transform_source(original)
    if updated == original:
        return False

    fd, temp_name = tempfile.mkstemp(prefix=path.name + ".pslink-", dir=path.parent)
    os.close(fd)
    temp = Path(temp_name)
    try:
        temp.write_text(updated, encoding="utf-8")
        temp.chmod(path.stat().st_mode & 0o777)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()

    if path.read_text(encoding="utf-8") != updated:
        raise RuntimeError(f"Room Converters visibility write verification failed: {path}")
    return True
