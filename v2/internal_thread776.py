# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native single-start 60 degree internal helical cuts on a cylindrical bore.

The caller owns the reviewed work part and all file operations. No arbitrary
expressions. No standards/tolerance class or manufacturing certification.
"""
import math

import helix_ops776 as helix
import solid_ops
import thread_ops776 as sym


def validate(spec):
    p = sym.validate(spec)
    if not p["internal"] or "length" not in p:
        raise ValueError("detailed thread requires internal cylinder and explicit length")
    pitch = p["pitch"]
    depth = (p["major"]-p["minor"])/2
    if (not .5 <= pitch <= 20 or p["major"] < pitch*3
            or not .4 <= depth/pitch <= .58 or not 4 <= p["length"]/pitch <= 40):
        raise ValueError("unsupported thread pitch, depth, diameter or turn count")
    return p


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
        b.TapDrillDiameterExp.RightHandSide = solid_ops.length(p["minor"])
        b.AngleExp.RightHandSide = "60"
        b.ThreadLength.RightHandSide = solid_ops.length(p["length"])
        if not b.Validate():
            raise ValueError("detailed thread builder rejected dimensions")
        return b.CommitFeature()
    finally:
        b.Destroy()


def _sections(p):
    u, v = helix._frame(p["axis"])
    pitch = p["pitch"]
    root = p["major"]/2
    crest = p["minor"]/2
    extension = min(.05, pitch*.03)
    # 1/4 pitch crest land, straight 60-degree flanks, flat root.
    half = pitch*3/8
    inner = half-(root-crest)/math.sqrt(3)
    outer = half+extension/math.sqrt(3)
    profile = [(root, -inner), (root, inner), (crest-extension, outer), (crest-extension, -outer)]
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


def _wall(m, body_tag, p):
    """Reject sampled breakthroughs at the major diameter, not a strength check."""
    axis, pitch = p["axis"], p["pitch"]
    u, v = helix._frame(axis)
    span = p["length"] + pitch*.5
    steps = math.ceil(span/pitch*2)
    for i in range(steps+1):
        centre = sym._offset(p["origin"], axis, .01+(span-.01)*i/steps)
        for k in range(12):
            angle = k*math.tau/12
            ray = [a*math.cos(angle)+b*math.sin(angle) for a, b in zip(u, v)]
            if m.AskPointContainment(sym._offset(centre, ray, p["major"]/2+.02), body_tag) != 1:
                raise ValueError("insufficient wall around internal thread")


def _geometry(m, body_tag, p):
    # A bore has material at increasing radius. Reflect only the
    # inspection points around the mid-radius to reuse the outer scanner.
    axis = p["axis"]
    origin = p["origin"]
    diameter = (p["minor"]+p["major"])/2

    class Bore:
        @staticmethod
        def AskPointContainment(pt, tag):
            z = sym._dot([x-y for x, y in zip(pt, origin)], axis)
            centre = sym._offset(origin, axis, z)
            radial = [x-y for x, y in zip(pt, centre)]
            radius = math.sqrt(sym._dot(radial, radial))
            sample = sym._offset(centre, sym._unit(radial), diameter-radius)
            return m.AskPointContainment(sample, tag)

    checks = helix._geometry(Bore, body_tag, p)
    # Measure the axial width at three radii across one complete pitch.
    # The two backends have different truncation at the root and crest.
    step = p["pitch"]/256
    ray, _ = helix._frame(axis)
    depth = (p["major"]-p["minor"])/2
    widths = []
    for fraction in (.15, .5, .85):
        point = sym._offset(origin, ray, p["minor"]/2+fraction*depth)
        statuses = [m.AskPointContainment(sym._offset(point, axis, step*(512+i)), body_tag)
                    for i in range(256)]
        if any(state not in (1, 2, 3) for state in statuses):
            raise ValueError("invalid tooth flank measurement")
        widths.append((statuses.count(2) + .5*statuses.count(3))*step)
    nominal = .7*depth/math.sqrt(3)
    if any(abs(a-b-nominal) > 4*step for a, b in zip(widths, widths[1:])):
        raise ValueError("flank width does not match a 60 degree tooth profile")
    checks.update(groove_width_mid_mm=widths[1], width_step_mm=step,
                  sampled_angle_deg=math.degrees(2*math.atan((widths[0]-widths[2])/(1.4*depth))))
    return checks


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
    if (data["symbolic"] or not data["internal"] or not data[p["hand"]] or not data["fixed"]
            or data["tapered"] or not data["manual"] or data["method"] != "Cut"
            or data["starts"] != 1):
        return False
    if any(not sym._close(data[k], v, 1e-6) for k, v in sym._dimensions(p).items()):
        return False
    kind, centre, axis, _, radius, _, sense = m.AskFaceData(data["cyl"])
    plane, point, normal = m.AskFaceData(data["start"])[:3]
    if (kind != 16 or plane != 22 or sense != -1 or not sym._close(radius, p["minor"]/2)
            or not sym._same(sym._offset([0., 0., 0.], axis, 1 if data["reverse"] else -1), p["axis"])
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
    _wall(uf.Modeling, bodies[0].Tag, p)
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
    _wall(uf.Modeling, body.Tag, p)
    before = solid_ops.measure(uf, body)["volume_mm3"]
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK internal helical cut")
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
