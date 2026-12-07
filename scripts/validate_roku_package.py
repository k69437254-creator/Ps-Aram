#!/usr/bin/env python3
"""Validate the PS Link Roku developer-sideload ZIP structure."""
from __future__ import annotations

import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import BadZipFile, ZipFile

REQUIRED = {
    "manifest",
    "source/main.brs",
    "source/receiver-config.json",
    "components/MainScene.xml",
    "components/MainScene.brs",
    "components/PairingTask.xml",
    "components/PairingTask.brs",
    "components/SubtitlePollTask.xml",
    "components/SubtitlePollTask.brs",
}


def fail(message: str) -> None:
    raise SystemExit(f"ROKU_PACKAGE_VALIDATION=FAIL: {message}")


def main() -> None:
    if len(sys.argv) != 2:
        fail("usage: python3 scripts/validate_roku_package.py <package.zip>")
    package = Path(sys.argv[1])
    if not package.is_file() or package.stat().st_size == 0:
        fail(f"package missing or empty: {package}")

    try:
        with ZipFile(package, "r") as archive:
            bad_member = archive.testzip()
            if bad_member is not None:
                fail(f"corrupt ZIP member: {bad_member}")
            names = archive.namelist()
            file_names = {name.rstrip("/") for name in names if not name.endswith("/")}
            missing = sorted(REQUIRED - file_names)
            if missing:
                fail("missing required package files: " + ", ".join(missing))

            if any(name.startswith("source/components/") for name in names):
                fail("SceneGraph components must be staged in the top-level components/ directory")
            if not any(name == "components/" or name.startswith("components/") for name in names):
                fail("top-level components/ directory missing")
            if not any(name == "images/" or name.startswith("images/") for name in names):
                fail("top-level images/ directory missing")
            if any(part in {"tests", "diagnostics", ".git"} for name in names for part in name.split("/")):
                fail("development-only files leaked into the package")

            manifest_bytes = archive.read("manifest")
            manifest = manifest_bytes.decode("utf-8")
            if not manifest.endswith("\n"):
                fail("manifest must end with a newline")
            metadata = {}
            for raw_line in manifest.splitlines():
                line = raw_line.strip()
                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    metadata[key.strip()] = value.strip()
            for key in ("title", "major_version", "minor_version", "build_version"):
                if not metadata.get(key):
                    fail(f"manifest field missing: {key}")
            for key in ("major_version", "minor_version", "build_version"):
                if not metadata[key].isdigit():
                    fail(f"manifest field must be numeric: {key}")

            config = json.loads(archive.read("source/receiver-config.json"))
            if config.get("phoneHost", "") != "" or config.get("pairingCode", "") != "":
                fail("package must not embed a phone address or pairing code")

            main_source = archive.read("source/main.brs").decode("utf-8")
            if 'scene = screen.CreateScene("MainScene")' not in main_source:
                fail("Main must create the MainScene receiver")
            if 'scene.callFunc("startPairing")' not in main_source:
                fail("Main must invoke startPairing after loading the saved pairing configuration")
            # Main first loads safe defaults from receiver-config.json, then lets
            # saved Roku Registry values override them before assigning the Scene fields.
            # Validate that real data flow rather than requiring a nonexistent direct
            # config-to-scene assignment.
            for marker in (
                'if config.phoneHost <> invalid then phoneHost = config.phoneHost.ToStr()',
                'if config.pairingCode <> invalid then pairingCode = config.pairingCode.ToStr()',
                'if settings.Exists("phoneHost") then phoneHost = settings.Read("phoneHost")',
                'if settings.Exists("pairingCode") then pairingCode = settings.Read("pairingCode")',
                'scene.phoneHost = phoneHost',
                'scene.pairingCode = pairingCode',
            ):
                if marker not in main_source:
                    fail(f"Main must load and initialize pairing field: {marker}")

            # The current implementation explicitly invokes the SceneGraph
            # function from main.brs; it does not observe phoneHost/pairingCode.
            scene_xml = archive.read("components/MainScene.xml").decode("utf-8")
            if '<function name="startPairing" />' not in scene_xml:
                fail("MainScene must expose startPairing to the Main entry point")

            scene_source = archive.read("components/MainScene.brs").decode("utf-8")
            for marker in (
                "function startPairing()",
                "m.task.host = host",
                "m.task.code = code",
                'm.task.control = "RUN"',
            ):
                if marker not in scene_source:
                    fail(f"MainScene pairing lifecycle missing: {marker}")

            components = sorted(name for name in file_names if name.startswith("components/") and name.endswith(".xml"))
            if not components:
                fail("no SceneGraph component XML files found")
            for name in components:
                try:
                    root = ET.fromstring(archive.read(name))
                except ET.ParseError as exc:
                    fail(f"invalid SceneGraph XML {name}: {exc}")
                for script in root.findall("script"):
                    uri = script.attrib.get("uri", "")
                    if not uri or "/" in uri or "\\" in uri:
                        fail(f"invalid component script URI in {name}: {uri!r}")
                    if f"components/{uri}" not in file_names:
                        fail(f"component script not packaged: {name} -> {uri}")


            for marker in (
                "StandardKeyboardDialog",
                "function normalizePhoneHost(input as Dynamic)",
                'settings.Flush()',
                'if key = "Options" or key = "options" then',
            ):
                if marker not in scene_source:
                    fail(f"Roku setup implementation missing: {marker}")

    except BadZipFile as exc:
        fail(f"invalid ZIP archive: {exc}")

    print(f"ROKU_PACKAGE_VALIDATION=PASS: {package} ({package.stat().st_size} bytes)")


if __name__ == "__main__":
    main()
