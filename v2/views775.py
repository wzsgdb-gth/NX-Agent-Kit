# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compare independent drawing landmarks with orthographic projections of a PRT.

Coordinates are absolute millimetres, in XY (top), XZ (front), YZ (right).
Include hidden linear edge endpoints. Only bores normal to a view form circles.
Multiple wall sections sharing a projection produce a single landmark. This is
not pixel matching, visibility determination, or proof of identical contours.
"""
import math

_SETS = ("points_mm", "circles_mm", "axes_mm", "segments_mm")

_PLANES = {"top": (0, 1, 2), "front": (0, 2, 1), "right": (1, 2, 0)}
_TOL = .01
_EPS = 1e-9
_LIMIT = 256


def _check(condition, reason):
    if not condition:
        raise ValueError(reason)


def _vector(row, n, label):
    _check(type(row) in (list, tuple) and len(row) == n and
           all(type(v) in (float, int) and -1e6 <= v <= 1e6 for v in row), label)
    return list(row)


def _box(row, n):
    box = _vector(row, 2*n, "invalid_bounds")
    _check(all(box[i] < box[i+n] for i in range(n)), "invalid_bounds")
    return box


def _inside(point, bounds, n):
    return all(bounds[i] - _TOL <= point[i] <= bounds[i+n] + _TOL for i in range(n))


def _circle(row, box):
    x, y, d = _vector(row, 3, "invalid_circle")
    _check(d > 0 and _inside([x-d/2, y-d/2], box, 2)
           and _inside([x+d/2, y+d/2], box, 2), "invalid_circle")
    return [x, y, d]


def _project_axis(row, box, projections):
    x, y, z = _vector(row.get("point"), 3, "invalid_axis_point")
    dx, dy, dz = _vector(row.get("direction"), 3, "invalid_direction")
    lo, hi, d = _vector([row.get(k) for k in ("start_z", "end_z", "diameter")], 3,
                        "invalid_axis_extent")
    _check(abs(dz) > 1e-9 and lo < hi and d > 0,
           "invalid_inclined_axis")
    # NX reports the wall bounds. A perpendicular flat bottom extends
    # beyond the centreline intercept by the projected rim radius.
    edge = .5*d*math.hypot(dx,dy)/math.hypot(dx,dy,dz)
    if lo > box[2]+1e-6:
        lo += edge
    if hi < box[5]-1e-6:
        hi -= edge
    _check(lo < hi, "invalid_blind_extent")
    a, b = [(x + dx*(level-z)/dz, y + dy*(level-z)/dz, level) for level in (lo, hi)]
    _check(_inside(a, box, 3) and _inside(b, box, 3), "axis_outside_body")
    if math.dist(a[:2], b[:2]) <= 1e-7:
        view = projections["top"]
        view["circles_mm"].append(_circle([a[0], a[1], d], view["bounds_mm"]))
        return
    for name, (i, j, _) in _PLANES.items():
        projections[name]["axes_mm"].append([a[i], a[j], b[i], b[j], d])


def _line(p):
    a, b = tuple(p[:2]), tuple(p[2:])
    return list(a+b if a < b else b+a)


def _distance(a, b):
    first = math.dist(a[:2], b[:2])
    if len(a) == 2:
        return first
    if len(a) == 3:
        return max(first, abs(a[2]-b[2]))
    forward = max(first, math.dist(a[2:4], b[2:4]))
    if len(a) == 4:
        return min(forward, max(math.dist(a[2:], b[:2]), math.dist(a[:2], b[2:])))
    return max(forward, abs(a[4]-b[4]))


def _project(evidence, views):
    _check(type(evidence) is dict and type(evidence.get("body_count")) is int
           and evidence["body_count"] == 1, "expected_one_body")
    box = _box(evidence.get("bounds_mm"), 3)
    vertices = evidence.get("vertices_mm")
    holes = evidence.get("holes")
    _check(type(vertices) is list and len(vertices) <= 2048, "invalid_vertices")
    _check(type(holes) is list and len(holes) <= 512, "invalid_holes")
    projections = {}
    for name, (i, j, _) in _PLANES.items():
        projections[name] = dict(bounds_mm=[box[i], box[j], box[i+3], box[j+3]],
                                 points_mm=[], circles_mm=[], axes_mm=[])
    for vertex in vertices:
        xyz = _vector(vertex, 3, "invalid_vertex")
        _check(_inside(xyz, box, 3), "vertex_outside_body")
        for name, (i, j, _) in _PLANES.items():
            projections[name]["points_mm"].append([xyz[i], xyz[j]])
    required = [name for name in views if "segments_mm" in views[name]]
    if required:
        edges = evidence.get("edges_mm")
        _check(type(edges) is list and len(edges) <= 2048, "invalid_edges")
        for name in required:
            projections[name]["segments_mm"] = []
        for edge in edges:
            p = _vector(edge, 6, "invalid_edge")
            _check(_inside(p[:3], box, 3) and _inside(p[3:], box, 3), "edge_outside_body")
            for name in required:
                i,j,_ = _PLANES[name]
                line = _line([p[i], p[j], p[i+3], p[j+3]])
                if _distance(line[:2], line[2:]) > 1e-6:
                    projections[name]["segments_mm"].append(line)
    for row in holes:
        if type(row) is dict and "direction" in row:
            _project_axis(row, box, projections)
            continue
        _check(type(row) is dict and row.get("axis") in ("X", "Y", "Z"), "invalid_hole_axis")
        axis = "XYZ".index(row["axis"])
        lo, hi = _vector([row.get("start"), row.get("end")], 2, "invalid_hole_extent")
        _check(box[axis]-_TOL <= lo < hi <= box[axis+3]+_TOL, "invalid_hole_extent")
        view = projections[("right", "front", "top")[axis]]
        center = _vector(row.get("center"), 2, "invalid_hole_center")
        view["circles_mm"].append(_circle(center+[row.get("diameter")], view["bounds_mm"]))
    for view in projections.values():
        for key in _SETS:
            if key not in view:
                continue
            # Collapse floating point noise, not distinct nearby features.
            unique = []
            for item in sorted(view[key]):
                if not any(_distance(item, p) <= 1e-6 for p in unique):
                    unique.append(item)
                    _check(len(unique) <= _LIMIT, "too_many_projected_features")
            view[key] = unique
    return projections


def _reference(view):
    _check(type(view) is dict and set(view) - {"axes_mm", "segments_mm"} == {"bounds_mm", "points_mm", "circles_mm"},
           "expected_bounds_points_circles")
    box = _box(view["bounds_mm"], 2)
    for key in _SETS:
        rows = view.get(key, [])
        _check(type(rows) is list and len(rows) <= _LIMIT, "invalid_reference_list")
        for i, p in enumerate(rows):
            if key == "points_mm":
                _check(_inside(_vector(p, 2, "invalid_point"), box, 2), "point_outside_view")
            elif key == "segments_mm":
                _vector(p, 4, "invalid_segment")
                _check(_inside(p[:2], box, 2) and _inside(p[2:], box, 2)
                       and math.dist(p[:2], p[2:]) > 1e-6, "invalid_segment")
            elif key == "axes_mm":
                _vector(p, 5, "invalid_inclined_axis")
                _check(p[4] > 0 and _inside(p[:2], box, 2) and _inside(p[2:4], box, 2),
                       "invalid_inclined_axis")
            else:
                _circle(p, box)
            _check(not any(_distance(p, q) <= 1e-6 for q in rows[:i]), "duplicate_reference")


def validate(views):
    """Validate declarations without reading any measured model values."""
    _check(type(views) is dict and views.keys() == _PLANES.keys(), "expected_top_front_right")
    ranges = {}
    for name, (i, j, _) in _PLANES.items():
        view = views[name]
        _reference(view)
        bounds = view["bounds_mm"]
        for k, axis in enumerate((i, j)):
            span = (bounds[k], bounds[k+2])
            if axis in ranges:
                _check(max(abs(a-b) for a,b in zip(span, ranges[axis])) <= _TOL+_EPS,
                       "inconsistent_view_bounds")
            ranges[axis] = span
        for u, v, x, y, d in view.get("axes_mm", []):
            _check((u != x or v != y) if name == "top" else y > v, "check_axis_endpoint_order")
    _check(any(view.get(k) for view in views.values() for k in _SETS), "no_reference_landmarks")
    if any(view.get("axes_mm") for view in views.values()):
        _check(all(view.get("axes_mm") for view in views.values()), "missing_axis_projection")
    return True


def _compare_set(ref, actual):
    candidates = [sorted((_distance(a,b), j) for j,b in enumerate(actual)) for a in ref]
    # Find a one-to-one matching even when two tolerances overlap.
    owner = {}

    def assign(i, seen):
        for diff, j in candidates[i]:
            if diff > _TOL + _EPS:
                break
            if j not in seen:
                seen.add(j)
                if j not in owner or assign(owner[j], seen):
                    owner[j] = i
                    return True
        return False

    missing = []
    for i, a in enumerate(ref):
        if not assign(i, set()):
            item = dict(index=i, expected=a)
            if candidates[i]:
                diff, j = candidates[i][0]
                item.update(nearest=actual[j], error_mm=diff)
            missing.append(item)
    extra = [a for j, a in enumerate(actual) if j not in owner]
    return dict(expected=len(ref), measured=len(actual), matched=len(owner),
                max_matched_error_mm=max((_distance(ref[i], actual[j]) for j,i in owner.items()), default=None),
                missing=missing[:16], unexpected=extra[:16])


def compare(views, evidence):
    """Return bounded diagnostics. Never fill absent reference data from the model."""
    issues = []
    per_view = {}
    report = dict(ok=False, verified=False, image_verified=False, tolerance_mm=_TOL,
                  scope="orthographic_bounds_linear_endpoints_bore_circles_inclined_axes",
                  issues=issues, per_view=per_view)
    try:
        validate(views)
        actual = _project(evidence, views)
    except ValueError as exc:
        issues.append(dict(code=str(exc)))
        return report
    for name, measured in actual.items():
        ref = views[name]
        delta = [b-a for a,b in zip(ref["bounds_mm"], measured["bounds_mm"])]
        row = dict(bounds_delta_mm=delta)
        per_view[name] = row
        if max(map(abs, delta)) > _TOL+_EPS:
            issues.append(dict(view=name, code="bounds_mismatch"))
        for key in _SETS:
            if key not in measured:
                continue
            m = row[key] = _compare_set(ref.get(key, []), measured[key])
            if m["missing"] or m["unexpected"]:
                issues.append(dict(view=name, code=key+"_mismatch"))
    report["verified"] = report["ok"] = not issues
    return report
