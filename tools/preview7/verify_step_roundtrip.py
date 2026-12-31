"""Developer-only two-process roundtrip of a freshly generated metric box.

No input path, no external tickets or live parts. The second NX process opens
only a scratch STEP copy into a new disposable work part, without saving it.
"""
import argparse
import ast
import json
import math
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory


JOURNAL = r"""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
import NXOpen
import NXOpen.UF

folder = Path(__file__).resolve().parent
if os.environ.pop("NXAK_ROUNDTRIP", "") != "__RUN_ID__":
    raise RuntimeError("isolated STEP check only")
sys.path.insert(0, str(folder))
import workshop
import solid_ops
session = NXOpen.Session.GetSession()
parts = session.Parts
if parts.Work is not None or parts.Display is not None or list(parts):
    raise RuntimeError("expected a fresh session")
source = folder / ".nxak-v2" / "test-parts" / "cycle.step"
dest = source.with_name("empty.prt")
with patch.object(Path, "home", return_value=folder):
    if (dest.exists() or source != workshop.step_path(source.name)
            or workshop.step_digest(source) != "__STEP_HASH__"):
        raise RuntimeError("unexpected input")
    part = parts.NewDisplay(str(dest), NXOpen.Part.Units.Millimeters)
    if (parts.Work.Tag != part.Tag or parts.Display.Tag != part.Tag
            or Path(part.FullPath) != dest or list(part.Bodies)):
        raise RuntimeError("wrong test part")
    if dest.exists():
        raise RuntimeError("expected unsaved test part")
    params = dict(path=source.name, digest="__STEP_HASH__")
    if __REFERENCE__:
        importer = session.DexManager.CreateStep214Importer()
        try:
            importer.ImportTo = NXOpen.Step214Importer.ImportToOption.WorkPart
            importer.FileOpenFlag = False
            importer.SettingsFile = str(Path(os.environ["UGII_BASE_DIR"]) / "STEP214UG" / "step214ug.def")
            importer.InputFile = str(source)
            importer.OutputFile = str(folder / "scratch.prt")
            importer.FlattenAssembly = True
            importer.ObjectTypes.Solids = True
            importer.ProcessHoldFlag = True
            importer.Commit()
        finally:
            importer.Destroy()
    else:
        job = dict(op="workshop", kind="import_step", params=params, snapshot=None)
        workshop.check(solid_ops, NXOpen, session, job)
        workshop.exchange(NXOpen, session, "import_step", params)
    if (parts.Work.Tag != part.Tag or parts.Display.Tag != part.Tag
            or [p.Tag for p in parts] != [part.Tag] or len(list(part.Bodies)) != 1
            or part.PartUnits != NXOpen.BasePart.Units.Millimeters
            or part.ComponentAssembly.RootComponent is not None):
        raise RuntimeError("unexpected imported part")
    body = list(part.Bodies)[0]
    if not body.IsSolidBody:
        raise RuntimeError("expected one imported solid")
    row = solid_ops.measure(NXOpen.UF.UFSession.GetUFSession(), body)
    del row["id"]
    if dest.exists():
        raise RuntimeError("unexpected save during import")
    vertices = sorted((v.X, v.Y, v.Z) for e in body.GetEdges() for v in e.GetVertices())
    expected = [] if __TUBE__ else [(x, y, z) for x in (0, 20) for y in (0, 12) for z in (0, 5)]
    for corner in expected:
        if sum(all(abs(a - b) < 0.001 for a, b in zip(point, corner))
               for point in vertices) != 3:
            raise RuntimeError("unexpected vertex")
    if not __TUBE__ and not __PLATE__ and len(vertices) != 24:
        raise RuntimeError("wrong number of edge endpoints")
    if not __TUBE__:
        row["vertex_bounds_mm"] = [f(axis) for f in (min, max) for axis in zip(*vertices)]
    if __TUBE__ or __PLATE__:
        along, u, v = (0, 1, 2) if __TUBE__ else (2, 0, 1)
        surfaces = []
        elevations = []
        for face in body.GetFaces():
            if face.SolidFaceType == NXOpen.Face.FaceType.Planar:
                if __BLIND__:
                    _,p,d,_,_,_,_ = NXOpen.UF.UFSession.GetUFSession().Modeling.AskFaceData(face.Tag)
                    if abs(abs(d[2]) - 1) < 1e-8:
                        elevations.append(p[2])
                continue
            if face.SolidFaceType != NXOpen.Face.FaceType.Cylindrical:
                raise RuntimeError("unexpected curved surface")
            _,p,d,box,r,_,sign = NXOpen.UF.UFSession.GetUFSession().Modeling.AskFaceData(face.Tag)
            if max(abs(d[u]), abs(d[v]), abs(abs(d[along])-1)) > 1e-8:
                raise RuntimeError("unexpected cylinder direction")
            surfaces.append([p[u],p[v],2*r,box[along],box[along+3],sign])
        row["cylinders"] = surfaces
        if __BLIND__:
            row["horizontal_planes_z_mm"] = sorted(elevations)
    result = dict(measurement=row, solid_count=1, units="mm", dest_exists=dest.exists(),
                  generic_api=hasattr(session.DexManager, "CreateStepImporter"),
                  ap214_api=hasattr(session.DexManager, "CreateStep214Importer"))
with (folder / "readback.json").open("x", encoding="ascii") as stream:
    json.dump(result, stream, allow_nan=False)
"""


def check_geometry(row, tube=False, plate=False, *, blind=False):
    if blind and (tube or not plate):
        raise ValueError("blind holes require the plate fixture")
    if tube or plate:
        expected = [[0,0,6,0,20,-1], [0,0,12,0,20,1]] if tube else [[10,6,4,0,2 if blind else 5,-1]]
        found = set()
        for face in row["cylinders"]:
            matches = [i for i, ref in enumerate(expected)
                       if all(math.isclose(a,b,rel_tol=0,abs_tol=0.005)
                              for a,b in zip(face,ref,strict=True))]
            if len(matches) != 1:
                raise RuntimeError("unexpected cylindrical face: %s" % face)
            found.add(matches[0])
        dimensions = [0,-6,-6,20,6,6] if tube else [0,0,0,20,12,5]
        area, volume = (414*math.pi,540*math.pi) if tube else (800+12*math.pi,1200-20*math.pi)
        if blind:
            area, volume = 800 + 8 * math.pi, 1200 - 8 * math.pi
            # UF cylinder boxes include importer padding. Use actual plane
            # origins for the axial length and the side of the cut.
            planes = row["horizontal_planes_z_mm"]
            if (len(planes) != 3
                    or not all(math.isclose(z, ref, rel_tol=0, abs_tol=0.001)
                               for z, ref in zip(planes, [0, 2, 5], strict=True))
                    or not math.isclose(planes[1] - planes[0], 2, rel_tol=0, abs_tol=0.001)):
                raise RuntimeError("wrong blind hole floor or depth")
        planar = 2 if tube else 7 if blind else 6
        if (len(found) != len(expected)
                or row["face_count"] - len(row["cylinders"]) != planar
                or not math.isclose(row["area_mm2"], area, rel_tol=0, abs_tol=0.001)
                or not math.isclose(row["volume_mm3"], volume, rel_tol=0, abs_tol=0.001)
                or not all(math.isclose(a,b,rel_tol=0,abs_tol=0.005)
                           for a,b in zip(row["bounds_mm"],dimensions,strict=True))):
            raise RuntimeError("unexpected STEP fixture: %s" % row)
        return
    bounds = [0, 0, 0, 20, 12, 5]
    values = row["vertex_bounds_mm"] + [row["area_mm2"], row["volume_mm3"]]
    if (row["face_count"] != 6 or row["edge_count"] != 12
            or not all(math.isclose(a, b, rel_tol=0, abs_tol=0.005)
                       for a, b in zip(row["bounds_mm"], bounds, strict=True))
            or not all(math.isclose(a, b, rel_tol=0, abs_tol=0.001)
                       for a, b in zip(values, bounds + [800, 1200], strict=True))):
        raise RuntimeError("imported geometry differs from synthetic fixture: %s" % row)


def readback(capture, v2, root, source, digest, reference, tube=False, plate=False, *, blind=False):
    if blind and (tube or not plate):
        raise ValueError("blind holes require the plate fixture")
    files = capture.files
    runner, stamp = files._runner_stamp(root)
    before = files._snapshot(source)
    if before[-1] != digest or source.name != "cycle.step" or source.stat().st_size > 65536:
        raise ValueError("unexpected STEP fixture")
    schema = re.search(rb"FILE_SCHEMA\s*\(\s*\(\s*'([^']{1,150})'\s*\)\s*\)", source.read_bytes())
    if not schema or b"AUTOMOTIVE_DESIGN" not in schema[1].upper():
        raise ValueError("expected automotive design schema")
    with TemporaryDirectory(prefix="nxak-roundtrip-") as tmp:
        folder = Path(tmp).resolve()
        step = folder / ".nxak-v2" / "test-parts" / source.name
        step.parent.mkdir(parents=True)
        capture._copy(source, step)
        copy = files._snapshot(step)
        if copy[-1] != digest:
            raise ValueError("wrong scratch copy")
        for name in ("solid_ops.py", "workshop.py"):
            capture._copy(v2 / name, folder / name)
        env = capture.nx_process.environment(root, folder)
        env["NXAK_ROUNDTRIP"] = secrets.token_hex(16)
        code = JOURNAL.replace("__RUN_ID__", env["NXAK_ROUNDTRIP"])
        code = code.replace("__STEP_HASH__", digest).replace("__REFERENCE__", str(reference))
        code = code.replace("__TUBE__", str(tube)).replace("__PLATE__", str(plate))
        code = code.replace("__BLIND__", str(blind))
        ast.parse(code, feature_version=(3, 7))
        journal = folder / "roundtrip.py"
        with journal.open("x", encoding="ascii") as stream:
            stream.write(code)
        if files._runner_stamp(root) != (runner, stamp):
            raise RuntimeError("runner changed")
        proc = subprocess.run(
            [str(runner), str(journal)], cwd=folder, env=env,
            stdin=subprocess.DEVNULL, capture_output=True, timeout=180,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if proc.returncode or not (folder / "readback.json").is_file():
            raise RuntimeError("STEP readback failed")
        report = json.loads((folder / "readback.json").read_bytes())
        if (files._runner_stamp(root) != (runner, stamp)
                or files._snapshot(source) != before or files._snapshot(step) != copy):
            raise RuntimeError("runner or STEP changed")
        check_geometry(report["measurement"], tube, plate, blind=blind)
        return dict(report, reference=reference, schema=schema[1].decode("ascii"),
                    step_unchanged=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--reference", action="store_true")
    parser.add_argument("--session", action="store_true")
    parser.add_argument("--tube", action="store_true")
    parser.add_argument("--sketch", action="store_true")
    parser.add_argument("--integrated", action="store_true")
    parser.add_argument("--constraints", action="store_true")
    args = parser.parse_args()
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import verify_file_cycle

    def second_process(capture, v2, root, source, digest):
        return readback(capture, v2, root, source, digest, args.reference, args.tube, args.sketch)

    print(json.dumps(verify_file_cycle.run(args.package, args.root, args.session,
                                           step_check=second_process, tube=args.tube, sketch=args.sketch,
                                           integrated=args.integrated, constraints=args.constraints), allow_nan=False))
