# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native Delete Face + Heal of one intact cylindrical through hole in a job copy."""
import math

import direct_edit776 as copy_edit
import solid_ops
from thread_ops776 import _centre, _close, _dot, _offset, _same, _unit


def _delta(p):
    return math.pi*(p["diameter"]/2)**2*p["depth"]


def _end(p):
    return _offset(p["origin"], p["axis"], p["depth"])


def validate(spec):
    """Origin is the entry centre. Axis points toward the opposite planar opening."""
    if type(spec) is not dict or set(spec) != {
            "origin", "axis", "depth", "diameter", "before_mm3", "after_mm3"}:
        raise ValueError("invalid through-hole removal fields")
    p = dict(origin=solid_ops.vector(spec["origin"]), axis=solid_ops.axis(spec["axis"]),
             diameter=float(solid_ops.scalar(spec["diameter"], .05)),
             depth=float(solid_ops.scalar(spec["depth"], .05)))
    solid_ops.vector(_end(p))
    for key in ("before_mm3", "after_mm3"):
        v = spec[key]
        if type(v) not in (int, float) or not 0 < v <= 1e16:
            raise ValueError("expected finite positive volumes")
        p[key] = float(v)
    if not math.isclose(p["after_mm3"]-p["before_mm3"], _delta(p), rel_tol=1e-6, abs_tol=1e-7):
        raise ValueError("volume difference does not match a full cylindrical hole")
    return p


def _select(nx, uf, body, p):
    """Require a single internal cylinder bounded by two complete circular rims."""
    m, axis, radius = uf.Modeling, p["axis"], p["diameter"]/2
    candidates = []
    for fc in body.GetFaces():
        kind, _, direction, _, r, _, sense = m.AskFaceData(fc.Tag)
        if (kind != 16 or sense != -1 or not _close(radius, r)
                or not _close(abs(_dot(direction, axis)), 1., 1e-8)):
            continue
        edges = list(fc.GetEdges())
        if len(edges) != 2:
            continue
        circles = [(_centre(nx, uf, e, radius, axis), e) for e in edges]
        measured = []
        for point, sign in ((p["origin"], -1), (_end(p), 1)):
            match = [(c, e) for c, e in circles if c is not None and _same(point, c)]
            if len(match) != 1:
                break
            centre, edge = match[0]
            others = [f for f in edge.GetFaces() if f.Tag != fc.Tag]
            if len(others) != 1:
                break
            data = m.AskFaceData(others[0].Tag)
            if data[0] != 22 or not _close(_dot(data[2], axis), sign, 1e-8):
                break
            measured.extend(centre)
        else:
            candidates.append((fc, measured+[2*r]))
    if len(candidates) != 1:
        raise ValueError("expected one intact through hole between parallel planes")
    return candidates[0]


def _probe(m, body, p, filled):
    axis = p["axis"]
    ref = [1., 0., 0.] if abs(axis[0]) < .8 else [0., 1., 0.]
    u = _unit(_offset(ref, axis, -_dot(axis, ref)))
    v = [axis[i-2]*u[i-1]-axis[i-1]*u[i-2] for i in range(3)]
    # In addition to the axis, sample a ring near the former wall.
    for radial in ([0., 0., 0.], u, [-x for x in u], v, [-x for x in v]):
        origin = _offset(p["origin"], radial, .45*p["diameter"])
        h = p["depth"]
        for t, final_state in ((-.005, 2), (0., 3), (.005, 1), (.5*h, 1),
                               (h-.005, 1), (h, 3), (h+.005, 2)):
            if m.AskPointContainment(_offset(origin, axis, t), body.Tag) != (final_state if filled else 2):
                raise ValueError("unexpected material at hole or end section")


def _create(nx, part, wall, measured):
    b = part.Features.CreateDeleteFaceBuilder(nx.Features.Feature.Null)
    try:
        b.Type = b.SelectTypes.Face
        b.Heal = True
        if hasattr(b, "AllowPartialDelete"):
            b.AllowPartialDelete = False
        b.FaceCollector.ReplaceRules([part.ScRuleFactory.CreateRuleFaceDumb([wall])], False)
        if [f.Tag for f in b.FaceCollector.GetObjects()] != [wall.Tag]:
            raise ValueError("delete selection changed")
        feature = b.CommitFeature()
    finally:
        b.Destroy()
    if not feature or feature.FeatureType != "DELETE FACE":
        raise RuntimeError("native deletion failed")
    # NX invalidates the removed cylinder. Store only measured rim centres
    # and diameter on the new feature to bind reopen checks to this hole.
    for index, value in enumerate(measured):
        feature.SetUserAttribute("NXAK_RIM_%d" % index, -1, float(value), nx.Update.Option.Now)
    return feature.Tag


def _verify(nx, session, p, created=None):
    part, body, uf = copy_edit._context(nx, session)
    active = [ft for ft in part.Features if ft.FeatureType == "DELETE FACE" and not ft.Suppressed]
    if not active or (created is not None and active[-1].Tag != created):
        raise ValueError("missing active face deletion")
    ft = active[-1]
    for i, value in enumerate(p["origin"]+_end(p)+[p["diameter"]]):
        if not _close(ft.GetRealUserAttribute("NXAK_RIM_%d" % i, -1), value):
            raise ValueError("removed hole location or diameter mismatch")
    b = part.Features.CreateDeleteFaceBuilder(ft)
    try:
        if (b.Type != b.SelectTypes.Face or not b.Heal or getattr(b, "AllowPartialDelete", False)
                or len(b.FaceCollector.GetObjects()) != 1):
            raise ValueError("expected a single healed face deletion")
    finally:
        b.Destroy()
    caps = list(ft.GetFaces())
    if len(caps) != 2:
        raise ValueError("expected two healed planes")
    for point, normal in ((p["origin"], [-x for x in p["axis"]]), (_end(p), p["axis"])):
        face, _ = copy_edit._select(uf.Modeling, body, point, normal)
        if face.Tag not in [cap.Tag for cap in caps]:
            raise ValueError("wrong healed face")
    _probe(uf.Modeling, body, p, True)
    final = solid_ops.measure(uf, body, precision=.99999999)
    if not math.isclose(final["volume_mm3"], p["after_mm3"], rel_tol=1e-6):
        raise ValueError("healed volume mismatch")
    return dict(verified=True, native_type="DELETE FACE", hole_removed=True,
                diameter=p["diameter"], depth=p["depth"], volume_mm3=final["volume_mm3"],
                after_mm3=final["volume_mm3"]), final


def verify(nx, session, spec):
    return _verify(nx, session, validate(spec))[0]


def apply(nx, session, spec):
    p = validate(spec)
    part, body, uf = copy_edit._context(nx, session)
    wall, measured = _select(nx, uf, body, p)
    _probe(uf.Modeling, body, p, False)
    before = solid_ops.measure(uf, body, precision=.99999999)
    if not math.isclose(before["volume_mm3"], p["before_mm3"], rel_tol=1e-6):
        raise ValueError("source volume mismatch")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK heal through hole")
    try:
        tag = _create(nx, part, wall, measured)
        if not session.Parts.Work or session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed")
        report, after = _verify(nx, session, p, tag)
        delta = after["volume_mm3"]-before["volume_mm3"]
        d = p["diameter"]
        area_change = math.pi*d*(d/2-p["depth"])
        if (not math.isclose(delta, _delta(p), rel_tol=1e-6, abs_tol=1e-7)
                or after["face_count"] != before["face_count"]-1
                or after["edge_count"] != before["edge_count"]-2
                or not math.isclose(after["area_mm2"]-before["area_mm2"], area_change,
                                    rel_tol=1e-6, abs_tol=1e-6)):
            raise ValueError("healing changed unexpected geometry")
        report.update(before_mm3=before["volume_mm3"], volume_change_mm3=delta)
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
