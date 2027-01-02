"""NX-side metric geometry and fixed builders, Python 3.7. No MCP dependencies."""

import hashlib
import json
import math
import os
import re
from contextlib import contextmanager

SHAPES = ("box", "cylinder", "cone", "sphere")
MODES = ("unite", "subtract", "intersect")
COPIES = ("linear", "circular", "mirror")
FINISH = ("chamfer", "blend")


def tag(value):
    if not isinstance(value, str) or not re.fullmatch("[1-9][0-9]{0,19}", value):
        raise ValueError("expected a decimal session tag")
    return value


def scalar(value, low=-100000):
    if type(value) not in (int, float) or not low <= value <= 100000:
        raise ValueError("invalid dimension")
    return value


def vector(values):
    if not isinstance(values, list) or len(values) != 3:
        raise ValueError("expected a three-component vector")
    # NX 1872 UF bindings require doubles even for integral coordinates.
    return [float(scalar(x)) for x in values]


def axis(values):
    direction = vector(values)
    size = math.sqrt(sum(x * x for x in direction))
    if size < 1e-9:
        raise ValueError("zero direction")
    return [x / size for x in direction]


def _hole_centers(params, bounds_mm, circular):
    # Both standalone MCP checks and the NX-side journal use this validator.
    required = {"target", "x", "y", "count", "d"}
    required.update(("pcd", "start_angle") if circular else ("dx", "dy"))
    if type(params) is not dict or set(params) != required:
        raise ValueError("invalid hole-pattern fields")
    tag(params["target"])
    x, y = scalar(params["x"]), scalar(params["y"])
    count, d = params["count"], scalar(params["d"], 0.01)
    if type(count) is not int or not 2 <= count <= 32:
        raise ValueError("expected 2..32 holes")
    if circular:
        radius = scalar(params["pcd"], 0.01) / 2
        start = scalar(params["start_angle"])
        if abs(start) > 360:
            raise ValueError("start angle must be in [-360, 360]")
        angles = (math.radians(start + i * 360 / count) for i in range(count))
        points = [(x + radius * math.cos(a), y + radius * math.sin(a)) for a in angles]
    else:
        dx, dy = scalar(params["dx"]), scalar(params["dy"])
        points = [(x + i * dx, y + i * dy) for i in range(count)]
    limits = (-100000, -100000, 100000, 100000)
    if bounds_mm is not None:
        if type(bounds_mm) not in (list, tuple) or len(bounds_mm) != 6:
            raise ValueError("missing measured bounds")
        left, bottom, low, right, top, high = map(scalar, bounds_mm)
        scalar(high - low, 0.01)
        limits = (left, bottom, right, top)
    left, bottom, right, top = limits
    for i, (u, v) in enumerate(points):
        if min(u - left, right - u, v - bottom, top - v) <= d / 2 + 0.01:
            raise ValueError("hole outside bounds or too close to boundary")
        if any(math.hypot(u - a, v - b) <= d + 0.01 for a, b in points[:i]):
            raise ValueError("overlapping or nearly touching holes")
    return points


def circular_points(params, bounds_mm=None):
    """Counterclockwise from +X in the XY plane, full circle without duplicate endpoint."""
    return _hole_centers(params, bounds_mm, True)


def linear_points(params, bounds_mm=None):
    """The first XY center is included in count."""
    return _hole_centers(params, bounds_mm, False)


THROUGH = {"circular_through": circular_points, "linear_through": linear_points}


def validate(job):
    if set(job) != {"op", "kind", "params", "snapshot"} or job["op"] != "solid":
        raise ValueError("bad solid task")
    k = job["kind"]
    p = job["params"]
    if k in THROUGH:
        THROUGH[k](p)
        if not isinstance(job["snapshot"], str) or not re.fullmatch("[0-9a-f]{64}", job["snapshot"]):
            raise ValueError("missing selection snapshot")
        return
    fields = {
        "linear": "target axis count spacing reverse",
        "circular": "target center axis count angle reverse",
        "mirror": "target plane shift",
        "box": "origin l w h",
        "sphere": "center d",
        "cylinder": "origin dir d h",
        "cone": "origin dir d1 d2 h",
        "boolean": "target tool operation",
        "unite_many": "target tools",
        "hole": "target x y d depth offset",
        "blend": "target indices size",
        "chamfer": "target indices size",
    }
    if k not in fields or not isinstance(p, dict) or set(p) != set(fields[k].split()):
        raise ValueError("unsupported parameters")
    for name, value in p.items():
        if name in ("origin", "center"):
            vector(value)
        elif name == "dir":
            axis(value)
        elif name == "axis":
            if value not in ("X", "Y", "Z"):
                raise ValueError("invalid axis")
        elif name == "plane":
            if value not in ("XY", "XZ", "YZ"):
                raise ValueError("invalid plane")
        elif name == "count":
            if type(value) is not int or not 2 <= value <= 32:
                raise ValueError("count must be 2..32 including source")
        elif name == "reverse":
            if type(value) is not bool:
                raise TypeError("expected boolean")
        elif name == "angle":
            if scalar(value, 0.01) > 360:
                raise ValueError("angle must be at most 360 degrees")
        elif name in ("x", "y", "shift"):
            scalar(value)
        elif name in ("target", "tool"):
            tag(value)
        elif name == "tools":
            if not isinstance(value, list) or not 2 <= len(value) <= 15:
                raise ValueError("expected 2..15 tool bodies")
            tags = [tag(t) for t in value]
            if len(tags) != len(set(tags)) or p["target"] in tags:
                raise ValueError("choose distinct solids")
        elif name == "operation":
            if value not in MODES:
                raise ValueError("unsupported boolean")
        elif name == "indices":
            if (
                not isinstance(value, list)
                or not 1 <= len(value) <= 32
                or any(type(i) is not int or not 0 <= i < 80 for i in value)
                or len(value) != len(set(value))
            ):
                raise ValueError("choose 1..32 distinct zero-based edge indices")
        else:
            scalar(value, 0 if name in ("offset", "d2") else 0.01)
    if k == "cone" and p["d2"] >= p["d1"]:
        raise ValueError("base diameter must exceed top diameter")
    if k == "boolean" and p["target"] == p["tool"]:
        raise ValueError("choose distinct solids")
    if k in SHAPES:
        if job["snapshot"] is not None:
            raise ValueError("unexpected selection")
    elif not isinstance(job["snapshot"], str) or not re.fullmatch(
        "[0-9a-f]{64}", job["snapshot"]
    ):
        raise ValueError("missing selection snapshot")


def bodies(part):
    result = {str(b.Tag): b for b in part.Bodies if b.IsSolidBody}
    if len(result) > 32:
        raise ValueError("test limit: 32 solids")
    return result


def measure(uf, body, *, precision=0.9999):
    bounds = list(uf.ModlGeneral.AskBoundingBox(body.Tag))
    # UF units 3 use centimetres. Convert area and volume to mm² and mm³.
    values = uf.Modeling.AskMassProps3d(
        [body.Tag], 1, 1, 3, 1.0, 1, [precision] + [0.0] * 10
    )[0]
    area, volume = values[0] * 100.0, values[1] * 1000.0
    if (
        len(bounds) != 6
        or not all(math.isfinite(v) for v in bounds + [area, volume])
        or min(area, volume) <= 0
        or any(bounds[i] > bounds[i + 3] for i in range(3))
    ):
        raise ValueError("invalid measurement")
    edges = list(body.GetEdges())
    return {
        "id": str(body.Tag),
        "bounds_mm": bounds,
        "area_mm2": area,
        "volume_mm3": volume,
        "face_count": len(body.GetFaces()),
        "edge_count": len(edges),
    }


def snapshot(part, uf, selection, readings=None, captured=None, captured_faces=None):
    records = []
    for key, body in sorted(selection.items()):
        m = measure(uf, body) if readings is None else readings[key]
        edges = captured[key] if captured and key in captured else body.GetEdges()
        faces = captured_faces[key] if captured_faces and key in captured_faces else body.GetFaces()
        records.append(
            (
                key,
                round(m["volume_mm3"], 6),
                round(m["area_mm2"], 6),
                [round(n, 6) for n in m["bounds_mm"]],
                [str(e.Tag) for e in edges],
                [str(f.Tag) for f in faces],
            )
        )
    data = [os.getpid(), str(part.Tag), records]
    return hashlib.sha256(json.dumps(data, separators=(",", ":")).encode()).hexdigest()


def inspect(nx, session, method):
    part = session.Parts.Work
    if (
        part is None
        or part.PartUnits != nx.BasePart.Units.Millimeters
        or part.Tag != session.Parts.Display.Tag
    ):
        raise ValueError("display the metric work part")
    uf = nx.UF.UFSession.GetUFSession()
    selected = bodies(part)
    if method == "nx_measure":
        readings = {key: measure(uf, b) for key, b in selected.items()}
        return {
            "part_id": str(part.Tag),
            "bodies": list(readings.values()),
            "snapshot": snapshot(part, uf, selected, readings),
        }
    if not method.startswith("nx_list_edges:"):
        raise ValueError("unknown inspection")
    key = tag(method.split(":")[1])
    if method != "nx_list_edges:" + key:
        raise ValueError("invalid selection")
    edges = list(selected[key].GetEdges())
    rows = []
    for i, e in enumerate(edges[:80]):
        rows.append(
            {
                "index": i,
                "tag": str(e.Tag),
                "vertices_mm": [[v.X, v.Y, v.Z] for v in e.GetVertices()],
            }
        )
    return {
        "body_id": key,
        "edges": rows,
        "partial": len(edges) > 80,
        "snapshot": snapshot(part, uf, selected, captured={key: edges}),
    }


def check(nx, session, job):
    validate(job)
    part = session.Parts.Work
    if (
        part is None
        or part.Tag != session.Parts.Display.Tag
        or part.PartUnits != nx.BasePart.Units.Millimeters
    ):
        raise ValueError("expected displayed metric work part")
    selection = bodies(part)
    uf = nx.UF.UFSession.GetUFSession()
    current = snapshot(part, uf, selection)
    if job["kind"] in SHAPES:
        if len(selection) >= 32:
            raise ValueError("too many bodies")
    else:
        if current != job["snapshot"]:
            raise ValueError("stale selection, measure again")
        p = job["params"]
        for field in ("target", "tool"):
            if field in p and p[field] not in selection:
                raise ValueError("missing solid")
        if job["kind"] in THROUGH:
            if len(selection) >= 32:
                raise ValueError("leave space for one cutter")
            THROUGH[job["kind"]](p, measure(uf, selection[p["target"]])["bounds_mm"])
        if job["kind"] == "unite_many" and not set(p["tools"]) <= selection.keys():
            raise ValueError("missing union tool")
        if job["kind"] in COPIES and len(selection) + p.get("count", 2) - 1 > 32:
            raise ValueError("result would exceed 32 solids")
        if job["kind"] in FINISH and max(p["indices"]) >= len(
            selection[p["target"]].GetEdges()
        ):
            raise ValueError("missing edge")
    return part.Tag, current


@contextmanager
def builder(part, nx, name):
    factory = getattr(part.Features, "Create" + name + "Builder")
    instance = factory(
        getattr(nx.Features, "Feature" if name == "BlockFeature" else name).Null
    )
    try:
        yield instance
    finally:
        instance.Destroy()


def length(v):
    return format(v, ".12f").rstrip("0").rstrip(".")


def create(nx, part, k, p):
    pt = nx.Point3d(*vector(p["center" if k == "sphere" else "origin"]))
    with builder(
        part,
        nx,
        {
            "box": "BlockFeature",
            "cylinder": "Cylinder",
            "cone": "Cone",
            "sphere": "Sphere",
        }[k],
    ) as b:
        if k == "box":
            b.SetOriginAndLengths(pt, *(length(p[n]) for n in ("l", "w", "h")))
        elif k == "sphere":
            b.CenterPoint.SetCoordinates(pt)
            b.Diameter.RightHandSide = length(p["d"])
        else:
            direction = nx.Vector3d(*axis(p["dir"]))
            b.Height.RightHandSide = length(p["h"])
            if k == "cylinder":
                b.Origin = pt
                b.Direction = direction
                b.Diameter.RightHandSide = length(p["d"])
            else:
                b.Axis.Point.SetCoordinates(pt)
                b.Axis.Direction = part.Directions.CreateDirection(
                    pt, direction, nx.SmartObject.UpdateOption.WithinModeling
                )
                b.BaseDiameter.RightHandSide = length(p["d1"])
                b.TopDiameter.RightHandSide = length(p["d2"])
        b.CommitFeature()


def volume(k, p):
    if k == "box":
        return p["l"] * p["w"] * p["h"]
    if k == "sphere":
        return math.pi * p["d"] ** 3 / 6
    if k == "cylinder":
        return math.pi * p["d"] ** 2 * p["h"] / 4
    return math.pi * p["h"] * (p["d1"] ** 2 + p["d1"] * p["d2"] + p["d2"] ** 2) / 12


def combine(nx, part, a, b, operation):
    tool = part.Features.CreateBooleanBuilderUsingCollector(
        nx.Features.BooleanFeature.Null
    )
    try:
        tool.Operation = getattr(
            nx.Features.Feature.BooleanType, operation.capitalize()
        )
        tool.Targets.Add(a)
        for operand in (b if isinstance(b, list) else [b]):
            tool.Tools.Add(operand)
        tool.CommitFeature()
    finally:
        tool.Destroy()


def finish(nx, part, body, k, p, uf, selection, expected):
    # Bind the exact ordered edge objects passed to NX to the reviewed snapshot.
    edges = list(body.GetEdges())
    if snapshot(part, uf, selection, captured={p["target"]: edges}) != expected:
        raise ValueError("edge selection changed, inspect again")
    finish_edges(nx, part, [edges[i] for i in p["indices"]], k, p["size"])


def finish_edges(nx, part, selected_edges, k, size):
    collector = part.ScCollectors.CreateCollector()
    rule = part.ScRuleFactory.CreateRuleEdgeDumb(selected_edges)
    collector.ReplaceRules([rule], False)
    with builder(part, nx, "Chamfer" if k == "chamfer" else "EdgeBlend") as b:
        if k == "chamfer":
            b.SmartCollector = collector
            b.Option = nx.Features.ChamferBuilder.ChamferOption.SymmetricOffsets
            b.FirstOffsetExp.RightHandSide = length(size)
        else:
            b.AddChainset(collector, length(size))
        b.CommitFeature()


def _cut_through_pattern(nx, part, uf, before, original, kind, params):
    """All cutters are inside the single outer task_journal.execute undo scope."""
    key = params["target"]
    bounds = original["bounds_mm"]
    points = THROUGH[kind](params, bounds)
    h = bounds[5] - bounds[2]
    d = params["d"]
    removed = math.pi * d * d * h / 4
    area_delta = math.pi * d * (h - d / 2)
    other = set(before) - {key}
    untouched = snapshot(part, uf, {t: before[t] for t in other})
    current = before
    previous = original
    for x, y in points:
        create(nx, part, "cylinder", dict(origin=[x, y, bounds[5]], dir=[0, 0, -1], d=d, h=h))
        tmp = bodies(part)
        if not before.keys() < tmp.keys() or len(tmp) != len(before) + 1:
            raise RuntimeError("missing pattern cutter")
        cutter = tmp[next(iter(tmp.keys() - before.keys()))]
        combine(nx, part, current[key], cutter, "subtract")
        current = bodies(part)
        if current.keys() != before.keys():
            raise RuntimeError("cut did not preserve the target and consume its tool")
        reading = measure(uf, current[key])
        # Bounding boxes alone cannot detect existing voids or clipped rim cuts.
        if (not math.isclose(previous["volume_mm3"] - reading["volume_mm3"],
                             removed, rel_tol=1e-5, abs_tol=1e-9)
                or not math.isclose(reading["area_mm2"] - previous["area_mm2"],
                                    area_delta, rel_tol=1e-5, abs_tol=1e-6)
                or reading["face_count"] != previous["face_count"] + 1
                or reading["edge_count"] != previous["edge_count"] + 2):
            raise RuntimeError("expected one complete, isolated through hole")
        previous = reading
    if snapshot(part, uf, {t: current[t] for t in other}) != untouched:
        raise RuntimeError("pattern changed other solids")


def apply(nx, session, job):
    check(nx, session, job)
    part = session.Parts.Work
    uf = nx.UF.UFSession.GetUFSession()
    before = bodies(part)
    k, p = job["kind"], job["params"]
    if k in SHAPES:
        create(nx, part, k, p)
        after = bodies(part)
        if not before.keys() < after.keys() or len(after) != len(before) + 1:
            raise RuntimeError("expected one additional solid")
        added = after[next(iter(after.keys() - before.keys()))]
        if not math.isclose(
            measure(uf, added)["volume_mm3"], volume(k, p), rel_tol=0.001, abs_tol=1e-8
        ):
            raise RuntimeError("unexpected primitive volume")
        return
    target = before[p["target"]]
    original = measure(uf, target)
    if k in THROUGH:
        _cut_through_pattern(nx, part, uf, before, original, k, p)
        return
    old = original["volume_mm3"]
    if k in COPIES:
        duplicate(nx, part, uf, target, k, p)
        after = bodies(part)
        if (
            not before.keys() < after.keys()
            or len(after) - len(before) != p.get("count", 2) - 1
        ):
            raise RuntimeError("missing copy")
        for key in after.keys() - before.keys():
            if not math.isclose(
                measure(uf, after[key])["volume_mm3"], old, rel_tol=0.001
            ):
                raise RuntimeError("copy volume mismatch")
        return
    other = set(before) - {p["target"]}
    if k == "unite_many":
        cutters = [before[t] for t in p["tools"]]
        volumes = [old] + [measure(uf, item)["volume_mm3"] for item in cutters]
        combine(nx, part, target, cutters, "unite")
        after = bodies(part)
        if set(after) != set(before) - set(p["tools"]):
            raise RuntimeError("union did not retain its target and consume all tools")
        new = measure(uf, after[p["target"]])["volume_mm3"]
        if not max(volumes) * 0.999 <= new < sum(volumes) - 1e-9:
            raise RuntimeError("unexpected union volume")
        return
    if k in FINISH:
        untouched = snapshot(part, uf, {key: before[key] for key in other})
        finish(nx, part, target, k, p, uf, before, job["snapshot"])
    else:
        if k == "hole":
            z = original["bounds_mm"][5] - p["offset"]
            create(
                nx,
                part,
                "cylinder",
                {
                    "origin": [p["x"], p["y"], z],
                    "dir": [0, 0, -1],
                    "d": p["d"],
                    "h": p["depth"],
                },
            )
            tmp = bodies(part)
            if not before.keys() < tmp.keys() or len(tmp) != len(before) + 1:
                raise RuntimeError("missing cutter")
            cutter = tmp[next(iter(tmp.keys() - before.keys()))]
            mode = "subtract"
        else:
            mode = p["operation"]
            cutter = before[p["tool"]]
            other.remove(p["tool"])
        tool_volume = measure(uf, cutter)["volume_mm3"]
        combine(nx, part, target, cutter, mode)
    after = bodies(part)
    if not other < after.keys() or len(after) != len(other) + 1:
        raise RuntimeError("unexpected body count")
    result = after[next(iter(after.keys() - other))]
    new = measure(uf, result)["volume_mm3"]
    if k in FINISH:
        if after.keys() != before.keys() or snapshot(
            part, uf, {key: after[key] for key in other}
        ) != untouched:
            raise RuntimeError("edge finish replaced target or changed other solids")
        ok = not math.isclose(new, old, rel_tol=1e-10)
    elif mode == "subtract":
        ok = 0 < new < old and old - new <= tool_volume * 1.001
    elif mode == "unite":
        ok = max(old, tool_volume) * 0.999 <= new < old + tool_volume - 1e-9
    else:
        ok = 0 < new <= min(old, tool_volume) * 1.001
    if not ok:
        raise RuntimeError("unexpected result volume")


def offsets(p):
    n = p["count"]
    sign = -1 if p["reverse"] else 1
    if "spacing" in p:
        step = p["spacing"]
    else:
        step = p["angle"] / (n if p["angle"] == 360 else n - 1)
    return [sign * i * step for i in range(1, n)]


def duplicate(nx, part, uf, source, kind, p):
    update = nx.SmartObject.UpdateOption.WithinModeling
    if kind == "mirror":
        normal = [float(c not in p["plane"]) for c in "XYZ"]
        location = nx.Point3d(*(n * p["shift"] for n in normal))
        anchor = part.Points.CreatePoint(location)
        normal_dir = part.Directions.CreateDirection(
            location, nx.Vector3d(*normal), update
        )
        plane = part.Features.CreateDatumPlaneBuilder(
            nx.Features.DatumPlaneFeature.Null
        )
        try:
            plane.SetPointAndDirection(anchor, normal_dir)
            entities = list(plane.Commit().GetEntities())
        finally:
            plane.Destroy()
        if len(entities) != 1:
            raise RuntimeError("ambiguous mirror datum")
        uf.Modeling.CreateMirrorBody(source.Tag, entities[0].Tag)
        return
    vector = [float(c == p["axis"]) for c in "XYZ"]
    if kind == "circular":
        rotation = part.Axes.CreateAxis(
            nx.Point3d(*map(float, p["center"])), nx.Vector3d(*vector), update
        )
    for distance in offsets(p):
        copy = part.BaseFeatures.CreateMoveObjectBuilder(nx.Features.MoveObject.Null)
        try:
            copy.MoveObjectResult = copy.MoveObjectResultOptions.CopyOriginal
            copy.ObjectToMoveObject.Add(source)
            motion = copy.TransformMotion
            if kind == "linear":
                motion.Option = motion.Options.DeltaXyz
                motion.DeltaX, motion.DeltaY, motion.DeltaZ = [
                    distance * x for x in vector
                ]
            else:
                motion.Option = motion.Options.Angle
                motion.AngularAxis = rotation
                motion.Angle.RightHandSide = length(distance)
            copy.Commit()
        finally:
            copy.Destroy()
