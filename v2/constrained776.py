# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Simple closed straight-sided XY polygon with driving dimensions and an associative +Z extrusion."""
import math

import sketch703
import solid_ops


def _pairs(points):
    return list(zip(points, points[1:]+points[:1]))


def _drivers(points):
    # Each axis has a single closure equation. Leave the last nonzero
    # component on each axis dependent, even when both belong to one edge.
    spans = _pairs(points)
    orthogonal = all(a[0] == b[0] or a[1] == b[1] for a, b in spans)
    last = [max(i for i, (a, b) in enumerate(spans) if a[k] != b[k]) for k in (0, 1)]
    for i, (a, b) in enumerate(spans):
        for k in (0, 1):
            if i != last[k] and a[k] != b[k]:
                # Preserve the expression names and ordering of orthogonal PRTs.
                prefix = "nxak_side_" if orthogonal else ("nxak_dx_", "nxak_dy_")[k]
                yield i, k, prefix + ("%02d" % (i+1)), abs(b[k]-a[k])


def _dimensions(p):
    dims = {name: value for _, _, name, value in _drivers(p["points"])}
    dims["nxak_height"] = p["height"]
    return dims


def _cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def _turns(points):
    return [_cross(points[i-1], a, b) > 0 for i, (a, b) in enumerate(_pairs(points))]


def _gap(p, a, b):
    dx, dy = b[0]-a[0], b[1]-a[1]
    t = ((p[0]-a[0])*dx + (p[1]-a[1])*dy) / (dx*dx+dy*dy)
    t = max(0., min(1., t))
    return math.hypot(p[0]-a[0]-t*dx, p[1]-a[1]-t*dy)


def _conflict(a, b, c, d):
    # A proper crossing can have all four endpoints far apart. For disjoint
    # finite segments, the minimum separation occurs at an endpoint.
    if _cross(a, b, c)*_cross(a, b, d) < 0 and _cross(c, d, a)*_cross(c, d, b) < 0:
        return True
    return min(_gap(a, c, d), _gap(b, c, d), _gap(c, a, b), _gap(d, a, b)) <= .01


def _directions(points):
    return [((b[0] > a[0])-(b[0] < a[0]), (b[1] > a[1])-(b[1] < a[1]))
            for a, b in _pairs(points)]


def _profile(data):
    if type(data) is not dict or set(data) != {"points", "height"}:
        raise ValueError("expected points and height")
    points = data["points"]
    if type(points) is not list or not 3 <= len(points) <= 64:
        raise ValueError("expected 3..64 vertices without repeating the first")
    if any(type(pt) is not list or len(pt) != 2 for pt in points):
        raise ValueError("expected XY point pairs")
    xy = [[float(solid_ops.scalar(v)) for v in pt] for pt in points]
    spans = _pairs(xy)
    for a, b in spans:
        if not .1 <= math.hypot(b[0]-a[0], b[1]-a[1]) <= 100000:
            raise ValueError("edge length outside supported range")
        if any(0 < abs(b[k]-a[k]) < .01 for k in (0, 1)):
            raise ValueError("nonzero dimension component below resolution")
    for i, (a, b) in enumerate(spans):
        prev = xy[i-1]
        if abs(_cross(prev, a, b)) <= .01 * max(
                math.hypot(a[0]-prev[0], a[1]-prev[1]),
                math.hypot(b[0]-a[0], b[1]-a[1])):
            raise ValueError("collinear or nearly degenerate corner")
        for j, (c, d) in enumerate(spans[:i]):
            if j != i-1 and not (j == 0 and i == len(spans)-1) and _conflict(a, b, c, d):
                raise ValueError("nonadjacent edges intersect or are too close")
    return dict(points=xy, height=float(solid_ops.scalar(data["height"], .1)))


def validate(spec):
    if type(spec) is not dict:
        raise ValueError("expected constrained profile")
    p = _profile({k: v for k, v in spec.items() if k != "regenerate"})
    if "regenerate" in spec:
        q = _profile(spec["regenerate"])
        if (q["points"][0] != p["points"][0] or _directions(p["points"]) != _directions(q["points"])
                or _turns(p["points"]) != _turns(q["points"]) or q == p):
            raise ValueError("regeneration requires new dimensions with same anchor and edge directions")
        p["regenerate"] = q
    return p


def _volume(p):
    origin = p["points"][0]
    area = .5*math.fsum(_cross(origin, a, b) for a, b in _pairs(p["points"]))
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
            elif pts[i].Y == pts[(i+1)%len(pts)].Y:
                sketch.CreateHorizontalConstraint(ref(line))
        sketch.CreateFixedConstraint(ref(lines[0], S.ConstraintPointType.StartVertex))
        for i, axis, name, _ in _drivers(p["points"]):
            line = lines[i]
            a, b = pts[i], pts[(i+1)%len(pts)]
            kind = S.ConstraintType.VerticalDim if axis else S.ConstraintType.HorizontalDim
            pos = nx.Point3d((a.X+b.X)/2+(2 if axis else 0),
                             (a.Y+b.Y)/2+(0 if axis else 2), 0.)
            sketch.CreateDimension(kind, dim(line, S.AssocType.StartPoint),
                                   dim(line, S.AssocType.EndPoint), pos,
                                   expressions[name], S.DimensionOption.CreateAsDriving)
        sketch.Update()
        _solved(nx, sketch)
    finally:
        sketch.Deactivate(S.ViewReorient.FalseValue, S.UpdateLevel.Model)
    sketch703._extrude(nx, part, lines)


def _check_lines(sketch, p):
    expected = _pairs(p["points"])
    for line in sketch.GetAllGeometry():
        def near(pt, goal):
            return all(abs(v) <= .0001 for v in (pt.X-goal[0], pt.Y-goal[1], pt.Z))
        found = [(a, b) for a, b in expected if near(line.StartPoint, a) and near(line.EndPoint, b)]
        if len(found) != 1:
            raise ValueError("sketch line endpoints mismatch")
        expected.remove(found[0])
    if expected:
        raise ValueError("missing sketch edges")


def _check_constraints(nx, sketch, points):
    _solved(nx, sketch)
    n = len(points)
    horizontal = sum(a[1] == b[1] for a, b in _pairs(points))
    vertical = sum(a[0] == b[0] for a, b in _pairs(points))
    expected = dict(Fixed=1, Horizontal=horizontal, Vertical=vertical, Coincident=n,
                    HorizontalDim=n-vertical-1, VerticalDim=n-horizontal-1)
    for name, count in expected.items():
        items = sketch.GetAllConstraintsOfType(nx.Sketch.ConstraintClass.Any,
                                                getattr(nx.Sketch.ConstraintType, name))
        if len(items) != count:
            raise ValueError("constraint count mismatch: "+name)
    return expected


def _check_association(part, sketch, dims):
    inputs = {e.Name: e.Value for e in part.Expressions}
    if any(k not in inputs or not math.isfinite(inputs[k]) or abs(inputs[k]-v) > 1e-6 for k, v in dims.items()):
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


def _check_prism(nx, uf, body, p):
    """Read actual NX edges and face incidence, without assuming their order."""
    n = len(p["points"])
    corners = [(x, y, z) for z in (0., p["height"]) for x, y in p["points"]]

    def corner(pt):
        coords = (pt.X, pt.Y, pt.Z)
        if not all(math.isfinite(x) for x in coords):
            raise ValueError("nonfinite prism vertex")
        hits = [i for i, q in enumerate(corners)
                if sum((a-b)*(a-b) for a, b in zip(coords, q)) <= .002**2]
        if len(hits) != 1:
            raise ValueError("unexpected or ambiguous prism vertex")
        return hits[0]

    def boundary(loop):
        return frozenset(tuple(sorted(pair)) for pair in _pairs(loop))

    expected = {boundary(list(range(n))), boundary(list(range(n, 2*n)))}
    for i in range(n):
        j = (i+1) % n
        expected.add(boundary([i, j, n+j, n+i]))
    remaining = set().union(*expected)
    edges, faces = list(body.GetEdges()), list(body.GetFaces())
    if len(edges) != 3*n or len(faces) != n+2:
        raise ValueError("unexpected prism topology")
    by_tag = {}
    for edge in edges:
        if edge.SolidEdgeType != nx.Edge.EdgeType.Linear:
            raise ValueError("expected linear prism edge")
        key = tuple(sorted(corner(pt) for pt in edge.GetVertices()))
        if key not in remaining or edge.Tag in by_tag:
            raise ValueError("duplicate or unexpected prism edge")
        by_tag[edge.Tag] = key
        remaining.remove(key)
    for face in faces:
        if uf.Modeling.AskFaceData(face.Tag)[0] != 22:
            raise ValueError("expected planar prism face")
        loop = [by_tag.get(e.Tag) for e in face.GetEdges()]
        key = frozenset(loop)
        if key not in expected or len(key) != len(loop):
            raise ValueError("invalid prism face boundary")
        expected.remove(key)
    if remaining or expected:
        raise ValueError("incomplete prism topology")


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
    counts = _check_constraints(nx, sketch, p["points"])
    report = dict(kind="constrained_profile", spec=p, verified=True, dimensions=dims,
                  constraints=counts, degrees_of_freedom=0, volume_checked=check_volume,
                  prism_checked=False)
    if check_volume:
        bodies = list(part.Bodies)
        if len(bodies) != 1 or not bodies[0].IsSolidBody:
            raise ValueError("expected a single extruded solid")
        uf = nx.UF.UFSession.GetUFSession()
        _check_prism(nx, uf, bodies[0], p)
        report["prism_checked"] = True
        reading = solid_ops.measure(uf, bodies[0])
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
