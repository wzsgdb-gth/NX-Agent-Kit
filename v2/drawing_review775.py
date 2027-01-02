# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Bind independent orthographic observations to one immutable review document."""
from hashlib import sha256
import math
import json

import plan771
import drawing_background775


def parse_document(raw):
    """Allow extra space for dimension references only on the background route."""
    if type(raw) is not str or len(raw) > 65536 or len(raw.encode("utf8")) > 65536:
        raise ValueError("oversize review document")
    if len(raw.encode("utf8")) <= 26000:
        return plan771.parse(raw)
    try:
        doc = json.loads(raw, object_pairs_hook=plan771.unique, parse_constant=plan771._invalid)
    except RecursionError:
        raise ValueError("document too deep") from None
    if type(doc) is not dict or not ({"compound","surface_sew"} & doc.keys()):
        raise ValueError("non-compound drawing exceeds 26000 bytes")
    return doc


def split(doc):
    if "compound" in doc or "surface_sew" in doc:
        kind = "compound" if "compound" in doc else "surface_sew"
        model = dict(doc)
        if "projection_sha256" in model:
            import section_matrix776
            if not section_matrix776._digest(model.pop("projection_sha256")):
                raise ValueError("invalid projection reference")
        if set(model) != {kind, "image_sha256", "drawing", "section_matrix"}:
            raise ValueError("compound drawings require dimensions, image and independent sections only")
        try:
            raw = json.dumps(doc, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
        except RecursionError:
            raise ValueError("document too deep") from None
        if len(raw) > 65536:
            raise ValueError("oversize compound drawing")
        return model, sha256(raw.encode("ascii")).hexdigest()
    model = dict(doc)
    if "reference_views" in model:
        import views775
        views775.validate(model.pop("reference_views"))
    digest = sha256(plan771.canonical(doc).encode("ascii")).hexdigest()
    return model, digest


def _sewn(model):
    from copy import deepcopy
    import re
    import background_shapes
    import section_matrix776
    import section_probe776
    import sew_plan776
    source = model["image_sha256"]
    d = model["drawing"]
    if (not isinstance(source, str) or not re.fullmatch("[0-9a-f]{64}", source)
            or len(set(source)) < 2 or source == sha256(b"").hexdigest()
            or type(d) is not dict or set(d) != {"title", "units", "assumptions"}
            or d["units"] != "mm" or type(d["assumptions"]) is not list
            or not 1 <= len(d["assumptions"]) <= 32
            or not all(type(x) is str and x.strip() and x.isprintable() and len(x) <= 160
                       for x in [d["title"]] + d["assumptions"])):
        raise ValueError("expected source, title and explicit surface assumptions in mm")
    matrix = model["section_matrix"]
    section_matrix776.validate_expectations(matrix)
    # Count each unoriented line once per frame. Padding repeated material
    # samples with different empty rays cannot establish independent evidence.
    owners = {}
    material = []
    for index, case in enumerate(matrix):
        if (case["image_sha256"] != source
                or any(row["estimated"] is not False for row in case["rows"])):
            raise ValueError("independent sections on the same source required")
        frame = section_probe776.validate(case["spec"])
        material.append(set())
        for line, row in zip(section_matrix776._lines(frame), case["rows"]):
            owners.setdefault(line, set()).add(index)
            if row["intervals"]:
                material[-1].add(line)
    if any(not any(len(owners[line]) == 1 for line in group) for group in material):
        raise ValueError("each section requires a unique nonempty material line")
    p = model["surface_sew"]
    if type(p) is not dict:
        raise ValueError("expected surface_sew parameters")
    # Check the bounded recipe structure before recursively copying user input.
    try:
        background_shapes.recipe(dict(shape="surface_sew", params=p))
    except RecursionError:
        raise ValueError("surface_sew document too deep") from None
    args = dict(shape="surface_sew", params=deepcopy(p))
    volume = sew_plan776.estimate_volume(p["sheets"], p["tolerance_mm"])
    if not math.isclose(volume, p["expected_mm3"], rel_tol=1.e-8):
        raise ValueError("surface volume differs from the integrated design")
    return [], dict(title=d["title"], image_sha256=source, assumptions=list(d["assumptions"]),
                    sheet_count=len(p["sheets"]), estimated_mm3=volume), dict(
                        ready=True, submit_arguments=args, scope="estimated_surface_and_sections",
                        submitted=False, execution_verified=False, drawing_verified=False)


def compile_background(model, digest):
    if "surface_sew" in model:
        steps, summary, candidate = _sewn(model)
    elif "compound" in model:
        import compound_drawing776
        import background_shapes
        steps, summary, candidate = compound_drawing776.compile_review(model)
        background_shapes.digest(candidate["submit_arguments"])
    elif "angled" in model:
        import angled775
        candidate = angled775.candidate(model)
        summary = dict(title=model["drawing"]["title"], image_sha256=model.get("image_sha256", ""),
                       operations=len(candidate["submit_arguments"]["params"].get("steps", [1])))
        steps = []
    else:
        steps, summary = plan771.compile_plan(model)
        candidate = drawing_background775.candidate(model, steps, summary)
    summary["digest"] = candidate["plan_digest"] = digest
    return steps, summary, candidate


def check(doc, model, steps, evidence):
    if "angled" in model:
        import angled775
        result = angled775.verify(model, evidence)
    else:
        import drawing_verify775
        result = drawing_verify775.verify(model, steps, evidence)
    result["image_verified"] = False
    if "reference_views" in doc:
        import views775
        try:
            if "angled" in model and result["verified"]:
                evidence = measured_geometry(model, evidence)
            views = views775.compare(doc["reference_views"], evidence)
        except ValueError as exc:
            views = dict(verified=False,ok=False,issues=[dict(code=str(exc))])
        result["reference_views"] = views
        if not views["verified"]:
            result["verified"] = result["ok"] = False
            result["issues"].append(dict(code="reference_views_mismatch"))
    else:
        result["reference_views"] = dict(verified=False, reason="no_independent_views")
    return result


def measured_geometry(model, evidence):
    """Use the plan to identify faces only. Recover arc data from the reopened body."""
    import angled775, edge775
    expected = angled775.candidate(model)
    rows = edge775.bore_rows(expected,evidence)
    h = evidence["bounds_mm"][5]
    if expected["intersecting_bores"]:
        rows = angled775.merge_walls(rows,h,expected["bores"])
    arcs = []
    for check in expected["edge_checks"]:
        if check["kind"] != "arc":
            continue
        faces = [f for f in evidence["edge_faces"] if edge775._matches(check,f,h)]
        if len(faces) != 1:
            raise ValueError("ambiguous blend support")
        face, = faces
        x,y,z = face["point"]
        u,v,w = face["direction"]
        center = [x-z*u/w,y-z*v/w]
        ends = []
        for target in (check["start"],check["end"]):
            matches = []
            for edge in evidence["edges_mm"]:
                a,b = sorted((edge[:3],edge[3:]),key=lambda q:q[2])
                if max(math.dist(a,target+[0]),math.dist(b,target+[h])) <= .01:
                    matches.append(list(a[:2]))
            if len(matches) != 1 or abs(math.dist(matches[0],center)-face["radius"]) > .01:
                raise ValueError("invalid blend tangency")
            ends.append(matches[0])
        a,b = [math.atan2(q[1]-center[1],q[0]-center[0]) for q in ends]
        # The supported blends always subtend less than a half circle.
        sweep = math.atan2(math.sin(b-a),math.cos(b-a))
        if sweep*check["sweep_rad"] <= 0:
            raise ValueError("inconsistent blend orientation")
        arcs.append(dict(start=ends[0],end=ends[1],center=center,
                         radius=face["radius"],sweep_rad=sweep))
    return dict(evidence,holes=rows,arcs_mm=arcs)


def _arc_segments(projected, arcs, box):
    """Add contour strokes only. Reference landmarks continue to use real linear edges."""
    top = projected["top"]["segments_mm"]
    # Allocate the rasterizer's bounded line budget by arc length in
    # square-root radius units, giving roughly equal chordal error.
    budget = 256-len(top)
    weights = [abs(a["sweep_rad"])*math.sqrt(a["radius"]) for a in arcs]
    total = math.fsum(weights)
    if budget < 2*len(arcs):
        raise ValueError("too many contour segments")
    for arc,weight in zip(arcs,weights):
        r,sweep = arc["radius"],arc["sweep_rad"]
        x,y = arc["center"]
        start,end = arc["start"],arc["end"]
        angle = math.atan2(start[1]-y,start[0]-x)
        count = min(64,2+int((budget-2*len(arcs))*weight/total))
        points = [start]
        for k in range(1,count):
            t = angle+sweep*k/count
            points.append([x+r*math.cos(t),y+r*math.sin(t)])
        points.append(end)
        top.extend(a+b for a,b in zip(points,points[1:]))
        # A vertical quarter or oblique blend may extend beyond both
        # tangent endpoints. Include exact silhouette generators.
        for i,name in enumerate(("front","right")):
            lines = projected[name]["segments_mm"]
            values = [start[i],end[i]]
            for sign in (-1,1):
                t = i*math.pi/2 + (math.pi if sign<0 else 0)
                if ((t-angle)*math.copysign(1,sweep))%math.tau < abs(sweep):
                    q = arc["center"][i]+sign*r
                    values.append(q)
                    lines.append([q,box[2],q,box[5]])
            for z in (box[2],box[5]):
                lines.append([min(values),z,max(values),z])


def outlines(image, crops, evidence, *, model=None):
    import contour775, views775
    if type(crops) is not dict or set(crops) != {"top","front","right"}:
        raise ValueError("three orthographic PNG crops required")
    try:
        if model is not None and model.get("angled",{}).get("edges"):
            evidence = measured_geometry(model,evidence)
        projected = views775._project(evidence, {k: {"segments_mm": []} for k in crops})
        if evidence.get("arcs_mm"):
            _arc_segments(projected,evidence["arcs_mm"],evidence["bounds_mm"])
    except ValueError as exc:
        return dict(verified=False, per_view={}, scope="exterior_only", image_verified=False,
                    issues=[dict(code=str(exc))])
    result = {k: contour775.compare(image, crop, projected[k]["segments_mm"], ignore_labels=True)
              for k,crop in crops.items()}
    return dict(verified=all(row["verified"] for row in result.values()), per_view=result,
                scope="exterior_only", image_verified=False)


def projected_check(doc, candidate):
    import views775
    return views775.compare(doc["reference_views"], projected_geometry(candidate))


def projected_geometry(candidate):
    """Predict landmarks from the plan without using the PRT or altering references."""
    params = candidate["submit_arguments"]["params"]
    vertices = params.get("steps", [params])[0]["vertices"]
    bounds = candidate["predicted"]["bounds_mm"]
    h = bounds[5]
    points, lines = [], []
    extras = params.get("steps", [])[1+len(candidate["bores"]):]
    plane = next((row for row in extras if row["op"] == "cylinder"), None)

    def roof(p):
        if plane is None:
            return h
        x, y, z = plane["origin"]
        u, v, w = plane["dir"]
        return z - ((p[0]-x)*u+(p[1]-y)*v)/w

    outline = candidate.get("outline")
    if outline and candidate.get("edge_checks"):
        vertices = [item["end"] for item in outline]
    else:
        outline = None
    seam = []
    for i, p in enumerate(vertices):
        q = vertices[i-1]
        a, b = roof(p)-h, roof(q)-h
        top = p+[min(h, h+a)]
        other = q+[min(h, h+b)]
        points.extend((p+[0], top))
        if outline and outline[i]["kind"] == "arc":
            # Surface cuts are guarded away from blends. Only the vertical
            # tangent remains a straight edge at this endpoint.
            lines.append(p+[0]+top)
            continue
        lines.extend((q+[0]+p+[0], p+[0]+top))
        if a*b < -1e-12:
            meet = [x+(y-x)*a/(a-b) for x,y in zip(p,q)]+[h]
            points.append(meet)
            seam.append(meet)
            lines.extend((other+meet, meet+top))
        else:
            lines.append(other+top)
            if plane and abs(a) < 1e-9:
                seam.append(top)
    if seam:
        # Join only ridge intervals inside a potentially concave polygon.
        import background_shapes as shapes
        ring = list(zip(vertices, vertices[1:]+vertices[:1]))
        seam.sort(key=lambda p: p[0]*plane["dir"][1]-p[1]*plane["dir"][0])
        for a,b in zip(seam, seam[1:]):
            if shapes.journal.inside(ring, [(x+y)/2 for x,y in zip(a[:2],b[:2])]):
                lines.append(a+b)
    holes = [dict(point=b["bottom"]+[0], direction=b["direction"],
                  diameter=b["diameter"], start_z=b.get("start_z",0), end_z=b.get("end_z",h)) for b in candidate["bores"]]
    data = dict(body_count=1, bounds_mm=bounds, vertices_mm=points, edges_mm=lines, holes=holes)
    if outline:
        data["arcs_mm"] = [item for item in outline if item["kind"] == "arc"]
    return data


def propose_axis(doc):
    """One literal oblique bore, independently dimensioned in three consistent views."""
    import copy
    import angled775
    fixed = copy.deepcopy(doc)
    views = fixed.get("reference_views")
    holes = fixed["angled"].get("holes", [])
    if len(holes) != 1 or "depth" in holes[0] or not views or any(len(v.get("axes_mm", [])) != 1 for v in views.values()):
        return None
    x, y, u, v, d = views["top"]["axes_mm"][0]
    hole = holes[0]
    changes = []
    for name, expected in (("bottom",[x,y]), ("top",[u,v]), ("diameter",d)):
        before = hole[name]
        if before == expected:
            continue
        if name == "diameter":
            if type(before) not in (int, float):
                return None
        elif any(type(old) not in (int,float) and old != new for old,new in zip(before, expected)):
            return None
        changes.append(dict(hole=1, field=name, before=before, after=expected))
        hole[name] = expected
    # All three fields are now literal. Apply the same endpoint, diameter
    # and bore-type limits as the multi-hole proposal before re-review.
    import multifix775
    if not changes or not multifix775._fits(doc["angled"]["holes"][0], hole):
        return None
    try:
        model, digest = split(fixed)
        if not projected_check(fixed, angled775.candidate(model))["verified"]:
            return None
    except ValueError:
        return None
    return dict(candidate_document=fixed, candidate_digest=digest, changes=changes,
                requires_review=True, submitted=False, nx_executed=False, scope="one_projected_axis")
