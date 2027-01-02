# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native single-start 60 degree external helical cuts on an intact cylinder.

The caller owns the reviewed work part and all file operations. No arbitrary
expressions. No standards/tolerance class or manufacturing certification.
"""
import math

import solid_ops
import thread_ops776 as sym


def validate(spec):
    p = sym.validate(spec)
    if p["internal"] or "length" not in p:
        raise ValueError("detailed thread requires external cylinder and explicit length")
    pitch = p["pitch"]
    depth = (p["major"]-p["minor"])/2
    if (not .5 <= pitch <= 20 or p["major"] < pitch*3
            or not .4 <= depth/pitch <= .65 or not 4 <= p["length"]/pitch <= 40):
        raise ValueError("unsupported thread pitch, depth, diameter or turn count")
    return p


def _frame(axis):
    i = min(range(3), key=lambda k: abs(axis[k]))
    u = sym._unit([(1 if j == i else 0)-axis[i]*axis[j] for j in range(3)])
    v = [axis[j-2]*u[j-1]-axis[j-1]*u[j-2] for j in range(3)]
    return u, v


def _native(nx, part, cyl, start, reverse, p):
    T = nx.Features.ThreadBuilder
    faces = {f.Tag: f for f in next(iter(part.Bodies)).GetFaces()}
    b = part.Features.CreateThreadBuilder(nx.Features.Thread.Null)
    try:
        b.ThreadType = T.Type.Detailed
        b.ThreadInput = T.Input.Manual
        b.MatchThreadSizeToCylinder = False
        b.ThreadMethod = "Cut"
        b.ThreadStandard = "Metric"
        b.CylindricalFace.Value = faces[cyl]
        b.StartObject.Value = faces[start]
        b.ReverseThreadDirection = reverse
        b.ThreadHandedness = T.Handedness.RightHand if p["hand"] == "right" else T.Handedness.LeftHand
        b.ThreadLimit = T.LimitOption.Value
        b.MajorDiameterExp.RightHandSide = solid_ops.length(p["major"])
        b.MinorDiameterExp.RightHandSide = solid_ops.length(p["minor"])
        b.PitchExp.RightHandSide = solid_ops.length(p["pitch"])
        b.ShaftDiameterExp.RightHandSide = solid_ops.length(p["major"])
        b.AngleExp.RightHandSide = "60"
        b.ThreadLength.RightHandSide = solid_ops.length(p["length"])
        if not b.Validate():
            raise ValueError("detailed thread builder rejected dimensions")
        return b.CommitFeature()
    finally:
        b.Destroy()


def _sections(p):
    u, v = _frame(p["axis"])
    pitch = p["pitch"]
    root = p["minor"]/2
    crest = p["major"]/2
    extension = min(.05, pitch*.03)
    # 1/8 pitch crest land, straight 60-degree flanks, flat root.
    half = pitch*7/16
    inner = half-(crest-root)/math.sqrt(3)
    outer = half+extension/math.sqrt(3)
    profile = [(root, -inner), (root, inner), (crest+extension, outer), (crest+extension, -outer)]
    turns = p["length"]/pitch
    count = math.ceil(turns*24)
    sign = 1 if p["hand"] == "right" else -1
    for k in range(count+1):
        theta = sign*math.tau*turns*k/count
        ray = [a*math.cos(theta)+b*math.sin(theta) for a, b in zip(u, v)]
        centre = sym._offset(p["origin"], p["axis"], p["length"]*k/count)
        yield [sym._offset(sym._offset(centre, ray, r), p["axis"], z) for r, z in profile]


def _loft(nx, part, body, p):
    # Earlier releases lack ThreadBuilder. Use a native through-curves
    # solid, preserving the axial section instead of transporting a frame.
    b = part.Features.CreateThroughCurvesBuilder(nx.Features.ThroughCurves.Null)
    try:
        b.BodyPreference = b.BodyPreferenceTypes.Solid
        b.PositionTolerance = .001
        b.Alignment.AlignType = b.Alignment.Type.Parameter
        sections = []
        for points in _sections(p):
            pts = [nx.Point3d(*x) for x in points]
            lines = [part.Curves.CreateLine(a, c) for a, c in zip(pts, pts[1:]+pts[:1])]
            sec = part.Sections.CreateSection(.001, .001, .5)
            rule = part.ScRuleFactory.CreateRuleCurveDumb(lines)
            sec.AddToSection([rule], lines[0], nx.NXObject.Null, nx.NXObject.Null,
                             pts[0], nx.Section.Mode.Create)
            b.SectionsList.Append(sec)
            for line in lines:
                line.Blank()
            sections.append(sec)
        b.Alignment.SetSections(sections)
        if not b.Validate():
            raise ValueError("helical loft validation failed")
        cutter, = b.CommitFeature().GetBodies()
    finally:
        b.Destroy()
    solid_ops.combine(nx, part, body, cutter, "subtract")


def _geometry(m, body_tag, p):
    # Paired axial scans locate actual tooth roots. A quarter-turn scan
    # distinguishes handedness even when a full pitch repeats identically.
    pitch, axis = p["pitch"], p["axis"]
    r0, r1 = p["minor"]/2, p["major"]/2
    mid = (r0+r1)/2
    eps = min(.02, pitch*.025)

    def occupied(v, z, radius):
        pt = sym._offset(sym._offset(p["origin"], axis, z), v, radius)
        status = m.AskPointContainment(pt, body_tag)
        if status not in (1, 2, 3):
            raise ValueError("thread containment unavailable")
        return status == 1

    def inspect(v):
        samples = 64
        flags = [occupied(v, pitch*(.5+i/samples), mid) for i in range(samples*3)]
        edges = [i for i in range(1, len(flags)) if flags[i-1] != flags[i]]
        if len(edges) not in (5, 6):
            raise ValueError("missing helical tooth transitions")
        if flags[edges[0]]:
            edges = edges[1:]
        roots = []
        for a, b in zip(edges[::2], edges[1::2]):
            if not .32 <= (b-a)/samples <= .72:
                raise ValueError("thread width outside expected range")
            z = pitch*(.5 + (a+b-1)/(2*samples))
            for radius, material in ((r0-eps, True), (r0+eps, False)):
                if occupied(v, z, radius) != material:
                    raise ValueError("thread root diameter mismatch")
            for radius, material in ((r1-eps, True), (r1+eps, False)):
                if occupied(v, z+pitch/2, radius) != material:
                    raise ValueError("thread crest diameter mismatch")
            roots.append(z)
        return roots

    u, v = _frame(axis)
    first, second = inspect(u), inspect(v)
    steps = [b-a for row in (first, second) for a, b in zip(row, row[1:])]
    if not all(sym._close(x, pitch, pitch/50) for x in steps):
        raise ValueError("geometric pitch mismatch")
    offset = ((second[0]-first[0])/pitch+.5)%1-.5
    if not sym._close(offset, .25 if p["hand"]=="right" else -.25, .025):
        raise ValueError("geometric handedness mismatch")
    return dict(measured_pitch_mm=sum(steps)/len(steps), quarter_turn_mm=offset*pitch,
                radius_tolerance_mm=eps, roots_checked=len(first)+len(second))


def _match_loft(part, feature, p):
    b = part.Features.CreateThroughCurvesBuilder(feature)
    try:
        if b.SectionsList.Length != 1 + math.ceil(p["length"]/p["pitch"]*24):
            return False
        for k, points in enumerate(_sections(p)):
            lines = b.SectionsList.FindItem(k).GetOutputCurves()
            if len(lines) != 4:
                return False
            expected = list(zip(points, points[1:]+points[:1]))
            for line in lines:
                if not hasattr(line, "StartPoint"):
                    return False
                a, c = ([pt.X, pt.Y, pt.Z] for pt in (line.StartPoint, line.EndPoint))
                for left, right in expected:
                    if ((sym._same(a, left) and sym._same(c, right))
                            or (sym._same(c, left) and sym._same(a, right))):
                        expected.remove((left, right))
                        break
                else:
                    return False
        return True
    finally:
        b.Destroy()


def _match_thread(nx, part, m, feature, p):
    data = sym._modern_data(nx, part, feature)
    if (data["symbolic"] or data["internal"] or not data[p["hand"]] or not data["fixed"]
            or data["tapered"] or not data["manual"] or data["method"] != "Cut"
            or data["starts"] != 1):
        return False
    if any(not sym._close(data[k], v, 1e-6) for k, v in sym._dimensions(p).items()):
        return False
    kind, centre, axis, _, radius, _, sense = m.AskFaceData(data["cyl"])
    plane, point, normal = m.AskFaceData(data["start"])[:3]
    if (kind != 16 or plane != 22 or sense != 1 or not sym._close(radius, p["major"]/2)
            or not sym._same(sym._offset([0., 0., 0.], axis, -1 if data["reverse"] else 1), p["axis"])
            or not sym._close(abs(sym._dot(normal, axis)), 1., 1e-8)):
        return False
    depth = sym._dot([x-y for x, y in zip(point, centre)], axis)
    return sym._same(sym._offset(centre, axis, depth), p["origin"])


def verify(nx, session, spec):
    """Independently read native feature and sample the solid after a reopen."""
    p = validate(spec)
    part = session.Parts.Work
    if (not part or not session.Parts.Display or part.Tag != session.Parts.Display.Tag
            or part.PartUnits != nx.BasePart.Units.Millimeters or part.ComponentAssembly.RootComponent):
        raise ValueError("expected standalone displayed metric work part")
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected one solid")
    uf = nx.UF.UFSession.GetUFSession()
    found = []
    for feature in part.Features:
        if feature.Suppressed or feature.FeatureType not in ("THREADS", "SUBTRACT"):
            continue
        if feature.GetFeatureErrorMessages():
            raise ValueError("thread history has feature errors")
        if feature.FeatureType == "THREADS":
            if _match_thread(nx, part, uf.Modeling, feature, p):
                found.append("ThreadBuilder")
        else:
            for parent in feature.GetParents():
                if (parent.FeatureType == "THRU_CURVE" and not parent.Suppressed
                        and not parent.GetFeatureErrorMessages() and _match_loft(part, parent, p)):
                    found.append("ThroughCurves+Subtract")
    if len(found) != 1:
        raise ValueError("missing or ambiguous native helical thread")
    checks = _geometry(uf.Modeling, bodies[0].Tag, p)
    volume = solid_ops.measure(uf, bodies[0])["volume_mm3"]
    if not math.isfinite(volume) or volume <= 0:
        raise ValueError("invalid threaded body volume")
    return dict(kind="detailed_thread", spec=p, backend=found[0], verified=True, helical_cut=True,
                profile_angle_deg=60, volume_mm3=volume, **checks)


def apply(nx, session, spec):
    """Cut once, requiring an unthreaded cylinder and one pitch of runout."""
    p = validate(spec)
    part, uf, cyl, start, span, found, _, reverse = sym._context(nx, session, p)
    if found or p["length"] + p["pitch"] > span + 1.e-5:
        raise ValueError("expected unthreaded cylinder with one pitch of runout")
    body, = part.Bodies
    before = solid_ops.measure(uf, body)["volume_mm3"]
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK helical cut")
    try:
        if callable(getattr(part.Features, "CreateThreadBuilder", None)):
            _native(nx, part, cyl, start, reverse, p)
        else:
            _loft(nx, part, body, p)
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed")
        report = verify(nx, session, p)
        removed = before-report["volume_mm3"]
        limit = math.pi*(p["major"]**2-p["minor"]**2)*p["length"]/4
        if not .2*limit < removed < .9*limit:
            raise ValueError("removed volume inconsistent with a helical cut")
        report["removed_mm3"] = removed
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
