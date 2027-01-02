# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Exact rectangular UV extraction from a surface776 sheet.

Insert knots in homogeneous coordinates and build an independent native
B-surface. Source sheet retained hidden; no associative Trim Sheet feature,
general trims, solid, files, or arbitrary curves. U and V are normalized.
"""
from bisect import bisect_right
import math
from types import SimpleNamespace

import continuity776 as geom
import surface776 as surface


def _window(interval):
    if type(interval) is not list or len(interval) != 2:
        raise ValueError("expected [low,high] in normalized coordinates")
    lo, hi = [surface._value(t, 0., 1.) for t in interval]
    if hi-lo < .001:
        raise ValueError("degenerate or reversed UV interval")
    return [lo, hi]


def _insert(row, knots, d, t):
    k = bisect_right(knots, t)-1
    s = knots.count(t)
    out = row[:k-d+1]
    for i in range(k-d+1, k-s+1):
        alpha = (t-knots[i])/(knots[i+d]-knots[i])
        out.append([(1-alpha)*a+alpha*b for a, b in zip(row[i-1], row[i])])
    out.extend(row[k-s:])
    return out, knots[:k+1]+[t]+knots[k+1:]


def _clip(row, knots, d, interval):
    a, b = interval
    for x in (a, b):
        for _ in range(d-knots.count(x)):
            row, knots = _insert(row, knots, d, x)
    first = knots.index(a)-1 if a else 0
    last = knots.index(b)
    inside = [(x-a)/(b-a) for x in knots if a < x < b]
    return row[first:last], [0.]*(d+1)+inside+[1.]*(d+1)


def _net(p):
    s = p["surface"]
    grid = [[(x*w, y*w, z*w, w) for (x, y, z), w in zip(row, weights)]
            for row, weights in zip(s["poles"], s["weights"])]
    patch = {}
    for axis in ("u", "v"):
        d = s["degree_"+axis]
        result = [_clip(list(row), s["knots_"+axis], d, p[axis]) for row in grid]
        patch["degree_"+axis] = d
        patch["knots_"+axis] = result[0][1]
        grid = list(zip(*(row for row, _ in result)))
    patch["poles"] = [[[x/w, y/w, z/w] for x, y, z, w in row] for row in grid]
    patch["weights"] = [[pt[3] for pt in row] for row in grid]
    return surface.validate(patch)


def _check_regular(p):
    for u in (0., .25, .5, .75, 1.):
        for v in (0., .25, .5, .75, 1.):
            jet = geom._jet(p, u, v, False, False)
            a, b = jet["du"], jet["dv"]
            if geom._norm(geom._cross(a, b)) <= max(1.e-8, geom._norm(a)*geom._norm(b)*1.e-7):
                raise ValueError("singular subpatch")
    corners = [surface._evaluate(p, u, v) for u in (0., 1.) for v in (0., 1.)]
    for i, x in enumerate(corners):
        if any(surface._distance(x, y) < .01 for y in corners[:i]):
            raise ValueError("subpatch corners coincide or are too close")


def validate(spec):
    if type(spec) is not dict or set(spec) != {"surface", "u", "v"}:
        raise ValueError("expected source and UV intervals")
    p = dict(surface=surface.validate(spec["surface"]), u=_window(spec["u"]), v=_window(spec["v"]))
    if p["u"] == p["v"] == [0., 1.]:
        raise ValueError("window must exclude part of the original sheet")
    _check_regular(_net(p))
    return p


def extract(spec):
    """Standalone analytic subpatch with new U and V both running 0 to 1."""
    return _net(validate(spec))


def _axes(p):
    return [list(surface._samples(p["knots_"+axis], p["degree_"+axis])) for axis in ("u", "v")]


def _original_uv(p, u, v):
    return [a+(b-a)*t for (a, b), t in zip((p["u"], p["v"]), (u, v))]


def _mapping(m, source, target, p, patch):
    us, vs = _axes(patch)
    deviation = 0.
    for u in us:
        for v in vs:
            a = m.AskFaceProps(source, _original_uv(p, u, v))[0]
            b = m.AskFaceProps(target, [u, v])[0]
            err = surface._distance(a, b)
            if not 0 <= err <= .0001:
                raise ValueError("source and subpatch differ")
            deviation = max(deviation, err)
    return deviation


def _boundary(m, source, face, p, patch):
    us, vs = _axes(patch)
    sides = [[[u, v] for u in us] for v in (0., 1.)]+[[[u, v] for v in vs] for u in (0., 1.)]
    remaining = list(face.GetEdges())
    if len(remaining) != 4:
        raise ValueError("expected four boundary curves")
    deviation = 0.
    for side in sides:
        points = [m.AskFaceProps(source, _original_uv(p, *uv))[0] for uv in side]
        matches = []
        for edge in remaining:
            a, b = [[pt.X, pt.Y, pt.Z] for pt in edge.GetVertices()]
            if any(max(surface._distance(a, x), surface._distance(b, y)) <= .0001
                   for x, y in ((points[0], points[-1]), (points[-1], points[0]))):
                matches.append(edge)
        if len(matches) != 1:
            raise ValueError("subpatch corner mismatch")
        edge, = matches
        remaining.remove(edge)
        for pt in points:
            distance = m.AskMinimumDist(edge.Tag, 0, 0, [0., 0., 0.], 1, pt)[0]
            if not 0 <= distance <= .0001:
                raise ValueError("subpatch boundary mismatch")
            deviation = max(deviation, distance)
    return deviation


def _inspect(body, m, p):
    tag = surface._sheet(SimpleNamespace(Bodies=[body]), m)
    report = surface._inspect(m, tag, p)
    return tag, report


def verify(nx, session, spec):
    p = validate(spec)
    patch = _net(p)
    part, uf = surface._context(nx, session)
    m = uf.Modeling
    bodies = list(part.Bodies)
    if (len(bodies) != 2 or sum(bool(b.IsBlanked) for b in bodies) != 1
            or any(not b.IsSheetBody or b.IsSolidBody for b in bodies)):
        raise ValueError("expected a hidden source sheet and a visible subpatch")
    old, new = sorted(bodies, key=lambda b: not b.IsBlanked)
    src_tag, src = _inspect(old, m, p["surface"])
    dst_tag, dst = _inspect(new, m, patch)
    error = _mapping(m, src_tag, dst_tag, p, patch)
    edge_error = _boundary(m, src_tag, new.GetFaces()[0], p, patch)
    us, vs = _axes(patch)
    return dict(kind="surface_trim", verified=True, sheet=True, solid=False, associative=False,
                u=p["u"], v=p["v"], edges=4, boundary_samples=2*(len(us)+len(vs)),
                source=src, patch=dst, max_mapping_error_mm=error, max_edge_error_mm=edge_error)


def check_report(spec, proof):
    p = validate(spec)
    patch = _net(p)
    us, vs = _axes(patch)
    fixed = dict(kind="surface_trim", verified=True, sheet=True, solid=False, associative=False,
                 edges=4, boundary_samples=2*(len(us)+len(vs)))
    measures = {"max_mapping_error_mm", "max_edge_error_mm"}
    if (type(proof) is not dict or set(proof) != set(fixed) | measures | {"u", "v", "source", "patch"}
            or any(type(proof[k]) is not type(v) or proof[k] != v for k, v in fixed.items())
            or any(_window(proof[key]) != p[key] for key in ("u", "v"))):
        raise ValueError("invalid subpatch report")
    for key in measures:
        surface._value(proof[key], 0., .0001)
    for key, net in (("source", p["surface"]), ("patch", patch)):
        x, y = _axes(net)
        data = proof[key]
        if (type(data) is not dict or set(data) != {"samples", "max_error_mm"}
                or type(data["samples"]) is not int or data["samples"] != len(x)*len(y)):
            raise ValueError("invalid sheet samples")
        surface._value(data["max_error_mm"], 0., .0001)
    return proof


def apply(nx, session, spec):
    """Start with a verified standalone sheet. Keep it hidden for comparison."""
    p = validate(spec)
    patch = _net(p)
    part, uf = surface._context(nx, session)
    surface.verify(nx, session, p["surface"])
    source, = part.Bodies
    grid = patch["poles"]
    packed = []
    for row, weights in zip(grid, patch["weights"]):
        for (x, y, z), w in zip(row, weights):
            packed.extend((x*w, y*w, z*w, w))
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK UV subpatch")
    try:
        tag, kfix, pfix = uf.ModlGeneral.CreateBsurf(
            len(grid[0]), len(grid), patch["degree_u"]+1, patch["degree_v"]+1,
            patch["knots_u"], patch["knots_v"], packed)
        if not tag or tag == source.Tag or kfix or pfix or session.Parts.Work.Tag != part.Tag:
            raise ValueError("unexpected subpatch fixup or work part change")
        source.Blank()
        report = verify(nx, session, p)
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
