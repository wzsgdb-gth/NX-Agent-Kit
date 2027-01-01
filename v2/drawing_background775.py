# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compile reviewed parallel sections to data-only background requests."""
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
    if not 2 <= len(steps) <= 32:
        return dict(report, reason="background compound requires 2..32 expanded steps")
    axis = steps[0][3]
    solids, rows = [], []
    try:
        for index, step in enumerate(steps):
            solid, row = _primitive(step, axis)
            if index:
                row["mode"] = "unite" if solid[3] else "subtract"
            solids.append(solid)
            rows.append(row)
        predicted = _measure(solids, axis)
        drawing771.check_target(doc["target"], predicted)
        arguments = dict(shape="compound", params=dict(steps=rows, expected_mm3=predicted["volume_mm3"]))
        recipe(arguments)
    except ValueError as error:
        return dict(report, reason=str(error))
    return dict(report, ready=True, predicted=predicted, submit_arguments=arguments,
                scope="plan_geometry_only", requires_runtime_check=True)
