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
    for face in body.GetFaces():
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
        if kind == 43:
            lo, hi, low, high = uf.Modeling.AskFaceUvMinmax(face.Tag)
            row["grid"] = [list(uf.Modeling.AskFaceProps(face.Tag,
                           [lo+(hi-lo)*i/4.,low+(high-low)*j/4.])[0])
                           for i in range(5) for j in range(5)]
        faces.append(row)
    return dict(body_count=1, consistency_faults=0, bounds_mm=bounds(body), units="mm",
                features=features, volume_mm3=volume, faces=faces, edges=edges)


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
            if isinstance(spec, list):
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
