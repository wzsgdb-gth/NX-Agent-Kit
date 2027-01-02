# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Bounded, open, clamped rational tensor-product surfaces in millimetres.

Rows advance along V, columns along U. Input poles are ordinary XYZ points.
UV parameters and knots are normalized to [0,1]. A standalone sheet is not
a solid and has no volume acceptance criterion. NX stores this as a BREP.
"""
import math


def _value(x, lo, hi):
    if type(x) not in (int, float) or not lo <= x <= hi:
        raise ValueError("expected a finite bounded number")
    return float(x)


def _point(x):
    if type(x) is not list or len(x) != 3:
        raise ValueError("expected a 3D point")
    return [_value(a, -10000, 10000) for a in x]


def _distance(x, y):
    return math.sqrt(sum((a-b)**2 for a, b in zip(x, y)))


def _grid(grid, rows, cols):
    if (type(grid) is not list or len(grid) != rows
            or any(type(r) is not list or len(r) != cols for r in grid)):
        raise ValueError("expected a rectangular control grid")


def _direction(spec, key, n):
    d = spec.get("degree_"+key, n-1)
    if type(d) is not int or not 1 <= d <= min(5, n-1):
        raise ValueError("expected degree 1..5, below pole count")
    knots = spec.get("knots_"+key, [0.]*(d+1)+[k/(n-d) for k in range(1, n-d)]+[1.]*(d+1))
    if type(knots) is not list or len(knots) != n+d+1:
        raise ValueError("invalid knot count")
    knots = [_value(x, 0., 1.) for x in knots]
    if knots[:d+1] != [0.]*(d+1) or knots[n:] != [1.]*(d+1):
        raise ValueError("clamped normalized knots required")
    for a, b in zip(knots, knots[1:]):
        if a != b and b-a < .0001:
            raise ValueError("decreasing or too close knots")
    for knot in knots[d+1:n]:
        if knot in (0., 1.) or knots.count(knot) > d:
            raise ValueError("excessive knot multiplicity")
    return d, knots


def validate(spec):
    allowed = {"poles", "weights", "degree_u", "degree_v", "knots_u", "knots_v"}
    if type(spec) is not dict or spec.keys()-allowed:
        raise ValueError("invalid surface fields")
    grid = spec.get("poles")
    if (type(grid) is not list or not 2 <= len(grid) <= 12
            or type(grid[0]) is not list or not 2 <= len(grid[0]) <= 12):
        raise ValueError("expected 2..12 rows and columns of poles")
    nv, nu = len(grid), len(grid[0])
    _grid(grid, nv, nu)
    poles = [[_point(x) for x in row] for row in grid]
    weights = spec.get("weights", [[1.]*nu for _ in range(nv)])
    _grid(weights, nv, nu)
    weights = [[_value(x, .01, 100.) for x in row] for row in weights]
    du, ku = _direction(spec, "u", nu)
    dv, kv = _direction(spec, "v", nv)
    for lines in (poles, zip(*poles)):
        for line in lines:
            if any(_distance(a, b) < .001 for a, b in zip(line, line[1:])):
                raise ValueError("adjacent poles must be distinct")
    return dict(poles=poles, weights=weights, degree_u=du, degree_v=dv, knots_u=ku, knots_v=kv)


def _basis(knots, degree, t):
    # Cox-de Boor recurrence, zero-width intervals carry no mass.
    if t == 1.:
        return [0.]*(len(knots)-degree-2)+[1.]
    vals = [float(a <= t < b) for a, b in zip(knots, knots[1:])]
    for d in range(1, degree+1):
        for i in range(len(vals)-1):
            a, b = knots[i+d]-knots[i], knots[i+d+1]-knots[i+1]
            left = (t-knots[i])*vals[i]/a if a else 0.
            right = (knots[i+d+1]-t)*vals[i+1]/b if b else 0.
            vals[i] = left+right
        vals.pop()
    return vals


def _evaluate(p, u, v):
    bu = _basis(p["knots_u"], p["degree_u"], u)
    bv = _basis(p["knots_v"], p["degree_v"], v)
    terms = [(x*y*p["weights"][j][i], p["poles"][j][i])
             for j, y in enumerate(bv) if y for i, x in enumerate(bu) if x]
    den = math.fsum(w for w, _ in terms)
    if den <= 0:
        raise ValueError("singular surface weights")
    return [math.fsum(w*pt[k] for w, pt in terms)/den for k in range(3)]


def point(spec, u, v):
    """Independent analytical point on the surface. Does not call NX."""
    return _evaluate(validate(spec), _value(u, 0., 1.), _value(v, 0., 1.))


def _context(nx, session):
    part = session.Parts.Work
    if (not part or not session.Parts.Display or part.Tag != session.Parts.Display.Tag
            or part.PartUnits != nx.BasePart.Units.Millimeters or part.ComponentAssembly.RootComponent):
        raise ValueError("expected a standalone displayed metric part")
    return part, nx.UF.UFSession.GetUFSession()


def _sheet(part, m):
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSheetBody or bodies[0].IsSolidBody:
        raise ValueError("expected one sheet body")
    return _sheet_face(bodies[0], m)


def _sheet_face(body, m):
    if not body.IsSheetBody or body.IsSolidBody:
        raise ValueError("expected a sheet")
    faces = list(body.GetFaces())
    if len(faces) != 1 or len(faces[0].GetEdges()) != 4:
        raise ValueError("expected one four-sided open face")
    tag = faces[0].Tag
    if m.AskFaceSelfIntersect(tag)[0] != 0:
        raise ValueError("self-intersecting surface")
    bounds = m.AskFaceUvMinmax(tag)
    if len(bounds) != 4 or any(not math.isclose(a, b, abs_tol=1.e-9)
                              for a, b in zip(bounds, [0., 1., 0., 1.])):
        raise ValueError("surface UV domain changed")
    return tag


def _samples(knots, degree):
    steps = 2*degree+2
    yield 0.
    for a, b in zip(knots, knots[1:]):
        if a == b:
            continue
        for i in range(1, steps):
            yield a+(b-a)*i/steps
        yield b


def _inspect(m, face, p):
    us = list(_samples(p["knots_u"], p["degree_u"]))
    vs = list(_samples(p["knots_v"], p["degree_v"]))
    largest = 0.
    for u in us:
        for v in vs:
            actual = m.AskFaceProps(face, [u, v])[0]
            expected = _evaluate(p, u, v)
            err = _distance(actual, expected)
            if len(actual) != 3 or not math.isfinite(err) or err > .0001:
                raise ValueError("NX sheet differs from the specified surface")
            if m.AskPointContainment(actual, face) not in (1, 3):
                raise ValueError("point outside face boundary")
            largest = max(largest, err)
    return dict(samples=len(us)*len(vs), max_error_mm=largest)


def check_report(spec, evidence):
    p = validate(spec)
    us = len(list(_samples(p["knots_u"], p["degree_u"])))
    vs = len(list(_samples(p["knots_v"], p["degree_v"])))
    bezier = (p["degree_u"]+1 == len(p["poles"][0]) and p["degree_v"]+1 == len(p["poles"]))
    fixed = dict(kind="surface_patch", form="bezier" if bezier else "nurbs", verified=True,
                 rational=len({w for row in p["weights"] for w in row}) > 1,
                 sheet=True, solid=False, self_intersection=False, samples=us*vs)
    if (type(evidence) is not dict or set(evidence) != set(fixed) | {"max_error_mm"}
            or any(type(evidence[k]) is not type(v) or evidence[k] != v for k,v in fixed.items())):
        raise ValueError("invalid sheet report")
    _value(evidence["max_error_mm"], 0., .0001)
    return evidence


def verify(nx, session, spec):
    """Re-evaluate every nonzero knot span, including boundaries and corners."""
    p = validate(spec)
    part, uf = _context(nx, session)
    face = _sheet(part, uf.Modeling)
    checks = _inspect(uf.Modeling, face, p)
    bezier = (p["degree_u"]+1 == len(p["poles"][0]) and p["degree_v"]+1 == len(p["poles"]))
    return dict(kind="surface_patch", form="bezier" if bezier else "nurbs", verified=True,
                rational=len({w for row in p["weights"] for w in row}) > 1,
                sheet=True, solid=False, self_intersection=False, **checks)


def project(nx, session, spec, xyz):
    """Ask NX for a projection and cross-check the returned UV against the design."""
    p = validate(spec)
    target = _point(xyz)
    part, uf = _context(nx, session)
    m = uf.Modeling
    face = _sheet(part, m)
    _inspect(m, face, p)
    uv, actual = m.AskFaceParm(face, target)
    if len(uv) != 2 or len(actual) != 3:
        raise ValueError("invalid surface projection")
    u, v = [_value(x, 0., 1.) for x in uv]
    err = _distance(actual, _evaluate(p, u, v))
    if not math.isfinite(err) or err > .0001 or m.AskPointContainment(actual, face) not in (1, 3):
        raise ValueError("projection does not match the intended surface")
    return dict(uv=[u, v], point_mm=list(actual), distance_mm=_distance(actual, target),
                point_error_mm=err)


def apply(nx, session, spec):
    p = validate(spec)
    part, uf = _context(nx, session)
    if list(part.Bodies) or list(part.Features):
        raise ValueError("expected an empty part")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK B-surface")
    try:
        _create_checked(nx, session, p)
        report = verify(nx, session, p)
    except Exception:
        session.UndoToMark(mark, None)
        raise
    finally:
        session.DeleteUndoMark(mark, None)
    return report


def _create_checked(nx, session, p):
    """Create one verified sheet under the caller's undo mark."""
    part, uf = _context(nx, session)
    previous = {body.Tag for body in part.Bodies}
    grid = p["poles"]
    packed = []
    for row, weights in zip(grid, p["weights"]):
        for (x, y, z), w in zip(row, weights):
            packed.extend((x*w, y*w, z*w, w))
    tag, knots_fixed, poles_fixed = uf.ModlGeneral.CreateBsurf(
        len(grid[0]), len(grid), p["degree_u"]+1, p["degree_v"]+1,
        p["knots_u"], p["knots_v"], packed)
    if not tag or knots_fixed or poles_fixed or session.Parts.Work.Tag != part.Tag:
        raise ValueError("NX rejected or modified the requested surface")
    bodies = {body.Tag: body for body in part.Bodies}
    if not previous < bodies.keys() or len(bodies) != len(previous)+1:
        raise ValueError("expected a single additional sheet")
    body = bodies[next(iter(bodies.keys()-previous))]
    face = _sheet_face(body, uf.Modeling)
    _inspect(uf.Modeling, face, p)
    return body
