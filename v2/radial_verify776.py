# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Independent radial checks on anonymous, absolute-frame survey evidence.

Only Z-aligned full circular walls and vertical tangent flats are checked.
Tool Z intervals establish overlap, not depth or material between sections.
"""
import math


_EPS = 1e-6
_COMMAND = .002


def _number(v):
    return type(v) in (float, int) and -1e9 <= v <= 1e9


def _vec(v, size):
    return type(v) in (list, tuple) and len(v) == size and all(map(_number, v))


def _require(ok):
    if not ok:
        raise ValueError("invalid radial measurement")


def _dot(a, b):
    return a[0]*b[0]+a[1]*b[1]


def _difference(a, b):
    return a[0]-b[0], a[1]-b[1]


def _dist(a, b):
    return math.hypot(*_difference(a, b))


def _overlap(z, *bounds):
    return min([z[1]]+[b[5] for b in bounds])-max([z[0]]+[b[2] for b in bounds])


def _row(row):
    _require(type(row) is dict and row["kind"] in ("bore", "flat"))
    _require(type(row["index"]) is int and 1 <= row["index"] <= 128
             and type(row["id"]) is str and 0 < len(row["id"]) <= 128)
    _require(all(_vec(row[k], 2) for k in ("normal", "nominal", "point", "center", "z")))
    n, d = row["normal"], _difference(row["nominal"], row["center"])
    _require(abs(math.hypot(*n)-1) <= 1e-8 and _dot(n, d) > 0
             and abs(n[0]*d[1]-n[1]*d[0]) <= _EPS)
    _require(_number(row["tolerance_mm"]) and 0 < row["tolerance_mm"] <= .25
             and _dist(row["point"], row["nominal"]) <= row["tolerance_mm"]+1e-10
             and row["z"][1] > row["z"][0])
    if row["kind"] == "bore":
        _require(_number(row["radius"]) and row["radius"] > 0)


def _index(m):
    _require(m["units"] == "mm" and type(m["body_count"]) is int and m["body_count"] == 1
             and type(m["consistency_faults"]) is int and m["consistency_faults"] == 0)
    edges, faces = m["edges"], m["faces"]
    _require(type(faces) is list and 0 < len(faces) <= 1000 and type(edges) is list and len(edges) <= 2000)
    planes, walls, borders = {}, {}, {}
    incidence = [0]*len(edges)
    for i, face in enumerate(faces):
        kind = face["uf_type"]
        if kind not in (16, 22):
            continue
        axis, b, ids = face["axis"], face["bounds"], face["edges"]
        _require(face["kind"] == ("Planar" if kind == 22 else "Cylindrical")
                 and _vec(axis, 3) and abs(sum(x*x for x in axis)-1) <= 1e-7
                 and _vec(b, 6) and all(b[k] <= b[k+3] for k in range(3))
                 and _vec(face["point"], 3) and type(face["sign"]) is int and abs(face["sign"]) == 1
                 and type(ids) is list and len(ids) <= len(edges)
                 and all(type(k) is int and 0 <= k < len(edges) for k in ids)
                 and len(set(ids)) == len(ids))
        for j in ids:
            incidence[j] += 1
            _require(incidence[j] <= 2)
        if kind == 22 and abs(axis[2]) < 1e-8:
            planes[i] = face
        if kind == 16 and face["sign"] == -1 and math.hypot(*axis[:2]) < 1e-8:
            _require(_number(face["radius"]) and face["radius"] > 0)
            walls[i] = face
            for j in ids:
                borders.setdefault(j, []).append(i)
    return planes, walls, borders, edges


def _closed(f, edges):
    # Reject partial cylindrical walls, even when their bounding box spans a
    # full diameter. Require both complete circular rims, without side trims.
    b, r, p = f["bounds"], f["radius"], f["point"]
    if len(f["edges"]) != 2 or b[5]-b[2] <= _EPS:
        return False
    rims = sorted((edges[i] for i in f["edges"]), key=lambda e:e["bounds"][2])
    for edge, z in zip(rims, (b[2], b[5])):
        box, ends = edge["bounds"], edge["ends"]
        target = (p[0]-r, p[1]-r, z, p[0]+r, p[1]+r, z)
        if (edge["kind"] != "arc" or not _number(edge["length"])
                or abs(edge["length"]-2*math.pi*r) > _EPS
                or not _vec(box, 6) or max(abs(a-c) for a,c in zip(box,target)) > _EPS
                or len(ends) != 2 or not all(_vec(v,3) for v in ends)
                or _dist(*ends) > _EPS or any(abs(v[2]-z) > _EPS for v in ends)
                or abs(_dist(ends[0],p)-r) > _EPS):
            return False
    return all(abs(b[k]-target[k]) <= _EPS for k in (0,1,3,4))


def _within(row, nominal, command):
    return nominal <= row["tolerance_mm"]+1e-10 and command <= _COMMAND+1e-10


def _bores(row, walls, edges):
    for i, f in walls.items():
        err = _dist(f["point"], row["nominal"])
        cmd = _dist(f["point"], row["point"])
        diameter = 2*abs(f["radius"]-row["radius"])
        overlap = _overlap(row["z"], f["bounds"])
        if (overlap > _EPS and _within(row, err, cmd) and _within(row, diameter, diameter)
                and _closed(f, edges)):
            yield ([i], err, cmd, overlap, diameter)


def _flats(row, planes, walls, borders, edges):
    n = row["normal"]
    tangent = (-n[1], n[0])
    pieces = {}
    for i, f in planes.items():
        a, b = f["axis"], f["bounds"]
        # The trimmed face must retain material towards the drawing centre.
        # Parameter axes and UF sign alone cannot certify the solid side.
        outward = f.get("outward_normal")
        if (not _vec(outward, 3) or abs(outward[2]) > 1e-8
                or _dist(outward, n) > 1e-8):
            continue
        if abs(_dot(a, tangent)) > 1e-8 or _overlap(row["z"], b) <= _EPS:
            continue
        err = abs(_dot(a, _difference(f["point"], row["nominal"])))
        cmd = abs(_dot(a, _difference(f["point"], row["point"])))
        if not _within(row, err, cmd):
            continue
        middle = tuple((b[k]+b[k+3])/2 for k in (0,1))
        width = sum(abs(tangent[k])*(b[k+3]-b[k]) for k in (0,1))
        offset = _dot(tangent, _difference(middle, row["nominal"]))
        if (width <= _EPS or abs(_dot(a, _difference(middle,f["point"]))) > _EPS
                or abs((b[3]-b[0])*abs(a[0])-(b[4]-b[1])*abs(a[1])) > _EPS):
            continue
        if abs(offset) < width/2-_EPS:
            yield ([i], err, cmd, _overlap(row["z"], b), None)
            continue
        # A tangent point removed by a round opening leaves two coplanar
        # faces. Join only via their actual shared inner cylindrical wall.
        for j in f["edges"]:
            for k in borders.get(j, ()):
                edge = edges[j]
                if edge["kind"] != "line":
                    continue
                ends = edge["ends"]
                _require(len(ends) == 2 and all(_vec(v,3) for v in ends))
                p, q = ends
                eb = edge["bounds"]
                _require(_vec(eb,6) and all(abs(min(p[d],q[d])-eb[d]) <= _EPS and
                         abs(max(p[d],q[d])-eb[d+3]) <= _EPS for d in range(3)))
                if (_dist(p,q) > _EPS or abs(p[2]-q[2]) <= _EPS
                        or abs(_dot(a, _difference(p,f["point"]))) > _EPS
                        or abs(_dist(p,walls[k]["point"])-walls[k]["radius"]) > _EPS
                        or abs(_dot(tangent,_difference(p,middle))+math.copysign(width/2,offset)) > _EPS):
                    continue
                pieces.setdefault(k, []).append((i, offset, err, cmd, eb))
    for k, pair in pieces.items():
        if len(pair) != 2 or pair[0][1]*pair[1][1] >= 0:
            continue
        left, right = pair
        a, b = planes[left[0]], planes[right[0]]
        overlap = _overlap(row["z"], a["bounds"], b["bounds"], walls[k]["bounds"], left[4], right[4])
        if overlap > _EPS and abs(_dot(n,_difference(a["point"], b["point"]))) <= _EPS:
            yield ([left[0], right[0]], max(left[2],right[2]), max(left[3],right[3]), overlap, None)


def verify(rows, measurements, dimensions=()):
    """Match each declared step to unique survey face indices (zero based)."""
    issues, matches = [], []
    try:
        _require(type(rows) is list and 0 < len(rows) <= 128)
        planes, walls, borders, edges = _index(measurements)
        used, seen = set(), set()
        for row in rows:
            _row(row)
            idx = row["index"]
            _require(idx not in seen)
            seen.add(idx)
            choices = list(_bores(row, walls, edges) if row["kind"] == "bore"
                           else _flats(row, planes, walls, borders, edges))
            if len(choices) != 1:
                issues.append(dict(index=idx, code="ambiguous" if choices else "unconfirmed"))
                continue
            faces, err, cmd, overlap, diameter = choices[0]
            if used.intersection(faces):
                issues.append(dict(index=idx, code="face_reused"))
                continue
            used.update(faces)
            hit = dict(index=idx, faces=faces, error_mm=err, command_error_mm=cmd, overlap_mm=overlap)
            if diameter is not None:
                hit["diameter_error_mm"] = diameter
                hit["diameter_source"] = "plan_only"
                # Group diameter is the pitch circle. Only direct d references
                # in the already reviewed document declare a bore diameter.
                refs = [d for d in dimensions if [idx, "d"] in d["refs"]]
                if refs:
                    _require(len(refs) == 1 and refs[0]["estimated"] is False
                             and _number(refs[0]["value"]) and refs[0]["value"] == 2*row["radius"])
                    hit.update(diameter_source="declared_dimension",
                               dimension_id=refs[0]["id"], declared_mm=refs[0]["value"])
            else:
                hit["material_side_verified"] = True
            matches.append(hit)
    except (TypeError, ValueError, KeyError, IndexError, OverflowError):
        return dict(verified=False, issues=[dict(code="invalid_radial_evidence")], matches=[])
    return dict(verified=not issues, issues=issues, matches=matches)
