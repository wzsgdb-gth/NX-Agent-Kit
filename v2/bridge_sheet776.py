# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Offline G1/G2 bridge between two full Bezier boundaries in millimetres.

Example:
    plan(dict(a=dict(poles=[[[0,0,0],[10,0,0]],[[0,8,0],[10,8,0]]]), edge_a="u1",
              b=dict(poles=[[[20,0,2],[30,0,2]],[[20,8,2],[30,8,2]]]), edge_b="u0",
              continuity="g2", reverse=False))

Output u0 joins A, u1 joins B. V follows increasing A edge parameter.
Set reverse=True when B's varying edge parameter runs the other way.
scale_a and scale_b multiply the cross-boundary derivative, whose default
midpoint length is the midpoint gap. Inputs may have positive rational
weights. Only regular, single-span, forward-advancing bridges are targeted.
This creates one independent sheet plan. It does not sew, edit or read PRTs.
"""
import math

import coons_sheet776 as coons
import continuity776 as seam
import surface776 as surface


def _edge(spec, name):
    p = surface.validate(spec[name])
    edge = spec["edge_"+name]
    if type(edge) is not str or edge not in ("u0", "u1", "v0", "v1"):
        raise ValueError("expected edge u0, u1, v0 or v1")
    if p["degree_u"]+1 != len(p["poles"][0]) or p["degree_v"]+1 != len(p["poles"]):
        raise ValueError("expected single-span Bezier sheets")
    return p, edge


def _jets(p, edge, t):
    uv = (float(edge[1]), t) if edge[0] == "u" else (t, float(edge[1]))
    return seam._jet(p, *uv, False, False)


def _strip(p, edge, reverse, m, n, length):
    # Work in homogeneous coordinates. Elevate along the shared boundary
    # before matching cross derivatives by Bezier endpoint differences.
    grid = [[[*seam._mul(w, x), w] for x, w in zip(row, weights)]
            for row, weights in zip(p["poles"], p["weights"])]
    if edge[0] == "u":
        grid = [list(line) for line in zip(*grid)]
    if edge[1] == "1":
        grid.reverse()
    if reverse:
        grid = [line[::-1] for line in grid]
    d = len(grid)-1
    speed = seam._norm(_jets(p, edge, .5)["d"+edge[0]])
    if speed < 1.e-9:
        raise ValueError("singular input boundary")
    scale = length/speed
    # Normalizing each source by its mean edge weight avoids artificial
    # changes when a whole input net is rescaled homogeneously.
    factor = len(grid[0])/math.fsum(q[3] for q in grid[0])
    bands = [coons._elevate([seam._mul(factor, q) for q in row], m) for row in grid[:3]]
    start, inner = bands[:2]
    first = [coons._blend(a, b, -scale*d/n) for a, b in zip(start, inner)]
    if n == 3:
        return [start, first]
    # For a linear source its homogeneous second derivative vanishes.
    k = scale**2*d*(d-1)/(n*(n-1))
    second = []
    for a, b, c, x in zip(start, inner, bands[-1], first):
        second.append([2*h-r+k*(r-2*s+t) for r, s, t, h in zip(a, b, c, x)])
    return [start, first, second]


def _net(columns):
    rows = list(zip(*columns))
    weights = [[q[3] for q in row] for row in rows]
    lo, hi = min(map(min, weights)), max(map(max, weights))
    if lo <= 0 or hi > 10000*lo:
        raise ValueError("unrepresentable bridge weights")
    factor = 1. if lo >= .01 and hi <= 100. else 1./math.sqrt(lo*hi)
    return surface.validate(dict(poles=[[[x/w, y/w, z/w] for x, y, z, w in row] for row in rows],
                                 weights=[[w*factor for w in row] for row in weights]))


def _regular(net):
    # Conservative local check. A bridge that doubles back along a sampled
    # chord needs manual surface design, even if both seams are smooth.
    count = 0
    for v in surface._samples(net["knots_v"], net["degree_v"]):
        chord = seam._sub(surface._evaluate(net, 1., v), surface._evaluate(net, 0., v))
        gap = seam._norm(chord)
        if gap < .001:
            raise ValueError("touching or misoriented edges")
        for u in surface._samples(net["knots_u"], net["degree_u"]):
            jet = seam._jet(net, u, v, False, False)
            du, dv = jet["du"], jet["dv"]
            la, lb = seam._norm(du), seam._norm(dv)
            if min(la, lb) < 1.e-9 or seam._norm(seam._cross(du, dv)) <= la*lb*1.e-7:
                raise ValueError("singular bridge sample")
            if seam._dot(chord, du) < -1.e-9*gap*la:
                raise ValueError("bridge reverses along sampled chord")
            count += 1
    return count


def plan(spec):
    """Check both joins and return a background surface_patch request, never submit."""
    required = {"a", "edge_a", "b", "edge_b"}
    if (type(spec) is not dict or not required <= spec.keys()
            or spec.keys()-required-{"continuity", "reverse", "scale_a", "scale_b"}):
        raise ValueError("expected two input sheets and their edges")
    grade, reverse = spec.get("continuity", "g1"), spec.get("reverse", False)
    if type(reverse) is not bool or grade not in ("g1", "g2"):
        raise ValueError("expected g1 or g2 and boolean reverse")
    a, ea = _edge(spec, "a")
    b, eb = _edge(spec, "b")
    m = max(p["degree_v" if e[0] == "u" else "degree_u"] for p, e in ((a, ea), (b, eb)))
    n = 3 if grade == "g1" else 5
    gap = surface._distance(_jets(a, ea, .5)["point"], _jets(b, eb, .5)["point"])
    if gap < .001:
        raise ValueError("input edges meet at their midpoints")
    left = _strip(a, ea, False, m, n, gap*surface._value(spec.get("scale_a", 1.), .1, 2.))
    right = _strip(b, eb, reverse, m, n, gap*surface._value(spec.get("scale_b", 1.), .1, 2.))
    net = _net(left+right[::-1])
    count = _regular(net)
    proofs = {}
    for key, p, edge, boundary, rev in (("a", a, ea, "u0", False), ("b", b, eb, "u1", reverse)):
        check = seam.check(net, boundary, p, edge, reverse=rev, samples_per_span=16,
                           gap_mm=1.e-6, angle_deg=1.e-5, curvature_per_mm=1.e-6)
        if check[grade] is not True or check["singular_samples"]:
            raise ValueError("unverified bridge seam "+key)
        proofs[key] = {k: check[k] for k in ("edge_a", "edge_b", "reverse", "g0", "g1", "g2",
                                              "samples", "peak", "tolerances")}
    return dict(scope="bezier_bridge_control_net", continuity=grade, seams=proofs,
                conversion_check=dict(samples=count, regular_at_samples=True),
                sampled_only=True, execution_verified=False, submitted=False, model_modified=False,
                limitations=["full_bezier_edges_only", "matched_normalized_parameters_only",
                             "no_self_intersection_check", "not_sewn", "requires_NX_reopen"],
                submit_arguments=dict(shape="surface_patch", params=net))


def patch(spec):
    """Return checked surface_patch parameters only."""
    return plan(spec)["submit_arguments"]["params"]
