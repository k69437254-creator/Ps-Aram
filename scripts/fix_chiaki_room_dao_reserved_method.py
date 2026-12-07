#!/usr/bin/env python3
"""Make the pinned Chiaki Room @Transaction DAO method Java-safe and overridable."""
from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile

OLD_CALL = "getDatabase(activity).importDao().import(settings)"
NEW_CALL = "getDatabase(activity).importDao().importSettings(settings)"
OLD_METHOD = re.compile(r"(?m)^([ \t]*)fun[ \t]+import\(settings: SerializedSettings\)[ \t]*$")
RENAMED_FINAL_METHOD = re.compile(
    r"(?m)^([ \t]*)fun[ \t]+importSettings\(settings: SerializedSettings\)[ \t]*$"
)
RENAMED_OPEN_METHOD = re.compile(
    r"(?m)^([ \t]*)open[ \t]+fun[ \t]+importSettings\(settings: SerializedSettings\)[ \t]*$"
)


def transform_source(source: str) -> str:
    """Rename the Java-keyword method and make the concrete transaction method open.

    Room generates a DAO implementation subclass and overrides concrete @Transaction
    methods to wrap their bodies in a database transaction. Kotlin methods are final
    by default, so the method must be explicitly open. The transform accepts exactly
    the pinned upstream state, the V1.5 renamed-but-final state, or the final open state.
    """
    old_methods = list(OLD_METHOD.finditer(source))
    final_methods = list(RENAMED_FINAL_METHOD.finditer(source))
    open_methods = list(RENAMED_OPEN_METHOD.finditer(source))
    old_calls = source.count(OLD_CALL)
    new_calls = source.count(NEW_CALL)

    # Already fully fixed: strict no-op, ensuring bootstrap idempotence.
    if (
        len(old_methods) == 0
        and len(final_methods) == 0
        and len(open_methods) == 1
        and old_calls == 0
        and new_calls == 1
    ):
        return source

    # Original pinned upstream source: rename the Java keyword and add `open`.
    if (
        len(old_methods) == 1
        and len(final_methods) == 0
        and len(open_methods) == 0
        and old_calls == 1
        and new_calls == 0
    ):
        match = old_methods[0]
        source = (
            source[:match.start()]
            + match.group(1)
            + "open fun importSettings(settings: SerializedSettings)"
            + source[match.end():]
        )
        source = source.replace(OLD_CALL, NEW_CALL, 1)
    # V1.5 already renamed the method/call, but Room rejected Kotlin's default `final`.
    elif (
        len(old_methods) == 0
        and len(final_methods) == 1
        and len(open_methods) == 0
        and old_calls == 0
        and new_calls == 1
    ):
        match = final_methods[0]
        source = (
            source[:match.start()]
            + match.group(1)
            + "open fun importSettings(settings: SerializedSettings)"
            + source[match.end():]
        )
    else:
        raise RuntimeError(
            "Pinned Chiaki SerializedSettings.kt has an unexpected Room DAO state; "
            "refusing a fuzzy edit: "
            f"old_method={len(old_methods)}, final_method={len(final_methods)}, "
            f"open_method={len(open_methods)}, old_call={old_calls}, new_call={new_calls}."
        )

    if (
        len(list(OLD_METHOD.finditer(source))) != 0
        or len(list(RENAMED_FINAL_METHOD.finditer(source))) != 0
        or len(list(RENAMED_OPEN_METHOD.finditer(source))) != 1
        or source.count(OLD_CALL) != 0
        or source.count(NEW_CALL) != 1
    ):
        raise RuntimeError("Room DAO open-method/call-site verification failed")
    return source


def patch_serialized_settings(path: Path) -> bool:
    """Patch the pinned upstream source atomically; return True when changed."""
    if not path.is_file():
        raise RuntimeError(f"Pinned Chiaki Room source is missing: {path}")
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
        raise RuntimeError(f"Room DAO source write verification failed: {path}")
    return True
