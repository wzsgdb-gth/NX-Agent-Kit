# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native constant-pitch cylindrical HELIX with associative solid round Tube."""
import math

import solid_ops


def _dot(a, b):
    return sum(x*y for x, y in zip(a, b))


def _cross(a, b):
    return [a[i-2]*b[i-1]-a[i-1]*b[i-2] for i in range(3)]


def _near(a, b, tol=.0001):
    return sum((x-y)**2 for x, y in zip(a, b)) <= tol*tol


def validate(spec):
    """origin is the starting axis centre. radial sets the initial phase perpendicular to axis."""
    fields = {"origin", "axis", "radial", "mean_diameter", "wire_diameter", "pitch", "turns", "hand"}
    if type(spec) is not dict or set(spec) != fields:
        raise ValueError("invalid spring fields")
    if type(spec["hand"]) is not str or spec["hand"] not in ("left", "right"):
        raise ValueError("expected left or right")
    axis, radial = solid_ops.axis(spec["axis"]), solid_ops.axis(spec["radial"])
    if abs(_dot(axis, radial)) > 1e-9:
        raise ValueError("start radial must be perpendicular to axis")
    d, w, pitch, turns = [float(solid_ops.scalar(spec[k], .1))
                          for k in ("mean_diameter", "wire_diameter", "pitch", "turns")]
    if not .25 <= turns <= 32 or d <= w+.05:
        raise ValueError("invalid coil diameter or turns")
    # For separations pi..2*pi, sin(theta/2) >= (2*pi-theta)/pi.
    # Minimise the squared chord plus axial rise to bound adjacent turn clearance.
    clearance = pitch/math.hypot(1., pitch/(2*d))
    if turns > .5 and clearance < w+.02:
        raise ValueError("insufficient clearance between turns")
    origin = solid_ops.vector(spec["origin"])
    if max(abs(x) for x in origin)+pitch*turns+(d+w)/2 > 100000:
        raise ValueError("spring outside workspace limits")
    return dict(origin=origin, axis=axis, radial=radial, hand=spec["hand"],
                mean_diameter=d, wire_diameter=w, pitch=pitch, turns=turns)


def _length(p):
    return math.hypot(math.pi*p["mean_diameter"], p["pitch"])*p["turns"]


def volume(spec):
    p = validate(spec)
    return math.pi*(p["wire_diameter"]/2)**2*_length(p)


def _point(p, turn, offset=0.):
    theta = math.tau*turn*(1 if p["hand"] == "right" else -1)
    radius = p["mean_diameter"]/2+offset
    y = _cross(p["axis"], p["radial"])
    return [o+z*turn*p["pitch"]+radius*(u*math.cos(theta)+v*math.sin(theta))
            for o, z, u, v in zip(p["origin"], p["axis"], p["radial"], y)]


def _part(nx, session):
    part, display = session.Parts.Work, session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    return part


def _create(nx, part, p):
    update = nx.SmartObject.UpdateOption.WithinModeling
    xf = part.Xforms.CreateXform(nx.Point3d(*p["origin"]), nx.Vector3d(*p["radial"]),
                                 nx.Vector3d(*_cross(p["axis"], p["radial"])), update, 1.)
    cs = part.CoordinateSystems.CreateCoordinateSystem(xf, update)
    b = part.Features.CreateHelixBuilder(nx.Features.Helix.Null)
    try:
        b.Type = b.Types.AlongVector
        b.OrientationOption = b.OrientationOptions.Specified
        b.CoordinateSystem = cs
        b.SizeOption = b.SizeOptions.Diameter
        b.SizeLaw.Value.RightHandSide = solid_ops.length(p["mean_diameter"])
        b.LengthMethod = b.LengthMethods.Turns
        b.NumberOfTurns = solid_ops.length(p["turns"])
        b.PitchLaw.Value.RightHandSide = solid_ops.length(p["pitch"])
        b.StartAngle.RightHandSide = "0"
        b.TurnDirection = b.TurnDirections.RightHand if p["hand"] == "right" else b.TurnDirections.LeftHand
        b.DistanceTolerance = .00001
        b.Evaluate()
        feature = b.CommitFeature()
    finally:
        b.Destroy()
    curve, = feature.GetEntities()
    tube = part.Features.CreateTubeBuilder(nx.Features.Feature.Null)
    try:
        tube.OuterDiameter.RightHandSide = solid_ops.length(p["wire_diameter"])
        tube.InnerDiameter.RightHandSide = "0"
        tube.Tolerance = .00001
        rule = part.ScRuleFactory.CreateRuleCurveDumb([curve])
        tube.PathSection.AddToSection([rule], curve, nx.NXObject.Null, nx.NXObject.Null,
                                     nx.Point3d(*_point(p, 0.)), nx.Section.Mode.Create)
        if not tube.CommitFeature():
            raise RuntimeError("spring sweep commit failed")
    finally:
        tube.Destroy()
    curve.Blank()
    cs.Blank()


def _controls(part, p):
    active = [ft for ft in part.Features if not ft.Suppressed]
    helix, = [ft for ft in active if ft.FeatureType == "HELIX"]
    tube, = [ft for ft in active if ft.FeatureType == "SWP104"
             and any(parent.Tag == helix.Tag for parent in ft.GetParents())]
    b = part.Features.CreateHelixBuilder(helix)
    try:
        cs = b.CoordinateSystem
        o, mat = cs.Origin, cs.Orientation.Element
        hand = b.TurnDirections.RightHand if p["hand"] == "right" else b.TurnDirections.LeftHand
        if (b.TurnDirection != hand or b.Type != b.Types.AlongVector
                or b.SizeOption != b.SizeOptions.Diameter or b.LengthMethod != b.LengthMethods.Turns
                or not _near([o.X, o.Y, o.Z], p["origin"])
                or not _near([mat.Xx, mat.Xy, mat.Xz], p["radial"], 1e-8)
                or not _near([mat.Zx, mat.Zy, mat.Zz], p["axis"], 1e-8)
                or not _near([b.SizeLaw.Value.Value, b.PitchLaw.Value.Value, b.Turns.Value, b.StartAngle.Value],
                             [p["mean_diameter"], p["pitch"], p["turns"], 0.], 1e-7)):
            raise ValueError("native helix controls mismatch")
    finally:
        b.Destroy()
    builder = part.Features.CreateTubeBuilder(tube)
    try:
        if not _near([builder.OuterDiameter.Value, builder.InnerDiameter.Value],
                     [p["wire_diameter"], 0.], 1e-7):
            raise ValueError("native spring wire mismatch")
        path, = builder.PathSection.GetOutputCurves()
        length = path.GetLength()
    finally:
        builder.Destroy()
    if not math.isclose(length, _length(p), rel_tol=1e-6):
        raise ValueError("swept path length mismatch")
    return length


def _gauge(m, body, p):
    # Probe the actual body along the theoretical centreline and on both
    # sides of the wire. The radial vector is normal to the helix tangent.
    count = max(4, math.ceil(p["turns"]*4))
    r = p["wire_diameter"]/2
    for i in range(count+1):
        t = i*p["turns"]/count
        if i in (0, count):
            if m.AskPointContainment(_point(p, t), body.Tag) != 3:
                raise ValueError("missing spring end section")
            continue
        for offset, state in ((0., 1), (r-.005, 1), (-r+.005, 1), (r+.005, 2), (-r-.005, 2)):
            if m.AskPointContainment(_point(p, t, offset), body.Tag) != state:
                raise ValueError("spring wire position, pitch or thickness mismatch")
    return count-1


def verify(nx, session, spec, check_volume=True):
    p = validate(spec)
    part = _part(nx, session)
    length = _controls(part, p)
    report = dict(kind="spring", verified=True, native_type="HELIX+SWP104",
                  path_length_mm=length, hand=p["hand"], pitch=p["pitch"], turns=p["turns"],
                  wire_diameter=p["wire_diameter"], mean_diameter=p["mean_diameter"],
                  volume_checked=check_volume)
    if check_volume:
        bodies = list(part.Bodies)
        if len(bodies) != 1 or not bodies[0].IsSolidBody:
            raise ValueError("expected one spring solid")
        uf = nx.UF.UFSession.GetUFSession()
        count = _gauge(uf.Modeling, bodies[0], p)
        reading = solid_ops.measure(uf, bodies[0], precision=.99999999)
        d = p["wire_diameter"]
        area = math.pi*d*(_length(p)+d/2)
        if (not math.isclose(reading["volume_mm3"], volume(p), rel_tol=1e-6)
                or not math.isclose(reading["area_mm2"], area, rel_tol=1e-6)):
            raise ValueError("spring volume or surface area mismatch")
        report.update(volume_mm3=reading["volume_mm3"], area_mm2=reading["area_mm2"],
                      radial_samples=count)
    return report


def apply(nx, session, spec):
    p = validate(spec)
    part = _part(nx, session)
    if list(part.Bodies) or list(part.Sketches):
        raise ValueError("expected an empty part")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK spring")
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
