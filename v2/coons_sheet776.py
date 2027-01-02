# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Bilinearly blended Coons sheet from four polynomial Bezier boundaries.

Example in mm:
    patch(dict(u0=[[0,0,0],[0,30,0]], u1=[[40,0,0],[40,15,4],[40,30,0]],
               v0=[[0,0,0],[20,0,5],[40,0,0]], v1=[[0,30,0],[40,30,0]]))

u0 and u1 run along increasing V. v0 and v1 run along increasing U.
Endpoints must match exactly. No snapping, auto-reversal, rational input,
tangent constraints or claims about self-intersections between samples.
"""
import math

import surface776 as surface


def _blend(a, b, t):
    return [(1-t)*x+t*y for x, y in zip(a, b)]


def _elevate(curve, degree):
    while len(curve) <= degree:
        n = len(curve)
        curve = ([curve[0]] + [_blend(curve[i], curve[i-1], i/n) for i in range(1, n)]
                 + [curve[-1]])
    return curve


def _edges(spec):
    if type(spec) is not dict or set(spec) != {"u0", "u1", "v0", "v1"}:
        raise ValueError("expected u0, u1, v0, v1 Bezier edges")
    edges = {}
    for key, points in spec.items():
        if type(points) is not list or not 2 <= len(points) <= 6:
            raise ValueError("each edge needs 2..6 ordinary XYZ control points")
        edges[key] = [surface._point(p) for p in points]
    corners = []
    for u in (0, 1):
        for v in (0, 1):
            p = edges["u"+str(u)][-v]
            if p != edges["v"+str(v)][-u]:
                raise ValueError("inconsistent Coons corner at U={}, V={}".format(u, v))
            if any(surface._distance(p, q) < .001 for q in corners):
                raise ValueError("expected four distinct corners")
            corners.append(p)
    return edges


def _net(edges):
    m = max(len(edges["v0"]), len(edges["v1"]))-1
    n = max(len(edges["u0"]), len(edges["u1"]))-1
    left, right = (_elevate(edges[k], n) for k in ("u0", "u1"))
    bottom, top = (_elevate(edges[k], m) for k in ("v0", "v1"))
    grid = [bottom]
    for j in range(1, n):
        # The two ruled sheets share the bilinear corner interpolant.
        # Subtract its degree-elevated control net exactly once.
        row = [left[j]]
        a = _blend(bottom[0], top[0], j/n)
        b = _blend(bottom[-1], top[-1], j/n)
        for i in range(1, m):
            along = _blend(left[j], right[j], i/m)
            across = _blend(bottom[i], top[i], j/n)
            corner = _blend(a, b, i/m)
            row.append([math.fsum((x, y, -z)) for x, y, z in zip(along, across, corner)])
        grid.append(row+[right[j]])
    grid.append(top)
    return surface.validate(dict(poles=grid, degree_u=m, degree_v=n))


def _curve(curve, t):
    # Original boundaries, evaluated without the surface basis or degree lift.
    while len(curve) > 1:
        curve = [_blend(x, y, t) for x, y in zip(curve, curve[1:])]
    return curve[0]


def _norm(v):
    return math.sqrt(math.fsum(x*x for x in v))


def _check(edges, net):
    m, n = net["degree_u"], net["degree_v"]
    grid = net["poles"]
    du = [[[m*(y-x) for x, y in zip(a, b)] for a, b in zip(row, row[1:])] for row in grid]
    dv = [[[n*(y-x) for x, y in zip(a, b)] for a, b in zip(low, high)]
          for low, high in zip(grid, grid[1:])]
    worst, count = 0., 0
    low, high = edges["v0"], edges["v1"]
    for u in surface._samples(net["knots_u"], m):
        bottom, top = _curve(low, u), _curve(high, u)
        d1, d2 = [_curve(row, u) for row in du], [_curve(row, u) for row in dv]
        for v in surface._samples(net["knots_v"], n):
            left, right = _curve(edges["u0"], v), _curve(edges["u1"], v)
            target = [(1-u)*left[k]+u*right[k]+(1-v)*bottom[k]+v*top[k]
                      - (1-u)*(1-v)*low[0][k]-u*(1-v)*low[-1][k]
                      - (1-u)*v*high[0][k]-u*v*high[-1][k] for k in range(3)]
            err = surface._distance(surface._evaluate(net, u, v), target)
            if not math.isfinite(err) or err > 1.e-7:
                raise ValueError("Coons net differs from original boundary interpolation")
            a, b = _curve(d1, v), _curve(d2, v)
            cross = [a[i-2]*b[i-1]-a[i-1]*b[i-2] for i in range(3)]
            la, lb = _norm(a), _norm(b)
            if min(la, lb) < 1.e-9 or _norm(cross) <= 1.e-7*la*lb:
                raise ValueError("singular Coons sample")
            count += 1
            worst = max(worst, err)
    return dict(samples=count, max_error_mm=worst, regular_at_samples=True)


def plan(spec):
    """Return a checked surface_patch request without starting NX."""
    edges = _edges(spec)
    net = _net(edges)
    return dict(scope="coons_control_net", conversion_check=_check(edges, net),
                execution_verified=False, sampled_only=True, submitted=False, model_modified=False,
                limitations=["open_sheet_only", "no_self_intersection_check", "requires_NX_reopen"],
                submit_arguments=dict(shape="surface_patch", params=net))


def patch(spec):
    """Return validated surface_patch parameters only."""
    return plan(spec)["submit_arguments"]["params"]
