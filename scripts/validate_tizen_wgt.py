#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-only
"""Validate PS-Link Tizen WGT structure and required signatures; no claim of trust-chain verification."""
from __future__ import annotations
import argparse
import pathlib
import tempfile
import zipfile
import xml.etree.ElementTree as ET

REQUIRED = {
    "config.xml",
    "index.html",
    "app.js",
    "config.js",
    "i18n.js",
    "platform.js",
    "style.css",
    "icon.png",
    "largeIcon.png",
    "panel-icon.png",
    "LICENSE-GameTranslator-AGPL-3.0.txt",
    "NOTICE-GameTranslator.txt",
}
SIGNATURES = {"author-signature.xml", "signature1.xml"}
FORBIDDEN = ("/tests/", "webrtc-diagnostic.html", "webrtc-diagnostic.js", "README.md")
NS = {"tizen": "http://tizen.org/ns/widgets"}


def validate(path: pathlib.Path) -> list[str]:
    if not path.is_file() or path.stat().st_size == 0:
        raise ValueError(f"WGT does not exist or is empty: {path}")
    if not zipfile.is_zipfile(path):
        raise ValueError("WGT is not a valid ZIP archive")
    with zipfile.ZipFile(path) as zf:
        bad = zf.testzip()
        if bad:
            raise ValueError(f"Corrupt ZIP member: {bad}")
        names = {n.lstrip("./") for n in zf.namelist() if not n.endswith("/")}
        missing = sorted(REQUIRED - names)
        if missing:
            raise ValueError("Missing required production files: " + ", ".join(missing))
        missing_sigs = sorted(SIGNATURES - names)
        if missing_sigs:
            raise ValueError("Missing Tizen WGT signature files: " + ", ".join(missing_sigs))
        forbidden = sorted(n for n in names if any(token in ("/" + n) for token in FORBIDDEN))
        if forbidden:
            raise ValueError("Development/test files leaked into WGT: " + ", ".join(forbidden))
        for sig in SIGNATURES:
            if len(zf.read(sig)) == 0:
                raise ValueError(f"Empty signature file: {sig}")
        try:
            config = ET.fromstring(zf.read("config.xml"))
        except ET.ParseError as exc:
            raise ValueError(f"Invalid config.xml in WGT: {exc}") from exc
        profile = config.find("tizen:profile", NS)
        app = config.find("tizen:application", NS)
        if profile is None or profile.get("name") != "tv-samsung":
            raise ValueError("WGT config.xml does not declare the tv-samsung profile")
        if app is None:
            raise ValueError("WGT config.xml has no tizen:application element")
        package = app.get("package", "")
        if len(package) != 10 or not package.isalnum() or not package.isascii():
            raise ValueError(f"Invalid Tizen package ID: {package!r}; expected 10 ASCII letters/digits")
        return sorted(REQUIRED | SIGNATURES)


def self_test() -> None:
    config = b'''<?xml version="1.0"?><widget xmlns:tizen="http://tizen.org/ns/widgets"><tizen:application id="x" package="PsLinkTv01"/><tizen:profile name="tv-samsung"/></widget>'''
    with tempfile.TemporaryDirectory() as tmp:
        p = pathlib.Path(tmp) / "sample.wgt"
        with zipfile.ZipFile(p, "w", zipfile.ZIP_DEFLATED) as zf:
            for name in REQUIRED:
                zf.writestr(name, config if name == "config.xml" else b"test")
            for name in SIGNATURES:
                zf.writestr(name, b"signature-test")
        found = validate(p)
        if len(found) != len(REQUIRED | SIGNATURES):
            raise AssertionError("validator self-test returned an unexpected entry set")
    print("Tizen WGT validator self-test passed.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--wgt", type=pathlib.Path)
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    if args.self_test:
        self_test()
        return 0
    if args.wgt is None:
        parser.error("--wgt is required unless --self-test is used")
    try:
        entries = validate(args.wgt)
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        print(f"Tizen WGT validation FAILED: {exc}")
        return 1
    print(f"Tizen WGT structure validation passed: {args.wgt} ({len(entries)} checked entries)")
    print("Note: signature presence was checked; signing trust and Samsung-device acceptance were not.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
