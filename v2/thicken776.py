# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""One-sided normal offset of one surface776 patch, retaining the source sheet.

Direction is relative to du cross dv. Validate the acquired source patch,
create an associative NX thicken feature, then check its faces and integrate
the original rational surface independently. No saving or file operations.
"""
import math
from types import SimpleNamespace

import continuity776 as geom
import solid_ops
import surface776 as surface


def validate(spec):
    if (type(spec) is not dict or set(spec) != {"surface", "direction", "thickness"}
            or spec["direction"] not in ("positive", "negative")):
        raise ValueError("expected surface, thickness and positive or negative direction")
    p = surface.validate(spec["surface"])
    spans = 1
    for a in ("u", "v"):
        knots = p["knots_"+a]
        if any(knots.count(t) >= p["degree_"+a] for t in knots if 0. < t < 1.):
            raise ValueError("cannot thicken across a potential crease")
        spans *= len(set(knots))-1
    if spans > 32:
        raise ValueError("expected at most 32 knot rectangles")
    return dict(surface=p, thickness=surface._value(spec["thickness"], .05, 1000.),
                direction=spec["direction"])


def _sign(spec):
    return 1. if spec["direction"] == "positive" else -1.


def _local(spec, u, v):
    jet = geom._jet(spec["surface"], u, v, False, False)
    a, b = jet["du"], jet["dv"]
    cross = geom._cross(a, b)
    area = geom._norm(cross)
    if area < max(1.e-10, 1.e-7*geom._norm(a)*geom._norm(b)):
        raise ValueError("singular source normal")
    n = geom._mul(_sign(spec)/area, cross)
    # Jacobian of S(u,v) + t*n(u,v) is |Su x Sv|*(1-t*k1)*(1-t*k2).
    l, m, r = [geom._dot(n, jet[key]) for key in ("duu", "duv", "dvv")]
    trace = (l*geom._dot(b, b)-2*m*geom._dot(a, b)+r*geom._dot(a, a))/(area*area)
    gauss = (l*r-m*m)/(area*area)
    t = spec["thickness"]
    peak = .5*(trace+math.sqrt(max(0., trace*trace-4*gauss)))
    if not math.isfinite(peak) or t*peak >= .999:
        raise ValueError("normal offset reaches a focal singularity")
    density = area*t*(1.-trace*t/2+gauss*t*t/3)
    if not math.isfinite(density) or density <= 0:
        raise ValueError("invalid volumetric Jacobian")
    return jet["point"], n, density


# Positive Gauss-Legendre nodes and weights. Compare two orders on each
# knot rectangle and bound subdivision work for badly conditioned inputs.
_GL4 = ((.3399810435848563, .6521451548625461), (.8611363115940526, .3478548451374538))
_GL8 = ((.1834346424956498, .3626837833783620), (.5255324099163290, .3137066458778873),
        (.7966664774136267, .2223810344533745), (.9602898564975363, .1012285362903763))


def _nodes(rule, a, b):
    for x, w in rule:
        for sign in (-1, 1):
            yield (a+b+sign*x*(b-a))/2, w*(b-a)/2


def _intervals(p, axis):
    knots = sorted(set(p["knots_"+axis]))
    return list(zip(knots, knots[1:]))


def volume(spec):
    """Estimate mm3 before NX execution. Overlapping offsets are not supported."""
    p = validate(spec)
    rows = [(a, b, c, d, 0) for a, b in _intervals(p["surface"], "u")
            for c, d in _intervals(p["surface"], "v")]
    pieces = []
    for _ in range(128):
        if not rows:
            return math.fsum(pieces)
        a, b, c, d, depth = rows.pop()

        def integrate(rule):
            return math.fsum(w*x*_local(p, u, v)[2] for u, w in _nodes(rule, a, b)
                             for v, x in _nodes(rule, c, d))

        coarse, fine = integrate(_GL4), integrate(_GL8)
        if math.isclose(coarse, fine, rel_tol=2.e-7):
            pieces.append(fine)
        elif depth >= 4:
            break
        else:
            s, t = (a+b)/2, (c+d)/2
            rows.extend((i, j, k, l, depth+1) for i, j in ((a, s), (s, b))
                        for k, l in ((c, t), (t, d)))
    raise ValueError("offset volume integration did not converge within budget")


def _reverse(m, face, p):
    _, n, _ = _local(p, .5, .5)
    dot = geom._dot(m.AskFaceProps(face.Tag, [.5, .5])[5], n)
    if not math.isclose(abs(dot), 1., rel_tol=1.e-6):
        raise ValueError("source face orientation mismatch")
    return dot < 0


def _history(part, m, source, solid, face, p):
    features = list(part.Features)
    if (len(features) != 2 or [f.FeatureType for f in features] != ["BREP", "THICKEN_SHEET"]
            or any(f.Suppressed or f.GetFeatureErrorMessages() for f in features)):
        raise ValueError("expected one active B-surface and one native thicken")
    base, feature = features
    if ([o.Tag for o in feature.GetParents()] != [base.Tag]
            or [o.Tag for o in base.GetBodies()] != [source.Tag]
            or [o.Tag for o in feature.GetBodies()] != [solid.Tag]):
        raise ValueError("lost sheet association")
    b = part.Features.CreateThickenBuilder(feature)
    try:
        if ([o.Tag for o in b.FaceCollector.GetObjects()] != [face.Tag]
                or not math.isclose(b.FirstOffset.Value, p["thickness"], abs_tol=1.e-8)
                or abs(b.SecondOffset.Value) > 1.e-8
                or b.ReverseDirection != _reverse(m, face, p)):
            raise ValueError("thicken parameters do not match")
    finally:
        b.Destroy()


def _station_values(rows):
    for a, b in rows:
        for t in (.2, .5, .8):
            yield a+(b-a)*t


def _distances(m, solid, p):
    faces = list(solid.GetFaces())
    if len(faces) != 6 or any(m.AskFaceSelfIntersect(f.Tag)[0] != 0 for f in faces):
        raise ValueError("unexpected or self-intersecting offset faces")
    count = 0
    max_err = 0.
    t = p["thickness"]
    uvals = list(_station_values(_intervals(p["surface"], "u")))
    vvals = list(_station_values(_intervals(p["surface"], "v")))
    assigned = {}
    for u in uvals:
        for v in vvals:
            origin, normal, _ = _local(p, u, v)

            def at(z):
                return [a+z*b for a, b in zip(origin, normal)]

            def projected(side):
                target = at(side*t)
                candidates = [assigned[side]] if side in assigned else faces
                hits = []
                for fc in candidates:
                    _, actual = m.AskFaceParm(fc.Tag, target)
                    if (surface._distance(actual, target) <= .001
                            and m.AskPointContainment(actual, fc.Tag) in (1, 3)):
                        hits.append((fc, actual))
                if len(hits) != 1:
                    raise ValueError("offset face not found at design station")
                assigned[side] = hits[0][0]
                return hits[0][1]

            pt, qt = projected(0), projected(1)
            error = abs(surface._distance(pt, qt)-t)
            if (assigned[0].Tag == assigned[1].Tag or error > .001
                    or m.AskPointContainment(at(t/2), solid.Tag) != 1
                    or m.AskPointContainment(at(-.003), solid.Tag) != 2
                    or m.AskPointContainment(at(t+.003), solid.Tag) != 2):
                raise ValueError("thickness or material side mismatch")
            max_err = max(max_err, error)
            count += 1
    return count, max_err


def check_report(spec, proof):
    """Check a serialized inspection report against its input and integral."""
    p = validate(spec)
    grid = p["surface"]
    counts = [len(list(surface._samples(grid["knots_"+a], grid["degree_"+a])))
              for a in ("u", "v")]
    samples = 9*len(_intervals(grid, "u"))*len(_intervals(grid, "v"))
    fixed = dict(kind="surface_thicken", verified=True, associative=True, solid=True,
                 direction=p["direction"], samples=samples)
    numbers = {"thickness_mm", "max_thickness_error_mm", "volume_mm3", "expected_mm3"}
    if (type(proof) is not dict or set(proof) != set(fixed) | numbers | {"source"}
            or any(type(proof[k]) is not type(v) or proof[k] != v for k, v in fixed.items())):
        raise ValueError("invalid thicken report")
    src = proof["source"]
    if (type(src) is not dict or set(src) != {"samples", "max_error_mm"}
            or type(src["samples"]) is not int or src["samples"] != counts[0]*counts[1]):
        raise ValueError("invalid source sheet report")
    surface._value(src["max_error_mm"], 0., .0001)
    surface._value(proof["max_thickness_error_mm"], 0., .001)
    if surface._value(proof["thickness_mm"], .05, 1000.) != p["thickness"]:
        raise ValueError("wrong offset thickness")
    design = surface._value(proof["expected_mm3"], 0., 1.e17)
    actual = surface._value(proof["volume_mm3"], 0., 1.e17)
    expected = volume(p)
    if (min(actual, design) <= 0 or not math.isclose(design, expected, rel_tol=1.e-12)
            or not math.isclose(actual, expected, rel_tol=1.e-6, abs_tol=1.e-6)):
        raise ValueError("invalid thicken volume evidence")
    return proof


def verify(nx, session, spec):
    p = validate(spec)
    part, uf = surface._context(nx, session)
    bodies = list(part.Bodies)
    solids = [b for b in bodies if b.IsSolidBody]
    sheets = [b for b in bodies if b.IsSheetBody]
    if len(bodies) != 2 or len(solids) != 1 or len(sheets) != 1 or not sheets[0].IsBlanked:
        raise ValueError("expected one solid and its hidden source sheet")
    solid, source = solids[0], sheets[0]
    m = uf.Modeling
    tag = surface._sheet(SimpleNamespace(Bodies=sheets), m)
    source_report = surface._inspect(m, tag, p["surface"])
    face, = source.GetFaces()
    _history(part, m, source, solid, face, p)
    samples, max_error = _distances(m, solid, p)
    expected = volume(p)
    measured = m.AskMassProps3d([solid.Tag], 1, 1, 3, 1., 1, [.99999999]+[0.]*10)[0][1]*1000.
    if not math.isclose(measured, expected, rel_tol=1.e-6, abs_tol=1.e-6):
        raise ValueError("offset volume mismatch: measured %.12g, expected %.12g" % (measured, expected))
    return dict(kind="surface_thicken", verified=True, associative=True, solid=True,
                direction=p["direction"], thickness_mm=p["thickness"], samples=samples,
                max_thickness_error_mm=max_error, source=source_report,
                volume_mm3=measured, expected_mm3=expected)


def apply(nx, session, spec):
    """Thicken an existing verified surface776 patch, retaining it for editing."""
    p = validate(spec)
    part, uf = surface._context(nx, session)
    surface.verify(nx, session, p["surface"])
    volume(p)
    source, = part.Bodies
    face, = source.GetFaces()
    reverse = _reverse(uf.Modeling, face, p)
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK thicken")
    try:
        b = part.Features.CreateThickenBuilder(nx.Features.Thicken.Null)
        try:
            b.FaceCollector.ReplaceRules([part.ScRuleFactory.CreateRuleFaceDumb([face])], False)
            b.FirstOffset.RightHandSide = solid_ops.length(p["thickness"])
            b.SecondOffset.RightHandSide = "0"
            b.Tolerance = .00001
            b.ReverseDirection = reverse
            b.ApproximateOffset = False
            if not b.Validate():
                raise ValueError("thicken rejected")
            b.CommitFeature()
        finally:
            b.Destroy()
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed during thicken")
        source.Blank()
        report = verify(nx, session, p)
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
