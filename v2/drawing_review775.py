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
        views = views775.compare(doc["reference_views"], evidence)
        result["reference_views"] = views
        if not views["verified"]:
            result["verified"] = result["ok"] = False
            result["issues"].append(dict(code="reference_views_mismatch"))
    else:
        result["reference_views"] = dict(verified=False, reason="no_independent_views")
    return result

def projected_check(doc, candidate):
    """Predict landmarks from the plan without using the PRT or altering references."""
    import views775
    params = candidate["submit_arguments"]["params"]
    vertices = params.get("steps", [params])[0]["vertices"]
    bounds = candidate["predicted"]["bounds_mm"]
    h = bounds[5]
    points, lines = [], []
    for i, p in enumerate(vertices):
        for z in (0, h):
            points.append(p+[z])
            lines.append(vertices[i-1]+[z]+p+[z])
        lines.append(p+[0]+p+[h])
    holes = [dict(point=b["bottom"]+[0], direction=b["direction"],
                  diameter=b["diameter"], start_z=0, end_z=h) for b in candidate["bores"]]
    data = dict(body_count=1, bounds_mm=bounds, vertices_mm=points, edges_mm=lines, holes=holes)
    return views775.compare(doc["reference_views"], data)


def propose_axis(doc):
    """One literal oblique bore, independently dimensioned in three consistent views."""
    import copy
    import angled775
    fixed = copy.deepcopy(doc)
    views = fixed.get("reference_views")
    holes = fixed["angled"].get("holes", [])
    if not views or len(holes) != 1 or any(len(v.get("axes_mm", [])) != 1 for v in views.values()):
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
