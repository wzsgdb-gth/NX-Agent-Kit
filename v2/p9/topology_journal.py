"""NX 1872 Python 3.7. Inspect one temporary copy in a fresh batch session."""
import hashlib
import json
import math
import os
from pathlib import Path
import re


def extract(nx, uf, body, edge_map=None):
    def bounds(obj):
        return list(uf.ModlGeneral.AskBoundingBox(obj.Tag))

    faces, edges = list(body.GetFaces()), list(body.GetEdges())
    if not 1 <= len(faces) <= 2000 or len(edges) > 6000:
        raise ValueError("Unsupported model size")
    ids = {}
    rows = []
    for index, edge in enumerate(edges, 1):
        key = "e" + str(index)
        ids[str(edge.Tag)] = key
        if edge_map is not None:
            edge_map[key] = edge
        box = bounds(edge)
        kind = "other"
        if edge.SolidEdgeType == nx.Edge.EdgeType.Linear:
            kind = "line"
        elif edge.SolidEdgeType == nx.Edge.EdgeType.Circular:
            # Require a complete horizontal ring for hole selection. A trimmed
            # arc may have the same X and Y extrema as the whole circle.
            diameter = box[3] - box[0]
            if (diameter > 0 and abs(box[5] - box[2]) < 1e-6
                    and abs(box[4] - box[1] - diameter) < 1e-6
                    and math.isclose(edge.GetLength(), math.pi * diameter,
                                     rel_tol=1e-8, abs_tol=1e-7)):
                kind = "circle"
        rows.append(dict(id=key, kind=kind, bounds_mm=box))

    surfaces = []
    remaining = 24000
    for index, face in enumerate(faces, 1):
        refs = [ids[str(edge.Tag)] for edge in face.GetEdges()]
        remaining -= len(refs)
        if remaining < 0:
            raise ValueError("Too many edge references")
        row = dict(id="f" + str(index), kind="other", bounds_mm=bounds(face), edge_ids=refs)
        if face.SolidFaceType == nx.Face.FaceType.Planar:
            row["kind"] = "plane"
        elif face.SolidFaceType == nx.Face.FaceType.Cylindrical:
            _, _, axis, _, radius, _, orientation = uf.Modeling.AskFaceData(face.Tag)
            if orientation not in (-1, 1):
                raise ValueError("Unknown face orientation")
            row.update(kind="cylinder", axis=list(axis), radius_mm=radius,
                       internal=orientation == -1)
        elif face.SolidFaceType == nx.Face.FaceType.Conical:
            row["kind"] = "cone"
        surfaces.append(row)
    return dict(schema=1, units="mm", bounds_mm=bounds(body), faces=surfaces, edges=rows)


def open_copy():
    import NXOpen
    import NXOpen.UF

    token = os.environ["NXAK_INSPECT_ID"]
    if not re.fullmatch("[0-9a-f]{32}", token):
        raise ValueError("Bad inspection ID")
    folder = Path(os.environ.get("NXAK_JOB_HOME", str(Path.home()))) / ".nxak-v2" / ("inspect-" + token)
    source = folder / "input.prt"
    if source.resolve() != source.absolute() or not source.is_file():
        raise ValueError("Missing inspection copy")
    digest = hashlib.sha256()
    with source.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1048576), b""):
            digest.update(chunk)
    if digest.hexdigest() != os.environ["NXAK_INSPECT_DIGEST"]:
        raise ValueError("Inspection copy changed")
    session = NXOpen.Session.GetSession()
    if session.Parts.Work is not None or session.Parts.Display is not None:
        raise ValueError("Fresh NX process required")
    part, status = session.Parts.OpenDisplay(str(source))
    status.Dispose()
    if (part != session.Parts.Work or part.PartUnits != NXOpen.BasePart.Units.Millimeters
            or len(list(part.Bodies)) != 1):
        raise ValueError("Expected a single metric body")
    body, = list(part.Bodies)
    if not body.IsSolidBody:
        raise ValueError("Expected a solid")
    uf = NXOpen.UF.UFSession.GetUFSession()
    return folder, session, part, body, uf


def expression_snapshot(part):
    """Read only dimension values and known NXAK formula slots."""
    rows = {}
    names = {expr.Name for expr in part.Expressions}
    derived = {"nxak_mid", "nxak_reach", "nxak_left", "nxak_right", "nxak_back", "nxak_ycenter"}
    if "nxak_length" not in names or "nxak_foot" in names:
        derived.add("nxak_height")
    for expr in part.Expressions:
        key = expr.Name
        if key.startswith("nxak_"):
            if len(rows) >= 11 or key in rows or not re.fullmatch("nxak_[a-z0-9]{1,12}", key):
                raise ValueError("unexpected native expressions")
            row = {"mm": expr.NumberValue}
            if key in derived:
                row["formula"] = expr.RightHandSide
            rows[key] = row
    return rows


def drawing_evidence(nx, uf, body, volume, angled=False):
    """Measure the reopened copy in the absolute frame; no expected geometry as input."""
    def bounds(tag):
        low, axes, spans = uf.ModlGeneral.AskBoundingBoxExact(tag, 0)
        if any(abs(axes[i][j] - int(i == j)) > 1e-8 for i in range(3) for j in range(3)):
            raise ValueError("expected absolute frame")
        return list(low) + [low[i] + spans[i] for i in range(3)]

    holes, cut_faces, edge_faces = [], [], []
    for face in body.GetFaces():
        if angled and face.SolidFaceType in (nx.Face.FaceType.Planar, nx.Face.FaceType.Spherical):
            _, point, direction, _, radius, _, _ = uf.Modeling.AskFaceData(face.Tag)
            plane = face.SolidFaceType == nx.Face.FaceType.Planar
            cut_faces.append(dict(kind="plane" if plane else "sphere", point=list(point),
                                  direction=list(direction) if plane else [0.,0.,0.],
                                  radius=0. if plane else radius))
            if plane:
                edge_faces.append(cut_faces[-1])
            if len(cut_faces) > 512:
                raise ValueError("too many cut faces")
            continue
        if face.SolidFaceType != nx.Face.FaceType.Cylindrical:
            continue
        _, point, direction, _, radius, _, sign = uf.Modeling.AskFaceData(face.Tag)
        if angled:
            box = bounds(face.Tag)
            edge_faces.append(dict(kind="cylinder", point=list(point), direction=list(direction),
                                   sign=sign, radius=radius, start_z=box[2], end_z=box[5]))
            if len(edge_faces) > 1024:
                raise ValueError("too many edge faces")
        if sign == 1:
            continue
        if angled:
            if sign != -1 or len(holes) >= 256:
                raise ValueError("unsupported bore")
            box = bounds(face.Tag)
            holes.append(dict(point=list(point), direction=list(direction), diameter=2*radius,
                              start_z=box[2], end_z=box[5]))
            continue
        k = max(range(3), key=lambda i: abs(direction[i]))
        if sign != -1 or abs(abs(direction[k])-1) > 1e-9 or len(holes) >= 256:
            raise ValueError("unsupported internal cylindrical surface")
        box = bounds(face.Tag)
        plane = [i for i in range(3) if i != k]
        if any(abs(box[i] - (point[i]-radius)) > .001
               or abs(box[i+3] - (point[i]+radius)) > .001 for i in plane):
            raise ValueError("incomplete bore wall")
        holes.append(dict(axis="XYZ"[k], center=[point[i] for i in plane],
                          diameter=radius*2, start=box[k], end=box[k+3]))
    vertices, lines = set(), []
    for edge in body.GetEdges():
        if edge.SolidEdgeType != nx.Edge.EdgeType.Linear:
            continue
        a, b = [(v.X, v.Y, v.Z) for v in edge.GetVertices()]
        vertices.update((a,b))
        lines.append(a+b)
        if len(vertices) > 2048 or len(lines) > 2048:
            raise ValueError("too many measured vertices")
    return dict(body_count=1, bounds_mm=bounds(body.Tag), volume_mm3=volume,
                holes=holes, vertices_mm=sorted(vertices), edges_mm=sorted(lines),
                **({'cut_faces': cut_faces, 'edge_faces': edge_faces} if angled else {}))


def _plane_outward(modeling, face_tag, body_tag, axis):
    """Check a UF face normal on trimmed material and against both solid sides.

    The plane axis is only a parallelism check. Neither its sign nor the UV
    derivative cross product establishes which side contains material.
    """
    def finite(values, size):
        return len(values) == size and all(type(x) in (int, float) and math.isfinite(x)
                                           for x in values)

    try:
        bounds = modeling.AskFaceUvMinmax(face_tag)
        if not finite(bounds, 4) or not finite(axis, 3):
            return None
        u0, u1, v0, v1 = bounds
        if u0 >= u1 or v0 >= v1:
            return None
        # UV midpoint may fall inside a cut. Include near-rim samples for
        # annular faces. Bound the number of UF calls on very fragmented PRTs.
        probes = [(0.5, 0.5)]
        for t in (.25, .015625, .001):
            probes.extend(((t, .5), (1-t, .5), (.5, t), (.5, 1-t)))
        probes.extend((u, v) for u in (.25, .75) for v in (.25, .75))
        for u, v in probes:
            props = modeling.AskFaceProps(face_tag, [u0+(u1-u0)*u, v0+(v1-v0)*v])
            point, normal = list(props[0]), list(props[5])
            if (not finite(point, 3) or not finite(normal, 3)
                    or abs(sum(x*x for x in normal)-1) > 1e-7
                    or abs(sum(x*x for x in axis)-1) > 1e-7
                    or abs(abs(sum(a*b for a,b in zip(axis, normal)))-1) > 1e-8):
                return None
            state = modeling.AskPointContainment(point, face_tag)
            if type(state) is not int or state not in (1, 2, 3):
                return None
            if state != 1:
                continue
            for offset, expected in ((-.005, 1), (.005, 2)):
                probe = [x+offset*n for x,n in zip(point, normal)]
                side = modeling.AskPointContainment(probe, body_tag)
                if type(side) is not int or side != expected:
                    return None
            return normal
    except Exception:
        # NXOpen exception types vary by release. An unavailable UF query
        # leaves orientation unknown without invalidating unrelated evidence.
        return None
    return None


def _sewn_normals(m, edge_ids, face_tags, faces, edges):
    """Sample the persisted two-sided normals. No claim of global G1 or G2."""
    report = dict(scope="sampled_edge_normals", complete=False, edges=len(edge_ids),
                  samples=0, max_angle_deg=None, max_residual_mm=None)
    if not 1 <= len(edge_ids) <= 64 or len(face_tags) != len(faces):
        return report
    owners = [[] for _ in edge_ids]
    for tag, face in zip(face_tags, faces):
        for index in face["edges"]:
            owners[index].append(tag)
    peak, residual = -1., 0.
    sampled = []
    def gap_mm(a, b):
        return math.sqrt(sum((x-y)**2 for x,y in zip(a,b)))
    def vector(v):
        if len(v) != 3 or not all(math.isfinite(x) for x in v):
            raise ValueError("invalid seam vector")
        return list(v)
    try:
        for edge, idx in edge_ids.items():
            if len(owners[idx]) != 2 or len(set(owners[idx])) != 2:
                return report
            # A trimmed face may not have a full UV side for this edge. Try
            # both owners, but never fall back after ambiguous or invalid data.
            ends = [vector(v) for v in edges[idx]["ends"]]
            if len(ends) != 2 or gap_mm(*ends) <= .0002:
                return report

            def side_point(owner, bounds, side, t):
                u0,u1,v0,v1 = bounds
                u,v = u0+t*(u1-u0), v0+t*(v1-v0)
                uv = ([u,v0], [u,v1], [u0,v], [u1,v])[side]
                return vector(m.AskFaceProps(owner, uv)[0])

            candidates = []
            for owner in sorted(owners[idx]):
                bounds = list(m.AskFaceUvMinmax(owner))
                if (len(bounds) != 4 or not all(math.isfinite(x) for x in bounds)
                        or bounds[0] >= bounds[1] or bounds[2] >= bounds[3]):
                    return report
                matches = []
                for side in range(4):
                    mid = side_point(owner, bounds, side, .5)
                    distance = m.AskMinimumDist(edge, 0, 0, [0.,0.,0.], 1, mid)[0]
                    if not math.isfinite(distance) or distance < 0:
                        return report
                    if distance <= .0001:
                        matches.append(side)
                if len(matches) > 1:
                    return report
                if not matches:
                    continue
                side = matches[0]
                start, finish = (side_point(owner, bounds, side, t) for t in (0., 1.))
                end_error = min(max(gap_mm(start,x),gap_mm(finish,y))
                                for x,y in (ends,ends[::-1]))
                if end_error <= .0001:
                    residual = max(residual, end_error)
                    candidates.append((owner, bounds, side, [start, finish]))
            if not candidates:
                return report
            angles = []
            for i in range(1, 16):
                # Owners need not share the same parameterization. Check both
                # traces against the edge and project one stable set of 15
                # positions onto both incident surfaces for comparison.
                point = None
                for owner, bounds, side, seen in candidates:
                    sample = side_point(owner, bounds, side, i/16.)
                    dist,actual,_ = m.AskMinimumDist(edge, 0, 0, [0.,0.,0.], 1, sample)
                    actual = vector(actual)
                    if (not 0 <= dist <= .0001 or gap_mm(actual,sample) > .0001
                            or any(gap_mm(actual,old) <= 1.e-8 for old in seen)):
                        return report
                    seen.append(actual)
                    residual = max(residual, dist, gap_mm(actual,sample))
                    if point is None:
                        point = actual
                normals = []
                for tag in owners[idx]:
                    uv, closest = m.AskFaceParm(tag, point)
                    props = m.AskFaceProps(tag, list(uv))
                    for measured in (vector(closest), vector(props[0])):
                        if m.AskPointContainment(measured,tag) not in (1,3):
                            return report
                        gap = gap_mm(measured, point)
                        if gap > .0001:
                            return report
                        residual = max(residual, gap)
                    normal = vector(props[5])
                    if abs(sum(x*x for x in normal)-1) > 1.e-7:
                        return report
                    normals.append(normal)
                a,b = normals
                cross = [a[j-2]*b[j-1]-a[j-1]*b[j-2] for j in range(3)]
                angle = math.degrees(math.atan2(math.sqrt(sum(x*x for x in cross)),
                                                 sum(x*y for x,y in zip(a,b))))
                if angle > peak:
                    peak = angle
                    peak_edge, fraction = idx, i/16.
                angles.append(angle)
                report["samples"] += 1
            sampled.append(dict(edge=idx,angles_deg=angles))
    except Exception:
        return report
    report.update(complete=True, max_angle_deg=peak, max_residual_mm=residual,
                  peak_edge=peak_edge, peak_face_fraction=fraction, by_edge=sampled)
    return report


def survey(nx, part, uf, body, volume):
    """Anonymous topology in model coordinates, including trim bounds and adjacency."""
    def bounds(obj):
        low, axes, size = uf.ModlGeneral.AskBoundingBoxExact(obj.Tag, 0)
        if any(abs(axes[i][j] - int(i == j)) > 1e-8 for i in range(3) for j in range(3)):
            raise ValueError("expected absolute frame")
        return list(low) + [low[i]+size[i] for i in range(3)]
    faults = uf.Modeling.AskBodyConsistency(body.Tag)
    if faults[0] != 0:
        raise ValueError("inconsistent reopened body")
    features = [str(f.FeatureType) for f in part.Features if not f.Suppressed]
    edges, faces, ids = [], [], {}
    for edge in body.GetEdges():
        if len(edges) >= 2000:
            raise ValueError("too many edges")
        ids[edge.Tag] = len(edges)
        edges.append(dict(kind=("line" if edge.SolidEdgeType == nx.Edge.EdgeType.Linear else
                                "arc" if edge.SolidEdgeType == nx.Edge.EdgeType.Circular else "other"),
                          length=edge.GetLength(), bounds=bounds(edge),
                          ends=[[p.X,p.Y,p.Z] for p in edge.GetVertices()]))
    face_tags = []
    for face in body.GetFaces():
        face_tags.append(face.Tag)
        if len(faces) >= 1000:
            raise ValueError("too many faces")
        kind, point, axis, _, radius, angle, sign = uf.Modeling.AskFaceData(face.Tag)
        row = dict(kind={16:"Cylindrical",17:"Conical",18:"Spherical",19:"Toroidal",
                         22:"Planar",43:"Parametric"}.get(kind,"Other"), uf_type=kind,
                   bounds=bounds(face), edges=[ids[e.Tag] for e in face.GetEdges()])
        if kind in (16,17,18,19,22):
            row.update(point=list(point), sign=sign)
            if kind != 18:
                row["axis"] = list(axis)
            if kind != 22:
                row["radius"] = radius
            if kind in (17,19):
                row["angle_or_minor"] = angle
        if kind == 22:
            row["outward_normal"] = _plane_outward(uf.Modeling, face.Tag, body.Tag, row["axis"])
        if kind == 43:
            lo, hi, low, high = uf.Modeling.AskFaceUvMinmax(face.Tag)
            row["grid"] = [list(uf.Modeling.AskFaceProps(face.Tag,
                           [lo+(hi-lo)*i/4.,low+(high-low)*j/4.])[0])
                           for i in range(5) for j in range(5)]
        faces.append(row)
    result = dict(body_count=1, consistency_faults=0, bounds_mm=bounds(body), units="mm",
                  features=features, volume_mm3=volume, faces=faces, edges=edges)
    if features and features[-1] == "SEW":
        result["seam_normals"] = _sewn_normals(uf.Modeling, ids, face_tags, faces, edges)
    return result


def main():
    import NXOpen

    folder, session, part, body, uf = open_copy()
    drawing = os.environ.get("NXAK_INSPECT_DRAWING")
    if drawing == "section776":
        import sys
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        try:
            import section_probe776
            raw = os.environ["NXAK_SECTION776"]
            if len(raw) > 8192:
                raise ValueError("section frames too large")
            spec = json.loads(raw)
            if isinstance(spec, dict) and set(spec) == {"refine_projection"}:
                frames = spec["refine_projection"]
                def measure(frame):
                    return section_probe776.extract(NXOpen, session, frame)
                report = section_probe776.guarded_refine(frames, measure)
                observations, _ = section_probe776.verify_guarded(frames, report)
                for frame, obs, group in zip(frames, observations, report):
                    cross, _ = section_probe776.cross_plan(frame, obs, group["edges"])
                    if cross is not None:
                        group["cross"] = measure(cross)
            elif isinstance(spec, list):
                if not 2 <= len(spec) <= 8 or sum(len(section_probe776.validate(s)["offsets"]) for s in spec) > 64:
                    raise ValueError("section matrix exceeds sampling budget")
                report = [section_probe776.extract(NXOpen, session, s) for s in spec]
            else:
                report = section_probe776.extract(NXOpen, session, spec)
            with (folder / "inspection.json").open("x", encoding="utf8") as out:
                json.dump(report, out, allow_nan=False)
            return
        finally:
            sys.path.pop(0)
    volume = uf.Modeling.AskMassProps3d(
        [body.Tag], 1, 1, 3, 1., 1, [0.99999] + [0.] * 10
    )[0][1] * 1000
    with (folder / "inspection.json").open("x", encoding="utf8") as out:
        if drawing == "survey":
            json.dump(survey(NXOpen, part, uf, body, volume), out, allow_nan=False)
            return
        if drawing in ("1", "angled"):
            json.dump(drawing_evidence(NXOpen, uf, body, volume, drawing == "angled"), out, allow_nan=False)
            return
        result = dict(snapshot=extract(NXOpen, uf, body), volume_mm3=volume)
        if os.environ.get("NXAK_INSPECT_NATIVE") == "1":
            result["expressions"] = expression_snapshot(part)
        json.dump(result, out, allow_nan=False)


if __name__ == "__main__":
    main()
