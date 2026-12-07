#!/usr/bin/env python3
"""Normalize a Kotlin Room DAO method whose name is a Java reserved keyword."""
from __future__ import annotations

import os
from pathlib import Path
import re
import tempfile

OLD_CALL = "getDatabase(activity).importDao().import(settings)"
NEW_CALL = "getDatabase(activity).importDao().importSettings(settings)"
OLD_METHOD = re.compile(r"(?m)^([ \t]*)fun[ \t]+import\(settings: SerializedSettings\)[ \t]*$")
NEW_METHOD = re.compile(r"(?m)^([ \t]*)fun[ \t]+importSettings\(settings: SerializedSettings\)[ \t]*$")


def transform_source(source: str) -> str:
    """Rename exactly the upstream DAO declaration and its sole call site.

    Kotlin permits a backticked function named `import`, but the Room KSP
    processor emits JavaPoet MethodSpecs for @Transaction DAO functions.
    JavaPoet rejects `import` because it is a Java language keyword. A safe
    Kotlin/JVM name avoids changing Room, KSP, schema, or database behavior.
    """
    old_methods = list(OLD_METHOD.finditer(source))
    new_methods = list(NEW_METHOD.finditer(source))
    old_calls = source.count(OLD_CALL)
    new_calls = source.count(NEW_CALL)

    if len(old_methods) == 0 and len(new_methods) == 1 and old_calls == 0 and new_calls == 1:
        return source

    if len(old_methods) != 1 or len(new_methods) != 0 or old_calls != 1 or new_calls != 0:
        raise RuntimeError(
            "Pinned Chiaki SerializedSettings.kt does not match the expected Room DAO state: "
            f"old_method={len(old_methods)}, new_method={len(new_methods)}, "
            f"old_call={old_calls}, new_call={new_calls}. Refusing a fuzzy edit."
        )

    method_match = old_methods[0]
    source = source[:method_match.start()] + method_match.group(1) + \
        "fun importSettings(settings: SerializedSettings)" + source[method_match.end():]
    source = source.replace(OLD_CALL, NEW_CALL, 1)

    if len(list(OLD_METHOD.finditer(source))) != 0 or len(list(NEW_METHOD.finditer(source))) != 1:
        raise RuntimeError("Room DAO method rename verification failed")
    if source.count(OLD_CALL) != 0 or source.count(NEW_CALL) != 1:
        raise RuntimeError("Room DAO call-site rename verification failed")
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
