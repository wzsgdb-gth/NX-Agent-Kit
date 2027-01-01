# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Exact partial top bevel and single or paired spherical caps for angled775 stock."""
import math

import background_shapes as shapes
import operations771

_MARGIN = .01


def _wedge(points):
    """Integrate positive affine depth on a possibly concave XY polygon."""
    clipped = []
    for a, b in zip(points[-1:]+points[:-1], points):
        if (a[2] > 0) != (b[2] > 0):
            t = a[2]/(a[2]-b[2])
            clipped.append((a[0]+t*(b[0]-a[0]), a[1]+t*(b[1]-a[1]), 0.))
        if b[2] > 0:
            clipped.append(b)
    # A signed fan also handles disconnected pieces. Artificial bridges
    # on the clipping line cancel, and triangle mean depth is exact.
    a = clipped[0]
    return abs(math.fsum(shapes.journal.cross(a,b,c)*(a[2]+b[2]+c[2])/6
                         for b,c in zip(clipped[1:],clipped[2:])))


def _plane(point, normal, vertices, h, footprints):
    x, y, z = point
    u, v, w = shapes.ops.axis(normal)
    slope = math.hypot(u,v)
    if w <= 0 or slope < 1e-9:
        raise ValueError("expected inclined plane with upward normal")

    def signed(p):
        return (p[0]-x)*u+(p[1]-y)*v+(h-z)*w

    distances = list(map(signed, vertices))
    if min(distances) > 0 or max(distances) <= _MARGIN or max(distances) >= (h-_MARGIN)*w:
        raise ValueError("plane must cut part of the top and clear the bottom")
    for a,b,r in footprints:
        if max(signed(a),signed(b))+r*slope >= -_MARGIN:
            raise ValueError("plane cannot clear a bore or spherical cap")

    # Project the stock centre onto the plane. A disk covering the stock's
    # bounding sphere makes the cylinder's near end the only cutting face.
    xs, ys = zip(*vertices)
    mid = [(min(xs)+max(xs))/2, (min(ys)+max(ys))/2, h/2]
    offset = signed(mid)-h*w/2
    axis = [u,v,w]
    origin = [m-offset*n for m,n in zip(mid,axis)]
    diameter = math.hypot(max(xs)-min(xs),max(ys)-min(ys),h)+2
    row = dict(op="cylinder",mode="subtract",origin=origin,dir=axis,
               d=diameter,h=max(distances)+1)
    return row, _wedge([(p[0],p[1],d/w) for p,d in zip(vertices,distances)])


def compile_cuts(cuts, vertices, h, bores, resolve):
    """Use validated stock and bore records. Return compound steps and removed mm³.

    A single upward plane preserves the bottom and maximum Z. Sphere centres
    at or above the top give shallow pockets without undercuts. Conservative
    XY footprints exclude contact even for tilted bores and blind holes.
    """
    if type(cuts) is not list or len(cuts)+len(bores) > 31:
        raise ValueError("expected list with at most 31 cuts and bores combined")
    if not cuts:
        return [], 0.

    def xyz(raw):
        return list(operations771._vector(raw,3,resolve))

    edges = list(zip(vertices,vertices[1:]+vertices[:1]))
    footprints = [(b["bottom"],b["top"],b["diameter"]/(2*abs(b["direction"][2])))
                  for b in bores]
    rows, losses = [], []
    plane = None
    j = shapes.journal
    for cut in cuts:
        if type(cut) is not dict:
            raise ValueError("expected a surface cut object")
        if cut.get("op") == "plane" and set(cut) == {"op","point","normal"}:
            if plane is not None:
                raise ValueError("only one inclined plane supported")
            plane = (len(rows),xyz(cut["point"]),xyz(cut["normal"]))
            continue
        if cut.get("op") == "sphere" and set(cut) == {"op","center","diameter"}:
            centers = [xyz(cut["center"])]
        elif cut.get("op") == "double_sphere" and set(cut) == {"op","centers","diameter"}:
            raw = cut["centers"]
            if type(raw) is not list or len(raw) != 2:
                raise ValueError("expected exactly two XYZ sphere centers")
            centers = [xyz(p) for p in raw]
            if any(p[2] != h for p in centers):
                raise ValueError("double_sphere centers must lie on the stock top")
        else:
            raise ValueError("expected plane, sphere or double_sphere with exact fields")
        r = resolve(cut["diameter"])/2
        dz = centers[0][2]-h
        depth = r-dz
        if dz < 0 or not _MARGIN < depth < h-_MARGIN:
            raise ValueError("expected a blind top spherical cap, at most a hemisphere")
        if len(centers) == 2:
            spacing = math.dist(*centers)
            if not 2*_MARGIN < spacing < 2*r-_MARGIN:
                raise ValueError("double_sphere requires distinct intersecting hemispheres")
            # The full lens is two caps of height r-spacing/2. Only its
            # lower half is in stock, so subtract exactly one cap volume.
            cap = r-spacing/2
            losses.append(-math.pi*cap**2*(r-cap/3))
        radius = math.sqrt(depth*(r+dz))
        # Check both footprints against all earlier groups before publishing
        # either. Only this explicit pair can share material.
        for center in centers:
            p = center[:2]
            if not j.inside(edges,p) or min(j.gap(p,a,b) for a,b in edges) <= radius+_MARGIN:
                raise ValueError("spherical cap must clear stock edges")
            for a,b,s in footprints:
                distance = math.dist(p,a) if a == b else j.gap(p,a,b)
                if distance <= radius+s+_MARGIN:
                    raise ValueError("spherical cap cannot clear another cut or bore")
        for center in centers:
            p = center[:2]
            footprints.append((p,p,radius))
            rows.append(dict(op="sphere",mode="subtract",center=center,d=2*r))
            losses.append(math.pi*depth**2*(r-depth/3))
    if len(rows)+len(bores)+(plane is not None) > 31:
        raise ValueError("expanded surface cuts and bores exceed 31 steps")
    if plane is not None:
        index, point, normal = plane
        row, loss = _plane(point,normal,vertices,h,footprints)
        rows.insert(index,row)
        losses.append(loss)
    return rows,math.fsum(losses)


def verify_cuts(rows, faces):
    """Check support surfaces, not trimmed boundaries. NX may split a face."""
    if not rows:
        return True
    if type(faces) is not list or not faces or len(faces) > 4096:
        return False

    def finite(v):
        return type(v) in (float,int) and -1e8 <= v <= 1e8

    def xyz(p):
        return type(p) in (tuple,list) and len(p) == 3 and all(map(finite,p))

    matches = [[] for _ in rows]
    for index,face in enumerate(faces):
        if type(face) is not dict or not xyz(face.get("point")):
            return False
        p = face["point"]
        if face.get("kind") == "sphere":
            radius = face.get("radius")
            if not finite(radius) or radius <= 0:
                return False
            for i,row in enumerate(rows):
                if (row["op"] == "sphere" and abs(2*radius-row["d"]) <= .01
                        and math.dist(p,row["center"]) <= .01):
                    matches[i].append(index)
                    break
            else:
                return False
        elif face.get("kind") == "plane":
            axis = face.get("direction")
            if not xyz(axis) or math.hypot(*axis) < 1e-9:
                return False
            norm = math.hypot(*axis)
            unit = [v/norm for v in axis]
            if unit[2] < 0:
                unit = [-v for v in unit]
            for i,row in enumerate(rows):
                if row["op"] == "cylinder" and math.dist(unit,row["dir"]) <= 1e-6:
                    # Bound the offset over the whole stock-covering disk.
                    delta = math.fsum((a-b)*n for a,b,n in zip(p,row["origin"],unit))
                    if abs(delta)+row["d"]*.5*math.dist(unit,row["dir"]) <= .01:
                        matches[i].append(index)
        else:
            return False
    # Distinct blind bores can have coplanar floors. Do not count one
    # measured plane as evidence for several cuts.
    assigned = {}

    def match(i,visited):
        for index in matches[i]:
            if index in visited:
                continue
            visited.add(index)
            if index not in assigned or match(assigned[index],visited):
                assigned[index] = i
                return True
        return False

    return all(match(i,set()) for i in range(len(rows)))
