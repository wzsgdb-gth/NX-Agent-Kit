# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Bind independent orthographic observations to one immutable review document."""
from hashlib import sha256

import plan771
import drawing_background775


def split(doc):
    model = dict(doc)
    if "reference_views" in model:
        import views775
        views775.validate(model.pop("reference_views"))
    digest = sha256(plan771.canonical(doc).encode("ascii")).hexdigest()
    return model, digest


def compile_background(model, digest):
    if "angled" in model:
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
        if model.get("angled", {}).get("allow_intersections") and result["verified"]:
            evidence = dict(evidence, holes=angled775.merge_walls(evidence["holes"], evidence["bounds_mm"][5], angled775.candidate(model)["bores"]))
        views = views775.compare(doc["reference_views"], evidence)
        result["reference_views"] = views
        if not views["verified"]:
            result["verified"] = result["ok"] = False
            result["issues"].append(dict(code="reference_views_mismatch"))
    else:
        result["reference_views"] = dict(verified=False, reason="no_independent_views")
    return result

def outlines(image, crops, evidence):
    import contour775, views775
    if type(crops) is not dict or set(crops) != {"top","front","right"}:
        raise ValueError("three orthographic PNG crops required")
    projected = views775._project(evidence, {k: {"segments_mm": []} for k in crops})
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

    seam = []
    for i, p in enumerate(vertices):
        q = vertices[i-1]
        a, b = roof(p)-h, roof(q)-h
        top = p+[min(h, h+a)]
        other = q+[min(h, h+b)]
        points.extend((p+[0], top))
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
    if not changes:
        return None
    try:
        model, digest = split(fixed)
        if not projected_check(fixed, angled775.candidate(model))["verified"]:
            return None
    except ValueError:
        return None
    return dict(candidate_document=fixed, candidate_digest=digest, changes=changes,
                requires_review=True, submitted=False, nx_executed=False, scope="one_projected_axis")
