"""Developer probe of NX builder dimensions. Synthetic, unsaved local bodies only."""
import argparse
import json
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory


JOURNAL = r"""
import json
import os
from pathlib import Path
import sys

import NXOpen
import NXOpen.Features
import NXOpen.UF

folder = Path(__file__).resolve().parent
if os.environ.pop("NXAK_DIMENSIONS", "") != "__RUN__":
    raise RuntimeError("private dimension test only")
sys.path.insert(0, str(folder))
import solid_ops as ops

session = NXOpen.Session.GetSession()
if session.Parts.Work or session.Parts.Display or list(session.Parts):
    raise RuntimeError("expected empty private session")
path = folder / "dimensions.prt"
if path.exists():
    raise RuntimeError("unexpected file")
part = session.Parts.NewDisplay(str(path), NXOpen.Part.Units.Millimeters)
ops.create(NXOpen,part,"box",dict(origin=[0,0,0],l=4,w=5,h=6))
ops.create(NXOpen,part,"cylinder",dict(origin=[30,0,0],dir=[0,0,1],d=10,h=10))
uf = NXOpen.UF.UFSession.GetUFSession()
body, = [b for b in part.Bodies if ops.measure(uf,b)["bounds_mm"][0] > 20]
feature, = body.GetFeatures()
names = {e.Tag:e.Name for e in feature.GetExpressions() if e is not None}
before = ops.inspect(NXOpen,session,"nx_measure")
original = path.read_bytes() if path.exists() else None
b = part.Features.CreateCylinderBuilder(feature)
try:
    result = dict(mode=str(b.Type), feature=feature.FeatureType,
                  names=sorted(names.values()), parameters={})
    for field,expression in (("d",b.Diameter),("h",b.Height)):
        if names.get(expression.Tag) != expression.Name or float(expression.Value) != 10:
            raise RuntimeError("builder expression does not match")
        data = dict(name=expression.Name, rhs=expression.RightHandSide, units=expression.Units.Name)
        for key in ("IsNoEdit","IsNoUpdate","IsInterpartExpression",
                    "IsMeasurementExpression","IsRightHandSideLockedFromEdit"):
            data[key] = getattr(expression,key,None)
        for key in ("GetUsingFeatures","GetReferencingExpressions","GetOwningFeature"):
            try:
                refs = getattr(expression,key)()
                if not isinstance(refs,(list,tuple)):
                    refs = [refs]
                data[key] = ["owner" if obj.Tag == feature.Tag else "other"
                             for obj in refs if obj is not None]
            except Exception as exc:
                data[key] = type(exc).__name__
        result["parameters"][field] = data
finally:
    b.Destroy()
result["initial_file"] = original is not None
after = ops.inspect(NXOpen,session,"nx_measure")
def shape(rows):
    return {row["id"]:row for row in rows}
left, right = shape(before["bodies"]), shape(after["bodies"])
if (before["part_id"] != after["part_id"] or set(left) != set(right)
        or len(left) != 2 or len(right) != 2):
    raise RuntimeError("work part or body identity changed")
delta = 0.0
for tag, row in left.items():
    other = right[tag]
    for key in ("face_count","edge_count"):
        if row[key] != other[key]:
            raise RuntimeError("topology changed")
    for key in ("area_mm2","volume_mm3"):
        delta = max(delta, abs(row[key]-other[key]))
    delta = max(delta, *(abs(x-y) for x,y in zip(row["bounds_mm"],other["bounds_mm"])))
result["max_numeric_delta"] = delta
result["same_order"] = list(left) == list(right)
result["same_geometry"] = before["snapshot"] == after["snapshot"] and delta <= 1e-9
result["same_snapshot"] = before["snapshot"] == after["snapshot"]
result["same_bodies"] = before["bodies"] == after["bodies"]
result["same_file"] = original == (path.read_bytes() if path.exists() else None)
if not result["same_geometry"] or not result["same_file"]:
    raise RuntimeError("probe changed state: snapshot=%s bodies=%s file=%s" %
                       (result["same_snapshot"],result["same_bodies"],result["same_file"]))
(folder/"result.json").write_text(json.dumps(result,allow_nan=False))
"""


def run(package, root):
    code = package.resolve(strict=True) / "v2"
    root = root.resolve(strict=True)
    sys.path.insert(0,str(code))
    import solid_capture as capture

    runner, digest = capture.files._runner_stamp(root)
    with TemporaryDirectory(prefix="nxak-dimensions-") as tmp:
        folder = Path(tmp).resolve()
        capture._copy(code/"solid_ops.py",folder/"solid_ops.py")
        env = capture.nx_process.environment(root,folder)
        env["NXAK_DIMENSIONS"] = secrets.token_hex(16)
        path = folder/"probe.py"
        path.write_text(JOURNAL.replace("__RUN__",env["NXAK_DIMENSIONS"]),encoding="ascii")
        job = subprocess.run([str(runner),str(path)],env=env,cwd=folder,timeout=90,
                             stdin=subprocess.DEVNULL,capture_output=True,
                             creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0))
        if job.returncode or not (folder/"result.json").is_file():
            raise RuntimeError((job.stdout+job.stderr)[-1100:])
        if capture.files._runner_stamp(root) != (runner,digest):
            raise RuntimeError("runner changed")
        report = json.loads((folder/"result.json").read_bytes())
        if report["parameters"]["d"]["name"] == report["parameters"]["h"]["name"]:
            raise RuntimeError("dimension alias collision")
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package","root"):
        parser.add_argument("--"+key,type=Path,required=True)
    print(json.dumps(run(**vars(parser.parse_args())),allow_nan=False))
