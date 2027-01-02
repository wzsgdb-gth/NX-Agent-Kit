# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compile reviewed parallel and orthogonal sections to data-only background requests."""
import math

import drawing771


def _bounds(p):
    if len(p) == 4:
        return p
    x, y, r = p
    return x-r, y-r, x+r, y+r


def _area(p):
    return math.pi*p[2]**2 if len(p) == 3 else (p[2]-p[0])*(p[3]-p[1])


def _contains(a, b):
    # Strict containment keeps the parent's extreme points after subtraction.
    x, y, u, v = _bounds(b)
    if len(a) == 4:
        return a[0] < x and a[1] < y and u < a[2] and v < a[3]
    h, k, r = a
    if len(b) == 3:
        return math.hypot(h-b[0], k-b[1])+b[2] < r
    return math.hypot(max(abs(h-x), abs(h-u)), max(abs(k-y), abs(k-v))) < r


def _apart(a, b):
    if len(a) > len(b):
        a, b = b, a
    if len(b) == 3:
        return math.hypot(a[0]-b[0], a[1]-b[1]) > a[2]+b[2]
    x, y, u, v = b
    if len(a) == 3:
        h, k, r = a
        return math.hypot(max(x-h, h-u, 0), max(y-k, k-v, 0)) > r
    return a[2] < x or u < a[0] or a[3] < y or v < a[1]


def _primitive(step, axis):
    _, mode, kind, direction, lo, hi, *args = step
    if direction != axis:
        raise ValueError("mixed extrusion axes need live review")
    i = "XYZ".index(axis)
    if kind == "cyl":
        p = tuple(args)
        origin = list(p[:2])
        origin.insert(i, lo)
        row = dict(op="cylinder", d=2*p[2], h=hi-lo, origin=origin,
                   dir=[int(j == i) for j in range(3)])
    else:
        points = args[0]
        if len(points) != 4 or any(len(v) != 2 for v in points):
            raise ValueError("only rectangular or circular sections supported")
        xs, ys = zip(*points)
        x, y, u, v = min(xs), min(ys), max(xs), max(ys)
        if set(map(tuple, points)) != {(x,y), (x,v), (u,y), (u,v)}:
            raise ValueError("cannot substitute a bounding box for an outline")
        p = (x,y,u,v)
        origin, size = [x,y], [u-x,v-y]
        origin.insert(i, lo)
        size.insert(i, hi-lo)
        row = dict(op="box", l=size[0], w=size[1], h=size[2], origin=origin)
    return (lo, hi, p, mode == "add"), row


def _measure(solids, axis):
    # Split along the extrusion axis. Within each slab, the latest operation
    # covering a point sets its material state. Nested boundaries telescope.
    levels = sorted({z for lo, hi, _, _ in solids for z in (lo, hi)})
    spans, volumes = [], []
    for low, high in zip(levels, levels[1:]):
        active = {}
        for j, (lo, hi, p, fill) in enumerate(solids):
            if lo <= low and high <= hi:
                active[p] = (j, fill)
        layers = {}
        for p in sorted(active, key=_area, reverse=True):
            ancestor = (-1, False)
            for q in reversed(layers):
                if _contains(q, p):
                    ancestor = layers[q]
                    break
                if not _apart(q, p):
                    raise ValueError("crossing or tangent profiles need live review")
            layers[p] = max(ancestor, active[p])
            change = int(layers[p][1]) - int(ancestor[1])
            if change:
                volumes.append(change*_area(p)*(high-low))
                if change > 0:
                    x, y, u, v = _bounds(p)
                    span = [(x,u), (y,v)]
                    span.insert("XYZ".index(axis), (low,high))
                    spans.append(span)
    if not spans:
        raise ValueError("no material remains")
    bounds = [fn(s[i][k] for s in spans) for k, fn in enumerate((min,max)) for i in range(3)]
    return dict(bounds_mm=bounds, volume_mm3=math.fsum(volumes))


def _round_end(step):
    """Decompose a rectangular tab with an exact outward semicircle."""
    points = step[6]
    if (step[1] != "add" or len(points) != 4 or
            sorted(map(len, points)) != [2, 2, 2, 4]):
        raise ValueError("only rectangular tabs with one semicircular end supported")
    j = next(i for i, v in enumerate(points) if len(v) == 4)
    a, b = points[j-1], points[j]
    u, v = ((a[i]+b[i])/2 for i in (0, 1))
    r = math.hypot(a[0]-u, a[1]-v)
    rect, row = _primitive((*step[:6], [p[:2] for p in points]), step[3])
    x, y, right, top = rect[2]
    if a[0] == b[0]:
        tip, length = (u + (r if u == right else -r), v), right-x
    elif a[1] == b[1]:
        tip, length = (u, v + (r if v == top else -r)), top-y
    else:
        raise ValueError("non-axial arc chord")
    if tuple(b[2:]) != tip or length < r:
        raise ValueError("expected an outward semicircle with full backing")
    disk, cap = _primitive((*step[:2], "cyl", *step[3:6], u, v, r), step[3])
    return (rect, row), (disk, cap)


def _spans(solid, axis):
    lo, hi, p, _ = solid
    x, y, u, v = _bounds(p)
    box = [(x,u), (y,v)]
    box.insert(axis, (lo,hi))
    return box


def _box_volume(boxes):
    """Integrate a union of overlapping rectangular additions by XYZ sweeps."""
    if not boxes:
        return 0
    intervals = sorted({t for box in boxes for t in box[0]})
    widths = []
    for lo, hi in zip(intervals, intervals[1:]):
        active = [box[1:] for box in boxes if box[0][0] <= lo and hi <= box[0][1]]
        if active:
            widths.append((hi-lo)*(_box_volume(active) if active[0] else 1))
    return math.fsum(widths)


def _box_gain(box, boxes):
    """Measure only new material, requiring at least a shared face."""
    clipped = []
    joined = False
    for prev in boxes:
        overlap = [(max(x, l), min(y, r)) for (x,y),(l,r) in zip(box,prev)]
        if any(x > y for x,y in overlap):
            continue
        positive = sum(x < y for x,y in overlap)
        joined |= positive >= 2
        if positive == 3:
            clipped.append(overlap)
    if boxes and not joined:
        raise ValueError("detached or edge-only box contact")
    return math.prod(y-x for x,y in box)-_box_volume(clipped)


def _project(box, axis):
    (x,u), (y,v) = [s for k,s in enumerate(box) if k != axis]
    return x,y,u,v


def _disjoint(a, b):
    return any(r < x or y < l for (l,r),(x,y) in zip(a,b))


def _removed(cutter, axis, stock):
    """A complete cutter profile must be inside material or clear in each slab."""
    lo, hi, section, _ = cutter
    levels = sorted({lo,hi} | {z for box, _, _ in stock for z in box[axis] if lo < z < hi})
    depths = []
    for a,b in zip(levels, levels[1:]):
        partial = False
        for box, direction, profile in stock:
            if box[axis][0] > a or box[axis][1] < b:
                continue
            # A transverse cylinder's bounding box may only prove clearance.
            p = profile if direction == axis else _project(box, axis)
            if direction in (axis, None) and _contains(p, section):
                depths.append(b-a)
                break
            if not _apart(p, section):
                partial = True
        else:
            if partial:
                raise ValueError("partial or tangent cutter intersection needs live review")
    if not depths:
        raise ValueError("cutter misses stock")
    return math.fsum(depths)*_area(section)


def _mixed(steps):
    """Orthogonal stock and internal cuts. Unsupported intersections fail closed."""
    stock, cuts, boxes, rows, changes, sources = [], [], [], [], [], []
    for index, step in enumerate(steps, 1):
        axis = "XYZ".index(step[3])
        rounded = step[2] == "poly" and any(len(p) == 4 for p in step[6])
        pieces = _round_end(step) if rounded else [_primitive(step, step[3])]
        if len(rows)+len(pieces) > 32:
            raise ValueError("round ends expand beyond 32 background steps")
        for solid, row in pieces:
            lo, hi, p, add = solid
            box = _spans(solid, axis)
            if rows:
                row["mode"] = "unite" if add else "subtract"
            rows.append(row)
            sources.append(index)
            if not add:
                for prev, i, q in cuts:
                    if not _disjoint(box, prev) and (i != axis or not _apart(p,q)):
                        raise ValueError("intersecting or tangent cuts need live review")
                cuts.append((box,axis,p))
                changes.append(-_removed(solid, axis, stock))
                continue
            if cuts:
                raise ValueError("mixed axes require additions before cuts")
            if len(p) == 4:
                if any(i is not None and not _disjoint(box, prev) for prev,i,_ in stock):
                    raise ValueError("box intersects a curved addition")
                if stock and not boxes:
                    raise ValueError("detached box")
                changes.append(_box_gain(box, boxes))
                boxes.append(box)
                stock.append((box,None,None))
            else:
                # A tab's backing rectangle already contains exactly half the disk.
                # Require clearance to all other stock, or a planar cylinder join.
                others = stock[:-1] if rounded else stock
                joined = rounded or not stock
                for prev,i,_ in others:
                    if _disjoint(box,prev):
                        continue
                    if (rounded or i is not None or
                            not (lo == prev[axis][1] or hi == prev[axis][0]) or
                            not _contains(_project(prev,axis),p)):
                        raise ValueError("overlapping cylinder stock needs live review")
                    joined = True
                if not joined:
                    raise ValueError("detached cylinder")
                changes.append((hi-lo)*_area(p)*(0.5 if rounded else 1))
                stock.append((box,axis,p))
    for i, change in enumerate(changes):
        if abs(change) <= 1e-10*math.fsum(changes[:i]):
            raise ValueError("no measurable material change at step %d" % sources[i])
    bounds = [fn(box[i][k] for box,_,_ in stock) for k,fn in enumerate((min,max)) for i in range(3)]
    return dict(bounds_mm=bounds, volume_mm3=math.fsum(changes)), rows, sources


def _outline_stock(steps):
    """One line/arc extrusion with separated, parallel, face-entering holes."""
    from outline776 import describe
    _, _, _, axis, lo, hi, vertices = steps[0]
    axis_id = "XYZ".index(axis)
    outline = describe(vertices, [list(op[6:]) for op in steps[1:]])
    u0, v0, u1, v1 = outline["bounds"]
    low, high = [u0,v0], [u1,v1]
    low.insert(axis_id, lo)
    high.insert(axis_id, hi)
    rows = [dict(op="section_prism", axis=axis, lo=lo, hi=hi,
                 vertices=[list(row) for row in vertices])]
    changes = [outline["area_mm2"]*(hi-lo)]
    for _, _, _, _, a, b, u, v, r in steps[1:]:
        if a > lo and b < hi:
            raise ValueError("enclosed void cannot be drilled from either face")
        depth = min(b,hi)-max(a,lo)
        if depth < .05:
            raise ValueError("insufficient depth inside stock")
        from_top = b >= hi
        origin, direction = [u,v], [0,0,0]
        origin.insert(axis_id, hi if from_top else lo)
        direction[axis_id] = -1 if from_top else 1
        rows.append(dict(op="profile_hole", origin=origin, axis=direction,
                         diameter=2*r, depth=depth, through=a <= lo and b >= hi))
        changes.append(-math.pi*r*r*depth)
    prediction = dict(bounds_mm=low+high, volume_mm3=math.fsum(changes),
                      min_edge_margin_mm=outline["min_edge_margin_mm"],
                      min_hole_gap_mm=outline["min_hole_gap_mm"])
    return prediction, rows, list(range(1,len(steps)+1))


def candidate(doc, steps, summary):
    """Only return arguments after dimensional, geometric and recipe checks."""
    from background_shapes import recipe
    report = dict(ready=False, submitted=False, execution_verified=False,
                  drawing_verified=False, plan_digest=summary["digest"])
    dims = doc["drawing"]["dimensions"]
    grouped = {i for group in doc.get("hole_groups", []) for i in group["indices"]}
    missing = [i for i, step in enumerate(steps, 1)
               if step[1:3] == ("cut", "cyl") and i not in grouped]
    if missing:
        return dict(report, reason="provide hole_groups for all cylindrical cuts", unchecked_cuts=missing)
    if summary["assumptions"] or summary["unused"] or any(
            d["source"] == "estimated" for d in dims.values()):
        return dict(report, reason="clarify assumptions, estimated or unused dimensions")
    if not any(dims[k]["source"] == "marked" for k in summary["linked"]):
        return dict(report, reason="link geometry to a marked dimension")
    import conflicts771
    outlined = (steps[0][2] == "poly" and not conflicts771._is_box(steps[0])
                and all(op[1:4] == ("cut", "cyl", steps[0][3]) for op in steps[1:]))
    if outlined and not 1 <= len(steps) <= 128:
        return dict(report, reason="outline supports 1..128 expanded steps")
    if not outlined and not 2 <= len(steps) <= 32:
        return dict(report, reason="background compound requires 2..32 expanded steps")
    axis = steps[0][3]
    solids, rows = [], []
    try:
        if outlined:
            predicted, rows, sources = _outline_stock(steps)
        elif any(s[3] != axis or (s[2] == "poly" and any(len(p) == 4 for p in s[6]))
               for s in steps):
            predicted, rows, sources = _mixed(steps)
        else:
            for index, step in enumerate(steps):
                solid, row = _primitive(step, axis)
                if index:
                    row["mode"] = "unite" if solid[3] else "subtract"
                solids.append(solid)
                rows.append(row)
                previous = predicted["volume_mm3"] if index else 0
                predicted = _measure(solids, axis)
                if math.isclose(previous, predicted["volume_mm3"], rel_tol=1e-10):
                    raise ValueError("no measurable material change at step %d" % (index+1))
            sources = list(range(1, len(steps)+1))
        drawing771.check_target(doc["target"], predicted)
        arguments = dict(shape="compound", params=dict(steps=rows, expected_mm3=predicted["volume_mm3"]))
        recipe(arguments)
    except ValueError as error:
        return dict(report, reason=str(error))
    return dict(report, ready=True, source_steps=sources, predicted=predicted, submit_arguments=arguments,
                scope="plan_geometry_only", requires_runtime_check=True)
