# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native uniform inward shell on one standalone solid. No arbitrary selectors or I/O."""

import math

import solid_ops
from thread_ops776 import _close, _dot, _number, _offset, _unit, _vector


def validate(spec):
    """Openings are interior points on distinct planar caps. [] creates a closed shell.

    Each wall probe supplies an absolute point on the retained outer surface
    and a direction along the inward normal. Use millimetres throughout.
    """
    if type(spec) is not dict or set(spec) != {"thickness", "openings", "walls"}:
        raise ValueError("invalid shell fields")
    thickness = _number(spec["thickness"], .05)
    openings, walls = spec["openings"], spec["walls"]
    if type(openings) not in (list, tuple) or len(openings) > 6:
        raise ValueError("expected 0..6 interior points on planar caps")
    if type(walls) not in (list, tuple) or not 1 <= len(walls) <= 12:
        raise ValueError("expected 1..12 wall probes")
    points = [_vector(p) for p in openings]
    probes = []
    for item in walls:
        if type(item) is not dict or set(item) != {"origin", "axis"}:
            raise ValueError("invalid wall probe")
        probes.append(dict(origin=_vector(item["origin"]), axis=_unit(_vector(item["axis"]))))
    all_points = points + [w["origin"] for w in probes]
    if len({tuple(p) for p in all_points}) != len(all_points):
        raise ValueError("duplicate opening or probe")
    return dict(thickness=thickness, openings=points, walls=probes)


def _context(nx, session):
    part = session.Parts.Work
    display = session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected a single solid")
    return part, bodies[0], nx.UF.UFSession.GetUFSession()


def _shells(part):
    return [ft for ft in part.Features if ft.FeatureType == "SHELL" and not ft.Suppressed]


def _select(m, body, points):
    selected = []
    for point in points:
        faces = [face for face in body.GetFaces() if m.AskFaceData(face.Tag)[0] == 22
                 and m.AskPointContainment(point, face.Tag) == 1]
        if len(faces) != 1 or faces[0].Tag in {f.Tag for f in selected}:
            raise ValueError("ambiguous, missing or repeated planar cap")
        selected.extend(faces)
    return selected


def _check_probes(m, body, p, after):
    t = p["thickness"]
    for probe in p["walls"]:
        origin, axis = probe["origin"], probe["axis"]
        # UF point containment returns 3 on a boundary, 1 in material, 2 outside.
        samples = [(-.005, 2), (0., 3), (.005, 1), (t/2, 1), (t-.005, 1),
                   (t, 3 if after else 1), (t+.005, 2 if after else 1)]
        for offset, expected in samples:
            if m.AskPointContainment(_offset(origin, axis, offset), body.Tag) != expected:
                raise ValueError("shell stock, wall direction or thickness mismatch")


def _check_caps(m, body, tags, points):
    if len(points) != len(tags):
        raise ValueError("shell opening count mismatch")
    available = set(tags)
    for point in points:
        if m.AskPointContainment(point, body.Tag) != 2:
            raise ValueError("shell opening still contains material")
        candidates = []
        for tag in available:
            kind, anchor, normal, bounds, _, _, _ = m.AskFaceData(tag)
            if (kind == 22 and _close(_dot(point, normal), _dot(anchor, normal))
                    and all(bounds[i]-.001 <= x <= bounds[i+3]+.001 for i, x in enumerate(point))):
                candidates.append(tag)
        if len(candidates) != 1:
            raise ValueError("missing or ambiguous pierced face")
        available.remove(candidates[0])


def verify(nx, session, spec):
    """Recheck active native feature, declared cap locations and sampled wall thickness."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    shells = _shells(part)
    if len(shells) != 1:
        raise ValueError("expected one active native shell")
    feature = shells[0]
    data = uf.ModlFeatures.AskHollowData(feature.Tag, 1 if p["openings"] else 3)
    _, expr, count, tags, boundary_count, _, variable_count, _, _ = data
    values = {e.Name: e.Value for e in feature.GetExpressions()}
    key = expr.partition("=")[0].strip()
    if (key not in values or not _close(values[key], p["thickness"], 1e-6)
            or boundary_count or variable_count or count != len(p["openings"])):
        raise ValueError("shell expression or mode mismatch")
    _check_caps(uf.Modeling, body, tags or [], p["openings"])
    _check_probes(uf.Modeling, body, p, True)
    return dict(kind="native_shell", spec=p, verified=True, native_type="SHELL",
                openings_verified=count, wall_probes_verified=len(p["walls"]),
                thickness_mm=values[key], scope="native_feature_and_specified_probes")


def _create(nx, part, body, selected, thickness):
    builder = part.Features.CreateShellBuilder(nx.Features.Feature.Null)
    try:
        builder.Body = body
        builder.Tolerance = .01
        builder.TgtPierceOption = False
        builder.DefaultThicknessFlip = True
        builder.DefaultThickness.RightHandSide = solid_ops.length(thickness)
        if selected:
            collector = part.ScCollectors.CreateCollector()
            collector.ReplaceRules([part.ScRuleFactory.CreateRuleFaceDumb(selected)], False)
            builder.RemovedFacesCollector = collector
            actual = [face.Tag for face in builder.RemovedFacesCollector.GetObjects()]
            if sorted(actual) != sorted(face.Tag for face in selected):
                raise RuntimeError("shell cap selection changed")
        if not builder.CommitFeature():
            raise RuntimeError("shell commit failed")
    finally:
        builder.Destroy()


def apply(nx, session, spec):
    """Create an inward shell. Revert any failed build or postcondition."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    if _shells(part):
        raise ValueError("part already has an active shell")
    selected = _select(uf.Modeling, body, p["openings"])
    _check_probes(uf.Modeling, body, p, False)
    before = solid_ops.measure(uf, body)
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK inward shell")
    try:
        _create(nx, part, body, selected, p["thickness"])
        if not session.Parts.Work or session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed")
        report = verify(nx, session, p)
        after = solid_ops.measure(uf, _context(nx, session)[1])
        loss = before["volume_mm3"] - after["volume_mm3"]
        if not math.isfinite(loss) or loss <= 0:
            raise RuntimeError("inward shell did not remove material")
        report["measured_removed_mm3"] = loss
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
