# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Exact ruled sheet between two bounded clamped NURBS rails, in mm.

patch({"curves": [{"degree": 1, "poles": [[0,0,0],[10,0,0]]},
                  {"degree": 1, "poles": [[0,0,5],[10,3,5]]}]})
returns parameters for surface_patch. Both rails run along normalized U;
V=0 and V=1 select the first and second rail. Positive rational weights
keep the rulings straight, but V need not represent distance fraction.
Set reverse_second explicitly for opposite orientations. No degree
elevation, closed rails or associative NX Through Curves feature. The
regularity check samples U; it cannot rule out all self-intersections.
"""
from bisect import bisect_right
from collections import Counter
from decimal import Decimal

import continuity776 as geom
import surface776 as surface
from trim776 import _insert


def _rail(curve, reverse):
    if (type(curve) is not dict or not {"degree", "poles"} <= curve.keys()
            or curve.keys() - {"degree", "poles", "weights", "knots"}):
        raise ValueError("expected degree, poles and optional weights and knots")
    poles = curve["poles"]
    if type(poles) is not list or not 2 <= len(poles) <= 12:
        raise ValueError("expected 2..12 rail poles")
    n = len(poles)
    points = [surface._point(x) for x in poles]
    weights = curve.get("weights", [1.] * n)
    if type(weights) is not list or len(weights) != n:
        raise ValueError("one positive weight per rail pole required")
    weights = [surface._value(w, .01, 100.) for w in weights]
    args = {"degree_u": curve["degree"]}
    if "knots" in curve:
        args["knots_u"] = curve["knots"]
    degree, knots = surface._direction(args, "u", n)
    if any(surface._distance(a, b) < .001 for a, b in zip(points, points[1:])):
        raise ValueError("adjacent rail poles must differ")
    row = [[x*w, y*w, z*w, w] for (x, y, z), w in zip(points, weights)]
    if reverse:
        # Avoid spuriously distinct decimal knots such as 0.3 vs 1-0.7.
        knots = [float(Decimal(1) - Decimal(str(t))) for t in reversed(knots)]
        row.reverse()
    return degree, knots, row


def _at(rail, u):
    """Evaluate the original homogeneous curve by de Boor without refinement."""
    degree, knots, row = rail
    span = min(bisect_right(knots, u)-1, len(row)-1)
    work = row[span-degree:span+1]
    for level in range(1, degree+1):
        for j in range(degree, level-1, -1):
            i = span-degree+j
            t = (u-knots[i]) / (knots[i+degree-level+1]-knots[i])
            work[j] = [(1.-t)*a+t*b for a, b in zip(work[j-1], work[j])]
    return work[-1]


def _check_ruling(p, u, left):
    # In distance-fraction coordinates the transverse tangent is a
    # linear blend of the two boundary tangents. Check its cross product
    # with the ruling at the actual minimum, not just at V=0.5.
    a, b = [geom._jet(p, u, v, left, False) for v in (0., 1.)]
    line = geom._sub(b["point"], a["point"])
    if geom._norm(line) < .001:
        raise ValueError("collapsed ruling")
    first, last = [geom._cross(end["du"], line) for end in (a, b)]
    delta = geom._sub(last, first)
    scale = geom._dot(delta, delta)
    t = max(0., min(1., -geom._dot(first, delta)/scale)) if scale else 0.
    cross = geom._sub(first, geom._mul(-t, delta))
    if geom._norm(cross) <= max(1.e-9, max(geom._norm(first), geom._norm(last))*1.e-9):
        raise ValueError("singular ruling; check rail orientation")


def _verify(rails, p):
    for u in surface._samples(p["knots_u"], p["degree_u"]):
        a, b = [_at(rail, u) for rail in rails]
        for v in (0., .25, .5, .75, 1.):
            h = [(1.-v)*x+v*y for x, y in zip(a, b)]
            ref = [x/h[3] for x in h[:3]]
            if surface._distance(ref, surface._evaluate(p, u, v)) > 1.e-7:
                raise ValueError("ruled patch departed from input rails")
        _check_ruling(p, u, False)
        if 0. < u < 1. and u in p["knots_u"]:
            _check_ruling(p, u, True)


def _roundoff(value, lo, hi):
    # Homogeneous convex combinations stay in bounds mathematically.
    # Only repair last-bit spill at existing limits, never invalid input.
    if lo-1.e-10 <= value < lo:
        return lo
    if hi < value <= hi+1.e-10:
        return hi
    return value


def patch(spec):
    """Refine the two homogeneous rows to the maximum knot multiplicities."""
    if (type(spec) is not dict or spec.keys()-{"curves", "reverse_second"}
            or type(spec.get("curves")) is not list or len(spec["curves"]) != 2
            or type(spec.get("reverse_second", False)) is not bool):
        raise ValueError("expected exactly two curves and optional reverse_second")
    a, b = spec["curves"]
    rails = [_rail(a, False), _rail(b, spec.get("reverse_second", False))]
    degree = rails[0][0]
    if rails[1][0] != degree:
        raise ValueError("both rails must have equal degree")
    ends = [[x/pt[3] for x in pt[:3]] for _, _, row in rails for pt in (row[0], row[-1])]
    for i, end in enumerate(ends):
        if any(surface._distance(end, other) < .001 for other in ends[:i]):
            raise ValueError("expected four distinct endpoints")
    joint = Counter(rails[0][1]) | Counter(rails[1][1])
    common = sorted(joint.elements())
    count = len(common)-degree-1
    if count > 12:
        raise ValueError("common refinement exceeds 12 poles per rail")
    surface._direction(dict(degree_u=degree, knots_u=common), "u", count)
    poles, weights = [], []
    for _, knots, row in rails:
        for t in sorted((joint-Counter(knots)).elements()):
            row, knots = _insert(row, knots, degree, t)
        if knots != common:
            raise ValueError("inconsistent knot refinement")
        poles.append([[_roundoff(x/pt[3], -10000., 10000.) for x in pt[:3]] for pt in row])
        weights.append([_roundoff(pt[3], .01, 100.) for pt in row])
    p = surface.validate(dict(poles=poles, weights=weights, knots_u=common,
                              degree_u=degree, degree_v=1))
    _verify(rails, p)
    return p
