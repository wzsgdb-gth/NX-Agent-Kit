# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline proposal for isolated, fully contained through-bores only.

Checks the before/after cutting volumes, not the resulting NX topology. Source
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


def _check(compound):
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
    if volume <= 0 or not math.isclose(volume, compound["expected_mm3"],
                                       rel_tol=1e-12, abs_tol=1e-7):
        raise ValueError("inconsistent independent volume")


def _proposal(doc):
    drawing._bounded(doc, [24000])
    # Round trip also separates any aliased input lists before editing.
    candidate = json.loads(json.dumps(doc, allow_nan=False))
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
    return dict(candidate_document=candidate, changes=changes, submitted=False, requires_review=True)


def suggest(doc):
    """Return a detached proposal, or None if any part is unsafe or unresolved."""
    try:
        return _proposal(doc)
    except (ValueError, TypeError, LookupError, ArithmeticError, AttributeError):
        return None
