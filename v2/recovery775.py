# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Data-only alternative cutter placement for a confirmed failed compound job."""
from fractions import Fraction
import json
import math
import re

import background_shapes as shapes


def _stock(step):
    if step["op"] == "box":
        origin = step.get("origin", [0, 0, 0])
        for k, size in enumerate(("l", "w", "h")):
            lo = Fraction(origin[k])
            yield k, lo, lo + Fraction(step[size])
    elif step["op"] == "extrude" and not step.get("reverse") and not step.get("offset"):
        yield 2, Fraction(0), Fraction(step["distance"])


def _inside_sides(stock, tool, k, lo, hi):
    """Prove the entire bore clears the stock sides, including inclined cuts.

    At each slab plane the cylinder section is an ellipse. Its center moves
    linearly, so checking both ends suffices for each inward half-plane.
    For a simple polygon the intersection of those half-planes is inside
    the profile, even for concave outlines (a conservative restriction).
    """
    i, j = [a for a in range(3) if a != k]
    if stock["op"] == "box":
        (_, x0, x1), (_, y0, y1) = [row for row in _stock(stock) if row[0] != k]
        points = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
    elif stock["op"] == "extrude" and k == 2 and not stock.get("holes"):
        points = [(Fraction(x), Fraction(y)) for x, y in stock["vertices"]]
    else:
        return False
    edges = list(zip(points, points[1:] + points[:1]))
    area2 = sum(x*b - y*a for (x, y), (a, b) in edges)
    if not area2:
        return False
    sign = 1 if area2 > 0 else -1
    v = list(map(Fraction, tool.get("dir", [0, 0, 1])))
    origin = list(map(Fraction, tool.get("origin", [0, 0, 0])))
    sx, sy = v[i]/v[k], v[j]/v[k]
    # Inflate the cutter by 1 micron to exclude near-tangent placements.
    radius = Fraction(tool["d"])/2 + Fraction(1, 1000)
    for (x, y), (a, b) in edges:
        nx, ny = sign*(y-b), sign*(a-x)
        slope = nx*sx + ny*sy
        # Projecting a perpendicular disk along v lifts the side normal
        # to (nx, ny, -slope), already orthogonal to the cylinder axis.
        extent2 = radius**2 * (nx**2 + ny**2 + slope**2)
        gap = nx*(origin[i]-x) + ny*(origin[j]-y)
        nearest = min(gap + slope*(z-origin[k]) for z in (lo, hi))
        if nearest <= 0 or nearest**2 <= extent2:
            return False
    return True


def _certificate(stock, tool):
    """Both original end disks must clear opposite stock planes.

    A pure subtraction chain stays inside the stock slab. Extruding either
    end disk further out therefore cannot intersect the current solid.
    """
    unit = shapes.ops.axis(tool.get("dir", [0, 0, 1]))
    origin = tool.get("origin", [0, 0, 0])
    for k, lo, hi in _stock(stock):
        cosine = abs(unit[k])
        if cosine < .1:
            continue
        start = Fraction(origin[k])
        near, far = (lo-start, hi-start) if unit[k] > 0 else (start-hi, start-lo)
        transverse = math.hypot(*(v for j, v in enumerate(unit) if j != k))
        rim = tool["d"] * .5 * transverse
        if transverse == 0:
            # Include exact cap/face coincidence but never round up a blind cut.
            gaps = [near, Fraction(tool["h"]) - far]
            if min(gaps) < 0:
                continue
        else:
            gaps = [float(near)-rim, cosine*tool["h"]-float(far)-rim]
            if min(gaps) < 1e-6:
                continue
        if min(gaps) > .5:
            continue  # Already padded. Do not propose a series of extensions.
        if not _inside_sides(stock, tool, k, lo, hi):
            continue
        return dict(axis="XYZ"[k], slab_mm=[float(lo), float(hi)],
                    cap_radius_projection_mm=rim, clearances_mm=list(map(float, gaps)),
                    unit_vector=unit, extension_each_end_mm=1.0/cosine)


def _suggest(request, status):
    if (status["state"] != "failed" or status["stage"] != "runner"
            or status.get("diagnostic", "runner_failed") != "runner_failed"
            or status["artifact_exists"] is not False
            or status.get("retry_allowed", False) is not False
            or any(k in status for k in ("artifact_sha256", "artifact_integrity", "receipt"))
            or not re.fullmatch("[0-9a-f]{32}", status["task_id"])
            or request["shape"] != "compound"):
        return None
    digest = shapes.digest(request)
    if digest != status["request_digest"]:
        return None
    # Break aliases even when a caller constructed the request in memory.
    fixed = json.loads(json.dumps(request, allow_nan=False))
    steps = fixed["params"]["steps"]
    n = status["failed_operation"]
    if type(n) is not int or not 2 <= n <= len(steps) <= 32:
        return None
    if any(s.get("mode") != "subtract" or s["op"] not in ("box", "sphere", "cylinder", "cone")
           for s in steps[1:]):
        return None
    # Earlier cuts can have removed the material or introduced tangent
    # walls. Only the first cut has a proven intact stock cross section.
    if n != 2:
        return None
    tool = steps[n-1]
    if tool["op"] != "cylinder":
        return None
    plan, _, expected = shapes.recipe(fixed)
    if expected >= plan["steps"][0]["volume"]:
        return None
    proof = _certificate(steps[0], tool)
    if not proof:
        return None
    pad = proof["extension_each_end_mm"]
    xyz = tool.get("origin", [0, 0, 0])
    new = [x-pad*u for x, u in zip(xyz, proof["unit_vector"])]
    changes = [dict(step=n, field="origin", before=xyz, after=new),
               dict(step=n, field="h", before=tool["h"], after=tool["h"]+2*pad)]
    tool.update(origin=new, h=tool["h"]+2*pad)
    shapes.recipe(fixed)
    return dict(task_id=status["task_id"], failed_operation=n, source_digest=digest,
                candidate_request=fixed, candidate_digest=shapes.digest(fixed),
                scope="extend_through_cutter_outside_stock", proof=proof, changes=changes,
                requires_review=True, submitted=False, retry_allowed=False, nx_executed=False)


def suggest(request, status):
    """Caller checks the job folder and binds artifact_exists and request_digest."""
    try:
        return _suggest(request, status)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, ArithmeticError, RecursionError):
        return None
