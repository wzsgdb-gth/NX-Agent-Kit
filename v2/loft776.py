# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Piecewise ruled solid lofts with shared NX input curves and an exact volume.

Sections are parallel, with coordinates in the two remaining axes in XYZ
order. A polygon starts at the corresponding vertex on each plane. A new
Through Curves span begins at every station, so tangent continuity across
stations is not implied. No file or expression input is accepted.
"""
import math

import feature_plan
import solid_ops


def _num(x):
    if type(x) not in (int, float) or not -10000 <= x <= 10000:
        raise ValueError("expected a bounded section dimension")
    return float(x)


def _pair(x):
    if type(x) is not list or len(x) != 2:
        raise ValueError("expected two section coordinates")
    return [_num(t) for t in x]


def _cross(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (c[0]-a[0])*(b[1]-a[1])


def _minimum(start, middle, end):
    # Quadratic on the unit interval, evaluated also at an interior minimum.
    a = 2*(start+end-2*middle)
    b = end-start-a
    y = min(start, end)
    if a > 0 and -2*a < b < 0:
        y = min(y, start-b*b/(4*a))
    return y


def _mid(a, b):
    return [[(x+u)/2, (y+v)/2] for (x, y), (u, v) in zip(a, b)]


def _check_span(a, b):
    # Every nonadjacent vertex must stay strictly left of each directed
    # edge for the entire interpolation, not just at the two end sections.
    rows = (a, _mid(a, b), b)
    for i in range(len(a)):
        j = (i+1) % len(a)
        lengths = [math.hypot(r[j][0]-r[i][0], r[j][1]-r[i][1]) for r in rows]
        if _minimum(*(d*d for d in lengths)) < .01:
            raise ValueError("loft edge collapses or is too short")
        for k in range(len(a)):
            if k not in (i, j):
                if _minimum(*(_cross(r[i], r[j], r[k]) for r in rows)) <= .01*max(lengths):
                    raise ValueError("expected aligned convex counterclockwise profiles")


def validate(spec):
    if (type(spec) is not dict or set(spec) != {"axis", "sections"}
            or spec["axis"] not in ("X", "Y", "Z")
            or type(spec["sections"]) is not list or not 2 <= len(spec["sections"]) <= 16):
        raise ValueError("expected an axis and 2..16 parallel sections")
    sections = []
    for row in spec["sections"]:
        if type(row) is not dict:
            raise ValueError("invalid section")
        if set(row) == {"at", "center", "radius"}:
            c, r = _pair(row["center"]), _num(row["radius"])
            if r < .1 or max(map(abs, c))+r > 10000:
                raise ValueError("invalid section radius")
            section = dict(at=_num(row["at"]), center=c, radius=r)
        elif set(row) == {"at", "vertices"}:
            points = row["vertices"]
            if type(points) is not list or not 3 <= len(points) <= 32:
                raise ValueError("expected 3..32 vertices per polygon")
            section = dict(at=_num(row["at"]), vertices=[_pair(pt) for pt in points])
        else:
            raise ValueError("unexpected section fields")
        if sections:
            prev = sections[-1]
            if section.keys() != prev.keys() or section["at"]-prev["at"] < .1:
                raise ValueError("sections must be of one kind and ordered by increasing station")
            if "vertices" in section:
                if len(section["vertices"]) != len(prev["vertices"]):
                    raise ValueError("loft needs matching vertex counts")
                _check_span(prev["vertices"], section["vertices"])
        sections.append(section)
    return dict(axis=spec["axis"], sections=sections)


def _area(pts):
    return math.fsum(_cross(pts[0], a, b) for a, b in zip(pts[1:], pts[2:]))/2


def _span_volume(a, b):
    h = b["at"]-a["at"]
    if "radius" in a:
        r, s = a["radius"], b["radius"]
        return math.pi*h*(r*r+r*s+s*s)/3
    u, v = a["vertices"], b["vertices"]
    # Interpolation of corresponding vertices gives a quadratic area.
    return h*(_area(u)+4*_area(_mid(u, v))+_area(v))/6


def _volume(rows):
    return math.fsum(_span_volume(a, b) for a, b in zip(rows, rows[1:]))


def volume(spec):
    return _volume(validate(spec)["sections"])


def _pt(axis, row, xy):
    return feature_plan.point(axis, row["at"], *xy)


def _curves(nx, part, axis, row):
    if "radius" in row:
        c = nx.Point3d(*_pt(axis, row, row["center"]))
        u = nx.Vector3d(*feature_plan.point(axis, 0, 1, 0))
        v = nx.Vector3d(*feature_plan.point(axis, 0, 0, 1))
        return [part.Curves.CreateArc(c, u, v, row["radius"], 0., math.tau)]
    points = [nx.Point3d(*_pt(axis, row, xy)) for xy in row["vertices"]]
    return [part.Curves.CreateLine(a, b) for a, b in zip(points, points[1:]+points[:1])]


def _span(nx, part, axis, pair, curves):
    b = part.Features.CreateThroughCurvesBuilder(nx.Features.ThroughCurves.Null)
    try:
        b.BodyPreference = b.BodyPreferenceTypes.Solid
        b.PositionTolerance = .00001
        b.Alignment.AlignType = b.Alignment.Type.Parameter
        sections = []
        for row, chain in zip(pair, curves):
            if "radius" in row:
                u, v = row["center"]
                first = [u+row["radius"], v]
            else:
                first = row["vertices"][0]
            sec = part.Sections.CreateSection(.001, .001, .5)
            rule = part.ScRuleFactory.CreateRuleCurveDumb(chain)
            sec.AddToSection([rule], chain[0], nx.NXObject.Null, nx.NXObject.Null,
                             nx.Point3d(*_pt(axis, row, first)), nx.Section.Mode.Create)
            b.SectionsList.Append(sec)
            sections.append(sec)
        b.Alignment.SetSections(sections)
        if not b.Validate():
            raise ValueError("NX rejected loft sections")
        tool, = b.CommitFeature().GetBodies()
        if not tool.IsSolidBody:
            raise ValueError("expected a closed solid loft")
        return tool
    finally:
        b.Destroy()


def _context(nx, session):
    part = session.Parts.Work
    if (not part or not session.Parts.Display or part.Tag != session.Parts.Display.Tag
            or part.PartUnits != nx.BasePart.Units.Millimeters or part.ComponentAssembly.RootComponent):
        raise ValueError("expected a standalone displayed metric part")
    return part, nx.UF.UFSession.GetUFSession()


def _same(point, expected):
    return all(abs(a-b) < 1.e-5 for a, b in zip((point.X, point.Y, point.Z), expected))


def _read_section(nx, axis, row, curves):
    if "radius" in row:
        if len(curves) != 1 or not isinstance(curves[0], nx.Arc):
            raise ValueError("circle missing")
        arc = curves[0]
        uf = nx.UF.UFSession.GetUFSession()
        frame = uf.Curve.AskArcData(arc.Tag)
        mat = uf.Csys.AskMatrixValues(frame.MatrixTag)
        if (abs(abs(mat[6+"XYZ".index(axis)])-1.) > 1.e-9
                or not _same(arc.CenterPoint, _pt(axis, row, row["center"]))
                or abs(arc.Radius-row["radius"]) > 1.e-5
                or abs(arc.GetLength()-math.tau*row["radius"]) > 1.e-4):
            raise ValueError("circle changed")
    else:
        points = [_pt(axis, row, x) for x in row["vertices"]]
        edges = list(zip(points, points[1:]+points[:1]))
        if len(edges) != len(curves):
            raise ValueError("loft edge count changed")
        for line in curves:
            if not isinstance(line, nx.Line):
                raise ValueError("loft line missing")
            for a, b in edges:
                if _same(line.StartPoint, a) and _same(line.EndPoint, b):
                    edges.remove((a, b))
                    break
            else:
                raise ValueError("loft edge changed")
    return frozenset(c.Tag for c in curves)


def _history(nx, part, p):
    rows = p["sections"]
    features = [f for f in part.Features if f.FeatureType == "THRU_CURVE"]
    if len(features) < len(rows)-1:
        raise ValueError("missing loft history")
    previous = None
    for i, feature in enumerate(features[:len(rows)-1]):
        if feature.Suppressed or feature.GetFeatureErrorMessages():
            raise ValueError("loft failed or suppressed")
        b = part.Features.CreateThroughCurvesBuilder(feature)
        try:
            if b.SectionsList.Length != 2 or b.BodyPreference != b.BodyPreferenceTypes.Solid:
                raise ValueError("invalid native loft")
            for j in range(2):
                sec = b.SectionsList.FindItem(j)
                curves = [el.GetSectionElementData1()[0] for data in sec.GetSectionData()
                          for el in data.GetSectionElementsData()]
                tags = _read_section(nx, p["axis"], rows[i+j], curves)
                if j == 0 and i and tags != previous:
                    raise ValueError("loft sections no longer share curves")
                previous = tags
        finally:
            b.Destroy()


def _measure(uf, body, expected):
    # Tighter UF integration for offset circular sections (cm3 to mm3).
    props = uf.Modeling.AskMassProps3d([body.Tag], 1, 1, 3, 1., 1, [.99999999]+[0.]*10)[0]
    actual = props[1]*1000.
    if not math.isclose(actual, expected, rel_tol=1.e-6, abs_tol=1.e-6):
        raise ValueError("measured volume differs from ruled loft")
    return actual


def _probe_boundaries(uf, body, p):
    """Bracket the outer wall at the midplane of each ruled interval."""
    checks = 0
    for a, b in zip(p["sections"], p["sections"][1:]):
        plane = {"at": (a["at"]+b["at"])/2}
        probes = []
        if "radius" in a:
            x, y = _mid([a["center"]], [b["center"]])[0]
            r = (a["radius"]+b["radius"])/2
            for k in range(8):
                u, v = math.cos(k*math.pi/4), math.sin(k*math.pi/4)
                probes.append((x+r*u, y+r*v, u, v))
        else:
            points = _mid(a["vertices"], b["vertices"])
            for (x, y), (u, v) in zip(points, points[1:]+points[:1]):
                d = math.hypot(u-x, v-y)
                probes.append(((x+u)/2, (y+v)/2, (v-y)/d, (x-u)/d))
        for x, y, u, v in probes:
            for delta, expected in ((-.003, 1), (.003, 2)):
                pt = _pt(p["axis"], plane, [x+u*delta, y+v*delta])
                if uf.Modeling.AskPointContainment(pt, body.Tag) != expected:
                    raise ValueError("loft wall does not follow the specified correspondence")
            checks += 1
    return checks


def verify(nx, session, spec, check_volume=True):
    p = validate(spec)
    part, uf = _context(nx, session)
    bodies = list(part.Bodies)
    if len(bodies) != 1 or not bodies[0].IsSolidBody:
        raise ValueError("expected one lofted solid")
    _history(nx, part, p)
    rows = p["sections"]
    report = dict(kind="section_loft", spec=p, section_count=len(rows), verified=True,
                  span_count=len(rows)-1, volume_checked=check_volume,
                  expected_mm3=_volume(rows))
    if check_volume:
        report["wall_samples"] = _probe_boundaries(uf, bodies[0], p)
        report["volume_mm3"] = _measure(uf, bodies[0], report["expected_mm3"])
    return report


def apply(nx, session, spec):
    p = validate(spec)
    part, uf = _context(nx, session)
    if list(part.Bodies) or list(part.Features):
        raise ValueError("expected an empty part")
    rows, axis = p["sections"], p["axis"]
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Invisible, "NXAK ruled loft")
    try:
        source = [_curves(nx, part, axis, r) for r in rows]
        for i in range(len(rows)-1):
            pair = rows[i:i+2]
            tool = _span(nx, part, axis, pair, source[i:i+2])
            _measure(uf, tool, _span_volume(*pair))
            if i:
                solid_ops.combine(nx, part, body, tool, "unite")
            body, = part.Bodies
        for chain in source:
            for curve in chain:
                curve.Blank()
        if session.Parts.Work.Tag != part.Tag:
            raise RuntimeError("work part changed during loft")
        report = verify(nx, session, p)
    except Exception:
        session.UndoToMark(mark, None)
        session.DeleteUndoMark(mark, None)
        raise
    session.DeleteUndoMark(mark, None)
    return report
