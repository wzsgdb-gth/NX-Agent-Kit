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
measure, = [item for item in json.loads((root / "docs/tools.json").read_bytes())
            if item["name"] == "nx_measure"]
if measure != json.loads((here / "measure.json").read_bytes()):
    raise ValueError("V1 measurement schema changed")
names += ["shape_probe.py", "shape_checks.py", "test_shape_checks.py", "test_shape_probe.py",
          "verify_job.py", "test_verify_job.py"]
names += ["measure.json", "measure_part.py", "read_solids.py", "solid_mcp.py", "solid_probe.py",
          "solid_values.py", "test_solid_values.py",
          "test_measure_part.py", "test_solid_probe.py", "verify_solids.py"]
names += ["audit_batch.py", "test_audit_batch.py", "profile_checks.py", "test_profile_checks.py",
          "batch_receipt.py", "test_batch_receipt.py"]
if args.migration:
    names += ["reference_probe.py", "test_reference_probe.py"]
    names += ["test_migration.py", "legacy_roller.py", "test_legacy_roller.py"]
files = {name: here / name for name in names}
for name in ("nx_process", "background", "background_batch", "background_shapes", "background_journal",
             "box_journal", "task_journal", "solid_ops", "production"):
    files["v2/" + name + ".py"] = root / "v2" / (name + ".py")
for case in ("serial", "stop", "profile"):
    path = "v2/examples/" + case + "-parts.json"
    files[path] = root / path
files["tools/preview2/runner_path.py"] = here.parent / "preview2/runner_path.py"
files.update({name: here.parent / "preview2" / name
              for name in ("runner_path.py", "measure_background.py", "measure_journal.py")})
files.update({name: root / name for name in ["v2/planning.py", "LICENSE", "LICENSE-GPL-3.0", "LICENSE-PERSONAL.md", "LICENSE-SCOPE.json", "THIRD_PARTY_NOTICES.md"]})
with zipfile.ZipFile(args.output, "x", zipfile.ZIP_DEFLATED) as archive:
    archive.writestr("source-map.json", json.dumps({n: p.relative_to(root).as_posix() for n,p in files.items()}))
    manifest = {}
    for name, path in files.items():
        data = path.read_bytes()
        manifest[name] = hashlib.sha256(data).hexdigest()
        archive.writestr(name, data)
    archive.writestr("sha256.json", json.dumps(manifest, indent=2))
