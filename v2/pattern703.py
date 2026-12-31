"""A 3x2 associative drilling layout built from NX expressions and linked axes."""

import importlib.util
import math
from pathlib import Path


NAMES = ("length", "width", "height", "pitch", "margin", "d")
FORMULAS = {
    "mid": "nxak_length/2",
    "left": "nxak_mid-nxak_pitch",
    "right": "nxak_mid+nxak_pitch",
    "back": "nxak_width-nxak_margin",
}
COLUMNS = ("left", "mid", "right")
ROWS = ("margin", "back")


def compile_plan(p):
    if type(p) is not dict or set(p) != set(NAMES):
        raise ValueError("native_pattern requires length, width, height, pitch, margin, d")
    if any(type(v) not in (int, float) or not 0.1 <= v <= 100000 for v in p.values()):
        raise ValueError("invalid plate dimension")
    length, width, height, pitch, margin, d = (p[name] for name in NAMES)
    if min(length / 2 - pitch - d / 2, margin - d / 2, pitch - d,
           width - 2 * margin - d) < 0.1:
        raise ValueError("insufficient clearance between holes or plate edges")
    expected = (length * width - 6 * math.pi * (d / 2)**2) * height
    return {"op": "native_pattern", "params": dict(p)}, [], expected


def _derived(p):
    mid = p["length"] / 2
    return dict(mid=mid, left=mid - p["pitch"], right=mid + p["pitch"],
                back=p["width"] - p["margin"])


def checked_expressions(kind, dimensions, rows):
    if kind != "native_pattern":
        raise ValueError("wrong pattern type")
    compile_plan(dimensions)
    values = dict(dimensions, **_derived(dimensions))
    if type(rows) is not dict or set(rows) != {"nxak_" + name for name in values}:
        raise ValueError("unexpected plate expression set")
    for name, value in values.items():
        row = rows["nxak_" + name]
        fields = {"mm", "formula"} if name in FORMULAS else {"mm"}
        if (type(row) is not dict or set(row) != fields or type(row["mm"]) not in (int, float)
                or not math.isclose(row["mm"], value, abs_tol=1e-6)):
            raise ValueError("unexpected plate dimension")
        if name in FORMULAS and (type(row["formula"]) is not str or
                                 row["formula"].replace(" ", "") != FORMULAS[name]):
            raise ValueError("unexpected plate formula")
    return rows


def _native():
    source = Path(__file__).resolve().with_name("native702.py")
    spec = importlib.util.spec_from_file_location("nxak2_native702", str(source))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _check_holes(nx, uf, body, p):
    values = dict(p, **_derived(p))
    centers = [(values[x], values[y]) for y in ROWS for x in COLUMNS]
    for face in body.GetFaces():
        if face.SolidFaceType != nx.Face.FaceType.Cylindrical:
            continue
        _, point, axis, _, radius, _, sign = uf.Modeling.AskFaceData(face.Tag)
        box = uf.ModlGeneral.AskBoundingBox(face.Tag)
        hits = [c for c in centers if math.hypot(c[0] - point[0], c[1] - point[1]) <= .002]
        if (len(hits) != 1 or sign != -1 or abs(abs(axis[2]) - 1) > 1e-6
                or abs(2 * radius - p["d"]) > .002 or abs(box[2]) > .002
                or abs(box[5] - p["height"]) > .002):
            raise RuntimeError("unexpected hole location or depth")
        centers.remove(hits[0])
    if centers:
        raise RuntimeError("missing patterned hole")


def execute(nx, session, job, expected):
    p = job["params"]
    plan, _, volume = compile_plan(p)
    if job != plan or expected != volume:
        raise ValueError("inconsistent pattern plan")
    helper = _native()
    ops = helper._operations()
    part = session.Parts.Work
    helper._active(nx, session, part, 0)
    computed = _derived(p)
    helper._expressions(part, ops, p, NAMES,
                        [(name, formula, computed[name]) for name, formula in FORMULAS.items()])
    origin = nx.Point3d(0., 0., 0.)
    with ops.builder(part, nx, "BlockFeature") as block:
        block.SetOriginAndLengths(origin, "nxak_length", "nxak_width", "nxak_height")
        block.CommitFeature()
    current, = helper._active(nx, session, part, 1)
    update = nx.SmartObject.UpdateOption.WithinModeling
    unit = nx.Scalar.DimensionalityType.Length
    expressions = {e.Name: e for e in part.Expressions}
    for y in ROWS:
        for x in COLUMNS:
            # A smart point per cutter keeps every axis associated after an NX edit.
            sx, sy = [part.Scalars.CreateScalarExpression(expressions["nxak_" + n], unit, update)
                      for n in (x, y)]
            sz = part.Scalars.CreateScalar(0., unit, update)
            point = part.Points.CreatePoint(sx, sy, sz, update)
            direction = part.Directions.CreateDirection(origin, nx.Vector3d(0., 0., 1.), update)
            with ops.builder(part, nx, "Cylinder") as cutter:
                cutter.Axis = part.Axes.CreateAxis(point, direction, update)
                cutter.ParentAssociativity = True
                cutter.Diameter.RightHandSide = "nxak_d"
                cutter.Height.RightHandSide = "nxak_height"
                cutter.CommitFeature()
            pair = helper._active(nx, session, part, 2)
            target, = [body for body in pair if body.Tag == current.Tag]
            tool, = [body for body in pair if body.Tag != current.Tag]
            ops.combine(nx, part, target, tool, "subtract")
            current, = helper._active(nx, session, part, 1)
    uf = nx.UF.UFSession.GetUFSession()
    _check_holes(nx, uf, current, p)
    actual = ops.measure(uf, current)["volume_mm3"]
    if not math.isclose(actual, expected, rel_tol=1e-6, abs_tol=min(.001, expected*1e-4)):
        raise RuntimeError("plate volume mismatch")
    return actual
