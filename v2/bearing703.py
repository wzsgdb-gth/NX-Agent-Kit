"""Associative bearing support on fixed mounting and shaft axes, NX Python 3.7+."""

import importlib.util
import math
from pathlib import Path

NAMES = ("length", "width", "foot", "span", "web", "boss", "bore", "bolt")


def compile_plan(p):
    if type(p) is not dict or set(p) != set(NAMES):
        raise ValueError("native_bearing requires " + ", ".join(NAMES))
    if any(type(v) not in (int, float) or not 0 < v <= 100000 for v in p.values()):
        raise ValueError("invalid bearing dimension")
    length, width, foot, span, web, boss, bore, bolt = (p[k] for k in NAMES)
    # Preserve two millimetres to the mounting holes and around both shoulders.
    # The web occupies x=28..28+span, y=14..14+web. Its top is foot+span.
    if (not 2 <= bolt <= 16 or length < 110 + bolt / 2 or width < 50 + bolt / 2
            or web < 8 or width < 21 + web or 28 + span > 106 - bolt / 2):
        raise ValueError("insufficient mounting or end clearance")
    if (bore < 6 or not bore + 6 <= boss <= 60 or span < 34 + boss / 2
            or not 4 <= foot <= 42 - boss / 2 or foot + span < 46 + boss / 2):
        raise ValueError("insufficient clearance around the bearing axis")
    stock = length * width * foot + span**2 * web
    expected = stock + math.pi / 4 * (
        10 * boss**2 - (web + 10) * bore**2 - 4 * foot * bolt**2)
    return {"op": "native_bearing", "params": dict(p)}, [], expected


def _native():
    source = Path(__file__).resolve().with_name("native702.py")
    spec = importlib.util.spec_from_file_location("nxak2_bearing_native", str(source))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _derived(p):
    return [("height", "nxak_foot+nxak_span", p["foot"] + p["span"]),
            ("reach", "nxak_web+10", p["web"] + 10)]


def execute(nx, session, job, expected):
    plan, _, volume = compile_plan(job["params"])
    if job != plan or volume != expected:
        raise ValueError("inconsistent bearing plan")
    native = _native()
    ops = native._operations()
    part = session.Parts.Work
    native._active(nx, session, part, 0)
    p = plan["params"]
    native._expressions(part, ops, p, NAMES, _derived(p))

    def merge(target, mode):
        if target is not None:
            pair = native._active(nx, session, part, 2)
            old, = [b for b in pair if b.Tag == target.Tag]
            tool, = [b for b in pair if b.Tag != target.Tag]
            ops.combine(nx, part, old, tool, mode)
        current, = native._active(nx, session, part, 1)
        return current

    # The upright starts at z=0 and overlaps the base. When the base grows,
    # the dependent top follows it without shifting the fixed shaft datum.
    current = None
    for origin, dims in [((0., 0., 0.), ("length", "width", "foot")),
                         ((28., 14., 0.), ("span", "web", "height"))]:
        with ops.builder(part, nx, "BlockFeature") as block:
            block.SetOriginAndLengths(nx.Point3d(*origin), *("nxak_" + key for key in dims))
            block.CommitFeature()
        current = merge(current, "unite")

    # One boss spans the web. The overlapping material is absorbed by the union.
    axis = (0., 1., 0.)
    center = (60., 9., 44.)
    tools = [("boss", "reach", center, axis, "unite"),
             ("bore", "reach", center, axis, "subtract")]
    for x in (12., 108.):
        for y in (12., 48.):
            tools.append(("bolt", "foot", (x, y, 0.), (0., 0., 1.), "subtract"))
    for diameter, height, origin, direction, mode in tools:
        with ops.builder(part, nx, "Cylinder") as cylinder:
            cylinder.Origin = nx.Point3d(*origin)
            cylinder.Direction = nx.Vector3d(*direction)
            cylinder.Diameter.RightHandSide = "nxak_" + diameter
            cylinder.Height.RightHandSide = "nxak_" + height
            cylinder.CommitFeature()
        current = merge(current, mode)
    reading = ops.measure(nx.UF.UFSession.GetUFSession(), current)
    bounds = [0, 0, 0, p["length"], p["width"], p["foot"] + p["span"]]
    if (len(reading["bounds_mm"]) != 6
            or not all(math.isclose(x, y, abs_tol=.002) for x, y in zip(reading["bounds_mm"], bounds))
            or not math.isclose(reading["volume_mm3"], expected, rel_tol=1e-6, abs_tol=.001)):
        raise RuntimeError("unexpected bearing geometry")
    return reading["volume_mm3"]


def checked_expressions(kind, dimensions, rows):
    if kind != "native_bearing":
        raise ValueError("unknown expression recipe")
    compile_plan(dimensions)
    values = {"nxak_" + k: v for k, v in dimensions.items()}
    formulas = {}
    for key, rhs, value in _derived(dimensions):
        formulas["nxak_" + key] = rhs
        values["nxak_" + key] = value
    if type(rows) is not dict or rows.keys() != values.keys():
        raise ValueError("unexpected bearing expression set")
    for key, value in values.items():
        row = rows[key]
        fields = {"mm", "formula"} if key in formulas else {"mm"}
        if (type(row) is not dict or row.keys() != fields
                or type(row["mm"]) not in (int, float)
                or not math.isclose(row["mm"], value, abs_tol=1e-6)):
            raise ValueError("bearing dimension changed")
        if key in formulas and (type(row["formula"]) is not str
                                or row["formula"].replace(" ", "") != formulas[key]):
            raise ValueError("bearing relationship changed")
    return rows
