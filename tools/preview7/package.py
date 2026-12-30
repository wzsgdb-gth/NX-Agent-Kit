"""Build a self-contained V2 edition or a migration kit with external V1 source."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

here = Path(__file__).resolve().parent
root = here.parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("output", type=Path)
parser.add_argument("--migration", action="store_true")
args = parser.parse_args()
schema, = [item for item in json.loads((root / "docs/tools.json").read_bytes())
           if item["name"] == "nx_roller_conveyor_plan"]
if schema != json.loads((here / "roller.json").read_bytes()):
    raise ValueError("V1 tool schema changed")
names = ["route.py", "roller_mcp.py", "roller_adapter.py", "roller.json", "parity.py",
         "test_parity.py", "test_roller_adapter.py", "test_route.py", "verify_live.py", "README.md"]
if args.migration:
    names += ["test_migration.py", "legacy_roller.py", "test_legacy_roller.py"]
files = {name: here / name for name in names}
files.update({name: root / name for name in ["v2/planning.py", "LICENSE", "THIRD_PARTY_NOTICES.md"]})
with zipfile.ZipFile(args.output, "x", zipfile.ZIP_DEFLATED) as archive:
    manifest = {}
    for name, path in files.items():
        data = path.read_bytes()
        manifest[name] = hashlib.sha256(data).hexdigest()
        archive.writestr(name, data)
    archive.writestr("sha256.json", json.dumps(manifest, indent=2))
