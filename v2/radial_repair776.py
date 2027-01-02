# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline proposal for isolated, fully contained through-bores only.

Checks clearances, candidate volume and drawing chords before NX execution. Source
dimensions, drawing sections and expected volume are never regenerated.
"""
import json
import math
from fractions import Fraction

import compound_drawing776 as drawing


def _span(step):
    z = Fraction(str(step.get("origin", [0, 0, 0])[2]))
    height = Fraction(str(step["h"]))
    dx, dy, dz = step.get("dir", [0, 0, 1])
    if dx or dy or not dz or height <= 0:
        raise ValueError("vertical stock and cuts required")
    return (z, z+height) if dz > 0 else (z-height, z)


def _dist(a, b):
    return math.hypot(a[0]-b[0], a[1]-b[1])


def _check(compound, *, check_volume=True):
    stock, *cuts = compound["steps"]
    lo, hi = _span(stock)
    x0, y0, _ = stock.get("origin", [0, 0, 0])
    if stock["op"] == "box":
        area = stock["l"]*stock["w"]
    elif stock["op"] == "cylinder":
        area = math.pi*(stock["d"]/2)**2
    else:
        raise ValueError("unsupported stock")
    holes = []
    for cut in cuts:
        if cut["op"] != "cylinder" or cut.get("mode") != "subtract":
            raise ValueError("linked or unsupported operation")
        start, end = _span(cut)
        if start > lo or end < hi:
            raise ValueError("incomplete through cut")
        x, y, _ = cut["origin"]
        radius = cut["d"]/2
        if stock["op"] == "box":
            room = min(x-x0, y-y0, x0+stock["l"]-x, y0+stock["w"]-y)
        else:
            room = stock["d"]/2-math.hypot(x-x0, y-y0)
        # Require positive machining clearance even from ungrouped holes.
        if (room-radius <= .010000001 or
                any(_dist((x, y), pt)-radius-r <= .010000001 for pt, r in holes)):
            raise ValueError("insufficient ligament")
        holes.append(((x, y), radius))
    remaining = math.fsum([area]+[-math.pi*r*r for _, r in holes])
    volume = remaining*stock["h"]
    if volume <= 0 or (check_volume and not math.isclose(
            volume, compound["expected_mm3"], rel_tol=1e-12, abs_tol=1e-7)):
        raise ValueError("inconsistent independent volume")


def _diameters(candidate):
    plan = candidate["compound"]
    steps = plan["steps"]
    if type(steps) is not list or not 2 <= len(steps) <= 128:
        return None
    changes = []
    for dim in candidate["drawing"]["dimensions"]:
        target = dim["value"]
        if dim["estimated"] is not False or type(target) not in (int, float):
            return None
        for ref in dim["refs"]:
            before = drawing._resolve(steps, ref)
            if before == target:
                continue
            if (len(ref) != 2 or ref[0] <= 1 or ref[1] != "d"
                    or steps[ref[0]-1]["op"] != "cylinder"
                    or target <= 0 or before <= 0 or abs(before-target) > min(2.,target*.1)):
                return None
            changes.append(dict(id=dim["id"], index=ref[0], field="d", before=before,
                                after=target, distance_mm=abs(before-target)))
    if not changes:
        return None
    # The old volume need not agree, but both layouts must be machinable.
    _check(plan, check_volume=False)
    for change in changes:
        steps[change["index"]-1]["d"] = change["after"]
    drawing.compile_review(candidate)
    _check(plan)
    _check_sections(candidate)
    return dict(candidate_document=candidate, changes=changes, submitted=False, requires_review=True)


def _proposal(doc):
    drawing._bounded(doc, [24000])
    # Round trip also separates any aliased input lists before editing.
    candidate = json.loads(json.dumps(doc, allow_nan=False))
    diameter_fix = _diameters(candidate)
    if diameter_fix:
        return diameter_fix
    plan = candidate["compound"]
    steps = plan["steps"]
    groups = candidate["drawing"]["radial_groups"]
    if type(groups) is not list or not 1 <= len(groups) <= 16:
        return None
    # Original geometry and dimensions must pass independently of the PCD errors.
    baseline = dict(candidate, drawing={k: v for k, v in candidate["drawing"].items()
                                       if k != "radial_groups"})
    drawing.compile_review(baseline)
    _check(plan)
    changes = []
    for group in groups:
        if group["kind"] != "bore" or group["estimated"] is not False:
            return None
        members = group["members"]
        if type(members) is not list or not 2 <= len(members) <= 64:
            return None
        cx, cy = group["center"]
        radius = group["diameter"]/2
        tol = group["tolerance_mm"]
        for position, index in enumerate(members):
            if type(index) is not int or not 2 <= index <= len(steps):
                return None
            origin = steps[index-1]["origin"]
            angle = math.radians(group["phase_deg"]+position*360/len(members))
            target = [cx+radius*math.cos(angle), cy+radius*math.sin(angle)]
            distance = _dist(origin, target)
            if distance <= tol+1e-10:
                continue
            if (distance > min(2., radius*.1)
                    or distance >= radius*math.sin(math.pi/len(members))):
                return None
            before = origin[:2]
            # Preserve coordinates already exact up to trigonometric roundoff.
            for axis in (0, 1):
                if abs(target[axis]-origin[axis]) > 1e-10:
                    origin[axis] = target[axis]
            changes.append(dict(id=group["id"], index=index, before=before,
                                after=origin[:2], distance_mm=_dist(before, origin)))
    if not changes:
        return None
    # Rechecking the unchanged dimensions also rejects moving a referenced X/Y.
    drawing.compile_review(candidate)
    _check(plan)
    _check_sections(candidate)
    return dict(candidate_document=candidate, changes=changes, submitted=False, requires_review=True)


def suggest(doc):
    """Return a detached proposal, or None if any part is unsafe or unresolved."""
    try:
        return _proposal(doc)
    except (ValueError, TypeError, LookupError, ArithmeticError, AttributeError):
        return None


def _check_sections(candidate):
    """Reject proposals contradicting any signed drawing chord, after _check.

    Intersect an infinite normalized line with the stock and subtract the
    full-height holes. No UF measurement or independent image reading is implied.
    """
    from decimal import Decimal, localcontext
    import section_matrix776 as matrix
    import section_probe776 as probe

    def dec(v):
        return Decimal(str(v))

    stock, *cuts = candidate["compound"]["steps"]
    sections = candidate["section_matrix"]
    matrix.validate_expectations(sections)
    eps = dec(probe._TOL)
    infinity = Decimal("Infinity")

    def slab(x, dx, low, high):
        if not dx:
            if min(abs(x-low), abs(x-high)) <= eps:
                raise ValueError("ambiguous section on planar boundary")
            return (-infinity, infinity) if low < x < high else None
        return sorted(((low-x)/dx, (high-x)/dx))

    def circle(step, point, axis):
        x, y = (p-dec(c) for p, c in zip(point[:2], step.get("origin", [0, 0, 0])))
        u, v = axis[:2]
        r = dec(step["d"])/2
        speed2 = u*u+v*v
        if not speed2:
            distance = (x*x+y*y).sqrt()
            if abs(distance-r) <= eps:
                raise ValueError("ambiguous axial section")
            return (-infinity, infinity) if distance < r else None
        distance = abs(x*v-y*u)/speed2.sqrt()
        if abs(distance-r) <= eps:
            raise ValueError("ambiguous tangent section")
        if distance > r:
            return None
        center = -(x*u+y*v)/speed2
        half = ((r-distance)*(r+distance)/speed2).sqrt()
        return center-half, center+half

    def material(point, axis):
        z0, z1 = _span(stock)
        z = slab(point[2], axis[2], dec(z0.numerator)/z0.denominator,
                 dec(z1.numerator)/z1.denominator)
        if z is None:
            return []
        bounds = [z]
        if stock["op"] == "box":
            origin = stock.get("origin", [0, 0, 0])
            for i, field in enumerate(("l", "w")):
                lo = dec(origin[i])
                bounds.append(slab(point[i], axis[i], lo, lo+dec(stock[field])))
        elif stock["op"] == "cylinder":
            bounds.append(circle(stock, point, axis))
        else:
            raise ValueError("unsupported stock")
        if None in bounds:
            return []
        lo = max(b[0] for b in bounds)
        hi = min(b[1] for b in bounds)
        if hi < lo-2*eps:
            return []
        if hi-lo <= 2*eps:
            raise ValueError("ambiguous stock chord")
        voids = []
        for cut in cuts:
            span = circle(cut, point, axis)
            if span is None:
                continue
            a, b = span
            if b < lo-2*eps or a > hi+2*eps:
                continue
            if min(abs(t-end) for t in span for end in (lo, hi)) <= 2*eps:
                raise ValueError("ambiguous section at bore rim")
            voids.append((max(lo, a), min(hi, b)))
        spans = []
        for a, b in sorted(voids):
            if b-a <= 2*eps or a < lo:
                raise ValueError("ambiguous cut chord")
            if a > lo:
                spans.append((lo, a))
            lo = b
        if hi > lo:
            spans.append((lo, hi))
        if any(b-a <= 2*eps for a, b in spans):
            raise ValueError("unresolved material interval")
        return spans

    with localcontext() as ctx:
        ctx.prec = 50
        for section in sections:
            frame = probe.validate(section["spec"])
            axis = list(map(dec, frame["axis"]))
            if (section["image_sha256"] != candidate["image_sha256"]
                    or not any(row["intervals"] for row in section["rows"])):
                raise ValueError("unbound section or missing material evidence")
            for row in section["rows"]:
                point = [dec(x)+dec(row["offset"])*dec(u)
                         for x, u in zip(frame["origin"], frame["up"])]
                actual = material(point, axis)
                expected = row["intervals"]
                tol = dec(row.get("tolerance_mm", section["tolerance_mm"]))
                if (row["estimated"] or len(actual) != len(expected)
                        or any(abs(t-dec(e)) > tol for span, nominal in zip(actual, expected)
                               for t, e in zip(span, nominal))):
                    raise ValueError("candidate conflicts with section " + row["evidence_id"])


def suggest_rebuild(model, reports):
    """Infer a single vertical bore centre from two independent chord families.

    The caller has bound the reports to the reopened part. Only the drawing
    chords supply the new position. UF measurements must explain the old plan.
    """
    import section_compare776 as comparison
    import section_probe776 as probe

    try:
        drawing.compile_review(model)
        source = model["drawing"]
        plan = model["compound"]
        if ("radial_groups" in source or "levels" in source or len(plan["steps"]) != 2
                or type(reports) is not list or len(reports) != len(model["section_matrix"])
                or not any([2, "d"] in dim["refs"] for dim in source["dimensions"])):
            return None
        _check(plan)
        candidate = json.loads(json.dumps(model, allow_nan=False))
        measured = json.loads(json.dumps(model, allow_nan=False))
        hole = candidate["compound"]["steps"][1]
        before = hole["origin"][:2]
        mismatch = False
        basis = None
        chords = [[], []]
        for section, report in zip(measured["section_matrix"], reports):
            spec = section["spec"]
            check = comparison.compare(spec, report, section)
            if check["uncertain"] or report["uncertain"]:
                return None
            mismatch |= check["status"] == "mismatch"
            frame = probe.validate(spec)
            axis = frame["axis"]
            for row, hit in zip(section["rows"], report["rows"]):
                nominal = row["intervals"]
                tol = row.get("tolerance_mm", section["tolerance_mm"])
                # Check the old geometry at the probe tolerance, never at a
                # potentially much wider drawing tolerance.
                row.update(intervals=hit["intervals"], tolerance_mm=probe._TOL)
                if axis[2] or len(nominal) != 2 or len(hit["intervals"]) != 2:
                    continue
                a, b = nominal[0][1], nominal[1][0]
                if b-a <= 2*tol:
                    continue
                if basis is None:
                    basis = [(axis[0], axis[1]), (-axis[1], axis[0])]
                # Parallel or reversed rays share a family. Never count the
                # same XY line twice merely because the depth changed.
                for j, (u, v) in enumerate(basis):
                    if abs(axis[0]*v-axis[1]*u) > 1e-12:
                        continue
                    x, y = [math.fsum((o, row["offset"]*up, (a+b)*.5*d))
                            for o, up, d in zip(frame["origin"][:2], frame["up"], axis)]
                    chords[j].append((u*x+v*y, -v*x+u*y, tol))
                    break
            section["tolerance_mm"] = probe._TOL
        if not mismatch:
            return None
        _check_sections(measured)
        coordinates = []
        for family in chords:
            if not any(abs(y-z) > t+s+2*probe._TOL for _, y, t in family for _, z, s in family):
                return None
            projected = math.fsum(x for x, _, _ in family)/len(family)
            if any(abs(x-projected) > t for x, _, t in family):
                return None
            coordinates.append(projected)
        for k in range(2):
            x = math.fsum(val*vec[k] for val, vec in zip(coordinates, basis))
            if abs(x-before[k]) > 1e-10:
                hole["origin"][k] = x
        after = hole["origin"][:2]
        distance = _dist(before, after)
        if not 0 < distance <= min(2., hole["d"]*.1):
            return None
        drawing.compile_review(candidate)
        _check(candidate["compound"])
        _check_sections(candidate)
        change = dict(id="section_chords", index=2, before=before,
                      after=after, distance_mm=distance)
        return dict(candidate_document=candidate, changes=[change],
                    submitted=False, requires_review=True)
    except (ValueError, TypeError, LookupError, ArithmeticError, AttributeError):
        return None
