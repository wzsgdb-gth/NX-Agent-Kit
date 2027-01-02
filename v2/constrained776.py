# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Closed orthogonal XY polygon with driving dimensions and an associative +Z extrusion."""
import math

import sketch703
import solid_ops


def _pairs(points):
    return list(zip(points, points[1:]+points[:1]))


def _dimensions(p):
    # Last horizontal and vertical spans follow from closure, so never drive those again.
    dims = {"nxak_side_%02d" % (i+1): math.hypot(a[0]-b[0], a[1]-b[1])
            for i, (a, b) in enumerate(_pairs(p["points"])[:-2])}
    dims["nxak_height"] = p["height"]
    return dims


def _directions(points):
    return [((b[0] > a[0])-(b[0] < a[0]), (b[1] > a[1])-(b[1] < a[1]))
            for a, b in _pairs(points)]


def _profile(data):
    if type(data) is not dict or set(data) != {"points", "height"}:
        raise ValueError("expected points and height")
    points = data["points"]
    if type(points) is not list or not 4 <= len(points) <= 64 or len(points)%2:
        raise ValueError("expected 4..64 even vertices without repeating the first")
    if any(type(pt) is not list or len(pt) != 2 for pt in points):
        raise ValueError("expected XY point pairs")
    xy = [[float(solid_ops.scalar(v)) for v in pt] for pt in points]
    spans = _pairs(xy)
    previous = spans[-1][0][0] == spans[-1][1][0]
    for i, (a, b) in enumerate(spans):
        vertical = a[0] == b[0]
        if vertical == previous or vertical == (a[1] == b[1]):
            raise ValueError("edges must alternate strictly horizontal and vertical")
        previous = vertical
        if not .1 <= math.hypot(b[0]-a[0], b[1]-a[1]) <= 100000:
            raise ValueError("edge length outside supported range")
        for j, (c, d) in enumerate(spans[:i]):
            if j == i-1 or (j == 0 and i == len(spans)-1):
                continue
            # Axis-aligned segment bounds are exact. Reject touches and narrow slivers.
            if all(max(min(a[k], b[k]), min(c[k], d[k])) <=
                   min(max(a[k], b[k]), max(c[k], d[k]))+.01 for k in (0, 1)):
                raise ValueError("nonadjacent edges intersect or are too close")
    return dict(points=xy, height=float(solid_ops.scalar(data["height"], .1)))


def validate(spec):
    if type(spec) is not dict:
        raise ValueError("expected constrained profile")
    p = _profile({k: v for k, v in spec.items() if k != "regenerate"})
    if "regenerate" in spec:
        q = _profile(spec["regenerate"])
        if (q["points"][0] != p["points"][0] or _directions(p["points"]) != _directions(q["points"])
                or q == p):
            raise ValueError("regeneration requires new dimensions with same anchor and edge directions")
        p["regenerate"] = q
    return p


def _volume(p):
    x, _ = p["points"][0]
    area = math.fsum((a[0]-x)*(b[1]-a[1]) for a, b in _pairs(p["points"]))
    return abs(area)*p["height"]


def volume(spec):
    p = validate(spec)
    return _volume(p.get("regenerate", p))


def _part(nx, session):
    part, display = session.Parts.Work, session.Parts.Display
    if (not part or not display or part.Tag != display.Tag or part.ComponentAssembly.RootComponent
            or part.PartUnits != nx.BasePart.Units.Millimeters):
        raise ValueError("expected a standalone displayed metric part")
    return part


def _solved(nx, sketch):
    status, free = sketch.GetStatus()
    if status == nx.Sketch.Status.NotEvaluated and hasattr(sketch, "CalculateStatus"):
        sketch.CalculateStatus()
        status, free = sketch.GetStatus()
    if status != nx.Sketch.Status.WellConstrained or free != 0:
        raise ValueError("profile not fully constrained")


def _create(nx, part, p):
    mm = part.UnitCollection.GetBase("Length")
    expressions = {name: part.Expressions.CreateWithUnits(name+"="+solid_ops.length(value), mm)
                   for name, value in _dimensions(p).items()}
    S = nx.Sketch
    builder = part.Sketches.CreateNewSketchInPlaceBuilder(S.Null)
    try:
        sketch = builder.Commit()
    finally:
        builder.Destroy()
    pts = [nx.Point3d(x, y, 0.) for x, y in p["points"]]
    lines = [part.Curves.CreateLine(a, b) for a, b in _pairs(pts)]

    def ref(line, vertex=S.ConstraintPointType.NotSet):
        g = S.ConstraintGeometry()
        g.Geometry = line
        g.PointType = vertex
        g.SplineDefiningPointIndex = 0
        return g

    def dim(line, assoc):
        d = S.DimensionGeometry()
        d.Geometry = line
        d.AssocType, d.AssocValue = assoc, 0
        d.HelpPoint, d.View = nx.Point3d(0., 0., 0.), nx.NXObject.Null
        return d

    sketch.Activate(S.ViewReorient.FalseValue)
    try:
        for line in lines:
            sketch.AddGeometry(line, S.InferConstraintsOption.InferNoConstraints)
        for i, (line, following) in enumerate(_pairs(lines)):
            sketch.CreateCoincidentConstraint(ref(line, S.ConstraintPointType.EndVertex),
                                              ref(following, S.ConstraintPointType.StartVertex))
            if pts[i].X == pts[(i+1)%len(pts)].X:
                sketch.CreateVerticalConstraint(ref(line))
            else:
                sketch.CreateHorizontalConstraint(ref(line))
        sketch.CreateFixedConstraint(ref(lines[0], S.ConstraintPointType.StartVertex))
        for i, line in enumerate(lines[:-2]):
            a, b = pts[i:i+2]
            vertical = a.X == b.X
            kind = S.ConstraintType.VerticalDim if vertical else S.ConstraintType.HorizontalDim
            pos = nx.Point3d((a.X+b.X)/2+(2 if vertical else 0),
                             (a.Y+b.Y)/2+(0 if vertical else 2), 0.)
            sketch.CreateDimension(kind, dim(line, S.AssocType.StartPoint),
                                   dim(line, S.AssocType.EndPoint), pos,
                                   expressions["nxak_side_%02d" % (i+1)], S.DimensionOption.CreateAsDriving)
        sketch.Update()
        _solved(nx, sketch)
    finally:
        sketch.Deactivate(S.ViewReorient.FalseValue, S.UpdateLevel.Model)
    sketch703._extrude(nx, part, lines)


def _check_lines(sketch, p):
    expected = _pairs(p["points"])
    for line in sketch.GetAllGeometry():
        def near(pt, goal):
            return max(abs(pt.X-goal[0]), abs(pt.Y-goal[1]), abs(pt.Z)) <= .0001
        found = [(a, b) for a, b in expected if near(line.StartPoint, a) and near(line.EndPoint, b)]
        if len(found) != 1:
            raise ValueError("sketch line endpoints mismatch")
        expected.remove(found[0])
    if expected:
        raise ValueError("missing sketch edges")


def _check_constraints(nx, sketch, n):
    _solved(nx, sketch)
    expected = dict(Fixed=1, Horizontal=n//2, Vertical=n//2, Coincident=n,
                    HorizontalDim=n//2-1, VerticalDim=n//2-1)
    for name, count in expected.items():
        items = sketch.GetAllConstraintsOfType(nx.Sketch.ConstraintClass.Any,
                                                getattr(nx.Sketch.ConstraintType, name))
        if len(items) != count:
            raise ValueError("constraint count mismatch: "+name)
    return expected


def _check_association(part, sketch, dims):
    inputs = {e.Name: e.Value for e in part.Expressions}
    if any(k not in inputs or abs(inputs[k]-v) > 1e-6 for k, v in dims.items()):
        raise ValueError("driving dimensions mismatch")
    if {e.Name for e in sketch.GetAllExpressions()} != set(dims)-{"nxak_height"}:
        raise ValueError("missing driving sketch expressions")
    parents = [ft for ft in part.Features if ft.FeatureType == "SKETCH" and not ft.Suppressed]
    if len(parents) != 1:
        raise ValueError("expected one active profile sketch")
    extrudes = [ft for ft in part.Features if ft.FeatureType == "EXTRUDE" and not ft.Suppressed
                and any(a.Tag == parents[0].Tag for a in ft.GetParents())
                and any(e.RightHandSide == "nxak_height" for e in ft.GetExpressions())]
    if len(extrudes) != 1:
        raise ValueError("missing associated extrusion")


def verify(nx, session, spec, check_volume=True):
    """Use check_volume=False for a profile followed by further machining."""
    p = validate(spec)
    p = p.get("regenerate", p)
    part = _part(nx, session)
    sketches = list(part.Sketches)
    if len(sketches) != 1:
        raise ValueError("expected a single sketch")
    sketch = sketches[0]
    dims = _dimensions(p)
    _check_association(part, sketch, dims)
    _check_lines(sketch, p)
    counts = _check_constraints(nx, sketch, len(p["points"]))
    report = dict(kind="constrained_profile", spec=p, verified=True, dimensions=dims,
                  constraints=counts, degrees_of_freedom=0, volume_checked=check_volume)
    if check_volume:
        bodies = list(part.Bodies)
        if len(bodies) != 1 or not bodies[0].IsSolidBody:
            raise ValueError("expected a single extruded solid")
        reading = solid_ops.measure(nx.UF.UFSession.GetUFSession(), bodies[0])
        v = reading["volume_mm3"]
        x, y = zip(*p["points"])
        bounds = [min(x), min(y), 0., max(x), max(y), p["height"]]
        if (not math.isclose(v, _volume(p), rel_tol=1e-6)
                or any(abs(a-b) > .002 for a, b in zip(bounds, reading["bounds_mm"]))):
            raise ValueError("measured extrusion differs from sketch")
        report["volume_mm3"] = v
    return report


def apply(nx, session, spec):
    p = validate(spec)
    part = _part(nx, session)
    if list(part.Bodies) or list(part.Sketches):
        raise ValueError("expected an empty part")
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK constrained profile")
    try:
        _create(nx, part, p)
        report = verify(nx, session, {k: p[k] for k in ("points", "height")})
        if "regenerate" in p:
            expressions = {e.Name: e for e in part.Expressions}
            for key, value in _dimensions(p["regenerate"]).items():
                expressions[key].RightHandSide = solid_ops.length(value)
            if session.UpdateManager.DoUpdate(mark) != 0:
                raise RuntimeError("NX rejected the requested changes")
            before = report["volume_mm3"]
            report = verify(nx, session, p)
            report["initial_volume_mm3"] = before
        if _part(nx, session).Tag != part.Tag:
            raise RuntimeError("work part changed")
        report["regenerated"] = "regenerate" in p
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
