# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""NX native round rod or hollow tube on a tangent line-arc path, millimetres."""
import math

import solid_ops


def _sub(a, b):
    return [x-y for x, y in zip(a, b)]


def _offset(a, v, length):
    return [x+y*length for x, y in zip(a, v)]


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _norm(v):
    return math.sqrt(_dot(v, v))


def _unit(v):
    length = _norm(v)
    if length < 1e-9:
        raise ValueError("degenerate path")
    return [x/length for x in v]


def _near(a, b):
    return _norm(_sub(a, b)) <= .0001


def _segments(p):
    pts = p["points"]
    start = pts[0]
    for i, (a, b) in enumerate(zip(pts, pts[1:])):
        incoming = _unit(_sub(b, a))
        if i == len(pts)-2:
            end = b
        else:
            outgoing = _unit(_sub(pts[i+2], b))
            theta = math.acos(max(-1., min(1., _dot(incoming, outgoing))))
            if not math.radians(1) <= theta <= math.radians(179):
                raise ValueError("expected turns between 1 and 179 degrees")
            r = p["bend_radii"][i]
            setback = r*math.tan(theta/2)
            end = _offset(b, incoming, -setback)
            exit_pt = _offset(b, outgoing, setback)
            bisector = _unit(_sub(outgoing, incoming))
            centre = _offset(b, bisector, r/math.cos(theta/2))
        length = _dot(_sub(end, start), incoming)
        if length < .05:
            raise ValueError("bend setbacks overlap or leave too little straight length")
        yield dict(start=start, end=end, length=length)
        if i < len(pts)-2:
            yield dict(start=end, mid=_offset(centre, bisector, -r), end=exit_pt,
                       radius=r, centre=centre, length=theta*r)
            start = exit_pt


def validate(spec):
    """points are theoretical corners of an open 3D polyline, one radius per interior point."""
    if type(spec) is not dict or set(spec) != {"points", "bend_radii", "od", "id"}:
        raise ValueError("expected points, bend_radii, od and id")
    pts, radii = spec["points"], spec["bend_radii"]
    if (type(pts) is not list or not 2 <= len(pts) <= 32 or type(radii) is not list
            or len(radii) != len(pts)-2):
        raise ValueError("expected 2..32 points and one radius per corner")
    od = float(solid_ops.scalar(spec["od"], .1))
    inner = float(solid_ops.scalar(spec["id"], 0))
    if od-inner < .05 or 0 < inner < .05:
        raise ValueError("inconsistent diameters or wall too thin")
    points = [solid_ops.vector(x) for x in pts]
    if len(set(map(tuple, points))) != len(points):
        raise ValueError("repeated corner or closed path")
    p = dict(points=points, od=od, id=inner,
             bend_radii=[float(solid_ops.scalar(r, od/2+.05)) for r in radii])
    list(_segments(p))
    return p


def _area(p):
    return math.pi*(p["od"]**2-p["id"]**2)/4


def volume(spec):
    p = validate(spec)
    return _area(p)*math.fsum(s["length"] for s in _segments(p))


def _part(nx, session):
    part, display = session.Parts.Work, session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    return part


def _create(nx, part, p):
    curves = []
    for seg in _segments(p):
        a, b = nx.Point3d(*seg["start"]), nx.Point3d(*seg["end"])
        if "radius" in seg:
            arc = part.Curves.CreateArc(a, nx.Point3d(*seg["mid"]), b, False)
            curve = arc[0] if isinstance(arc, tuple) else arc
        else:
            curve = part.Curves.CreateLine(a, b)
        curves.append(curve)
    builder = part.Features.CreateTubeBuilder(nx.Features.Feature.Null)
    try:
        builder.OuterDiameter.RightHandSide = solid_ops.length(p["od"])
        builder.InnerDiameter.RightHandSide = solid_ops.length(p["id"])
        builder.Tolerance = .001
        builder.OutputOption = nx.Features.TubeBuilder.Output.MultipleSegments
        rule = part.ScRuleFactory.CreateRuleCurveDumb(curves)
        builder.PathSection.AddToSection([rule], curves[0], nx.NXObject.Null, nx.NXObject.Null,
                                         nx.Point3d(*p["points"][0]), nx.Section.Mode.Create)
        if not builder.CommitFeature():
            raise RuntimeError("native tube commit failed")
    finally:
        builder.Destroy()
    for curve in curves:
        curve.Blank()


def _xyz(pt):
    return [pt.X, pt.Y, pt.Z]


def _read(curve):
    if hasattr(curve, "Radius"):
        centre, r = _xyz(curve.CenterPoint), curve.Radius
        mat = curve.Matrix.Element
        u, v = [mat.Xx, mat.Xy, mat.Xz], [mat.Yx, mat.Yy, mat.Yz]

        def point(angle):
            return _offset(_offset(centre, u, r*math.cos(angle)), v, r*math.sin(angle))

        return dict(start=point(curve.StartAngle), end=point(curve.EndAngle), centre=centre,
                    radius=r, mid=point((curve.StartAngle+curve.EndAngle)/2), length=curve.GetLength())
    return dict(start=_xyz(curve.StartPoint), end=_xyz(curve.EndPoint), length=curve.GetLength())


def _check_path(curves, p):
    # NX may enumerate path members in reverse or arbitrary order.
    remaining = [_read(c) for c in curves]
    measured = []
    for seg in _segments(p):
        matches = [(c, rev) for c in remaining for rev in (False, True)
                   if _near(seg["start"], c["end" if rev else "start"])
                   and _near(seg["end"], c["start" if rev else "end"])]
        if len(matches) != 1:
            raise ValueError("wrong or ambiguous path segments")
        c, reverse = matches[0]
        remaining.remove(c)
        if reverse:
            c["start"], c["end"] = c["end"], c["start"]
        if (set(c) != set(seg) or not math.isclose(c["length"], seg["length"], abs_tol=.0001)
                or ("radius" in seg and (not _near(c["centre"], seg["centre"])
                    or not _near(c["mid"], seg["mid"]) or abs(c["radius"]-seg["radius"]) > .0001))):
            raise ValueError("path length, arc or radius mismatch")
        measured.append(c)
    if remaining:
        raise ValueError("unexpected path curves")
    for i in range(1, len(measured), 2):
        arc = measured[i]
        for k, line in (("start", measured[i-1]), ("end", measured[i+1])):
            direction = _unit(_sub(line["end"], line["start"]))
            radial = _unit(_sub(arc[k], arc["centre"]))
            if abs(_dot(direction, radial)) > 1e-7:
                raise ValueError("non-tangent bend")
    return measured


def _surfaces(uf, body, segments, p):
    # MultipleSegments gives analytic cylinders and tori for each wall.
    faces = [uf.Modeling.AskFaceData(face.Tag) for face in body.GetFaces()]
    for seg in segments:
        for sign, diameter in ((1, p["od"]), (-1, p["id"])):
            if not diameter:
                continue
            matches = []
            for data in faces:
                kind, anchor, axis, _, r, minor, sense = data
                if sense != sign:
                    continue
                if "radius" in seg:
                    if (kind == 19 and abs(r-seg["radius"]) <= .0001 and abs(minor-diameter/2) <= .0001
                            # AskFaceData returns a point on the torus axis, not necessarily its centre.
                            and _near(anchor, _offset(seg["centre"], axis,
                                                     _dot(_sub(anchor, seg["centre"]), axis)))
                            and all(abs(_dot(axis, _unit(_sub(seg[k], seg["centre"])))) <= 1e-7
                                    for k in ("start", "mid", "end"))):
                        matches.append(data)
                elif kind == 16 and abs(r-diameter/2) <= .0001:
                    direction = _unit(_sub(seg["end"], seg["start"]))
                    along = _dot(_sub(anchor, seg["start"]), direction)
                    if (abs(_dot(axis, direction)) >= 1-1e-8 and -.001 <= along <= seg["length"]+.001
                            and _near(anchor, _offset(seg["start"], direction, along))):
                        matches.append(data)
            if len(matches) != 1:
                raise ValueError("unexpected tube wall geometry")
            faces.remove(matches[0])
    if len(faces) != 2 or any(f[0] != 22 for f in faces):
        raise ValueError("missing end caps or extra tube faces")


def verify(nx, session, spec, check_volume=True):
    """Check the native Tube controls and its line/arc chain, even after downstream cuts."""
    p = validate(spec)
    part = _part(nx, session)
    tubes = [f for f in part.Features if f.FeatureType == "SWP104" and not f.Suppressed]
    if len(tubes) != 1:
        raise ValueError("expected one active Tube feature")
    builder = part.Features.CreateTubeBuilder(tubes[0])
    try:
        od, inner = builder.OuterDiameter.Value, builder.InnerDiameter.Value
        if not (abs(od-p["od"]) < 1e-6 and abs(inner-p["id"]) < 1e-6):
            raise ValueError("native diameter controls mismatch")
        segments = _check_path(builder.PathSection.GetOutputCurves(), p)
    finally:
        builder.Destroy()
    length = math.fsum(s["length"] for s in segments)
    report = dict(kind="path_sweep", native_type="SWP104", verified=True, od=od, id=inner,
                  path_length_mm=length, bend_radii_mm=[s["radius"] for s in segments[1::2]],
                  tangent_joints=len(segments)-1, volume_checked=check_volume)
    if check_volume:
        bodies = list(part.Bodies)
        if len(bodies) != 1 or not bodies[0].IsSolidBody:
            raise ValueError("expected a single tube solid")
        uf = nx.UF.UFSession.GetUFSession()
        _surfaces(uf, bodies[0], segments, p)
        reading = solid_ops.measure(uf, bodies[0])
        area = math.pi*(od+inner)*length + 2*_area(p)
        if (not math.isclose(reading["volume_mm3"], volume(p), rel_tol=1e-6)
                or not math.isclose(reading["area_mm2"], area, rel_tol=1e-6)):
            raise ValueError("tube volume or surface area mismatch")
        report.update(volume_mm3=reading["volume_mm3"], area_mm2=reading["area_mm2"])
    return report


def apply(nx, session, spec):
    p = validate(spec)
    part = _part(nx, session)
    if list(part.Bodies) or list(part.Sketches):
        raise ValueError("expected an empty part")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK path sweep")
    try:
        _create(nx, part, p)
        if _part(nx, session).Tag != part.Tag:
            raise RuntimeError("work part changed")
        report = verify(nx, session, p)
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
