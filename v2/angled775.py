# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Straight polygonal stock with oblique through bores, in the drawing's XY frame.

No arbitrary execution. All dimensions resolve before the reviewed background
recipe is returned. Side faces follow polygon edges and need not align to X/Y.
"""
import hashlib
import math
import re

import background_shapes as shapes
import chains771
import drawing771
import operations771
import plan771


def _clear(vertices, bottom, top, radius, cosine):
    # An oblique bore's XY slice is an ellipse. Compress the coordinate along
    # the slope by cos(tilt) so the entire swept section becomes a capsule.
    dx, dy = (t-b for t, b in zip(top, bottom))
    run = math.hypot(dx, dy)
    ux, uy = (dx/run, dy/run) if run else (1., 0.)

    def project(p):
        x, y = p[0]-bottom[0], p[1]-bottom[1]
        return (cosine*(ux*x+uy*y), ux*y-uy*x)

    points = list(map(project, vertices))
    edges = list(zip(points, points[1:]+points[:1]))
    a, b = (0., 0.), (cosine*run, 0.)
    j = shapes.journal
    if not j.inside(edges, a):
        return False
    for c, d in edges:
        if min(j.gap(a,c,d), j.gap(b,c,d)) <= radius+.01:
            return False
        if b != a:
            if min(j.gap(c,a,b), j.gap(d,a,b)) <= radius+.01:
                return False
            if j.cross(a,b,c)*j.cross(a,b,d) < 0 and j.cross(c,d,a)*j.cross(c,d,b) < 0:
                return False
    return True


def _separated(first, second):
    # Conservative: circular bounds of both ellipses must be disjoint at
    # every common z, including between the two end planes.
    def difference(key):
        return [x-y for x, y in zip(first[key], second[key])]
    p, q = difference("bottom"), difference("top")
    gap = math.hypot(*p) if p == q else shapes.journal.gap((0., 0.), p, q)
    return gap > .01 + sum(s["diameter"]/(2*s["direction"][2]) for s in (first, second))


def candidate(doc):
    """Accept drawing, target and angled={vertices,distance,holes?}; no NX calls."""
    if type(doc) is not dict or set(doc)-{"chains","image_sha256"} != {"drawing","target","angled"}:
        raise ValueError("expected drawing, target and angled")
    if "image_sha256" in doc and (type(doc["image_sha256"]) is not str
                                 or not re.fullmatch("[0-9a-f]{64}",doc["image_sha256"])):
        raise ValueError("invalid image digest")
    drawing, spec = doc["drawing"], doc["angled"]
    dims = drawing771.validate_drawing(drawing)
    chains = doc.get("chains", [])
    chains771.check_chains(chains, dims)
    if drawing["assumptions"]:
        raise ValueError("clarify estimated or assumed dimensions")
    if type(spec) is not dict or set(spec)-{"holes"} != {"vertices","distance"}:
        raise ValueError("expected vertices, distance and optional holes")
    raw = spec["vertices"]
    holes = spec.get("holes", [])
    if type(raw) is not list or not 3 <= len(raw) <= 64 or type(holes) is not list or len(holes)>31:
        raise ValueError("expected 3..64 vertices and 0..31 through bores")
    resolve = operations771._resolver(dims)

    def xy(p):
        return list(operations771._vector(p, 2, resolve))

    vertices = list(map(xy, raw))
    h = resolve(spec["distance"])
    profile = dict(vertices=vertices, distance=h)
    _, _, stock = shapes.profile_recipe("extrude", profile)
    rows, bores, losses = [dict(op="extrude", **profile)], [], []
    for index, hole in enumerate(holes, 1):
        if type(hole) is not dict or set(hole) != {"bottom","top","diameter"}:
            raise ValueError("expected bottom and top XY centres, diameter")
        a, b, d = xy(hole["bottom"]), xy(hole["top"]), resolve(hole["diameter"])
        dx, dy = b[0]-a[0], b[1]-a[1]
        length = math.hypot(dx, dy, h)
        direction = [v/length for v in (dx,dy,h)]
        cosine = direction[2]
        if d < .02 or cosine < .1:
            raise ValueError("bore %d: diameter <0.02 mm or excessive inclination" % index)
        if not _clear(vertices, a, b, d/2, cosine):
            raise ValueError("bore %d: swept ellipse exits or touches profile" % index)
        bore = dict(bottom=a, top=b, diameter=d, direction=direction)
        if any(not _separated(bore, prev) for prev in bores):
            raise ValueError("bore %d: cannot prove separation from other bores" % index)
        bores.append(bore)
        # Keep both cylinder end disks entirely outside the slab.
        pad = (d/2*math.hypot(dx,dy)+.25*length)/h
        origin = [x-pad*u for x,u in zip(a+[0.], direction)]
        rows.append(dict(op="cylinder", mode="subtract", origin=origin, dir=direction,
                         d=d, h=length+2*pad))
        losses.append(math.pi*(d/2)**2*length)
    refs = set(plan771._refs(spec))
    if not any(drawing["dimensions"][key]["source"] == "marked" for key in refs):
        raise ValueError("link geometry to at least one marked dimension")
    check_refs = set(plan771._refs([[c['left'],c['right']] for c in chains]))
    if set(dims)-refs-check_refs:
        raise ValueError("unused drawing dimensions")
    volume = stock - math.fsum(losses)
    xs, ys = zip(*vertices)
    predicted = dict(bounds_mm=[min(xs),min(ys),0.,max(xs),max(ys),h], volume_mm3=volume)
    drawing771.check_target(doc["target"], predicted)
    if bores:
        args = dict(shape="compound", params=dict(steps=rows, expected_mm3=volume))
    else:
        args = dict(shape="extrude", params=profile)
    shapes.recipe(args)
    shapes.digest(args)
    return dict(ready=True, submitted=False, execution_verified=False, drawing_verified=False,
                plan_digest=hashlib.sha256(plan771.canonical(doc).encode("ascii")).hexdigest(),
                predicted=predicted, bores=bores, submit_arguments=args,
                scope="plan_geometry_only", requires_runtime_check=True)


def _reading(v):
    return type(v) in (float, int) and -1e16 <= v <= 1e16


def _vector(p, n):
    return type(p) in (tuple, list) and len(p) == n and all(map(_reading,p))


def _axis(row, h):
    if (type(row) is not dict or not _vector(row.get("point"),3)
            or not _vector(row.get("direction"),3)
            or not all(_reading(row.get(k)) for k in ("start_z","end_z","diameter"))
            or row["diameter"] <= 0 or row["end_z"] <= row["start_z"]):
        raise ValueError("invalid measured cylindrical wall")
    x, y, z = row["point"]
    u, v, w = row["direction"]
    if not w or abs(w) < .099999*math.hypot(u,v,w):
        raise ValueError("invalid measured axis")
    return [[x+(level-z)*(u/w), y+(level-z)*(v/w)] for level in (0.,h)]


def verify(doc, evidence):
    """Compare unordered reopened bore axes with both XY intercepts and through spans."""
    expected = candidate(doc)
    pred = expected["predicted"]
    issues, matches = [], []
    report = dict(ok=False,verified=False,issues=issues,matches=matches,
                  scope="bounds_volume_bore_axes",image_verified=False)
    if type(evidence) is not dict:
        issues.append(dict(code="missing_evidence"))
        return report
    if type(evidence.get("body_count")) is not int or evidence["body_count"] != 1:
        issues.append(dict(code="expected_one_body"))
    bounds, vol = evidence.get("bounds_mm"), evidence.get("volume_mm3")
    tol = .01+1e-9
    if (not _vector(bounds,6)
            or any(abs(a-b)>tol for a,b in zip(bounds,pred["bounds_mm"]))
            or any(bounds[i+3] <= bounds[i] or abs(bounds[i+3]-bounds[i]-size)>tol
                   for i,size in enumerate(doc["target"]["size_mm"]))):
        issues.append(dict(code="bounds_mismatch"))
    if (not _reading(vol) or vol<=0 or not math.isclose(vol,pred["volume_mm3"],rel_tol=1e-5)
            or not math.isclose(vol,doc["target"].get("volume_mm3",vol),rel_tol=1e-5)):
        issues.append(dict(code="volume_mismatch"))
    rows = evidence.get("holes")
    h = pred["bounds_mm"][5]
    if type(rows) is not list or len(rows) != len(expected["bores"]):
        issues.append(dict(code="wall_count", expected=len(expected["bores"])))
        return report
    try:
        axes = [_axis(row,h) for row in rows]
    except ValueError:
        issues.append(dict(code="invalid_hole_evidence"))
        return report
    unused = set(range(len(rows)))
    for i,bore in enumerate(expected["bores"],1):
        def diff(k):
            a,b = axes[k]
            row = rows[k]
            return dict(bottom_mm=math.dist(a,bore["bottom"]), top_mm=math.dist(b,bore["top"]),
                        diameter_mm=row["diameter"]-bore["diameter"],
                        start_mm=row["start_z"],end_mm=row["end_z"]-h,
                        depth_z_mm=row["end_z"]-row["start_z"]-h)
        score,j,delta = min((max(map(abs,d.values())),k,d) for k in unused for d in [diff(k)])
        unused.remove(j)
        if score>tol:
            issues.append(dict(code="bore_mismatch",index=i,row=j,delta=delta))
        else:
            matches.append(dict(index=i,row=j,delta=delta))
    report["ok"] = report["verified"] = not issues
    return report
