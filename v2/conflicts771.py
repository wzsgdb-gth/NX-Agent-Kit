"""Conservative redundant-volume diagnostics for validated feature_plan tuples."""
import math


def _bounds(op):
    """Enclose an operand. Arc extrema may extend past all supplied vertices."""
    if op[2] == "cyl":
        u, v, r = op[6:]
        plane = [(u-r, u+r), (v-r, v+r)]
    elif any(len(p) == 4 for p in op[6]):
        plane = [(-math.inf, math.inf)] * 2
    else:
        plane = [(min(values), max(values)) for values in zip(*op[6])]
    plane.insert("XYZ".index(op[3]), (op[4], op[5]))
    return tuple(plane)


def _is_box(op):
    if op[2] != "poly":
        return False
    points = op[6]
    if len(points) != 4 or any(len(p) != 2 for p in points):
        return False
    # Only accept a genuine axis-aligned rectangle, in either winding.
    return (len({tuple(p) for p in points}) == 4 and
            all((p[0] == points[i-1][0]) != (p[1] == points[i-1][1])
                for i, p in enumerate(points)))


def _contains(old, old_bounds, new, region):
    if any(a > lo or b < hi for (a, b), (lo, hi) in zip(old_bounds, region)):
        return False
    if old[2] == "poly":
        return _is_box(old)
    u, v, radius = old[6:]
    if new[2] == "cyl" and old[3] == new[3]:
        return math.hypot(new[6]-u, new[7]-v) + new[8] <= radius
    # A cylinder covers an axis-aligned box if the furthest corner in
    # its transverse plane lies inside the disk and axial depth suffices.
    axis = "XYZ".index(old[3])
    plane = [span for i, span in enumerate(region) if i != axis]
    du, dv = (max(abs(lo-c), abs(hi-c)) for (lo, hi), c in zip(plane, (u, v)))
    return math.hypot(du, dv) <= radius


def check_conflicts(steps):
    """Reject only when the whole affected region is already empty or solid."""
    stock = None
    history = []
    for index, op in enumerate(steps, 1):
        bounds = _bounds(op)
        region = bounds
        if op[1] == "cut" and stock:
            # Ignore drill overtravel beyond all possible material.
            region = tuple((max(lo, a), min(hi, b))
                           for (lo, hi), (a, b) in zip(bounds, stock))
        if all(lo < hi for lo, hi in region):
            for prior, old, old_bounds in reversed(history):
                if old[1] != op[1]:
                    # Intervening fills or cuts invalidate an older claim.
                    # In doubt, leave the operation to the NX kernel.
                    if all(a < hi and lo < b
                           for (lo, hi), (a, b) in zip(region, old_bounds)):
                        break
                elif _contains(old, old_bounds, op, region):
                    reason = ("cut inside previously removed material" if op[1] == "cut"
                              else "addition inside existing solid")
                    raise ValueError("expanded step %d (%s): %s from expanded step %d (%s)"
                                     % (index, op[0], reason, prior, old[0]))
        history.append((index, op, bounds))
        if op[1] == "add":
            stock = bounds if stock is None else tuple(
                (min(lo, a), max(hi, b)) for (lo, hi), (a, b) in zip(stock, bounds))
