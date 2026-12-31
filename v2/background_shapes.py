"""Fixed local geometry recipes shared by the worker and NX Python 3.7 Journal."""

import hashlib
import importlib.util
import json
import math
from pathlib import Path


def _load(name):
    path = Path(__file__).resolve().with_name(name + ".py")
    spec = importlib.util.spec_from_file_location("nxak2_" + name, str(path))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


ops = _load("solid_ops")
production = _load("production")
dimensions = _load("box_journal").dimensions


def _unique(pairs):
    out = {}
    for k, v in pairs:
        if k in out:
            raise ValueError("duplicate field")
        out[k] = v
    return out


def read_json(path):
    if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1:
        raise ValueError("expected a private regular file")
    with path.open("rb") as stream:
        raw = stream.read(32769)
    if len(raw) > 32768:
        raise ValueError("oversized job")
    data = json.loads(raw.decode("utf8"), object_pairs_hook=_unique)
    if not isinstance(data, dict):
        raise TypeError("expected object")
    return data


def digest(data):
    encoded = json.dumps(data, sort_keys=True, allow_nan=False).encode("utf8")
    if len(encoded) > 32768:
        raise ValueError("oversized job")
    return hashlib.sha256(encoded).hexdigest()


PROFILES = ("extrude", "revolve", "plate", "arc_extrude")
journal = _load("task_journal")


def xy(pair):
    if not isinstance(pair, list) or len(pair) != 2:
        raise ValueError("use [x,y] in mm")
    return {"x": journal.number(pair[0]), "y": journal.number(pair[1])}


def outlines(points, holes):
    if not isinstance(points, list) or not 3 <= len(points) <= 64:
        raise ValueError(
            "use 3..64 ordered vertices, without repeating the first point"
        )
    if not isinstance(holes, list) or len(holes) > 32:
        raise ValueError("use 0..32 through holes")
    vertices = [xy(p) for p in points]
    lines = [[p, vertices[(i + 1) % len(vertices)]] for i, p in enumerate(vertices)]
    circles = []
    for hole in holes:
        if not isinstance(hole, list) or len(hole) != 3:
            raise ValueError("use [x,y,diameter] for holes")
        circles.append([xy(hole[:2]), journal.number(hole[2], 0.02)])
    edges, rings = journal.profile(lines, circles)
    # Reject nearly collinear neighboring edges before sending them to NX.
    if any(journal.gap(a, edges[i - 1][0], b) < 0.01 for i, (a, b) in enumerate(edges)):
        raise ValueError("profile corner below minimum clearance")
    area = journal.profile_area(edges, rings)
    return lines, circles, area


def profile_recipe(kind, p):
    if kind == "plate":
        production.fields(p, "l w h holes")
        length, width = production.positive(p["l"]), production.positive(p["w"])
        p = {
            "vertices": [[0, 0], [length, 0], [length, width], [0, width]],
            "holes": p["holes"],
            "distance": p["h"],
        }
        kind = "extrude"
    if kind == "revolve":
        args = {"reverse": False, **p}
        production.fields(args, "vertices axis_start axis_end angle reverse")
        lines, _, _ = outlines(args["vertices"], [])
        job = {
            "op": "revolve",
            "lines": lines,
            "circles": [],
            "axis_start": xy(args["axis_start"]),
            "axis_end": xy(args["axis_end"]),
            "angle": args["angle"],
            "reverse": args["reverse"],
        }
        expected = journal.revolution(job)[2]
    else:
        args = {"offset": 0, "reverse": False, **p}
        job = {
            "op": "extrude",
            "offset": args["offset"],
            "reverse": args["reverse"],
            "distance": args.get("distance"),
        }
        if kind == "extrude":
            args.setdefault("holes", [])
            production.fields(args, "vertices holes distance offset reverse")
            job["lines"], job["circles"], area = outlines(
                args["vertices"], args["holes"]
            )
        else:
            production.fields(
                args, "center radius start_deg end_deg closure distance offset reverse"
            )
            arc = {k: args[k] for k in ("radius", "start_deg", "end_deg", "closure")}
            arc["center"] = xy(args["center"])
            job["arc"] = arc
            area = journal.arc_profile(arc)[-1]
        journal.validate(job)
        expected = area * job["distance"]
    if not math.isfinite(expected) or expected <= 0:
        raise ValueError("invalid profile volume")
    return job, [], expected


def recipe(data):
    """Return one creation job, optional through cuts, and expected volume in mm³."""
    if not isinstance(data, dict):
        raise TypeError("expected request object")
    if set(data) == {"l", "w", "h"}:
        dimensions(data)
        return None, [], ops.volume("box", data)
    production.fields(data, "shape params")
    k, p = data["shape"], data["params"]
    if not isinstance(k, str) or not isinstance(p, dict):
        raise TypeError("expected shape and dimensions")
    if k == "keyed_pulley":
        # Already centered along X. Placement keys would defeat the fixed recipe.
        job = {"op": "production", "kind": k, "params": dict(p)}
        return job, [], production.validate(ops, job)[0]
    if k in PROFILES:
        return profile_recipe(k, p)
    cuts = []
    origin = [0.0, 0.0, 0.0]
    if k == "flange":
        production.fields(p, "od id h pcd hole_d count")
        od, bore, h, pitch, d = (
            production.positive(p[name]) for name in ("od", "id", "h", "pcd", "hole_d")
        )
        count = p["count"]
        if type(count) is not int or not 2 <= count <= 32:
            raise ValueError("use 2..32 holes")
        if (
            min(
                (pitch - d - bore) / 2,
                (od - pitch - d) / 2,
                pitch * math.sin(math.pi / count) - d,
            )
            < 0.01
        ):
            raise ValueError("insufficient spacing or edge clearance")
        ops.scalar(h + 2, 0.01)
        for i in range(count):
            angle = 2 * math.pi * i / count
            cuts.append(
                {
                    "x": pitch / 2 * math.cos(angle),
                    "y": pitch / 2 * math.sin(angle),
                    "d": d,
                    "depth": h + 2,
                    "offset": 0.0,
                }
            )
        k, p = "tube", {"od": od, "id": bore, "h": h}
    if k == "sphere":
        placement = {"center": origin}
    elif k in ("cylinder", "cone", "tube", "vpulley", "shaft"):
        placement = {"origin": origin, "dir": [1, 0, 0] if k == "shaft" else [0, 0, 1]}
    else:
        raise ValueError("unsupported background shape")
    if p.keys() & placement.keys():
        raise ValueError("placement is fixed")
    job = {"op": "production", "kind": k, "params": dict(p, **placement)}
    expected = production.validate(ops, job)[0]
    if cuts:
        expected -= len(cuts) * math.pi * d * d * h / 4
    return job, cuts, expected


def verify_volume(value, expected):
    if type(value) not in (int, float) or not math.isclose(
        value, expected, rel_tol=0.001
    ):
        raise ValueError("unexpected measured volume")


def _check_pulley(faces, p):
    """Independently verify the keyway, groove count and every off-axis cylinder."""
    sides = sorted(f[1][1] for f in faces if f[0] == 22 and abs(f[2][1]) > 0.99999)
    top = [f[1][2] for f in faces if f[0] == 22 and abs(f[2][2]) > 0.99999]
    half = p["key_w"] / 2
    if (len(sides) != 2 or abs(sides[0] + half) > 0.001 or abs(sides[1] - half) > 0.001
            or len(top) != 1 or abs(top[0] - (p["bore"] / 2 - 1 + p["key_h"])) > 0.001
            or sum(f[0] == 17 for f in faces) != 2 * p["grooves"]):
        raise RuntimeError("unexpected pulley keyway or groove count")
    holes = [f for f in faces if f[0] == 16 and math.hypot(*f[1][1:3]) > 0.001]
    count = p.get("light_holes", 0)
    if len(holes) != count:
        raise RuntimeError("unexpected pulley hole count")
    for i in range(count):
        angle = i * 2 * math.pi / count
        y, z = p["light_r"] * math.cos(angle), p["light_r"] * math.sin(angle)
        if not any(abs(f[2][0]) > 0.99999 and abs(f[4] - p["light_d"] / 2) < 0.001
                   and math.hypot(f[1][1] - y, f[1][2] - z) < 0.001 for f in holes):
            raise RuntimeError("unexpected pulley hole axis or radius")


def execute(nx, session, data):
    job, cuts, expected = recipe(data)
    if job is None:
        raise ValueError("use the original block builder")
    if job["op"] in ("extrude", "revolve"):
        journal.check_part(nx, session, job)
        journal.solid(nx, session.Parts.Work, job)
    else:
        production.apply(ops, nx, session, job)
    report = ops.inspect(nx, session, "nx_measure")
    for cut in cuts:
        if len(report["bodies"]) != 1:
            raise RuntimeError("expected one flange blank")
        ops.apply(
            nx,
            session,
            {
                "op": "solid",
                "kind": "hole",
                "params": dict(cut, target=report["bodies"][0]["id"]),
                "snapshot": report["snapshot"],
            },
        )
        report = ops.inspect(nx, session, "nx_measure")
    if len(report["bodies"]) != 1:
        raise RuntimeError("expected one finished solid")
    if job.get("kind") == "keyed_pulley":
        body, = session.Parts.Work.Bodies
        uf = nx.UF.UFSession.GetUFSession()
        _check_pulley([uf.Modeling.AskFaceData(f.Tag) for f in body.GetFaces()], job["params"])
    actual = report["bodies"][0]["volume_mm3"]
    verify_volume(actual, expected)
    return actual
