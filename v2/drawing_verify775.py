# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compare validated drawing dimensions with untrusted, reopened metric readings.

Checks extents, volume and complete cylindrical wall spans. Never certifies the
image interpretation, a thread, surface finish or the entire boundary topology.
"""
import math

import conflicts771
import holes771
import operations771
from drawing_background775 import _round_end
from outline776 import describe

_AXES = "XYZ"
_EPS = 1e-9


def _number(n):
    return type(n) in (int, float) and -1e17 <= n <= 1e17


def _vector(x, length):
    return type(x) in (list, tuple) and len(x) == length and all(map(_number, x))


def _cap(op):
    """Use the same exact semicircle decomposition in all four orientations."""
    if op[2] != "poly" or not any(len(p) == 4 for p in op[6]):
        return None
    try:
        (stem, _), (disk, _) = _round_end(op)
    except ValueError:
        return None
    return stem[2], disk[2]


def _bounds(op):
    cap = _cap(op)
    if not cap:
        if op[2] == "poly" and any(len(v) == 4 for v in op[6]):
            try:
                a, b, c, d = describe(op[6])["bounds"]
            except ValueError:
                return conflicts771._bounds(op)
            spans = [(a,c),(b,d)]
            spans.insert(_AXES.index(op[3]), op[4:6])
            return spans
        return conflicts771._bounds(op)
    (a, b, c, d), (x, y, radius) = cap
    spans = [(min(a, x-radius), max(c, x+radius)), (min(b, y-radius), max(d, y+radius))]
    spans.insert(_AXES.index(op[3]), op[4:6])
    return spans


def _overlap(op, axis, u, v, r, box):
    """Classify whether material at the full circumference is affected."""
    (a, b), (c, d) = [pair for j, pair in enumerate(box) if j != axis]
    if math.hypot(max(a-u, u-b, 0), max(c-v, v-d, 0)) > r:
        return False
    if conflicts771._is_box(op):
        if a < u-r and u+r < b and c < v-r and v+r < d:
            return True
    elif op[3] == _AXES[axis]:
        if op[2] == "cyl":
            x, y, radius = op[6:]
            dist = math.hypot(u-x, v-y)
            if dist+r < radius:
                return True
            if dist+radius < r or dist > r+radius:
                return False
        if op[2] == "poly":
            describe(op[6], [[u,v,r]])
            return True
    raise ValueError("intersecting or unsupported wall")


def _walls(steps, boxes, index):
    # Intersect the cutter with stock, preserving gaps (e.g. a pair of ears).
    # A later larger counterbore can shorten an existing wall.
    _, _, _, axis, lo, hi, u, v, radius = steps[index]
    k = _AXES.index(axis)
    points = {lo, hi}
    history = []
    for j, (op, box) in enumerate(zip(steps, boxes)):
        a, b = max(lo, box[k][0]), min(hi, box[k][1])
        if j == index or b <= a or not _overlap(op, k, u, v, radius, box):
            continue
        points.update((a, b))
        history.append((a, b, j < index and op[1] == "add"))
    levels = sorted(points)
    spans = []
    for a, b in zip(levels, levels[1:]):
        if next((solid for x, y, solid in reversed(history) if x <= a and b <= y), False):
            if spans and spans[-1][1] == a:
                spans[-1][1] = b
            else:
                spans.append([a, b])
    return spans


def _valid_wall(row):
    return (type(row) is dict and row.get("axis") in tuple(_AXES)
            and _vector(row.get("center"), 2) and _number(row.get("diameter"))
            and row["diameter"] > 0 and _number(row.get("start"))
            and _number(row.get("end")) and row["start"] < row["end"])


def _match(expected, rows, issues):
    available = set(range(len(rows)))
    matches = []
    for index, axis, (x, y), d, start, end, tol in expected:
        candidates = []
        for j in sorted(available):
            row = rows[j]
            if row["axis"] != axis:
                continue
            u, v = row["center"]
            center = math.hypot(x-u, y-v)
            diameter = row["diameter"]-d
            a, b = row["start"]-start, row["end"]-end
            delta = dict(center_mm=center, diameter_mm=diameter, start_mm=a, end_mm=b, depth_mm=b-a)
            good = max(center, abs(diameter)) <= tol+_EPS and max(abs(a), abs(b), abs(b-a)) <= .01+_EPS
            candidates.append((not good, sum(map(abs, delta.values())), j, delta))
        if not candidates:
            issues.append(dict(code="missing_wall_or_wrong_axis", index=index, axis=axis, span=[start,end]))
            continue
        failed, _, j, delta = min(candidates)
        if failed:
            issues.append(dict(code="wall_mismatch", index=index, nearest=j, delta=delta))
        else:
            available.remove(j)
            matches.append(dict(index=index, row=j, delta=delta))
    if available:
        issues.append(dict(code="unexpected_walls", rows=sorted(available)))
    return matches


def verify(doc, steps, evidence):
    """Require complete evidence. Step indices are 1-based, reading indices 0-based."""
    issues = []
    report = dict(ok=False, verified=False, issues=issues, scope="bounds_volume_bore_walls",
                  matches=[], image_verified=False)
    if not isinstance(evidence, dict):
        issues.append(dict(code="missing_evidence"))
        return report
    if type(evidence.get("body_count")) is not int or evidence["body_count"] != 1:
        issues.append(dict(code="expected_one_body"))
    drawing = doc["drawing"]
    if drawing["assumptions"] or drawing["unresolved"] or any(
            d["source"] == "estimated" for d in drawing["dimensions"].values()):
        issues.append(dict(code="uncertain_dimensions"))
    boxes = [_bounds(step) for step in steps]
    additions = [box for op, box in zip(steps, boxes) if op[1] == "add"]
    bounds = evidence.get("bounds_mm")
    target = doc["target"]
    if not _vector(bounds, 6):
        issues.append(dict(code="invalid_bounds"))
    else:
        for i, size in enumerate(target["size_mm"]):
            a, b = bounds[i], bounds[i+3]
            low, high = min(s[i][0] for s in additions), max(s[i][1] for s in additions)
            if b <= a or abs(b-a-size) > .01+_EPS:
                issues.append(dict(code="span_mismatch", axis=_AXES[i], delta_mm=b-a-size))
            if not math.isfinite(high-low) or abs(high-low-size) > .01+_EPS:
                issues.append(dict(code="datum_unverified", axis=_AXES[i]))
            elif max(abs(a-low), abs(b-high)) > .01+_EPS:
                issues.append(dict(code="origin_mismatch", axis=_AXES[i], delta_mm=[a-low,b-high]))
    volume = target.get("volume_mm3")
    if volume is None:
        import drawing_background775
        import plan771
        _, summary = plan771.compile_plan(doc)
        candidate = drawing_background775.candidate(doc, steps, summary)
        volume = candidate.get("predicted", {}).get("volume_mm3")
    measured = evidence.get("volume_mm3")
    if not _number(volume) or not _number(measured) or measured <= 0:
        issues.append(dict(code="volume_unverified"))
    elif not math.isclose(measured, volume, rel_tol=1e-5):
        issues.append(dict(code="volume_mismatch", delta_mm3=measured-volume))
    walls = _verify_wall_spans(doc, steps, evidence.get("holes"), boxes)
    issues.extend(walls["issues"])
    report.update(matches=walls["matches"], expected_walls=walls["expected_walls"])
    report["ok"] = report["verified"] = not issues
    return report


def verify_wall_spans(doc, steps, rows):
    """Check all measured wall segments against a validated, expanded drawing.

    Input rows are independent readings, never predictions or per-cut summaries.
    This verdict covers walls only, not the body's volume, origin or topology.
    """
    return _verify_wall_spans(doc, steps, rows, [_bounds(step) for step in steps])


def _verify_wall_spans(doc, steps, rows, boxes):
    issues = []
    report = dict(verified=False, issues=issues, expected_walls=0, matches=[])
    if type(rows) is not list or len(rows) > 512 or not all(_valid_wall(r) for r in rows):
        issues.append(dict(code="invalid_hole_evidence"))
        return report
    resolve = operations771._resolver({k:v["mm"] for k,v in doc["drawing"]["dimensions"].items()})
    expected = []
    groups = doc.get("hole_groups", [])
    for group in groups:
        d = resolve(group["diameter"])
        tol = resolve(group["tolerance_mm"])
        for index, center in zip(group["indices"], group["centers"]):
            try:
                spans = _walls(steps, boxes, index-1)
            except ValueError:
                spans = []
            if not spans:
                issues.append(dict(code="wall_depth_unverified", index=index))
            for a,b in spans:
                expected.append((index, group["axis"], tuple(map(resolve, center)), d, a, b, tol))
    missing = holes771.unchecked_cuts(groups, steps)
    if missing:
        issues.append(dict(code="missing_hole_dimensions", indices=missing))
    report["expected_walls"] = len(expected)
    if len(expected) > 512:
        issues.append(dict(code="wall_budget_exceeded"))
        return report
    report["matches"] = _match(expected, rows, issues)
    for group in groups:
        min_web = resolve(group.get("min_web_mm", 0))
        indices = set(group["indices"])
        group_rows = [m for m in report["matches"] if m["index"] in indices]
        for j, member in enumerate(group_rows):
            r = rows[member["row"]]
            for prior in group_rows[:j]:
                q = rows[prior["row"]]
                if min(r["end"],q["end"]) <= max(r["start"],q["start"])+_EPS:
                    continue
                distance = math.hypot(r["center"][0]-q["center"][0], r["center"][1]-q["center"][1])
                web = distance - (r["diameter"]+q["diameter"])/2
                if web+_EPS < min_web:
                    issues.append(dict(code="web_too_thin", indices=[member["index"], prior["index"]],
                                       web_mm=web, required_mm=min_web))
    report["verified"] = not issues
    return report
