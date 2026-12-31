"""Associative hub and counterbored shaft in a new metric part. NX Python 3.7+."""

import importlib.util
import math
from pathlib import Path

NAMES = ("od", "plate", "hub", "rise", "bore")

SHAFT_NAMES = ("d1", "d2", "d3", "l1", "l2", "l3", "bore", "recess", "depth")
HUB_STEPS = (
    ("od", "plate", None), ("hub", "height", "unite"), ("bore", "height", "subtract")
)
SHAFT_STEPS = (
    ("d1", "l1", None), ("d2", "mid", "unite"), ("d3", "height", "unite"),
    ("bore", "height", "subtract"), ("recess", "depth", "subtract"),
)


def compile_plan(p):
    if type(p) is not dict or set(p) != set(NAMES):
        raise ValueError("native_hub requires od, plate, hub, rise, bore")
    if any(type(x) not in (int, float) or not 0.1 <= x <= 100000 for x in p.values()):
        raise ValueError("invalid native hub dimension")
    od, plate, hub, rise, bore = (p[k] for k in NAMES)
    if plate + rise > 100000 or hub < bore + 0.2 or od < hub + 0.2:
        raise ValueError("native hub requires clearance and bounded height")
    expected = math.pi / 4 * ((od**2 - bore**2) * plate + (hub**2 - bore**2) * rise)
    return {"op": "native_hub", "params": dict(p)}, [], expected


def compile_shaft(p):
    if type(p) is not dict or set(p) != set(SHAFT_NAMES):
        raise ValueError("native_shaft requires " + ", ".join(SHAFT_NAMES))
    if any(type(x) not in (int, float) or not 0.1 <= x <= 100000 for x in p.values()):
        raise ValueError("invalid native shaft dimension")
    d1, d2, d3, l1, l2, l3, bore, recess, depth = (p[k] for k in SHAFT_NAMES)
    if (l1 + l2 + l3 > 100000 or d1 < d2 + 0.2 or d2 < d3 + 0.2
            or d3 < bore + 0.2 or recess < bore + 0.2 or d1 < recess + 0.2
            or l1 < depth + 0.1):
        raise ValueError("expected decreasing shaft diameters and a recess within the base")
    # Sum four annular slices. The large recess starts at Z=0, in the d1 end.
    expected = math.pi / 4 * ((d1**2 - recess**2) * depth + (d1**2 - bore**2) * (l1 - depth)
                              + (d2**2 - bore**2) * l2 + (d3**2 - bore**2) * l3)
    return {"op": "native_shaft", "params": dict(p)}, [], expected


def _operations():
    # NX journals are started without the package directory on sys.path.
    path = Path(__file__).resolve().with_name("solid_ops.py")
    spec = importlib.util.spec_from_file_location("nxak2_native_solid_ops", str(path))
    ops = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ops)
    return ops


def _active(nx, session, part, count):
    if (session.Parts.Work.Tag != part.Tag or session.Parts.Display.Tag != part.Tag
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise RuntimeError("expected the original displayed metric work part")
    bodies = list(part.Bodies)
    if len(bodies) != count or not all(b.IsSolidBody for b in bodies):
        raise RuntimeError("unexpected native bodies")
    return bodies


def _expressions(part, ops, p, names, derived):
    mm = part.UnitCollection.GetBase("Length")
    formulas = [(name, ops.length(p[name]), p[name]) for name in names]
    for name, rhs, expected in formulas + derived:
        expr = part.Expressions.CreateWithUnits("nxak_" + name + "=" + rhs, mm)
        if expr.Name != "nxak_" + name or not math.isclose(expr.Value, expected, abs_tol=1e-8):
            raise RuntimeError("unexpected NX expression " + name)


def execute(nx, session, job, expected):
    if job.get("op") == "native_shaft":
        plan, _, volume = compile_shaft(job["params"])
        names, steps = SHAFT_NAMES, SHAFT_STEPS
        p = plan["params"]
        mid = p["l1"] + p["l2"]
        derived = [("mid", "nxak_l1+nxak_l2", mid),
                   ("height", "nxak_mid+nxak_l3", mid + p["l3"])]
    else:
        plan, _, volume = compile_plan(job["params"])
        names, steps = NAMES, HUB_STEPS
        p = plan["params"]
        derived = [("height", "nxak_plate+nxak_rise", p["plate"] + p["rise"])]
    if job != plan or volume != expected:
        raise ValueError("inconsistent native plan")
    ops = _operations()
    part = session.Parts.Work
    _active(nx, session, part, 0)
    _expressions(part, ops, p, names, derived)
    # Coincident origins keep the shoulder and through bore fully driven
    # by expressions without baking any current height into the placement.
    for diameter, height, operation in steps:
        with ops.builder(part, nx, "Cylinder") as builder:
            builder.Origin = nx.Point3d(0.0, 0.0, 0.0)
            builder.Direction = nx.Vector3d(0.0, 0.0, 1.0)
            builder.Diameter.RightHandSide = "nxak_" + diameter
            builder.Height.RightHandSide = "nxak_" + height
            builder.CommitFeature()
        if operation:
            pair = _active(nx, session, part, 2)
            old, = [b for b in pair if b.Tag == current.Tag]
            tool, = [b for b in pair if b.Tag != current.Tag]
            ops.combine(nx, part, old, tool, operation)
        current, = _active(nx, session, part, 1)
    reading = ops.measure(nx.UF.UFSession.GetUFSession(), current)
    actual = reading["volume_mm3"]
    if not math.isclose(actual, expected, rel_tol=1e-6, abs_tol=min(.001, expected * 1e-4)):
        raise RuntimeError("native volume mismatch")
    return actual


def checked_expressions(kind, dimensions, rows):
    """Check actual reopened values, including linked formulas, before reporting."""
    p = dimensions
    values = {"nxak_" + key: val for key, val in p.items()}
    if kind == "native_shaft":
        compile_shaft(p)
        values["nxak_mid"] = p["l1"] + p["l2"]
        values["nxak_height"] = values["nxak_mid"] + p["l3"]
        formulas = {"nxak_mid": "nxak_l1+nxak_l2", "nxak_height": "nxak_mid+nxak_l3"}
    elif kind == "native_hub":
        compile_plan(p)
        values["nxak_height"] = p["plate"] + p["rise"]
        formulas = {"nxak_height": "nxak_plate+nxak_rise"}
    else:
        raise ValueError("unknown expression recipe")
    if type(rows) is not dict or rows.keys() != values.keys():
        raise ValueError("unexpected native expression set")
    for key, expected in values.items():
        row = rows[key]
        fields = {"mm", "formula"} if key in formulas else {"mm"}
        if (type(row) is not dict or row.keys() != fields or type(row["mm"]) not in (int, float)
                or not math.isclose(row["mm"], expected, abs_tol=1e-6)):
            raise ValueError("native dimension changed")
        if key in formulas and (type(row["formula"]) is not str
                                or row["formula"].replace(" ", "") != formulas[key]):
            raise ValueError("native relationship changed")
    return rows
