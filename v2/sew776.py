# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native sheet sew on an empty standalone metric part. No file operations.

One input patch per output face, no retained sheets or optimized-away seams.
Verify the solid again from geometry on reopen, not from transient NX tags.
"""
import hashlib
import json
import math

import surface776 as surface


def validate(spec):
    from sew_plan776 import validate as plan
    return plan(spec)


def _stations(patch, axis):
    knots = sorted(set(patch["knots_"+axis]))
    return [a+(b-a)*q for a, b in zip(knots, knots[1:]) for q in (.2, .5, .8)]


def _identity(p):
    encoded = json.dumps(p, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("ascii")
    n = len(p["sheets"])
    samples = sum(len(_stations(s, "u")) * len(_stations(s, "v")) for s in p["sheets"])
    return dict(kind="surface_sew", spec_sha256=hashlib.sha256(encoded).hexdigest(),
                verified=True, solid=True, solid_count=1, sheet_count=n, faces=n,
                samples=samples)


def _check_settings(p, report):
    # Read back the persisted feature, not just the startup options. Reject
    # booleans masquerading as a count and tolerate only representational drift.
    fixed = dict(input_kind="sheet", body_preference="solid",
                 output_multiple_sheets=False, unsewn_count=0)
    if any(type(report.get(k)) is not type(v) or report[k] != v for k, v in fixed.items()):
        raise ValueError("sew feature settings mismatch")
    tol = surface._value(report["tolerance_mm"], 0., 1.)
    if not math.isclose(tol, p["tolerance_mm"], rel_tol=1.e-10):
        raise ValueError("sew feature tolerance mismatch")


def _read_settings(nx, part, feature, p):
    # FeatureCollection.CreateSewBuilder(feature) opens an editor. Never
    # change, validate or commit it. Destroy before inspecting the final body.
    builder = part.Features.CreateSewBuilder(feature)
    try:
        settings = dict(
            input_kind="sheet" if builder.Type == nx.Features.SewBuilder.Types.Sheet else "other",
            body_preference=("solid" if builder.BodyPreference ==
                             nx.Features.SewBuilder.BodyPreferenceTypes.Solid else "other"),
            output_multiple_sheets=builder.OutputMultipleSheets,
            unsewn_count=len(list(builder.GetUnsewnBodies())),
            tolerance_mm=builder.Tolerance)
        _check_settings(p, settings)
        return settings
    finally:
        builder.Destroy()


def check_report(spec, evidence):
    p = validate(spec)
    fixed = _identity(p)
    measures = {"expected_mm3", "volume_mm3", "tolerance_mm", "max_error_mm",
                "input_kind", "body_preference", "output_multiple_sheets", "unsewn_count"}
    if (type(evidence) is not dict or set(evidence) != set(fixed) | measures
            or any(type(evidence[k]) is not type(v) or evidence[k] != v for k, v in fixed.items())):
        raise ValueError("invalid sew report")
    tol = p["tolerance_mm"]
    expected = p["expected_mm3"]
    _check_settings(p, evidence)
    surface._value(evidence["max_error_mm"], 0., tol)
    surface._value(evidence["expected_mm3"], expected, expected)
    measured = surface._value(evidence["volume_mm3"], 0., 1.e17)
    # An absolute floor can exceed an entire sub-mm solid's volume.
    if measured <= 0 or not math.isclose(measured, expected, rel_tol=1.e-6):
        raise ValueError("sew volume mismatch")
    return evidence


def _closed(m, body, n):
    faces = list(body.GetFaces())
    by_tag = {face.Tag: face for face in faces}
    if len(faces) != n or len(by_tag) != n:
        raise ValueError("sew changed patch count")
    incidence = {}
    for face in faces:
        if m.AskFaceSelfIntersect(face.Tag)[0] != 0:
            raise ValueError("self-intersecting sewn face")
        edges = [edge.Tag for edge in face.GetEdges()]
        if len(edges) != 4 or len(set(edges)) != 4:
            raise ValueError("expected four distinct edges per patch")
        for edge in edges:
            incidence.setdefault(edge, []).append(face.Tag)
    links = {tag: set() for tag in by_tag}
    for adjacent in incidence.values():
        if len(adjacent) != 2:
            raise ValueError("open or non-manifold sew boundary")
        a, b = adjacent
        links[a].add(b)
        links[b].add(a)
    seen, todo = set(), [faces[0].Tag]
    while todo:
        tag = todo.pop()
        if tag not in seen:
            seen.add(tag)
            todo.extend(links[tag]-seen)
    if seen != set(by_tag):
        raise ValueError("disconnected sew boundary")
    return faces


def _check_patches(m, faces, p):
    def residual(face, point):
        _, actual = m.AskFaceParm(face.Tag, point)
        if len(actual) != 3 or not all(map(math.isfinite, actual)):
            raise ValueError("invalid projected point")
        error = surface._distance(actual, point)
        if error > p["tolerance_mm"] or m.AskPointContainment(actual, face.Tag) not in (1, 3):
            return None
        return error

    used = set()
    worst = 0.
    for grid in p["sheets"]:
        us, vs = _stations(grid, "u"), _stations(grid, "v")
        seed = surface._evaluate(grid, us[len(us)//2], vs[len(vs)//2])
        matches = [fc for fc in faces if residual(fc, seed) is not None]
        if len(matches) != 1 or matches[0].Tag in used:
            raise ValueError("ambiguous or missing sewn face")
        face = matches[0]
        used.add(face.Tag)
        for u in us:
            for v in vs:
                err = residual(face, surface._evaluate(grid, u, v))
                if err is None:
                    raise ValueError("sewn surface deviation")
                worst = max(worst, err)
    return worst


def verify(nx, session, spec):
    """Check the actual saved/reopened part independently of construction data."""
    p = validate(spec)
    part, uf = surface._context(nx, session)
    bodies = list(part.Bodies)
    if (len(bodies) != 1 or not bodies[0].IsSolidBody or bodies[0].IsSheetBody
            or bodies[0].IsBlanked):
        raise ValueError("expected exactly one visible solid and no residual sheets")
    body = bodies[0]
    entries = list(part.Features)
    if (not entries or not isinstance(entries[-1], nx.Features.Sew)
            or any(f.Suppressed or f.GetFeatureErrorMessages() for f in entries)
            or [b.Tag for b in entries[-1].GetBodies()] != [body.Tag]):
        raise ValueError("expected a healthy native sew feature owning the solid")
    settings = _read_settings(nx, part, entries[-1], p)
    model = uf.Modeling
    faces = _closed(model, body, len(p["sheets"]))
    err = _check_patches(model, faces, p)
    measured = model.AskMassProps3d([body.Tag], 1, 1, 3, 1., 1, [.99999999]+[0.]*10)[0][1]*1000.
    if session.Parts.Work.Tag != part.Tag:
        raise RuntimeError("work part changed during sew inspection")
    evidence = dict(_identity(p), expected_mm3=p["expected_mm3"], volume_mm3=measured,
                    max_error_mm=err, **settings)
    return check_report(p, evidence)


def _commit(nx, part, sheets, tolerance):
    b = part.Features.CreateSewBuilder(nx.Features.Feature.Null)
    try:
        b.Type = nx.Features.SewBuilder.Types.Sheet
        b.BodyPreference = nx.Features.SewBuilder.BodyPreferenceTypes.Solid
        b.OutputMultipleSheets = False
        b.Tolerance = tolerance
        for prop in ("KeepTarget", "KeepTool", "OptimizeFaces"):
            if hasattr(b, prop):
                setattr(b, prop, False)
        if hasattr(b, "TargetBodiesCollector") and hasattr(b, "ToolBodiesCollector"):
            for collector, group in ((b.TargetBodiesCollector, sheets[:1]),
                                     (b.ToolBodiesCollector, sheets[1:])):
                rule = part.ScRuleFactory.CreateRuleBodyDumb(group, True)
                collector.ReplaceRules([rule], False)
        else:
            b.TargetBodies.Add(sheets[0])
            for sheet in sheets[1:]:
                b.ToolBodies.Add(sheet)
        if not math.isclose(b.Tolerance, tolerance, rel_tol=1.e-10) or not b.Validate():
            raise ValueError("sew settings rejected")
        feature = b.CommitFeature()
        if not feature or list(b.GetUnsewnBodies()):
            raise ValueError("sew left unjoined bodies")
    finally:
        b.Destroy()


def apply(nx, session, spec):
    """Create all source sheets and the native sew under one rollback mark."""
    p = validate(spec)
    part, _ = surface._context(nx, session)
    if list(part.Bodies) or list(part.Features):
        raise ValueError("sew requires an empty work part")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK sew")
    try:
        sheets = []
        for grid in p["sheets"]:
            sheet = surface._create_checked(nx, session, grid)
            if (session.Parts.Work.Tag != part.Tag or not sheet.IsSheetBody or sheet.IsSolidBody
                    or any(sheet.Tag == old.Tag for old in sheets)):
                raise ValueError("unexpected sew input or work part change")
            sheets.append(sheet)
        _commit(nx, part, sheets, p["tolerance_mm"])
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed during sew")
        report = verify(nx, session, p)
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
