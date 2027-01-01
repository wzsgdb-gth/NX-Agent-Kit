# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Native equal-setback chamfers and circular blends on polygon extrusion edges."""
import math

import background_shapes as shapes


def _clear(i, reach, vertices, h, bores, cuts, used):
    # Both the arc and chord lie in the closed triangle formed by the
    # original vertex and the two setbacks. Enclose this in a disk.
    p = vertices[i]
    gap = shapes.journal.gap
    for k,a in enumerate(vertices):
        b = vertices[(k+1)%len(vertices)]
        if p != a and p != b and gap(p,a,b) <= reach+.01:
            raise ValueError("edge treatment may meet another side")
    if any(math.dist(p,q) <= reach+s+.01 for q,s in used):
        raise ValueError("overlapping corner envelopes")
    for bore in bores:
        a,b = bore["bottom"],bore["top"]
        if (math.dist(p,a) if a == b else gap(p,a,b)) <= reach+.01+bore["diameter"]/(2*bore["direction"][2]):
            raise ValueError("edge treatment may meet a bore")
    for row in cuts:
        if row["op"] == "sphere":
            x,y,z = row["center"]
            if math.dist(p,[x,y]) <= reach+.01+math.sqrt((row["d"]/2)**2-(z-h)**2):
                raise ValueError("edge treatment may meet a cap")
        else:
            x,y,z = row["origin"]
            u,v,w = row["dir"]
            if (p[0]-x)*u+(p[1]-y)*v+(h-z)*w+reach*math.hypot(u,v) >= -.01:
                raise ValueError("edge treatment may meet a bevel")
    used.append((p,reach))


def compile_edges(groups, vertices, h, bores, cuts, resolve):
    """Indices are zero-based. Return compound steps, signed loss and finished outline."""
    if type(groups) is not list or len(groups)+len(bores)+len(cuts)>31:
        raise ValueError("invalid edge groups or compound step count")
    n = len(vertices)
    cross = shapes.journal.cross
    winding = math.fsum(cross(vertices[0],a,b) for a,b in zip(vertices,vertices[1:]))
    rows, losses, used, corners = [], [], [], {}
    for group in groups:
        if type(group) is not dict or set(group) != {"op","vertices","size"}:
            raise ValueError("expected op, vertices and size")
        op, ids, size = group["op"],group["vertices"],resolve(group["size"])
        if (op not in ("fillet","chamfer") or type(ids) is not list
                or not 1 <= len(ids) <= 32 or size < .01):
            raise ValueError("expected fillet or chamfer with 1..32 indices and size >= .01")
        boxes = {}
        for i in ids:
            if type(i) is not int or not 0 <= i < n or i in corners:
                raise ValueError("invalid or repeated corner index")
            a,p,b = vertices[i-1],vertices[i],vertices[(i+1)%n]
            la,lb = math.dist(a,p),math.dist(b,p)
            u,v = [[(x-y)/length for x,y in zip(q,p)] for q,length in ((a,la),(b,lb))]
            turn = math.atan2(cross(a,p,b)/(la*lb),-sum(x*y for x,y in zip(u,v)))
            sign = 1 if winding*turn > 0 else -1
            half = abs(turn)/2
            reach = size if op == "chamfer" else size*math.tan(half)
            if (min(la,lb) <= reach+.01 or reach*math.sin(half) <= .01
                    or 2*reach*math.cos(half) <= .01):
                raise ValueError("edge treatment exceeds side or is below tolerance")
            _clear(i,reach,vertices,h,bores,cuts,used)
            start,end = [[x+reach*y for x,y in zip(p,d)] for d in (u,v)]
            corner = dict(kind="line",start=start,end=end,sign=sign)
            area = abs(cross(p,start,end))/2
            if op == "fillet":
                # Inward normal of incoming tangent, reversed at a reflex
                # corner. Two right triangles minus the circular sector.
                offset = math.copysign(size,turn)
                center = [start[0]+offset*u[1],start[1]-offset*u[0]]
                corner.update(kind="arc",center=center,radius=size,sweep_rad=turn)
                area = size**2*(math.tan(half)-half)
            corners[i] = corner
            losses.append(sign*area*h)
            boxes.setdefault(sign,[]).append(p+[0.]+p+[h])
        # Separate additions and removals so each NX feature changes volume.
        rows.extend(dict(op=op,size=size,edges=edges) for edges in boxes.values())
    if len(rows)+len(bores)+len(cuts)>31:
        raise ValueError("expanded compound step limit")
    outline = []
    for i,p in enumerate(vertices):
        j = (i+1)%n
        start = corners[i]["end"] if i in corners else p
        end = corners[j]["start"] if j in corners else vertices[j]
        outline.append(dict(kind="line",start=start,end=end))
        if j in corners:
            outline.append({k:v for k,v in corners[j].items() if k != "sign"})
    return rows,math.fsum(losses),outline,list(corners.values())


def bounds(outline,h):
    points = [edge["start"] for edge in outline]
    for edge in outline:
        if edge["kind"] != "arc":
            continue
        x,y = edge["center"]
        r,sweep = edge["radius"],edge["sweep_rad"]
        start = math.atan2(edge["start"][1]-y,edge["start"][0]-x)
        for u,v in ((1,0),(0,1),(-1,0),(0,-1)):
            delta = (math.atan2(v,u)-start)*math.copysign(1,sweep)
            if delta%math.tau <= abs(sweep):
                points.append([x+r*u,y+r*v])
    xs,ys = zip(*points)
    return [min(xs),min(ys),0.,max(xs),max(ys),h]


def _number(x):
    return type(x) in (int,float) and -1e12 <= x <= 1e12


def _vector(v,n):
    return type(v) in (list,tuple) and len(v) == n and all(map(_number,v))


def _matches(corner,face,h,wall=False):
    if type(face) is not dict:
        return False
    p,d = face.get("point"),face.get("direction")
    if not _vector(p,3) or not _vector(d,3) or math.hypot(*d)<1e-9:
        return False
    if corner["kind"] == "line":
        if face.get("kind") != "plane":
            return False
        normal = [x/math.hypot(*d) for x in d]
        a,b = corner["start"],corner["end"]
        if (abs(normal[2])>1e-6 or
                abs(sum((x-y)*n for x,y,n in zip(a,b,normal))) > math.dist(a,b)*1e-6):
            return False
        return all(abs(sum((x-y)*n for x,y,n in zip(q+[z],p,normal))) <= .01
                   for q in (a,b) for z in (0.,h))
    if not wall and (face.get("kind") != "cylinder" or type(face.get("sign")) is not int
                     or face["sign"] != corner["sign"]):
        return False
    size = "diameter" if wall else "radius"
    if (not all(_number(face.get(k)) for k in (size,"start_z","end_z"))
            or face[size] <= 0 or abs(face[size]-corner["radius"]*(2 if wall else 1)) > .01
            or face["start_z"] >= face["end_z"] or abs(face["start_z"]) > .01
            or abs(face["end_z"]-h) > .01 or math.hypot(*d[:2]) > abs(d[2])*1e-6):
        return False
    return all(math.dist([p[i]+(z-p[2])*d[i]/d[2] for i in range(2)],corner["center"]) <= .01
               for z in (0.,h))


def bore_rows(expected,evidence):
    """Check support faces and vertical tangent edges, then exclude reflex blends."""
    rows = evidence.get("holes")
    checks = expected["edge_checks"]
    if not checks:
        return rows
    faces,lines = evidence.get("edge_faces"),evidence.get("edges_mm")
    if (type(rows) is not list or len(rows)>512 or type(faces) is not list or len(faces)>1024
            or type(lines) is not list or len(lines)>2048 or not all(_vector(l,6) for l in lines)):
        raise ValueError("missing or invalid edge evidence")
    h = expected["predicted"]["bounds_mm"][5]
    rows,faces,lines = rows.copy(),faces.copy(),lines.copy()
    for corner in checks:
        for point in (corner["start"],corner["end"]):
            for i,line in enumerate(lines):
                a,b = sorted((line[:3],line[3:]),key=lambda p:p[2])
                if max(math.dist(a,point+[0.]),math.dist(b,point+[h])) <= .01:
                    lines.pop(i)
                    break
            else:
                raise ValueError("missing setback line")
        for i,face in enumerate(faces):
            if _matches(corner,face,h):
                faces.pop(i)
                break
        else:
            raise ValueError("missing corner support face")
        if corner["kind"] == "arc" and corner["sign"] < 0:
            matches = [i for i,row in enumerate(rows) if _matches(corner,row,h,True)]
            if len(matches) != 1:
                raise ValueError("missing or ambiguous reflex blend")
            rows.pop(matches[0])
    return rows
