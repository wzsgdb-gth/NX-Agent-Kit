# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Bounded metric symbolic threads on intact cylindrical faces (NX Journal).

No source or expression strings accepted. The caller owns the isolated part
or a reviewed undo scope and all I/O. A symbolic thread does not cut teeth.
"""
import math

import solid_ops


_TOL = 1e-4
_REQUIRED = {"origin", "axis", "major", "minor", "pitch", "internal"}


def _number(x, minimum=0.001):
    if type(x) not in (int, float) or not minimum <= x <= 100000:
        raise ValueError("expected a bounded finite thread dimension")
    return float(x)


def _vector(x):
    if type(x) not in (tuple, list) or len(x) != 3:
        raise ValueError("expected three coordinates")
    return [_number(v, -100000) for v in x]


def _unit(v):
    norm = math.sqrt(sum(x*x for x in v))
    if not math.isfinite(norm) or norm < 1e-8:
        raise ValueError("invalid axis")
    return [x/norm for x in v]


def validate(spec):
    """origin is the start circle centre. axis points into the thread.

    Diameters and length are millimetres. Omit length for a full thread.
    This checks dimensions, not conformance to a manufacturing standard.
    """
    if (type(spec) is not dict or not _REQUIRED <= spec.keys()
            or spec.keys() - _REQUIRED - {"hand", "length"}):
        raise ValueError("invalid thread fields")
    hand = spec.get("hand", "right")
    if type(spec["internal"]) is not bool or type(hand) is not str or hand not in ("left", "right"):
        raise ValueError("invalid thread type or handedness")
    p = {k: _number(spec[k]) for k in ("major", "minor", "pitch")}
    if p["major"] - p["minor"] <= _TOL or p["pitch"] >= p["major"]:
        raise ValueError("invalid thread diameters or pitch")
    if "length" in spec:
        p["length"] = _number(spec["length"])
        if p["length"] < p["pitch"]:
            raise ValueError("expected at least one turn")
    p.update(origin=_vector(spec["origin"]), axis=_unit(_vector(spec["axis"])),
             hand=hand, internal=spec["internal"])
    return p


def _close(a, b, tol=_TOL):
    return abs(a-b) <= tol


def _same(a, b):
    return len(a) == len(b) == 3 and all(_close(x, y) for x, y in zip(a, b))


def _offset(p, v, length):
    return [a+b*length for a, b in zip(p, v)]


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _centre(nx, uf, edge, radius, axis):
    if edge.SolidEdgeType != nx.Edge.EdgeType.Circular:
        return None
    arc = uf.Curve.AskArcData(edge.Tag)
    # ArcCenter is in the edge's own coordinate system, not absolute.
    mat = uf.Csys.AskMatrixValues(arc.MatrixTag)
    if (not _close(arc.Radius, radius) or not _close(edge.GetLength(), 2*math.pi*radius)
            or not _close(abs(_dot(mat[6:9], axis)), 1, 1e-8)):
        return None
    return [_dot(mat[i::3], arc.ArcCenter) for i in range(3)]


def _support(nx, uf, body, p):
    axis, origin = p["axis"], p["origin"]
    radius = p["minor" if p["internal"] else "major"]/2
    sense = -1 if p["internal"] else 1
    m = uf.Modeling
    matches = []
    for face in body.GetFaces():
        kind, _, direction, _, r, _, normal = m.AskFaceData(face.Tag)
        if (kind != 16 or normal != sense or not _close(r, radius)
                or not _close(abs(_dot(direction, axis)), 1, 1e-8)):
            continue
        edges = list(face.GetEdges())
        if len(edges) != 2:
            continue
        centres = [_centre(nx, uf, e, r, axis) for e in edges]
        if None in centres:
            continue
        for i, point in enumerate(centres):
            if not _same(point, origin):
                continue
            end = centres[1-i]
            span = _dot([a-b for a, b in zip(end, origin)], axis)
            if (not _same(end, _offset(origin, axis, span)) or span + _TOL < p["pitch"]
                    or p.get("length", span) > span + _TOL):
                continue
            for adjacent in edges[i].GetFaces():
                data = m.AskFaceData(adjacent.Tag)
                if data[0] == 22 and _close(abs(_dot(data[2], axis)), 1, 1e-8):
                    matches.append((face.Tag, adjacent.Tag, span))
    if len(matches) != 1:
        raise ValueError("expected one full cylindrical face and planar entry, check depth and axis")

    # NX 1872 can report inconsistent InternalThread flags on repeated UF
    # inquiry. Require matching face sense and independent material evidence.
    cyl, start, span = matches[0]
    i = min(range(3), key=lambda j: abs(axis[j]))
    radial = _unit([(1 if j == i else 0) - axis[i]*axis[j] for j in range(3)])
    mid = _offset(origin, axis, span/2)
    for step, expected in ((-sense, 1), (sense, 2)):
        pt = _offset(mid, radial, radius + step * min(.005, radius/10))
        if m.AskPointContainment(pt, body.Tag) != expected:
            raise ValueError("cylinder material side mismatch")
    return cyl, start, span


def _modern_data(nx, part, feature):
    # NX 2007+ no longer exports the UF thread constructor. Its legacy
    # inquiry may still exist but rejects newer ThreadBuilder features.
    t = part.Features.CreateThreadBuilder(feature)
    try:
        T = nx.Features.ThreadBuilder
        d = dict(cyl=t.CylindricalFace.Value.Tag, start=t.StartObject.Value.Tag,
                 internal=t.IsInternalThread, reverse=t.ReverseThreadDirection,
                 right=t.ThreadHandedness == T.Handedness.RightHand,
                 left=t.ThreadHandedness == T.Handedness.LeftHand,
                 full=t.ThreadLimit == T.LimitOption.Full,
                 fixed=t.ThreadLimit == T.LimitOption.Value,
                 symbolic=t.ThreadType == T.Type.Symbolic,
                 manual=t.ThreadInput == T.Input.Manual, method=t.ThreadMethod,
                 starts=t.NumStarts, tapered=t.TaperedValue,
                 Pitch=t.PitchExp.Value, Length=t.ThreadLength.Value,
                 Angle=t.AngleExp.Value, MajorDia=t.MajorDiameterExp.Value,
                 MinorDia=t.MinorDiameterExp.Value,
                 TappedDia=(t.TapDrillDiameterExp if t.IsInternalThread
                            else t.ShaftDiameterExp).Value)
        return d
    finally:
        t.Destroy()


def _modern_create(nx, part, cyl, start, reverse, p):
    T = nx.Features.ThreadBuilder
    faces = {f.Tag: f for f in next(iter(part.Bodies)).GetFaces()}
    t = part.Features.CreateThreadBuilder(nx.Features.Thread.Null)
    try:
        t.ThreadType = T.Type.Symbolic
        t.ThreadInput = T.Input.Manual
        t.MatchThreadSizeToCylinder = False
        t.ThreadMethod = "Cut"
        t.ThreadStandard = "Metric"
        t.CylindricalFace.Value = faces[cyl]
        t.StartObject.Value = faces[start]
        t.ReverseThreadDirection = reverse
        t.ThreadHandedness = T.Handedness.RightHand if p["hand"] == "right" else T.Handedness.LeftHand
        t.ThreadLimit = T.LimitOption.Value if "length" in p else T.LimitOption.Full
        t.MajorDiameterExp.RightHandSide = solid_ops.length(p["major"])
        t.MinorDiameterExp.RightHandSide = solid_ops.length(p["minor"])
        t.PitchExp.RightHandSide = solid_ops.length(p["pitch"])
        t.TapDrillDiameterExp.RightHandSide = solid_ops.length(p["minor"])
        t.ShaftDiameterExp.RightHandSide = solid_ops.length(p["major"])
        t.AngleExp.RightHandSide = "60"
        if "length" in p:
            t.ThreadLength.RightHandSide = solid_ops.length(p["length"])
        if not t.Validate():
            raise ValueError("thread builder rejected specification")
        return t.CommitFeature().Tag
    finally:
        t.Destroy()


def _modern_verify(data, start, reverse, p):
    if (data["start"] != start or data["internal"] != p["internal"]
            or data["reverse"] != reverse or not data[p["hand"]]
            or not data["fixed" if "length" in p else "full"]
            or not data["symbolic"] or not data["manual"] or data["method"] != "Cut"
            or data["starts"] != 1 or data["tapered"]):
        raise ValueError("thread placement, depth mode or type mismatch")
    for key, expected in _dimensions(p).items():
        if not _close(data[key], expected, 1e-6):
            raise ValueError("thread expression mismatch: " + key)


def _verify_uf(feature, data, start, p):
    if (data.StartFace != start or not _same(data.AxisDirection, p["axis"])
            or data.Rotation != (2 if p["hand"] == "left" else 1)
            or data.NumStarts != 1 or data.Tapered != 0 or data.IncludeInstances != 0
            or data.LengthFlag != int("length" not in p)
            or data.Form != "Metric" or data.Method != "Cut"):
        raise ValueError("thread placement, depth mode or type mismatch")
    values = {e.Name: e.Value for e in feature.GetExpressions()}
    for key, expected in _dimensions(p).items():
        name = getattr(data, key).partition("=")[0].strip()
        if name not in values or not _close(values[name], expected, 1e-6):
            raise ValueError("thread expression mismatch: " + key)


def _create_uf(nx, uf, cyl, start, span, p):
    data = nx.UF.Modl.SymbThreadData()
    data.CylFace, data.StartFace, data.AxisDirection = cyl, start, p["axis"]
    data.Rotation = 2 if p["hand"] == "left" else 1
    data.InternalThread = p["internal"]
    data.LengthFlag = int("length" not in p)
    data.Length = solid_ops.length(span)
    data.Form, data.Method = "Metric", "Cut"
    data.NumStarts = 1
    for key, value in _dimensions(p).items():
        setattr(data, key, solid_ops.length(value))
    return uf.Modeling.CreateSymbThread(data)


def _context(nx, session, p):
    part = session.Parts.Work
    if (not part or not session.Parts.Display or part.Tag != session.Parts.Display.Tag
            or part.PartUnits != nx.BasePart.Units.Millimeters or part.ComponentAssembly.RootComponent):
        raise ValueError("expected a displayed standalone metric part")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected a single solid")
    uf = nx.UF.UFSession.GetUFSession()
    cyl, start, span = _support(nx, uf, bodies[0], p)
    modern = not callable(getattr(uf.Modeling, "CreateSymbThread", None))
    if modern and not callable(getattr(part.Features, "CreateThreadBuilder", None)):
        raise ValueError("symbolic threads unavailable on this build")
    face_data = uf.Modeling.AskFaceData(cyl)
    reverse = _dot(face_data[2], p["axis"]) * face_data[6] < 0
    found = []
    for feature in part.Features:
        if feature.FeatureType == "SYMBOLIC_THREAD" and not feature.Suppressed:
            if modern:
                data = _modern_data(nx, part, feature)
                on_cylinder = data["cyl"] == cyl
            else:
                data = uf.Modeling.AskSymbThreadParms(feature.Tag)
                on_cylinder = data.CylFace == cyl
            if on_cylinder:
                found.append((feature, data))
    return part, uf, cyl, start, span, found, modern, reverse


def _dimensions(p):
    values = dict(MajorDia=p["major"], MinorDia=p["minor"], Pitch=p["pitch"],
                  TappedDia=p["minor" if p["internal"] else "major"], Angle=60.)
    if "length" in p:
        values["Length"] = p["length"]
    return values


def verify(nx, session, spec):
    """Re-select geometry and check the active feature, including after reopening."""
    p = validate(spec)
    _, _, _, start, span, found, modern, reverse = _context(nx, session, p)
    if len(found) != 1:
        raise ValueError("missing or ambiguous symbolic thread")
    feature, data = found[0]
    if modern:
        _modern_verify(data, start, reverse, p)
    else:
        _verify_uf(feature, data, start, p)
    return dict(kind="symbolic_thread", spec=p, length_mm=p.get("length", span),
                cylinder_length_mm=span, verified=True, material_side_verified=True,
                helical_cut=False, backend="ThreadBuilder" if modern else "UF")


def apply(nx, session, spec):
    """Apply a single thread without saving. Roll back if postconditions fail."""
    p = validate(spec)
    part, uf, cyl, start, span, found, modern, reverse = _context(nx, session, p)
    if found:
        raise ValueError("cylinder already threaded")
    before = solid_ops.measure(uf, next(iter(part.Bodies)))
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK symbolic thread")
    try:
        if modern:
            tag = _modern_create(nx, part, cyl, start, reverse, p)
        else:
            tag = _create_uf(nx, uf, cyl, start, span, p)
        if not tag or session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("thread creation or work part changed")
        report = verify(nx, session, p)
        after = solid_ops.measure(uf, next(iter(part.Bodies)))
        if (not _close(before["volume_mm3"], after["volume_mm3"])
                or not _close(before["area_mm2"], after["area_mm2"])
                or before["face_count"] != after["face_count"]):
            raise RuntimeError("symbolic thread changed solid geometry")
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
