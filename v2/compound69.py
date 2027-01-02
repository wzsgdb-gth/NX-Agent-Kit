"""Bounded single-solid plans for the isolated worker and embedded Python 3.7.

Only the current result is addressable. There are no paths, script hooks,
reference IDs, or user-selected NX objects in a plan. The caller supplies an
independent design volume for the final check, never a substitute for measuring.
"""

import math


def _fields(data, names):
    if set(data) != set(names.split()):
        raise ValueError("unexpected compound step fields")


def _holes(ops, name, p):
    fields = "x y d top depth through"
    if name == "circle":
        p.setdefault("start_deg", 0)
        fields += " count radius start_deg"
    if name == "grid":
        fields += " rows cols pitch_x pitch_y"
    _fields(p, fields)
    x, y = ops.scalar(p["x"]), ops.scalar(p["y"])
    d = ops.scalar(p["d"], 0.02)
    top, depth = ops.scalar(p["top"]), ops.scalar(p["depth"], 0.01)
    ops.scalar(top - depth)
    if type(p["through"]) is not bool:
        raise ValueError("specify through true or false")
    if name == "circle":
        radius = ops.scalar(p["radius"], 0.01)
        count = p["count"]
        angle = ops.scalar(p["start_deg"])
        if type(count) is not int or not 2 <= count <= 32 or abs(angle) > 360:
            raise ValueError("invalid circular array")
        angles = (math.radians(angle + i * 360 / count) for i in range(count))
        centers = [(x + radius * math.cos(a), y + radius * math.sin(a)) for a in angles]
    elif name == "grid":
        rows, cols = p["rows"], p["cols"]
        if (any(type(n) is not int or not 1 <= n <= 32 for n in (rows, cols))
                or not 2 <= rows * cols <= 32):
            raise ValueError("expected grid of 2..32 holes")
        dx, dy = ops.scalar(p["pitch_x"], 0), ops.scalar(p["pitch_y"], 0)
        if (cols == 1) != (dx == 0) or (rows == 1) != (dy == 0):
            raise ValueError("use zero pitch only for singleton axes")
        centers = [(x + i * dx, y + j * dy) for j in range(rows) for i in range(cols)]
    else:
        centers = [(x, y)]
    for index, (u, v) in enumerate(centers):
        if (max(abs(u), abs(v)) + d / 2 > 100000 or
                any(math.hypot(u - a, v - b) <= d + 0.01 for a, b in centers[:index])):
            raise ValueError("hole centers outside limits or too close")
        yield dict(op="hole", params=dict(origin=[u, v, top], dir=[0, 0, -1], h=depth, d=d),
                   through=p["through"])


def _finish(ops, name, p):
    _fields(p, "size edges")
    size, edges = ops.scalar(p["size"], 0.01), p["edges"]
    if not isinstance(edges, list) or not 1 <= len(edges) <= 32:
        raise ValueError("expected 1..32 line edge bounds")
    for i, box in enumerate(edges):
        if not isinstance(box, list) or len(box) != 6:
            raise ValueError("use [x_min,y_min,z_min,x_max,y_max,z_max]")
        spans = [ops.scalar(box[k + 3]) - ops.scalar(box[k]) for k in range(3)]
        if min(spans) < 0 or max(spans) < 0.01 or box in edges[:i]:
            raise ValueError("invalid or duplicate edge bounds")
    return dict(op=name, size=size, edges=edges)


FINAL_OPS = ("native_variable_blend", "native_face_blend", "detailed_thread")
BASE_OPS = ("constrained_profile", "section_loft", "path_sweep", "spring")
NATIVE_OPS = BASE_OPS + ("profile_hole", "symbolic_thread", "native_shell", "face_draft") + FINAL_OPS
PYTHON_OPS = NATIVE_OPS + ("section_prism",)


def _native(op, spec=None):
    if op == "spring":
        import spring776
        return spring776
    if op == "section_loft":
        import loft776
        return loft776
    if op == "path_sweep":
        import path_sweep776
        return path_sweep776
    if op == "constrained_profile":
        import constrained776
        return constrained776
    if op == "profile_hole":
        import profile_ops776
        return profile_ops776
    if op == "symbolic_thread":
        import thread_ops776
        return thread_ops776
    if op == "native_shell":
        import shell_ops776
        return shell_ops776
    if op == "detailed_thread":
        if spec and spec.get("internal") is True:
            import internal_thread776
            return internal_thread776
        import helix_ops776
        return helix_ops776
    if op == "native_face_blend":
        import face_blend776
        return face_blend776
    if op == "native_variable_blend":
        import blend_ops776
        return blend_ops776
    if op == "face_draft":
        import draft_ops776
        return draft_ops776
    raise ValueError("unknown feature")


def compile_plan(ops, profile_recipe, params):
    _fields(params, "expected_mm3 steps")
    steps, expected = params["steps"], params["expected_mm3"]
    limit = 128 if isinstance(steps, list) and any(
        isinstance(s, dict) and s.get("op") in PYTHON_OPS for s in steps) else 32
    if (type(expected) not in (int, float) or not 0 < expected <= 1e17
            or not isinstance(steps, list) or not 1 <= len(steps) <= limit
            or (len(steps) == 1 and (not isinstance(steps[0],dict) or steps[0].get("op") not in BASE_OPS + ("freeform", "section_prism")))):
        raise ValueError("expected a positive design volume and valid step count")
    plan, count = [], 0
    for index, step in enumerate(steps):
        if not isinstance(step, dict):
            raise ValueError("expected a compound step object")
        p = dict(step)
        op = p.pop("op", None)
        if op == "freeform" and not index:
            import freeform775
            _fields(p,"length width heights")
            values = freeform775.validate(p["length"],p["width"],p["heights"])
            volume = freeform775.volume(values)
            if len(steps) == 1 and not _same(volume,expected):
                raise ValueError("freeform design volume mismatch")
            plan.append(dict(op=op,values=values,volume=volume))
        elif op == "arc_extrude":
            mode = p.pop("mode",None) if index else None
            if index and mode not in ops.MODES:
                raise ValueError("expected boolean mode")
            _, _, volume = profile_recipe(op,p)
            plan.append(dict(op=op,params=p,mode=mode,volume=volume))
        elif op in BASE_OPS:
            if index:
                raise ValueError("native base must be first")
            volume = _native(op).volume(p)
            if len(steps) == 1 and not _same(volume, expected):
                raise ValueError("native base volume mismatch")
            plan.append(dict(op=op, params=p, volume=volume))
        elif index and op in NATIVE_OPS:
            if op == "native_shell" and any(row["op"] == op for row in plan):
                raise ValueError("one shell per part")
            if op in FINAL_OPS and index != len(steps)-1:
                raise ValueError("advanced blend or helical cut must be the final operation")
            _native(op, p).validate(p)
            plan.append(dict(op=op, params=p))
        elif op == "section_prism":
            import section776
            mode = p.pop("mode", None) if index else None
            if index and mode not in ops.MODES:
                raise ValueError("expected boolean mode")
            _fields(p, "axis lo hi vertices")
            volume = section776.volume(p)
            if len(steps) == 1 and not _same(volume, expected):
                raise ValueError("section volume mismatch")
            plan.append(dict(op=op, params=p, mode=mode, volume=volume))
        elif op == "prism":
            mode = p.pop("mode",None) if index else None
            if index and mode not in ops.MODES:
                raise ValueError("expected boolean mode")
            _fields(p, "origin u normal vertices distance")
            origin = ops.vector(p["origin"])
            u, n = ops.axis(p["u"]), ops.axis(p["normal"])
            if abs(sum(a*b for a,b in zip(u,n))) > 1e-9:
                raise ValueError("profile basis is not perpendicular")
            v = [n[i-2]*u[i-1]-n[i-1]*u[i-2] for i in range(3)]
            _, _, volume = profile_recipe("extrude", dict(vertices=p["vertices"],distance=p["distance"]))
            points = [[origin[i]+x*u[i]+y*v[i] for i in range(3)] for x,y in p["vertices"]]
            for point in points:
                ops.vector(point)
                ops.vector([x+d*p["distance"] for x,d in zip(point,n)])
            plan.append(dict(op=op,mode=mode,points=points,axis=n,distance=p["distance"],volume=volume))
        elif op in ops.SHAPES:
            mode = None
            if index:
                mode = p.pop("mode", None)
                if mode not in ops.MODES:
                    raise ValueError("expected unite, subtract or intersect")
            p.setdefault("center" if op == "sphere" else "origin", [0, 0, 0])
            if op in ("cylinder", "cone"):
                p.setdefault("dir", [0, 0, 1])
            ops.validate(dict(op="solid", kind=op, params=p, snapshot=None))
            plan.append(dict(op=op, params=p, mode=mode, volume=ops.volume(op, p)))
        elif not index and op in ("extrude", "revolve"):
            job, _, volume = profile_recipe(op, p)
            plan.append(dict(op=op, job=job, volume=volume))
        elif index and op in ("hole", "grid", "circle"):
            cuts = list(_holes(ops, op, p))
            count += len(cuts)
            if count > 32:
                raise ValueError("compound limit of 32 holes")
            plan.extend(cuts)
        elif index and op in ("chamfer", "fillet"):
            plan.append(_finish(ops, op, p))
        else:
            raise ValueError("unsupported compound step or order")
    if limit == 128 and (len(plan) > limit or any(
            row["op"] in ("prism", "arc_extrude", "freeform") for row in plan)):
        raise ValueError("mixed channels or too many expanded steps")
    return dict(op="compound", steps=plan), [], float(expected)


def _same(actual, expected):
    return math.isclose(actual, expected, rel_tol=1e-6, abs_tol=min(.001, abs(expected) * 1e-4))


def _active(nx, session, target, size):
    part = session.Parts.Work
    if (part is None or part.Tag != target or session.Parts.Display.Tag != target
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise RuntimeError("expected same displayed metric part")
    rows = list(part.Bodies)
    if len(rows) != size or any(not body.IsSolidBody for body in rows):
        raise RuntimeError("unexpected body count or non-solid")
    return rows


def _edge_objects(nx, uf, body, boxes):
    # Re-resolve geometric selections on this step's body. Never retain a tag
    # or trust a traversal index from a previous topology.
    lines = [(e, uf.ModlGeneral.AskBoundingBox(e.Tag)) for e in body.GetEdges()
             if e.SolidEdgeType == nx.Edge.EdgeType.Linear]
    selected = []
    for box in boxes:
        matches = [edge for edge, limits in lines if len(limits) == 6
                   and all(abs(a - b) <= .001 for a, b in zip(limits, box))]
        if len(matches) != 1 or any(edge.Tag == matches[0].Tag for edge in selected):
            raise ValueError("missing, reused or ambiguous line edge")
        selected.append(matches[0])
    return selected


def _combine(ops, nx, part, uf, current, step, pair):
    old, = [b for b in pair if b.Tag == current.Tag]
    tool, = [b for b in pair if b.Tag != current.Tag]
    volume = ops.measure(uf, tool)["volume_mm3"]
    expected = ops.volume("cylinder", step["params"]) if step["op"] == "hole" else step["volume"]
    if not _same(volume, expected):
        raise RuntimeError("cutter or operand volume mismatch")
    mode = "subtract" if step["op"] == "hole" else step["mode"]
    ops.combine(nx, part, old, tool, mode)
    return volume


def _verify_change(step, previous, reading, tool):
    before, after = previous["volume_mm3"], reading["volume_mm3"]
    if step["op"] == "symbolic_thread":
        if not _same(before, after):
            raise RuntimeError("symbolic thread changed geometry")
        return
    if step["op"] == "face_draft":
        # A neutral plane through the stock can preserve net volume.
        return
    if step["op"] == "native_face_blend":
        if not (after < before if step["params"]["side"] == "convex" else after > before):
            raise RuntimeError("unexpected face blend material side")
        return
    if step["op"] in ("profile_hole", "native_shell", "native_variable_blend", "detailed_thread"):
        if not after < before:
            raise RuntimeError("native operation did not remove material")
        return
    if math.isclose(before, after, rel_tol=1e-10):
        raise RuntimeError("no measurable change")
    if step["op"] == "hole":
        d, h = step["params"]["d"], step["params"]["h"]
        # A blind hole replaces the top disk with a floor. A through hole
        # removes both disks. Reject partial cuts, voids and wrong end types.
        area = math.pi * d * (h - (d / 2 if step["through"] else 0))
        if (not _same(before - after, tool)
                or not math.isclose(reading["area_mm2"] - previous["area_mm2"], area,
                                    rel_tol=1e-6, abs_tol=1e-6)
                or reading["face_count"] - previous["face_count"] != (1 if step["through"] else 2)):
            raise RuntimeError("incomplete, intersecting or wrong hole")
    elif step["op"] in ("fillet", "chamfer"):
        if reading["face_count"] <= previous["face_count"]:
            raise RuntimeError("missing edge treatment")
    elif step["mode"] == "unite":
        if after < max(before, tool) * (1 - 1e-7) or after > (before + tool) * (1 + 1e-7):
            raise RuntimeError("invalid union")
    elif step["mode"] == "subtract":
        if after >= before or before - after > tool * (1 + 1e-6):
            raise RuntimeError("invalid cut")
    elif after >= before or after > tool * (1 + 1e-6):
        raise RuntimeError("invalid intersection")


def measure_body(ops, uf, body, job):
    if job["steps"][0]["op"] in ("section_loft", "path_sweep", "spring"):
        return ops.measure(uf, body, precision=0.99999999)
    return ops.measure(uf, body)


def execute(ops, journal, nx, session, job, expected, progress=None, guard=None):
    part = session.Parts.Work
    target = part.Tag
    _active(nx, session, target, 0)
    uf = nx.UF.UFSession.GetUFSession()
    for index, step in enumerate(job["steps"]):
        try:
            if guard is not None:
                guard()
            op = step["op"]
            tool = None
            if op in ("extrude", "revolve"):
                journal.check_part(nx, session, step["job"])
                journal.solid(nx, part, step["job"])
            elif op in NATIVE_OPS:
                _native(op, step["params"]).apply(nx, session, step["params"])
            elif op in ("fillet", "chamfer"):
                edges = _edge_objects(nx, uf, current, step["edges"])
                ops.finish_edges(nx, part, edges, "blend" if op == "fillet" else op, step["size"])
            else:
                if op == "section_prism":
                    import section776
                    section776.create(nx, part, step["params"])
                else:
                    ops.create(nx, part, "cylinder" if op == "hole" else op, step["params"])
                if index:
                    if guard is not None:
                        guard()
                    pair = _active(nx, session, target, 2)
                    tool = _combine(ops, nx, part, uf, current, step, pair)
            current, = _active(nx, session, target, 1)
            reading = measure_body(ops, uf, current, job)
            if index:
                _verify_change(step, previous, reading, tool)
            elif not _same(reading["volume_mm3"], step["volume"]):
                raise RuntimeError("invalid base volume")
            previous = reading
            if progress is not None:
                progress(index + 1, op, reading["volume_mm3"])
            if guard is not None:
                guard()
        except Exception as exc:
            error = RuntimeError("compound step %d failed" % (index + 1))
            error.step_index = index + 1
            raise error from exc
    actual = previous["volume_mm3"]
    if not _same(actual, expected):
        error = RuntimeError("design volume mismatch")
        error.step_index = len(job["steps"])
        raise error
    return actual
