# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native constant-radius rolling ball face blend between two adjacent planes."""
import math

import solid_ops
from thread_ops776 import _close, _dot, _number, _vector


def validate(spec):
    """Two retained face interior points (not edge indices), radius in mm, convex or concave."""
    if type(spec) is not dict or set(spec) != {"first", "second", "side", "radius"}:
        raise ValueError("invalid face blend fields")
    a, b = _vector(spec["first"]), _vector(spec["second"])
    if a == b or type(spec["side"]) is not str or spec["side"] not in ("convex", "concave"):
        raise ValueError("expected distinct points and a known blend side")
    return dict(first=a, second=b, radius=_number(spec["radius"], .05), side=spec["side"])


def _context(nx, session):
    part, display = session.Parts.Work, session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected a single solid")
    return part, bodies[0], nx.UF.UFSession.GetUFSession()


def _shared_line(nx, a, b):
    tags = {edge.Tag for edge in a.GetEdges()}
    common = [edge for edge in b.GetEdges() if edge.Tag in tags]
    if len(common) != 1 or common[0].SolidEdgeType != nx.Edge.EdgeType.Linear:
        raise ValueError("expected a unique shared straight edge")


def _select(m, body, p):
    faces = [face for face in body.GetFaces() if m.AskFaceData(face.Tag)[0] == 22]
    selected = []
    for k in ("first", "second"):
        found = [face for face in faces if m.AskPointContainment(p[k], face.Tag) == 1]
        if len(found) != 1:
            raise ValueError("missing or ambiguous planar support")
        selected.append(found[0])
    a, b = selected
    if a.Tag == b.Tag or _close(abs(_dot(m.AskFaceData(a.Tag)[2], m.AskFaceData(b.Tag)[2])), 1, 1e-8):
        raise ValueError("expected nonparallel planar supports")
    return selected


def _collector(part, face):
    c = part.ScCollectors.CreateCollector()
    c.ReplaceRules([part.ScRuleFactory.CreateRuleFaceDumb([face])], False)
    if [obj.Tag for obj in c.GetObjects()] != [face.Tag]:
        raise ValueError("face selection changed")
    return c


def _create(nx, part, faces, p):
    fb = nx.Features.FaceBlendBuilder
    b = part.Features.CreateFaceBlendBuilder(nx.Features.Feature.Null)
    try:
        b.FaceBlendDefineType = fb.DefiningType.BlendTwoFace
        b.BlendType = fb.Type.RollingBall
        b.CrossSectionType = fb.CrossSectionOption.Circular
        b.FirstFaceCollector = _collector(part, faces[0])
        b.SecondFaceCollector = _collector(part, faces[1])
        b.ReverseFirstFaceNormal = p["side"] == "convex"
        b.ReverseSecondFaceNormal = p["side"] == "convex"
        b.TrimInputFacesToBlendFaces = True
        b.SewAllFaces = True
        b.AddTangentFaces = False
        b.PropagatePastSharpEdges = False
        b.CircularCrossSection.SetRadius(solid_ops.length(p["radius"]))
        if not b.CommitFeature():
            raise RuntimeError("face blend commit failed")
    finally:
        b.Destroy()


def _controls(nx, part, ft, faces, p):
    fb = nx.Features.FaceBlendBuilder
    b = part.Features.CreateFaceBlendBuilder(ft)
    try:
        if (b.FaceBlendDefineType != fb.DefiningType.BlendTwoFace or b.BlendType != fb.Type.RollingBall
                or b.CrossSectionType != fb.CrossSectionOption.Circular
                or not _close(b.CircularCrossSection.Radius.Value, p["radius"], 1e-6)):
            raise ValueError("native face blend mode or radius mismatch")
        for c, face in zip((b.FirstFaceCollector, b.SecondFaceCollector), faces):
            if [obj.Tag for obj in c.GetObjects()] != [face.Tag]:
                raise ValueError("native face blend support mismatch")
    finally:
        b.Destroy()


def _geometry(nx, m, surface, faces, p):
    kind, centre, axis, _, radius, _, sense = m.AskFaceData(surface.Tag)
    wanted = 1 if p["side"] == "convex" else -1
    if kind != 16 or sense != wanted or not _close(radius, p["radius"]):
        raise ValueError("blend cylinder, side or radius mismatch")
    for plane in faces:
        _shared_line(nx, plane, surface)
        _, origin, normal, _, _, _, _ = m.AskFaceData(plane.Tag)
        # UF returns oriented normals for planes, including reversed cut faces.
        distance = _dot(centre, normal)-_dot(origin, normal)
        if not _close(distance, -wanted*radius) or not _close(_dot(axis, normal), 0., 1e-8):
            raise ValueError("blend surface not tangent to support plane")
    return radius


def verify(nx, session, spec):
    """Check the latest active FACE_BLEND, both collectors and measured cylinder tangency."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    faces = _select(uf.Modeling, body, p)
    blends = [ft for ft in part.Features if ft.FeatureType == "FACE_BLEND" and not ft.Suppressed]
    if not blends:
        raise ValueError("missing native face blend")
    ft = blends[-1]
    surfaces = list(ft.GetFaces())
    if len(surfaces) != 1:
        raise ValueError("expected a single blend surface")
    _controls(nx, part, ft, faces, p)
    r = _geometry(nx, uf.Modeling, surfaces[0], faces, p)
    return dict(kind="native_face_blend", spec=p, verified=True, native_type="FACE_BLEND",
                radius_mm=r, scope="latest_face_blend_controls_and_cylinder_tangency")


def apply(nx, session, spec):
    """Create one native face blend with rollback on build or verification error."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    faces = _select(uf.Modeling, body, p)
    _shared_line(nx, *faces)
    before = solid_ops.measure(uf, body)
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK face blend")
    try:
        _create(nx, part, faces, p)
        if not session.Parts.Work or session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed")
        report = verify(nx, session, p)
        after = solid_ops.measure(uf, _context(nx, session)[1])
        delta = after["volume_mm3"] - before["volume_mm3"]
        if not math.isfinite(delta) or (delta >= 0 if p["side"] == "convex" else delta <= 0):
            raise RuntimeError("face blend volume change inconsistent with side")
        report["volume_change_mm3"] = delta
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
