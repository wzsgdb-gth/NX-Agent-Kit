# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Conservative preflight for sewing four-sided normalized rational sheets.

One connected, orientable shell only. Edges must correspond over their whole
domain in the same or reversed normalized parameter, with a unique pair per
endpoint pair. This excludes partial joins, T-joints and coincident vertices
with ambiguous adjacency. Preflight cannot establish absence of intersections,
sheet validity or the requested volume. Verify the actual sewn solid in NX.
"""
from decimal import Decimal
from math import factorial, fsum

import continuity776 as geom
import surface776 as surface
from trim776 import _clip


def _reverse(knots):
    return [float(Decimal(1)-Decimal(str(x))) for x in reversed(knots)]


def _flip(p):
    return surface.validate(dict(p, poles=[row[::-1] for row in p["poles"]],
                                 weights=[row[::-1] for row in p["weights"]],
                                 knots_u=_reverse(p["knots_u"])))


def _boundaries(p):
    # Positive boundary traversal for the local U x V normal.
    net = [[(x*w, y*w, z*w, w) for (x, y, z), w in zip(row, weights)]
           for row, weights in zip(p["poles"], p["weights"])]
    return [(net[0], p["knots_u"], p["degree_u"]),
            ([row[-1] for row in net], p["knots_v"], p["degree_v"]),
            (net[-1][::-1], _reverse(p["knots_u"]), p["degree_u"]),
            ([row[0] for row in reversed(net)], _reverse(p["knots_v"]), p["degree_v"])]


def _binomial(n, k):
    return factorial(n)//factorial(k)//factorial(n-k)


def _bounded_difference(a, b, tolerance):
    # For homogeneous Beziers X/W and Y/V the difference has controls
    # derived from (XV-YW)/(WV). Its positive weights bound the entire
    # curve by the convex hull, even if degrees and rational weights differ.
    m, n = len(a)-1, len(b)-1
    for k in range(m+n+1):
        terms = [(_binomial(m, i)*_binomial(n, k-i), a[i], b[k-i])
                 for i in range(max(0, k-n), min(k, m)+1)]
        denominator = fsum(c*x[3]*y[3] for c, x, y in terms)
        numerator = [fsum(c*(x[d]*y[3]-x[3]*y[d]) for c, x, y in terms) for d in range(3)]
        if denominator <= 0 or geom._norm(numerator) > tolerance*denominator:
            raise ValueError("unconfirmed full edge within sewing tolerance")


def _match(first, second, same, tolerance):
    a, ka, m = first
    b, kb, n = second
    if not same:
        b, kb = b[::-1], _reverse(kb)
    # Split at every break from either side. Reject numerically ambiguous
    # refinements rather than silently coalescing distinct breakpoints.
    knots = sorted(set(ka+kb))
    for lo, hi in zip(knots, knots[1:]):
        if hi-lo < 1.e-12:
            raise ValueError("ambiguous common edge knots")
        x, _ = _clip(a, ka, m, [lo, hi])
        y, _ = _clip(b, kb, n, [lo, hi])
        if len(x) != m+1 or len(y) != n+1:
            raise ValueError("failed edge refinement")
        _bounded_difference(x, y, tolerance)


def _vertex(groups, point, tolerance):
    matches = []
    for i, group in enumerate(groups):
        near = [surface._distance(point, q) <= tolerance for q in group]
        if any(near):
            if not all(near):
                raise ValueError("ambiguous corner tolerance")
            matches.append(i)
    if not matches:
        groups.append([point])
        return len(groups)-1
    if len(matches) != 1:
        raise ValueError("ambiguous corner match")
    groups[matches[0]].append(point)
    return matches[0]


def _walk(graph):
    # Across an edge, adjacent boundaries must travel in opposite directions.
    seed = next(iter(graph))
    flips, todo = {seed: False}, [seed]
    while todo:
        i = todo.pop()
        for j, same in graph[i]:
            required = flips[i] != same
            if j not in flips:
                flips[j] = required
                todo.append(j)
            elif flips[j] != required:
                raise ValueError("non-orientable shell")
    if len(flips) != len(graph):
        raise ValueError("disconnected shell or split vertex fan")
    return flips


def _orient(sheets, tolerance):
    groups, edges = [], {}
    graph = {i: [] for i in range(len(sheets))}
    for i, p in enumerate(sheets):
        grid = p["poles"]
        vertices = [_vertex(groups, x, tolerance)
                    for x in (grid[0][0], grid[0][-1], grid[-1][-1], grid[-1][0])]
        if len(set(vertices)) != 4:
            raise ValueError("collapsed sheet corners")
        for j, curve in enumerate(_boundaries(p)):
            start, end = vertices[j], vertices[(j+1)%4]
            edges.setdefault(tuple(sorted((start, end))), []).append((i, start, curve))
    fans = [{} for _ in groups]
    for endpoints, pair in edges.items():
        if len(pair) != 2:
            raise ValueError("expected one mate per full edge")
        (a, u, first), (b, v, second) = pair
        _match(first, second, u == v, tolerance)
        graph[a].append((b, u == v))
        graph[b].append((a, u == v))
        for key in endpoints:
            fans[key].setdefault(a, []).append((b, False))
            fans[key].setdefault(b, []).append((a, False))
    flips = _walk(graph)
    for fan in fans:
        _walk(fan)
    return [_flip(p) if flips[i] else p for i, p in enumerate(sheets)]


def _screen(sheets):
    # Coarse degeneracy screen, not a volume measurement or intersection test.
    base = sheets[0]["poles"][0][0]
    contributions = []
    for p in sheets:
        grid = []
        for v in (0., .5, 1.):
            row = []
            for u in (0., .5, 1.):
                j = geom._jet(p, u, v, False, False)
                a, b = j["du"], j["dv"]
                if geom._norm(geom._cross(a, b)) <= max(1.e-12, 1.e-8*geom._norm(a)*geom._norm(b)):
                    raise ValueError("singular sheet sample")
                row.append(geom._sub(j["point"], base))
            grid.append(row)
        for lower, upper in zip(grid, grid[1:]):
            for a, b, c, d in zip(lower, lower[1:], upper[1:], upper):
                contributions.extend((geom._dot(a, geom._cross(b, c)), geom._dot(a, geom._cross(c, d))))
    if abs(fsum(contributions)) < 6.e-9:
        raise ValueError("collapsed sampled enclosure")


def validate(spec):
    """Normalize parameters only. No NX execution or solid acceptance."""
    if type(spec) is not dict or set(spec) != {"sheets", "tolerance_mm", "expected_mm3"}:
        raise ValueError("expected sheets, tolerance_mm and expected_mm3")
    items = spec["sheets"]
    if type(items) is not list or not 4 <= len(items) <= 12:
        raise ValueError("expected 4..12 sheets")
    tolerance = surface._value(spec["tolerance_mm"], .0001, .01)
    expected = surface._value(spec["expected_mm3"], 1.e-9, 1.e17)
    parsed = [surface.validate(p) for p in items]
    sheets = _orient(parsed, tolerance)
    # Recheck the actual reversed knot vectors as floating-point data.
    # Never return a normalization that would fail or drift on revalidation.
    if sheets != parsed and _orient(sheets, tolerance) != sheets:
        raise ValueError("unstable shell orientation")
    _screen(sheets)
    return dict(sheets=sheets, tolerance_mm=tolerance, expected_mm3=expected)
