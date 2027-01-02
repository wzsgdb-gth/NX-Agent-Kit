# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native planar face draft for isolated metric parts, with geometric readback.

Callers own the authorized session and save/reopen policy. This operation
uses a neutral plane and one signed draft angle, with no automatic retries.
"""
import math

import solid_ops
from profile_ops776 import _context
from thread_ops776 import _close, _dot, _number, _offset, _same, _unit, _vector


def validate(spec):
    """Origin fixes a neutral plane perpendicular to axis. Units are mm and degrees.

    Select a point strictly inside each planar wall with its outward unit normal.
    A positive angle narrows the part toward +axis. The wall must survive at
    the selected height. The neutral plane may pass through the stock.
    """
    if type(spec) is not dict or set(spec) != {"origin", "axis", "angle", "faces"}:
        raise ValueError("invalid draft fields")
    faces = spec["faces"]
    if type(faces) is not list or not 1 <= len(faces) <= 32:
        raise ValueError("expected 1..32 draft faces")
    axis = _unit(_vector(spec["axis"]))
    angle = _number(spec["angle"], -75.)
    if not .01 <= abs(angle) <= 75.:
        raise ValueError("draft angle must have magnitude 0.01..75 degrees")
    p = dict(origin=_vector(spec["origin"]), axis=axis, angle=angle, faces=[])
    for face in faces:
        if type(face) is not dict or set(face) != {"point", "normal"}:
            raise ValueError("invalid draft selector")
        point = _vector(face["point"])
        normal = _unit(_vector(face["normal"]))
        if abs(_dot(normal, axis)) > 1e-8:
            raise ValueError("wall normal must be perpendicular to draft axis")
        if any(_same(point, f["point"]) for f in p["faces"]):
            raise ValueError("duplicate draft selector")
        p["faces"].append(dict(point=point, normal=normal))
    return p


def _target(p, selector):
    # The wall pivots about its intersection with the neutral plane. Compare
    # the point at unchanged axial height, not its orthogonal projection.
    point, normal, axis = selector["point"], selector["normal"], p["axis"]
    angle = math.radians(p["angle"])
    height = _dot(point, axis) - _dot(p["origin"], axis)
    new_point = _offset(point, normal, -math.tan(angle)*height)
    new_normal = [a*math.cos(angle) + b*math.sin(angle) for a, b in zip(normal, axis)]
    return dict(point=new_point, normal=new_normal)


def _select(m, body, selectors):
    planes = []
    for face in body.GetFaces():
        kind, location, direction, _, _, _, _ = m.AskFaceData(face.Tag)
        if kind == 22:
            planes.append((face.Tag, location, direction))
    chosen = []
    for selector in selectors:
        point, normal = selector["point"], selector["normal"]
        tags = [tag for tag, origin, direction in planes
                if _close(abs(_dot(direction, normal)), 1., 1e-10)
                and _close(_dot(origin, direction), _dot(point, direction), 1e-5)
                and m.AskPointContainment(point, tag) == 1]
        if len(tags) != 1 or tags[0] in chosen:
            raise ValueError("expected one unique planar wall per selector")
        if (m.AskPointContainment(_offset(point, normal, -.005), body.Tag) != 1
                or m.AskPointContainment(_offset(point, normal, .005), body.Tag) != 2):
            raise ValueError("draft wall material side mismatch")
        chosen.append(tags[0])
    return chosen


def verify(nx, session, spec):
    """Match the original neutral plane, direction, expression and all final walls."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    m, axis = uf.Modeling, p["axis"]
    targets = [_target(p, selector) for selector in p["faces"]]
    tags = set(_select(m, body, targets))
    candidates = [ft for ft in part.Features
                  if ft.FeatureType == "TAPER" and not ft.Suppressed
                  and {fc.Tag for fc in ft.GetFaces()} == tags]
    if len(candidates) != 1:
        raise ValueError("missing or ambiguous native draft")
    feature = candidates[0]
    if (not _same(m.AskFeatDirection(feature.Tag)[0], axis)
            or not _close(_dot(axis, p["origin"]), _dot(axis, m.AskFeatLocation(feature.Tag)))):
        raise ValueError("draft neutral plane or axis mismatch")
    key = uf.ModlFeatures.AskTaperParms(feature.Tag, 0).partition("=")[0].strip()
    values = {e.Name: e.Value for e in feature.GetExpressions()}
    if key not in values or not _close(p["angle"], values[key], 1e-6):
        raise ValueError("draft angle expression mismatch")
    return dict(kind="face_draft", spec=p, native_type="TAPER", verified=True,
                walls_checked=len(tags), checked_targets=targets)


def apply(nx, session, spec):
    """Create one native feature. Roll back on errors or failed postconditions."""
    p = validate(spec)
    part, body, uf = _context(nx, session)
    create = getattr(uf.ModlFeatures, "CreateFaceTaper", None)
    if not callable(create):
        raise RuntimeError("native face draft unavailable")
    tags = _select(uf.Modeling, body, p["faces"])
    before = solid_ops.measure(uf, body)
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK face draft")
    try:
        tag = create(p["origin"], p["axis"], solid_ops.length(p["angle"]), tags)
        if not tag or not session.Parts.Work or session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("native draft creation or work part changed")
        report = verify(nx, session, p)
        after = solid_ops.measure(uf, _context(nx, session)[1])
        report["volume_change_mm3"] = after["volume_mm3"] - before["volume_mm3"]
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
