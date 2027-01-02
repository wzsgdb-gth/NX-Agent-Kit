# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Two end radii on a straight convex right-angle edge of a standalone solid."""
import math

import solid_ops
from thread_ops776 import _close, _dot, _number, _same, _unit, _vector


def _sub(a, b):
    return [x-y for x, y in zip(a, b)]


def _norm(a):
    return math.sqrt(_dot(a, a))


def validate(spec):
    """Identify a straight edge by its endpoints and bind each radius to that end (mm)."""
    if type(spec) is not dict or set(spec) != {"start", "end", "start_radius", "end_radius"}:
        raise ValueError("invalid variable blend fields")
    p = {k: _vector(spec[k]) for k in ("start", "end")}
    p.update({k: _number(spec[k], .05) for k in ("start_radius", "end_radius")})
    if _norm(_sub(p["start"], p["end"])) < .1:
        raise ValueError("expected distinct edge endpoints")
    if abs(p["start_radius"]-p["end_radius"]) < .01:
        raise ValueError("expected distinct end radii")
    return p


def _context(nx, session):
    part, display = session.Parts.Work, session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected a single solid")
    return part, bodies[0], nx.UF.UFSession.GetUFSession()


def _vertices(edge):
    return [[v.X, v.Y, v.Z] for v in edge.GetVertices()]


def _select(nx, m, body, p):
    matches = []
    for edge in body.GetEdges():
        if edge.SolidEdgeType != nx.Edge.EdgeType.Linear:
            continue
        a, b = _vertices(edge)
        if _same(a, p["start"]) and _same(b, p["end"]):
            matches.append((edge, p["start_radius"], p["end_radius"]))
        elif _same(a, p["end"]) and _same(b, p["start"]):
            matches.append((edge, p["end_radius"], p["start_radius"]))
    if len(matches) != 1:
        raise ValueError("missing or ambiguous straight edge")
    faces = [m.AskFaceData(f.Tag) for f in matches[0][0].GetFaces()]
    if (len(faces) != 2 or any(f[0] != 22 for f in faces)
            or not _close(_dot(faces[0][2], faces[1][2]), 0., 1e-8)):
        raise ValueError("expected perpendicular planar faces")
    return matches[0]


def _create(nx, part, edge, first, last):
    builder = part.Features.CreateEdgeBlendBuilder(nx.Features.Feature.Null)
    try:
        collector = part.ScCollectors.CreateCollector()
        collector.ReplaceRules([part.ScRuleFactory.CreateRuleEdgeDumb([edge])], False)
        if [obj.Tag for obj in collector.GetObjects()] != [edge.Tag]:
            raise ValueError("edge selection changed")
        builder.AddChainset(collector, solid_ops.length(first))
        for t, radius in (("0", first), ("100", last)):
            builder.AddVariablePointData(edge, t, solid_ops.length(radius), "0", "0.5",
                                         nx.Point.Null, False, False)
        if not builder.CommitFeature():
            raise RuntimeError("variable blend commit failed")
    finally:
        builder.Destroy()


def _controls(part, feature, p):
    builder = part.Features.CreateEdgeBlendBuilder(feature)
    try:
        if builder.GetNumberOfValidChainsets() != 1:
            raise ValueError("expected a single blend chain")
        collector, _ = builder.GetChainset(0)
        edges = collector.GetObjects()
        if len(edges) != 1:
            raise ValueError("expected a single blend edge")
        params, radii, points, external = builder.GetVariableRadiusDataNew(edges[0])
        expected = sorted([p["start_radius"], p["end_radius"]])
        if (len(params) != 2 or len(radii) != 2 or any(points) or any(external)
                or sorted(x.Value for x in params) != [0., 100.]
                or not all(_close(a, b, 1e-6) for a, b in zip(sorted(x.Value for x in radii), expected))):
            raise ValueError("blend endpoint controls changed")
    finally:
        builder.Destroy()


def _end_radius(m, edges, point, axis, radius):
    # NX can represent an end arc as an ellipse. Check both setbacks, the
    # quarter-arc length and actual intermediate points on that trimmed edge.
    found = []
    for edge in edges:
        a, b = [_sub(v, point) for v in _vertices(edge)]
        if (not _close(_dot(a, axis), 0) or not _close(_dot(b, axis), 0)
                or not _close(_norm(a), radius) or not _close(_norm(b), radius)
                or not _close(_dot(_unit(a), _unit(b)), 0.)
                or not _close(edge.GetLength(), math.pi*radius/2, .001)):
            continue
        for angle in (30., 45., 60.):
            t = math.radians(angle)
            sample = [x+y*(1-math.cos(t))+z*(1-math.sin(t)) for x, y, z in zip(point, a, b)]
            if m.AskPointContainment(sample, edge.Tag) != 1:
                break
        else:
            found.append(2*edge.GetLength()/math.pi)
    if len(found) != 1:
        raise ValueError("missing or ambiguous blend end section")
    return found[0]


def _blends(part):
    return [ft for ft in part.Features if ft.FeatureType == "BLEND" and not ft.Suppressed]


def verify(nx, session, spec):
    """Check both native controls and the two resulting quarter sections after reopen."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    features = _blends(part)
    if not features:
        raise ValueError("missing native edge blend")
    ft = features[-1]
    faces = list(ft.GetFaces())
    if len(faces) != 1:
        raise ValueError("expected a single blend face")
    _controls(part, ft, p)
    edges = list(faces[0].GetEdges())
    axis = _unit(_sub(p["end"], p["start"]))
    measured = {}
    for k in ("start", "end"):
        if uf.Modeling.AskPointContainment(p[k], body.Tag) != 2:
            raise ValueError("expected a cut convex edge")
        measured[k] = _end_radius(uf.Modeling, edges, p[k], axis, p[k+"_radius"])
    return dict(kind="native_variable_blend", spec=p, verified=True, native_type="BLEND",
                radii_mm=measured, scope="latest_blend_controls_and_end_sections")


def apply(nx, session, spec):
    """Add the blend inside an undo mark and reject concave or clipped results."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    edge, first, last = _select(nx, uf.Modeling, body, p)
    before = solid_ops.measure(uf, body)
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK variable edge blend")
    try:
        _create(nx, part, edge, first, last)
        if not session.Parts.Work or session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed")
        report = verify(nx, session, p)
        after = solid_ops.measure(uf, _context(nx, session)[1])
        loss = before["volume_mm3"] - after["volume_mm3"]
        if not math.isfinite(loss) or loss <= 0:
            raise RuntimeError("expected material removal")
        report["measured_removed_mm3"] = loss
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
