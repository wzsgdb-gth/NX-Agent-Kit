"""Single-use, interactive NX tasks. Python 3.7 standard library plus NXOpen."""

import json
import math
import os
import re
import secrets
import time
import sys
from pathlib import Path


def load_component(workshop=False, production=False, engineering=False):
    import importlib.util

    source = (
        Path(__file__)
        .resolve()
        .with_name(
            "engineering.py"
            if engineering
            else "production.py"
            if production
            else "workshop.py"
            if workshop
            else "solid_ops.py"
        )
    )
    spec = importlib.util.spec_from_file_location("nxak2_" + source.stem, str(source))
    ops = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ops)
    return ops


def workspace():
    return Path.home() / ".nxak-v2" / "test-parts"


def ticket():
    return workspace().parent / "pending-task.json"


def part_path(name):
    if not isinstance(name, str) or not re.fullmatch(
        r"[A-Za-z0-9_\-\u4e00-\u9fff]{1,64}\.prt", name, re.IGNORECASE
    ):
        raise ValueError("use a simple .prt filename in the test workspace")
    if re.fullmatch(r"CON|NUL|PRN|AUX|COM[0-9]|LPT[0-9]", name[:-4], re.IGNORECASE):
        raise ValueError("reserved filename")
    root = workspace()
    path = root / name
    if (
        root.resolve() != root.absolute()
        or path.is_symlink()
        or path.resolve().parent != root
    ):
        raise ValueError("redirected workspace")
    if path.exists() and (not path.is_file() or path.stat().st_nlink != 1):
        raise ValueError("expected ordinary unshared file")
    return path


FILE_OPS = ("new", "open", "save", "close", "save_close")


def file_binding(job):
    """Record the exact target, including a still absent new or first-save path."""
    path = part_path(job["path"])
    result = {"operation": job["op"], "path": str(path), "exists": False}
    try:
        path.lstat()
    except FileNotFoundError:
        if job["op"] in ("open", "close"):
            raise ValueError("missing test part") from None
        return result
    if job["op"] == "new":
        raise ValueError("destination exists")

    stamp, digest = load_component(workshop=True)._read_file(path)
    if part_path(job["path"]) != path:
        raise ValueError("part replaced while reading")
    # Normalize Windows volume serial width across Python versions.
    device = stamp[0] & 0xffffffff if os.name == "nt" else stamp[0]
    result.update(exists=True, stamp=[device, *stamp[1:]], sha256=digest)
    return result


def verify_file_binding(data):
    job = data["job"]
    if job["op"] in FILE_OPS:
        if "file_binding" not in data or data["file_binding"] != file_binding(job):
            raise ValueError("file target changed or not bound, prepare a new task")
    elif "file_binding" in data:
        raise ValueError("unexpected file binding")


def number(v, low=-100000):
    if type(v) not in (float, int) or not low <= v <= 100000:
        raise ValueError("invalid length or coordinate")
    return float(v)


def point(p):
    if not isinstance(p, dict) or set(p) != {"x", "y"}:
        raise ValueError("expected x,y")
    return number(p["x"]), number(p["y"])


def cross(a, b, c):
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def gap(p, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    t = max(0, min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - a[0] - dx * t, p[1] - a[1] - dy * t)


def segment(start, end):
    a, b = point(start), point(end)
    if math.hypot(a[0] - b[0], a[1] - b[1]) < 0.01 - 1e-10:
        raise ValueError("short segment")
    return a, b


def chain(lines, require_closed=True):
    """Check only real segments, including the closing edge when supplied."""
    if not isinstance(lines, list) or len(lines) > 64:
        raise ValueError("invalid line count")
    edges = []
    for pair in lines:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("bad segment")
        a, b = segment(*pair)
        if edges and edges[-1][1] != a:
            raise ValueError("disconnected segments")
        edges.append((a, b))
    if not edges:
        return edges
    closed = edges[-1][1] == edges[0][0]
    if closed and len(edges) < 3 or not closed and (require_closed or len(edges) == 64):
        raise ValueError("close the profile within 64 segments")
    vertices = [a for a, _ in edges]
    if not closed:
        vertices.append(edges[-1][1])
    if len(set(vertices)) != len(vertices):
        raise ValueError("repeated vertex")
    for i, (a, b) in enumerate(edges):
        if i or closed:
            prev = edges[i - 1][0]
            if min(gap(a, prev, b), gap(prev, a, b), gap(b, prev, a)) < 0.001:
                raise ValueError("corner below section tolerance")
        for j in range(i - 1):
            if closed and j == 0 and i == len(edges) - 1:
                continue
            c, d = edges[j]
            if (cross(a, b, c) * cross(a, b, d) < 0
                    and cross(c, d, a) * cross(c, d, b) < 0):
                raise ValueError("self-intersecting profile")
            if min(gap(c, a, b), gap(d, a, b), gap(a, c, d), gap(b, c, d)) < 0.001:
                raise ValueError("touching or too close edges")
    return edges


def inside(edges, center):
    # Half-open ray crossing counts a shared vertex once. Boundary checked separately.
    x, y = center
    odd = False
    for a, b in edges:
        if (a[1] > y) != (b[1] > y):
            if (cross(a, b, center) > 0) == (b[1] > a[1]):
                odd = not odd
    return odd


def profile(lines, circles):
    """Accept one simple polygon or one circle, plus disjoint inner circles."""
    if not isinstance(circles, list) or len(circles) > 33:
        raise ValueError("profile too large")
    edges = chain(lines)
    rings = []
    for pair in circles:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("bad circle")
        center, radius = point(pair[0]), number(pair[1], 0.02) / 2
        if max(map(abs, center)) + radius > 100000:
            raise ValueError("circle exceeds coordinate limits")
        rings.append((center, radius))
    if edges:
        for c, r in rings:
            if not inside(edges, c) or any(gap(c, a, b) <= r + 0.01 for a, b in edges):
                raise ValueError("circle outside or touching profile")
        holes = rings
    else:
        if not rings:
            raise ValueError("empty profile")
        center, radius = rings[0]
        holes = rings[1:]
        for c, r in holes:
            if math.hypot(c[0] - center[0], c[1] - center[1]) + r + 0.01 >= radius:
                raise ValueError("hole outside outer circle")
    for i, (a, r) in enumerate(holes):
        for b, s in holes[:i]:
            if math.hypot(a[0] - b[0], a[1] - b[1]) <= r + s + 0.01:
                raise ValueError("overlapping holes")
    return edges, rings


def signed_area(edges):
    # Use a local origin to retain precision for small translated profiles.
    origin = edges[0][0]
    return math.fsum(cross(origin, a, b) for a, b in edges) / 2


def profile_area(edges, rings):
    """Validated polygon or circle minus circular voids, in mm²."""
    if edges:
        outer = abs(signed_area(edges))
        holes = rings
    else:
        outer = math.pi * rings[0][1] ** 2
        holes = rings[1:]
    area = outer - math.fsum(math.pi * r ** 2 for _, r in holes)
    if not math.isfinite(area) or area <= 0:
        raise ValueError("invalid profile area")
    return area


def revolution(job):
    edges, rings = profile(job["lines"], job["circles"])
    turns = [cross(edges[i - 1][0], a, b) for i, (a, b) in enumerate(edges)]
    if rings or not edges or min(turns) < 0 < max(turns):
        raise ValueError("revolve requires one convex polygon without circles")
    a, b = point(job["axis_start"]), point(job["axis_end"])
    span = math.hypot(b[0] - a[0], b[1] - a[1])
    angle = number(job["angle"], 0.01)
    if span < 0.01 or angle > 360 or type(job["reverse"]) is not bool:
        raise ValueError("invalid axis, angle or direction")
    radii = [cross(a, b, x) / span for x, y in edges]
    if min(radii) < 0 < max(radii):
        raise ValueError("revolution axis crosses the profile")
    # Integrate radius over a triangle fan, then multiply by the swept angle.
    base = edges[0][0]
    moment = 0.0
    for x, y in edges[1:-1]:
        area = abs(cross(base, x, y)) / 2
        moment += area * sum(abs(cross(a, b, v)) for v in (base, x, y)) / (3 * span)
    sign = -1 if job["reverse"] else 1
    return (
        [*a, 0.0],
        [sign * (b[0] - a[0]) / span, sign * (b[1] - a[1]) / span, 0.0],
        moment * math.radians(angle),
    )


def arc_profile(arc):
    """Return exact arc parameters, straight closure edges and enclosed area."""
    if not isinstance(arc, dict) or set(arc) != {
        "center",
        "radius",
        "start_deg",
        "end_deg",
        "closure",
    }:
        raise ValueError("invalid arc")
    c = point(arc["center"])
    r = number(arc["radius"], 0.01)
    start = number(arc["start_deg"])
    sweep = number(arc["end_deg"]) - start
    if not 0 < sweep < 360 or arc["closure"] not in ("chord", "sector"):
        raise ValueError(
            "expected a positive sweep below 360 degrees and chord or sector"
        )
    if max(map(abs, c)) + r > 100000:
        raise ValueError("arc exceeds coordinate limits")
    a = math.radians(start % 360)
    angle = math.radians(sweep)
    b = a + angle

    def at(t):
        return (c[0] + r * math.cos(t), c[1] + r * math.sin(t))

    first, last = at(a), at(b)
    if 2 * r * math.sin(angle / 2) < 0.01:
        raise ValueError("arc endpoints too close")
    if arc["closure"] == "chord":
        if r * (1 - math.cos(angle / 2)) < 0.01:
            raise ValueError("arc sagitta too small")
        edges = [(last, first)]
        area = r * r * (angle - math.sin(angle)) / 2
    else:
        edges = [(last, c), (c, first)]
        area = r * r * angle / 2
    return c, r, a, b, edges, area


def validate(job):
    if not isinstance(job, dict):
        raise TypeError("bad task")
    op = job.get("op")
    if op == "engineering":
        load_component(engineering=True).validate(load_component(), job)
    elif op == "production":
        load_component(production=True).validate(load_component(), job)
    elif op == "workshop":
        load_component(workshop=True).validate(job)
    elif op == "solid":
        load_component().validate(job)
    elif op in FILE_OPS and set(job) == {"op", "path"}:
        part_path(job["path"])
    elif op == "revolve" and set(job) == {
        "op",
        "lines",
        "circles",
        "axis_start",
        "axis_end",
        "angle",
        "reverse",
    }:
        revolution(job)
    elif op == "extrude" and set(job) in (
        {"op", "lines", "circles", "distance", "reverse", "offset"},
        {"op", "arc", "distance", "reverse", "offset"},
    ):
        if "arc" in job:
            arc_profile(job["arc"])
        else:
            profile(job["lines"], job["circles"])
        if (
            type(job["reverse"]) is not bool
            or number(job["distance"], 0.01) + number(job["offset"], 0) > 100000
        ):
            raise ValueError("bad extrusion limits")
    else:
        raise ValueError("unsupported task")


# Contexts belong to the external MCP host. NX 12 can import the geometry
# functions under 3.6, but must never emulate or share host request state.
if sys.version_info[:2] >= (3, 7):
    from contextvars import ContextVar
    bound_installation = ContextVar("nxak_installation", default=None)
    bound_work = ContextVar("nxak_work", default=None)
else:
    bound_installation = bound_work = None


def work_id(session):
    part = session.Parts.Work
    if part is None or session.Parts.Display is None or session.Parts.Display.Tag != part.Tag:
        raise ValueError("expected the displayed work part")
    return [os.getpid(), str(part.Tag)]


def tracked_file_job(job):
    if job.get("op") == "workshop" and job.get("kind") == "import_bound":
        name = job["params"]["save_to"]
        if name is not None:
            part_path(name)
            return dict(op="save", path=name)
    return job


def verify_work(data, session):
    job = data.get("job", {})
    if job.get("op") == "workshop" and job.get("kind") == "import_bound":
        bound = data.get("bound_work") or {}
        name = job["params"]["save_to"]
        if (not bound.get("id") or not data.get("installation_id")
                or bound["binding"]["exists"] or (name is not None and name != bound["name"])
                or (name is not None) != (data.get("track_file") is True)):
            raise ValueError("import requires a confirmed new work part and matching save target")
    if "bound_work" not in data:
        return
    target = data["bound_work"]
    name = target["name"]
    part = session.Parts.Work
    if (part is None or not part.FullPath or Path(part.FullPath) != part_path(name)
            or (target["id"] is not None and work_id(session) != target["id"])
            or file_binding(dict(op="save", path=name)) != target["binding"]):
        raise ValueError("file session target changed")



def verify_installation(data):
    if "installation_id" in data:
        load_component(engineering=True).require_installation(data["installation_id"])


def stage(job, *, approval=None, expected_file=None, track_file=False):
    if bound_installation is None or bound_work is None:
        raise RuntimeError("task staging requires the external MCP host")
    validate(job)
    path = ticket()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    key = secrets.token_hex(16)
    payload = {"created": time.time(), "job": job, "id": key}
    if job["op"] in FILE_OPS:
        payload["file_binding"] = file_binding(job)
    if expected_file is not None and payload.get("file_binding") != expected_file:
        raise ValueError("bound test part changed, recheck and restart")
    if bound_installation.get() is not None:
        payload["installation_id"] = bound_installation.get()
    if bound_work.get() is not None:
        payload["bound_work"] = bound_work.get()
    if track_file:
        if tracked_file_job(job)["op"] not in FILE_OPS or "installation_id" not in payload:
            raise ValueError("file session requires a bound installation")
        payload["track_file"] = True
    evidence = None
    if approval is not None:
        grant, raw = approval
        if (
            not re.fullmatch("[0-9a-f]{64}", grant)
            or "installation_id" not in payload
            or job.get("kind") != "script"
        ):
            raise ValueError("expected bound script approval")
        payload["approval"] = grant
        evidence = path.parent / "approvals" / (key + ".staged")
    encoded = json.dumps(
        payload,
        allow_nan=False,
        separators=(",", ":"),
    ).encode("utf8")
    if len(encoded) > 32768:
        raise ValueError("task exceeds 32 KiB")
    if evidence is not None:
        with evidence.open("x", encoding="ascii") as out:
            json.dump(
                {"grant": grant, "raw": raw.decode("ascii"), "task_id": key},
                out,
                separators=(",", ":"),
            )
    try:
        with path.open("xb") as f:
            f.write(encoded)
    except FileExistsError:
        if evidence is not None:
            evidence.unlink()
        raise
    return {
        "state": "pending_manual_review",
        "task_id": key,
        "operation": job["op"],
        "model_modified": False,
        "journal": "authorized_journal.py"
        if evidence is not None
        else "task_journal.py",
    }


def solid(nx, part, job):
    if "arc" in job:
        center, radius, start, end, edges, area = arc_profile(job["arc"])
        rings = []
    else:
        edges, rings = profile(job["lines"], job["circles"])
        area = profile_area(edges, rings)

    def xyz(p):
        return nx.Point3d(p[0], p[1], 0.0)

    builder = part.Sketches.CreateNewSketchInPlaceBuilder(nx.Sketch.Null)
    try:
        sketch = builder.Commit()
    finally:
        builder.Destroy()
    curves = []
    for a, b in edges:
        curves.append(part.Curves.CreateLine(xyz(a), xyz(b)))
    if "arc" in job:
        curves.append(
            part.Curves.CreateArc(
                xyz(center),
                nx.Vector3d(1.0, 0.0, 0.0),
                nx.Vector3d(0.0, 1.0, 0.0),
                radius,
                start,
                end,
            )
        )
    for center, radius in rings:
        curves.append(
            part.Curves.CreateArc(
                xyz(center),
                nx.Vector3d(1.0, 0.0, 0.0),
                nx.Vector3d(0.0, 1.0, 0.0),
                radius,
                0.0,
                2 * math.pi,
            )
        )
    sketch.Activate(nx.Sketch.ViewReorient.FalseValue)
    try:
        for curve in curves:
            sketch.AddGeometry(curve, nx.Sketch.InferConstraintsOption.InferNoConstraints)
        sketch.Update()
    finally:
        sketch.Deactivate(nx.Sketch.ViewReorient.FalseValue, nx.Sketch.UpdateLevel.Model)
    if job["op"] == "revolve":
        origin, vector, expected = revolution(job)
        uf = nx.UF.UFSession.GetUFSession()
        uf.Modl.CreateRevolved(
            [c.Tag for c in curves],
            ["0", str(job["angle"])],
            origin,
            vector,
            uf.Modl.FeatureSigns.NULLSIGN,
        )
        bodies = list(part.Bodies)
        if (
            len(bodies) != 1
            or not bodies[0].IsSolidBody
            or not math.isclose(
                load_component().measure(uf, bodies[0])["volume_mm3"],
                expected,
                rel_tol=0.001,
                abs_tol=1e-8,
            )
        ):
            raise RuntimeError("revolved volume mismatch")
        return
    section = part.Sections.CreateSection(0.001, 0.001, 0.5)
    loops = []
    if edges:
        loops.append((curves if "arc" in job else curves[: len(edges)], edges[0][0]))
    for i, ((x, y), r) in enumerate(rings):
        loops.append(([curves[len(edges) + i]], (x + r, y)))
    for loop, seed in loops:
        rule = part.ScRuleFactory.CreateRuleCurveDumb(loop)
        section.AddToSection(
            [rule],
            loop[0],
            nx.NXObject.Null,
            nx.NXObject.Null,
            xyz(seed),
            nx.Section.Mode.Create,
        )
    extrude = part.Features.CreateExtrudeBuilder(nx.Features.Extrude.Null)
    try:
        extrude.Section = section
        axis = nx.Vector3d(0.0, 0.0, -1.0 if job["reverse"] else 1.0)
        extrude.Direction = part.Directions.CreateDirection(
            xyz((0.0, 0.0)), axis, nx.SmartObject.UpdateOption.WithinModeling
        )
        extrude.Limits.StartExtend.Value.RightHandSide = str(job["offset"])
        extrude.Limits.EndExtend.Value.RightHandSide = str(
            job["offset"] + job["distance"]
        )
        extrude.CommitFeature()
    finally:
        extrude.Destroy()
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise RuntimeError("expected one solid")
    measured = load_component().measure(nx.UF.UFSession.GetUFSession(), bodies[0])
    if not math.isclose(
        measured["volume_mm3"], area * job["distance"], rel_tol=0.001, abs_tol=1e-8
    ):
        raise RuntimeError("extrusion volume mismatch")
    low, high = job["offset"], job["offset"] + job["distance"]
    if job["reverse"]:
        low, high = -high, -low
    bounds = measured["bounds_mm"]
    if not (abs(bounds[2] - low) <= 0.001 and abs(bounds[5] - high) <= 0.001):
        raise RuntimeError("extrusion Z limits mismatch")


def check_part(nx, session, job):
    part = session.Parts.Work
    if job["op"] == "engineering":
        return load_component(engineering=True).check(
            load_component(), nx, session, job
        )
    if job["op"] == "production":
        if (job["kind"] == "stl" and "snapshot" in job["params"]
                and part is not None and load_component(workshop=True).is_modified(nx, part)):
            raise ValueError("save the modified work part before STL export")
        return load_component(production=True).check(load_component(), nx, session, job)
    if job["op"] == "workshop":
        return load_component(workshop=True).check(load_component(), nx, session, job)
    if job["op"] == "solid":
        return load_component().check(nx, session, job)
    if job["op"] in ("extrude", "revolve"):
        if (
            part is None
            or part.PartUnits != nx.BasePart.Units.Millimeters
            or any(True for _ in part.Bodies)
        ):
            raise ValueError("use a metric test part without bodies")
    elif job["op"] in ("save", "close", "save_close"):
        if (
            part is None
            or not part.FullPath
            or Path(part.FullPath) != part_path(job["path"])
            or Path(part.FullPath).resolve() != part_path(job["path"])
        ):
            raise ValueError("active part does not match requested test filename")
    else:
        path = part_path(job["path"])
        if (job["op"] == "new" and path.exists()) or (
            job["op"] == "open" and not path.is_file()
        ):
            raise ValueError("file already exists or source is missing")
        return None
    if session.Parts.Display.Tag != part.Tag:
        raise ValueError("display and work part differ")
    if job["op"] == "save_close":
        if (
            part.ComponentAssembly.RootComponent is not None
            or [obj.Tag for obj in session.Parts] != [part.Tag]
            or part.PartUnits != nx.BasePart.Units.Millimeters
        ):
            raise ValueError("save and close only one standalone metric test part")
    if job["op"] == "close":
        path = part_path(job["path"])
        if (
            not path.is_file()
            or load_component(workshop=True).is_modified(nx, part)
            or part.ComponentAssembly.RootComponent is not None
        ):
            raise ValueError("close requires an unmodified standalone test part")
        if [obj.Tag for obj in session.Parts] != [part.Tag]:
            raise ValueError("close only when this is the sole loaded part")
        stats = path.stat()
        return part.Tag, stats.st_size, stats.st_mtime_ns
    return part.Tag


def receipt(key):
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("invalid task id")
    return ticket().parent / "receipts" / (key + ".json")


def task_status(key):
    target = receipt(key)
    result = {}
    if target.is_file():
        result = json.loads(target.read_text(encoding="utf8"))
        state = result["state"]
        if state not in (
            "review_or_execution",
            "completed",
            "failed",
            "cancelled",
            "rolled_back",
            "review_unavailable",
            "rollback_uncertain",
            "expired",
        ):
            raise ValueError("invalid receipt")
    elif ticket().is_file():
        data = json.loads(ticket().read_text(encoding="utf8"))
        if data["id"] != key:
            raise ValueError("unknown task")
        state = (
            "pending_manual_review"
            if 0 <= time.time() - data["created"] <= 900
            else "expired"
        )
    else:
        raise ValueError("unknown task")
    info = {"task_id": key, "state": state}
    if state == "failed" and isinstance(result.get("failed_item"), int):
        info["failed_item"] = result["failed_item"]
    if state == "failed" and result.get("import_completed") is True:
        info.update(import_completed=True, manual_review=True)
        if result.get("save_completed") is True:
            info["save_completed"] = True
    elif state == "failed" and result.get("save_completed") is True:
        info.update(save_completed=True, close_verified=False, manual_review=True)
    if state == "completed" and "verified_steps" in result:
        info["verified_steps"] = result["verified_steps"]
    return info


PREVIEW_OPS = ("solid", "extrude", "revolve", "engineering")


def run(nx, session, approve, preview=None):
    path = ticket()
    if path.is_symlink() or path.stat().st_size > 32768:
        raise ValueError("invalid ticket")
    data = json.loads(path.read_text(encoding="utf8"))
    if "approval" in data:
        raise ValueError("use authorized_journal.py for a reviewed batch")
    verify_installation(data)
    if preview is not None and data["job"].get("op") not in PREVIEW_OPS:
        raise ValueError("use task_journal.py for this job")
    target = receipt(data["id"])
    target.parent.mkdir(exist_ok=True, mode=0o700)
    with target.open("x", encoding="utf8") as f:
        json.dump({"state": "review_or_execution"}, f)
    path.unlink()

    def finish(state, failed_item=None, completed_file=None):
        temp = target.with_suffix(".tmp")
        with temp.open("x", encoding="utf8") as f:
            info = {"state": state}
            job = data["job"]
            if state == "failed" and data.get("_imported") is True:
                info["import_completed"] = True
            if state == "failed" and data.get("_save_completed") is True:
                info["save_completed"] = True
            if completed_file is not None:
                info["completed_file"] = completed_file
            if (
                job.get("op") == "production"
                and job.get("kind") == "script"
                and state == "completed"
            ):
                info["verified_steps"] = len(job["params"]["ops"])
            if type(failed_item) is int and 1 <= failed_item <= 12:
                info["failed_item"] = failed_item
            json.dump(info, f)
        temp.replace(target)

    if not 0 <= time.time() - data["created"] <= 900:
        finish("expired")
        raise ValueError("expired ticket")
    data.pop("_save_completed", None)
    data.pop("_imported", None)
    completed_file = None
    try:
        done = execute(nx, session, approve, data, preview)
        if done is True and data.get("track_file") is True:
            job = tracked_file_job(data["job"])
            op = job["op"]
            completed_file = dict(operation=op, installation_id=data["installation_id"])
            if op in ("new", "open", "save"):
                check_part(nx, session, dict(op="save", path=job["path"]))
                binding = file_binding(dict(op="save", path=job["path"]))
                if op != "new" and not binding["exists"]:
                    raise RuntimeError("missing completed file")
                if op == "open" and binding != dict(data["file_binding"], operation="save"):
                    raise RuntimeError("opened file changed")
                completed_file["binding"] = binding
                completed_file["work_id"] = work_id(session)
                if op in ("open", "save"):
                    try:
                        report = load_component().inspect(nx, session, "nx_measure")
                        if report["bodies"]:
                            completed_file["snapshot"] = report["snapshot"]
                    except Exception:
                        # A completed save stays completed if optional STEP data is unavailable.
                        completed_file["snapshot_unavailable"] = True
    except Exception as exc:
        finish("failed", getattr(exc, "batch_index", None))
        raise
    if done in ("rolled_back", "review_unavailable", "rollback_uncertain"):
        finish(done)
        return False
    finish("completed" if done else "cancelled", completed_file=completed_file)
    return done


def execute(nx, session, approve, data, preview=None):
    job = data["job"]
    validate(job)
    if preview is not None and job["op"] not in PREVIEW_OPS:
        raise ValueError(
            "preview supports only standalone modeling and engineering jobs"
        )
    verify_file_binding(data)
    verify_work(data, session)
    tag = check_part(nx, session, job)
    if not approve(job):
        return False
    if not 0 <= time.time() - data["created"] <= 900:
        raise ValueError("ticket expired during review")
    verify_installation(data)
    if tag != check_part(nx, session, job):
        raise RuntimeError("work part changed")
    verify_file_binding(data)
    verify_work(data, session)
    op = job["op"]
    if op in ("extrude", "revolve", "solid", "workshop", "production", "engineering"):
        preview_part = session.Parts.Work.Tag if preview is not None else None
        mark = session.SetUndoMark(
            nx.Session.MarkVisibility.Visible, f"NXAK {job.get('kind', op)}"
        )
        try:
            if op == "engineering":
                load_component(engineering=True).apply(
                    load_component(), nx, session, job
                )
            elif op == "production":
                load_component(production=True).apply(
                    load_component(), nx, session, job, mark
                )
            elif op == "workshop":
                load_component(workshop=True).apply(
                    load_component(), nx, session, job, mark
                )
            elif op == "solid":
                load_component().apply(nx, session, job)
            else:
                solid(nx, session.Parts.Work, job)
        except Exception:
            session.UndoToMark(mark, None)
            raise
        if op == "workshop" and job["kind"] == "import_bound" and job["params"]["save_to"] is not None:
            # Save is irreversible. Recheck the absent destination outside the modeling undo block.
            data["_imported"] = True
            verify_installation(data)
            verify_work(data, session)
            check_part(nx, session, tracked_file_job(job))
            status = session.Parts.Work.Save(
                nx.BasePart.SaveComponents.FalseValue, nx.BasePart.CloseAfterSave.FalseValue
            )
            try:
                if status.NumberUnsavedParts:
                    raise RuntimeError("import succeeded but save failed")
                data["_save_completed"] = True
            finally:
                status.Dispose()
        if preview is not None:
            # While the synchronous Journal owns the NX thread no later user edit can enter.
            try:
                requested = preview(data["id"])
            except Exception:  # noqa: BLE001 - the modeling operation already succeeded
                return "review_unavailable"
            if requested:
                try:
                    if (
                        session.Parts.Work.Tag != preview_part
                        or session.Parts.Display.Tag != preview_part
                    ):
                        return "rollback_uncertain"
                    session.UndoToMark(mark, None)
                except Exception:  # noqa: BLE001 - do not attempt a second undo
                    return "rollback_uncertain"
                return "rolled_back"
    else:
        dest = part_path(job["path"])
        if op in ("save", "save_close"):
            status = session.Parts.Work.Save(
                nx.BasePart.SaveComponents.FalseValue, nx.BasePart.CloseAfterSave.FalseValue
            )
            try:
                if status.NumberUnsavedParts:
                    raise RuntimeError("part was not saved")
                if op == "save_close":
                    data["_save_completed"] = True
            finally:
                status.Dispose()
            if op == "save":
                return True
            # A saved file cannot be rolled back by a failed close. Recheck the
            # active part and stop on any uncertainty, without retrying Save.
            verify_installation(data)
            if not 0 <= time.time() - data["created"] <= 900:
                raise ValueError("review expired after save")
            tag_after = check_part(nx, session, dict(op="close", path=job["path"]))
            if tag_after[0] != tag:
                raise RuntimeError("work part changed after save")
            tag = tag_after
        if op in ("close", "save_close"):
            part = session.Parts.Work
            part.Close(
                nx.BasePart.CloseWholeTree.FalseValue,
                nx.BasePart.CloseModified.UseResponses,
                None,
            )
            if any(obj.Tag == tag[0] for obj in session.Parts):
                raise RuntimeError("test part still open")
        elif op == "new":
            dest.parent.mkdir(mode=0o700, exist_ok=True)
            session.Parts.NewDisplay(str(dest), nx.Part.Units.Millimeters)
        elif op == "open":
            _, status = session.Parts.OpenBaseDisplay(str(dest))
            try:
                if status.NumberUnloadedParts:
                    raise RuntimeError("part load incomplete")
            finally:
                status.Dispose()
    return True


def main(preview=None):
    import NXOpen
    import NXOpen.Features
    import NXOpen.GeometricUtilities
    import NXOpen.UF

    session = NXOpen.Session.GetSession()

    def approve(job):
        if job["op"] == "engineering":
            heading = f"{session.Parts.Work.Leaf}: {job['kind']}"
            details = [f"{k}: {v}" for k, v in job["params"].items()]
            if job["kind"] == "delete_body":
                details.insert(0, "Removes the selected solid and its single independent owning feature.")
            if job["kind"] in ("delete_body", "delete_face"):
                details.insert(
                    0,
                    "DELETE selected geometry. Verify tags on a test copy before continuing.",
                )
        elif job["op"] == "production":
            m = load_component(production=True)
            k = job["kind"]
            heading = f"{session.Parts.Work.Leaf}: {k} (mm)"
            details = []
            if k in m.NOTES:
                from NXOpen import Annotations
                if not Annotations:
                    raise RuntimeError("NX annotation module unavailable")
            if k in m.FORMATS:
                details = [
                    str(m.export_path(job["params"]["filename"], k)),
                    job["params"].get("sheet", "All work-part solids"),
                ]
            elif k == "delete_note":
                details = [
                    "DELETE plain note tag " + job["params"]["id"],
                    job["params"]["text"],
                ]
            elif k in m.NOTES:
                details = ["Plain text only", str(job["params"])]
            else:
                for index, item in enumerate(m.steps(job), 1):
                    details.append(f"{index}. {item['op']}")
                    for key, value in item["params"].items():
                        if key == "segments":
                            details.extend(str(row) for row in value)
                        else:
                            details.append(f"{key}: {value}")
        elif job["op"] == "workshop":
            heading = f"{session.Parts.Work.Leaf}: {job['kind']} (mm)"
            details = [
                f"{key}: {val}"
                for key, val in job["params"].items()
                if key != "profiles"
            ]
            details += [str(row) for row in job["params"].get("profiles", [])]
            if job["kind"] == "dimensions":
                details.insert(0, "Update cylinder dimensions in mm: d = diameter, h = height.")
            if job["kind"] in ("import_step", "import_bound", "export_step"):
                details.append(
                    str(load_component(workshop=True).step_path(job["params"]["path"]))
                )
            if job["kind"] in ("dimension", "sheet", "radial", "refresh", "project"):
                from NXOpen import Annotations, Drawings

                if not Annotations or not Drawings:
                    raise RuntimeError("NX drafting module unavailable")
        elif job["op"] == "solid":
            heading = f"{session.Parts.Work.Leaf}: {job['kind']} (mm)"
            details = [f"{name}: {value}" for name, value in job["params"].items()]
            if job["kind"] == "boolean":
                details.append("The tool body will be consumed.")
            elif job["kind"] == "unite_many":
                details.append("All listed tool bodies will be consumed in a single union.")
            elif job["kind"] == "hole":
                details.append("Cut along -Z from upper bounding box minus offset.")
            elif job["kind"] in ("blend", "chamfer"):
                details.append("Zero-based edge indices. Confirm selection.")
        elif job["op"] == "revolve":
            edges, _ = profile(job["lines"], job["circles"])
            origin, vector, expected = revolution(job)
            heading = (
                f"{session.Parts.Work.Leaf}: XY revolve (mm), {job['angle']} degrees"
            )
            details = [
                f"Axis origin {origin}, direction {vector}",
                f"Expected volume {expected:.4f} mm3",
            ] + [f"Line {a} to {b}" for a, b in edges]
        elif job["op"] == "extrude":
            if "arc" in job:
                _, _, _, _, edges, area = arc_profile(job["arc"])
                rings = []
                details = [str(job["arc"])]
            else:
                edges, rings = profile(job["lines"], job["circles"])
                area = profile_area(edges, rings)
                details = []
            details.append("Expected volume %.5f mm3" % (area * job["distance"]))
            details += [f"Line {a} to {b}" for a, b in edges]
            details += [f"Circle {c} diameter {r * 2}" for c, r in rings]
            heading = "{}: XY profile (mm), offset {}, distance {} along {}Z".format(
                session.Parts.Work.Leaf,
                job["offset"],
                job["distance"],
                "-" if job["reverse"] else "+",
            )
        else:
            heading = job["op"].upper() + " " + str(part_path(job["path"]))
            details = [
                "Save this test file, then close it? A failed close will not undo the save."
                if job["op"] == "save_close"
                else "Save changes to this file?"
                if job["op"] == "save"
                else "Close this saved test part without saving?"
                if job["op"] == "close"
                else "Use this test part?"
            ]
        if preview is not None:
            details.insert(
                0,
                "Preview: 20s undo window after execution. Without confirmed undo, changes remain.",
            )
        for i in range(0, len(details), 8):
            question = (
                "Continue review?" if i + 8 < len(details) else "Execute this task?"
            )
            message = "\n".join([heading] + details[i : i + 8] + [question])
            if (
                NXOpen.UI.GetUI().NXMessageBox.Show(
                    "NXAK V2 test", NXOpen.NXMessageBox.DialogType.Question, message
                )
                != 1
            ):
                return False
        return True

    run(NXOpen, session, approve, preview)


if __name__ == "__main__":
    main()
