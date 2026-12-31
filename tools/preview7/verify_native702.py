"""Two-process batch verification of one disposable, hash-pinned native hub or shaft copy."""
import hashlib
import json
import math
import os
from pathlib import Path
import stat
import traceback


BASE = dict(nxak_od=100, nxak_plate=12, nxak_hub=48, nxak_rise=16,
            nxak_bore=20, nxak_height=28)
EDITS = dict(nxak_plate=16, nxak_od=112, nxak_bore=24)
CHANGED = dict(BASE, nxak_height=32, **EDITS)


SHAFT = dict(nxak_d1=64, nxak_d2=48, nxak_d3=32, nxak_l1=12, nxak_l2=28, nxak_l3=40,
             nxak_bore=16, nxak_recess=26, nxak_depth=6, nxak_mid=40, nxak_height=80)
SHAFT_EDITS = dict(nxak_l2=36, nxak_d3=36, nxak_depth=8, nxak_bore=18)
SHAFT_CHANGED = dict(SHAFT, nxak_mid=48, nxak_height=88, **SHAFT_EDITS)


def digest(path):
    value = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            value.update(chunk)
    return value.hexdigest()


def isolated(folder):
    if (not folder.is_absolute() or folder.anchor.startswith("\\")
            or ".." in folder.parts or not folder.is_dir()):
        raise ValueError("expected a private local lab")
    for path in (folder,) + tuple(folder.parents):
        meta = path.lstat()
        if stat.S_ISLNK(meta.st_mode) or getattr(meta, "st_file_attributes", 0) & 1024:
            raise ValueError("redirected lab")


def private_copy(path, expected):
    meta = path.lstat()
    if (not stat.S_ISREG(meta.st_mode) or meta.st_nlink != 1 or not meta.st_size
            or getattr(meta, "st_file_attributes", 0) & 1024 or digest(path) != expected):
        raise ValueError("invalid or changed disposable copy")


def close(a, b):
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=.002)


def inspect(nx, uf, part, target):
    expressions = {e.Name: e for e in part.Expressions if e.Name in target}
    values = {k: e.NumberValue for k, e in expressions.items()}
    if values.keys() != target.keys() or not all(
            math.isclose(values[k], v, abs_tol=1e-6) for k, v in target.items()):
        raise ValueError("expression readback failed: %r" % values)
    formula = expressions["nxak_height"].RightHandSide
    height, bore = target["nxak_height"], target["nxak_bore"]
    extra = {}
    if "nxak_mid" in target:
        extra["mid_formula"] = expressions["nxak_mid"].RightHandSide
        if ("nxak_l1" not in extra["mid_formula"] or "nxak_l2" not in extra["mid_formula"]
                or "nxak_mid" not in formula or "nxak_l3" not in formula):
            raise ValueError("missing shaft dependency: %r %r" % (extra, formula))
        od, d2, d3 = target["nxak_d1"], target["nxak_d2"], target["nxak_d3"]
        l1, mid = target["nxak_l1"], target["nxak_mid"]
        recess, depth = target["nxak_recess"], target["nxak_depth"]
        profile = [(od, 0, l1, 1), (d2, l1, mid, 1), (d3, mid, height, 1),
                   (recess, 0, depth, -1), (bore, depth, height, -1)]
    else:
        if "nxak_plate" not in formula or "nxak_rise" not in formula:
            raise ValueError("missing height dependency: %r" % formula)
        od, hub, plate = target["nxak_od"], target["nxak_hub"], target["nxak_plate"]
        profile = [(od, 0, plate, 1), (hub, plate, height, 1), (bore, 0, height, -1)]
    body, = list(part.Bodies)
    if not body.IsSolidBody:
        raise ValueError("not a solid")
    expected = math.pi / 4 * sum(d**2 * (hi - lo) * s for d, lo, hi, s in profile)
    volume = uf.Modeling.AskMassProps3d(
        [body.Tag], 1, 1, 3, 1., 1, [.99999] + [0.] * 10
    )[0][1] * 1000
    if not math.isclose(volume, expected, rel_tol=1e-6, abs_tol=.001):
        raise ValueError("volume mismatch: %r vs %r" % (volume, expected))
    bounds = list(uf.ModlGeneral.AskBoundingBox(body.Tag))
    if len(bounds) != 6 or not all(close(a, b) for a, b in zip(
            bounds, [-od/2, -od/2, 0, od/2, od/2, height])):
        raise ValueError("bounds mismatch: %r" % bounds)
    surfaces = []
    for face in body.GetFaces():
        if face.SolidFaceType == nx.Face.FaceType.Cylindrical:
            _, center, axis, _, radius, _, sign = uf.Modeling.AskFaceData(face.Tag)
            box = uf.ModlGeneral.AskBoundingBox(face.Tag)
            if not (close(center[0], 0) and close(center[1], 0) and close(abs(axis[2]), 1)):
                raise ValueError("cylinder not coaxial with Z")
            surfaces.append([2*radius, box[2], box[5], sign])
    # A through bore may be split into coaxial faces by the boolean.
    for diameter, start, end, sign in profile:
        spans = sorted((lo, hi) for d, lo, hi, s in surfaces if close(d, diameter) and sign == s)
        z = start
        for lo, hi in spans:
            if not (start - .002 <= lo <= z + .002 and lo < hi <= end + .002):
                raise ValueError("unexpected axial span: %r" % surfaces)
            z = max(z, hi)
        if not close(z, end):
            raise ValueError("missing axial span: %r" % surfaces)
    return expressions, dict(values=values, height_formula=formula, volume_mm3=volume,
                             expected_mm3=expected, bounds_mm=bounds, cylinders=surfaces, **extra)


def run(nx, session, uf, path, phase, kind="native_hub"):
    if kind == "native_hub":
        base, edits, changed = BASE, EDITS, CHANGED
    elif kind == "native_shaft":
        base, edits, changed = SHAFT, SHAFT_EDITS, SHAFT_CHANGED
    else:
        raise ValueError("unknown native kind")
    parts = session.Parts
    if parts.Work is not None or parts.Display is not None:
        raise ValueError("fresh NX session required")
    part, status = parts.OpenDisplay(str(path))
    try:
        if status.NumberUnloadedParts:
            raise ValueError("incomplete part load")
    finally:
        status.Dispose()
    if (part is None or part != parts.Work or part != parts.Display
            or Path(part.FullPath).resolve() != path
            or part.ComponentAssembly.RootComponent is not None
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("not the disposable metric part")
    if phase == "verify":
        return dict(phase=phase, reopened=inspect(nx, uf, part, changed)[1])
    if phase != "edit":
        raise ValueError("unknown phase")
    parameters, before = inspect(nx, uf, part, base)
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK disposable expression test")
    for key, value in edits.items():
        parameters[key].RightHandSide = str(value)
    if session.UpdateManager.DoUpdate(mark) != 0:
        raise RuntimeError("update failed")
    after = inspect(nx, uf, part, changed)[1]
    if part != parts.Work or Path(part.FullPath).resolve() != path:
        raise ValueError("copy changed")
    result = part.Save(nx.BasePart.SaveComponents.FalseValue, nx.BasePart.CloseAfterSave.FalseValue)
    try:
        if result.NumberUnsavedParts:
            raise RuntimeError("copy not saved")
    finally:
        result.Dispose()
    return dict(phase=phase, before=before, after=after)


def main():
    phase = os.environ["NXAK_NATIVE_PHASE"]
    if phase not in ("edit", "verify"):
        raise ValueError("unknown phase")
    folder = Path(os.environ["NXAK_NATIVE_LAB"])
    isolated(folder)
    source = folder / "copy.prt"
    out = folder / (phase + ".json")
    try:
        if os.path.lexists(str(out)):
            raise ValueError("receipt already exists")
        private_copy(source, os.environ["NXAK_NATIVE_SHA256"].lower())
        import NXOpen
        import NXOpen.UF
        report = run(NXOpen, NXOpen.Session.GetSession(), NXOpen.UF.UFSession.GetUFSession(),
                     source, phase, os.environ.get("NXAK_NATIVE_KIND", "native_hub"))
        with out.open("x", encoding="utf8") as stream:
            json.dump(report, stream, allow_nan=False)
    except Exception:
        with (folder / (phase + "-error.txt")).open("x", encoding="utf8") as stream:
            traceback.print_exc(file=stream)
        raise


if __name__ == "__main__":
    main()
