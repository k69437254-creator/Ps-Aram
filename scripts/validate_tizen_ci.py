from pathlib import Path
import sys, zipfile
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[1]
app = root / "receivers/tizen"
required = [
    "config.xml", "index.html", "app.js", "app.css",
    "media-player.js", "pslink-client.js", "icon.png",
    "shared/tv-remote.js",
    "shared/pslink-spatial-captions.js",
]

def fail(message):
    raise SystemExit("ERROR: " + message)

missing = [x for x in required if not (app / x).is_file()]
if missing:
    fail("Missing files: " + ", ".join(missing))

tree = ET.parse(app / "config.xml").getroot()
ns = {"t":"http://tizen.org/ns/widgets"}
meta = tree.find("t:application", ns)
if meta is None:
    fail("Missing Tizen application metadata")
app_id, package = meta.get("id", ""), meta.get("package", "")
if not app_id.startswith(package + "."):
    fail("Invalid application id/package")

icon = next((e for e in tree.iter()
             if e.tag.split("}")[-1] == "icon"), None)
if icon is None or not icon.get("src") or not (app / icon.get("src")).is_file():
    fail("Missing or invalid declared icon")

print("Tizen source/resource validation passed.")

if len(sys.argv) > 1:
    wgt = Path(sys.argv[1])
    if not zipfile.is_zipfile(wgt):
        fail("WGT is not a valid ZIP archive")
    with zipfile.ZipFile(wgt) as z:
        names = set(z.namelist())
        missing = [x for x in required if x not in names]
        if missing:
            fail("WGT missing: " + ", ".join(missing))
        bad = [x for x in names if x.startswith(("tests/", ".git/"))
               or x.endswith((".bak", ".pyc")) or "__pycache__" in x]
        if bad:
            fail("Development files found in WGT: " + ", ".join(bad[:10]))
        if z.testzip():
            fail("Corrupt WGT archive")
    print("WGT archive validation passed.")
