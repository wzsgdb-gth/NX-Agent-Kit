"""Fixed local geometry recipes shared by the worker and NX Python Journal."""

import hashlib
import importlib.util
import json
import math
import sys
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
# The profile geometry module needs secrets, available from Python 3.6.
# Only load it on interpreters that can run the full recipe set.
if sys.version_info[:2] < (3, 5):
    raise RuntimeError("NX background Python requires Python 3.5 or newer")
journal = _load("task_journal") if sys.version_info[:2] >= (3, 6) else None
_LEGACY = sys.version_info[:2] < (3, 7)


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


def array_recipe(p):
    """Centered XY array of straight holes, with a 45-degree top entry."""
    args = {"corner_r": 0, **p}
    production.fields(args, "l w h rows cols pitch_x pitch_y hole_d chamfer corner_r")
    rows, cols = args["rows"], args["cols"]
    if any(type(n) is not int or not 1 <= n <= 32 for n in (rows, cols)) or not 2 <= rows*cols <= 32:
        raise ValueError("expected a grid of 2..32 holes")
    l, w, h, d, c = (production.positive(args[k]) for k in ("l", "w", "h", "hole_d", "chamfer"))
    r = ops.scalar(args["corner_r"], 0)
    if (d < .02 or c > 10 or c + .01 >= h or (r and r < .01) or 2*r + .01 >= min(l, w)):
        raise ValueError("invalid hole, chamfer or corner dimensions")

    def axis(span, count, pitch):
        pitch = ops.scalar(pitch, 0)
        if (count == 1 and pitch != 0) or (count > 1 and pitch <= d + 2*c + .01):
            raise ValueError("use zero pitch for a singleton axis, otherwise separate the mouths")
        start = (span - (count-1)*pitch)/2
        # Match the half-gap limit in p9.edge_analysis for the square blank.
        if start <= d/2 + 2*c + .01:
            raise ValueError("insufficient edge clearance")
        return [start + i*pitch for i in range(count)]

    xs, ys = axis(l, cols, p["pitch_x"]), axis(w, rows, p["pitch_y"])
    if (xs[0] < r and ys[0] < r
            and math.hypot(r-xs[0], r-ys[0]) + d/2 + c + .01 >= r):
        raise ValueError("hole mouth intersects rounded corner")
    holes = [[x, y, d] for x in xs for y in ys]
    job, cuts, volume = profile_recipe("plate", dict(l=l, w=w, h=h, holes=holes))
    volume -= len(holes) * math.pi * c*c * (d/2 + c/3)
    volume -= (4-math.pi) * r*r * h
    if not math.isfinite(volume) or volume <= 0:
        raise ValueError("invalid finished plate volume")
    return job, cuts, volume


def _corners(snapshot, p):
    """Re-resolve vertical edges after chamfer, never reuse the prior edge list."""
    keys = []
    for x in (0, p["l"]):
        for y in (0, p["w"]):
            expected = [x, y, 0, x, y, p["h"]]
            key, = (edge["id"] for edge in snapshot["edges"] if edge["kind"] == "line"
                    and all(abs(a-b) <= .001 for a, b in zip(edge["bounds_mm"], expected)))
            keys.append(key)
    if len(set(keys)) != 4:
        raise ValueError("expected four distinct vertical edges")
    return keys


def _check_array(snapshot, entries, job, p):
    faces = snapshot["faces"]
    bounds = {face["id"]: face["bounds_mm"] for face in faces}
    d, c, r = p["hole_d"], p["chamfer"], p.get("corner_r", 0)
    if (len(entries) != len(job["circles"])
            or sum(f["kind"] == "cone" for f in faces) != len(entries)):
        raise ValueError("unexpected chamfer count")
    for center, _ in job["circles"]:
        matches = 0
        for row in entries:
            if row["kind"] != "conical_entry" or row["entry_side"] != "top":
                continue
            x, y, z, X, Y, Z = bounds[row["face_ids"][0]]
            if (abs((x+X)/2-center["x"]) <= .001 and abs((y+Y)/2-center["y"]) <= .001
                    and abs(z) <= .001 and abs(Z-(p["h"]-c)) <= .001
                    and abs(row["diameter_mm"]-d) <= .001
                    and abs(row["mouth_diameter_mm"]-d-2*c) <= .001
                    and abs(row["depth_mm"]-c) <= .001
                    and abs(row["included_angle_deg"]-90) <= .01):
                matches += 1
        if matches != 1:
            raise ValueError("unexpected hole position or entry geometry")
    rounds = [f for f in faces if f["kind"] == "cylinder" and not f["internal"]]
    if len(rounds) != (4 if r else 0) or any(abs(f["radius_mm"]-r) > .001 for f in rounds):
        raise ValueError("unexpected plate corner radius")


def _finish_array(nx, session, job, p, expected):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    try:
        from p9.topology_journal import extract
        from p9.edge_analysis import analyze_rims
        from p9.bore import classify_bores
    finally:
        sys.path.pop(0)
    part = session.Parts.Work
    uf = nx.UF.UFSession.GetUFSession()
    body, = part.Bodies
    edges = {}
    blank = extract(nx, uf, body, edges)
    rims = analyze_rims(blank, p["hole_d"], len(job["circles"]), "top")
    if any(p["chamfer"] + .001 >= rim["max_equal_setback_mm"] for rim in rims):
        raise ValueError("insufficient top clearance")
    ops.finish_edges(nx, part, [edges[rim["edge_id"]] for rim in rims], "chamfer", p["chamfer"])
    if p.get("corner_r"):
        body, = part.Bodies
        edges = {}
        profile = extract(nx, uf, body, edges)
        ops.finish_edges(nx, part, [edges[key] for key in _corners(profile, p)], "blend", p["corner_r"])
    body, = part.Bodies
    final = extract(nx, uf, body)
    _check_array(final, classify_bores(final), job, p)
    if not math.isclose(ops.measure(uf, body)["volume_mm3"], expected, rel_tol=1e-7, abs_tol=.001):
        raise ValueError("finished plate failed volume check")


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
    if journal is None and k not in ("sphere", "cylinder", "cone"):
        # The block request has already passed dimensions() above.
        raise ValueError("NX Python 3.5 supports only box, sphere, cylinder and cone")
    if _LEGACY and k not in PROFILES + ("sphere", "cylinder", "cone", "shaft", "tube", "flange", "array_plate"):
        raise ValueError("NX Python 3.6 supports only basic and reviewed composite solids")
    if k in ("face_offset", "heal_hole"):
        spec = _load("edit703").direct_spec(p, "heal" if k == "heal_hole" else "offset")
        return {"op": k, "params": p}, [], spec["after_mm3"]
    if k == "surface_sew":
        digest({"request": data, "receipt_margin": " " * 1536})
        spec = _load("sew_plan776").validate(p)
        return {"op": k, "params": p}, [], spec["expected_mm3"]
    if k == "surface_trim":
        _load("trim776").extract(p)
        return {"op": k, "params": p}, [], None
    if k == "surface_thicken":
        return {"op": k, "params": p}, [], _load("thicken776").volume(p)
    if k == "surface_patch":
        _load("surface776").validate(p)
        return {"op": k, "params": p}, [], None
    if k == "native_edit":
        kind, final = _load("edit703").validate(recipe, p)
        target = recipe({"shape": kind, "params": final})[2]
        return {"op": k, "params": p}, [], target
    if k in ("native_bearing", "native_sketch", "native_pattern", "native_nodes"):
        return _load(k[7:] + "703").compile_plan(p)
    if k == "native_shaft":
        return _load("native702").compile_shaft(p)
    if k == "native_hub":
        return _load("native702").compile_plan(p)
    if k in ("compound", "parametric"):
        digest(data)
        # Leave room for the request, native proof, drawing binding and digest
        # in the 32 KiB status file, including up to 128 verified step indices.
        digest({"request": data, "receipt_margin": " " * 1536})
        if k == "parametric":
            p = _load("parametric70").expand(p)
        return _load("compound69").compile_plan(ops, profile_recipe, p)
    if k == "keyed_pulley":
        # Already centered along X. Placement keys would defeat the fixed recipe.
        job = {"op": "production", "kind": k, "params": dict(p)}
        return job, [], production.validate(ops, job)[0]
    if k == "array_plate":
        return array_recipe(p)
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
    if data["shape"] in ("native_bearing", "native_sketch", "native_pattern", "native_nodes"):
        return _load(data["shape"][7:] + "703").execute(nx, session, job, expected)
    if data["shape"] == "native_edit":
        raise ValueError("edits require the isolated copy worker")
    if job["op"] in ("native_hub", "native_shaft"):
        return _load("native702").execute(nx, session, job, expected)
    if job["op"] == "compound":
        return _load("compound69").execute(ops, journal, nx, session, job, expected)
    if job["op"] in ("extrude", "revolve"):
        journal.check_part(nx, session, job)
        journal.solid(nx, session.Parts.Work, job)
        if data["shape"] == "array_plate":
            _finish_array(nx, session, job, data["params"], expected)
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
