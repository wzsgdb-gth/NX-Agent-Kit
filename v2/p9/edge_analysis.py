"""Conservative, read-only screening of equal setbacks at through-hole rims."""

import math

from p9.plane import select_end_plane
from p9.selection import _TOL_MM, select_hole_rims


def _circle(bounds):
    x, y, _, X, Y, _ = bounds
    if min(X-x, Y-y) <= _TOL_MM or abs((X-x) - (Y-y)) > 1e-6:
        raise ValueError("Ambiguous circular boundary")
    return (x+X)/2, (y+Y)/2, min(X-x, Y-y)/2, max(X-x, Y-y)/2


def _clearance(x, y, radius, edge):
    bounds = edge["bounds_mm"]
    encloses = False
    if edge["kind"] == "circle":
        cx, cy, r_min, r_max = _circle(bounds)
        distance = math.hypot(x-cx, y-cy)
        # A neighboring opening is outside the selected hole. The outer rim
        # encloses it. Coincidence, intersection and a ring inside the bore
        # are all unsupported.
        encloses = r_min > distance + radius
        gap = r_min - distance - radius if encloses else distance - r_max - radius
    elif edge["kind"] == "line":
        # A diagonal segment's endpoints are not available in schema 1.
        # Its XY bounding rectangle can only underestimate the true distance.
        left, bottom, _, right, top, _ = bounds
        gap = math.hypot(max(left-x, 0, x-right), max(bottom-y, 0, y-top)) - radius
    else:
        raise ValueError("Unsupported end-plane boundary")
    if not math.isfinite(gap) or gap <= _TOL_MM:
        raise ValueError("Insufficient or ambiguous rim clearance")
    return gap, encloses


def analyze_rims(snapshot, diameter_mm, expected_count, side="top"):
    """Add estimates in mm for one side of a validated schema 1 snapshot.

    Use half the nearest gap for two equal neighboring setbacks, capped by
    the full wall height. This is a screening limit, not a guaranteed blend
    radius. It cannot account for subsurface geometry or simultaneous work
    on the opposite side. Avoid using equality as a machining allowance.
    """
    rims = select_hole_rims(snapshot, diameter_mm, expected_count, side)
    cap = select_end_plane(snapshot, side)
    edges = {e["id"]: e for e in snapshot["edges"]}
    walls = {f["id"]: f for f in snapshot["faces"]}
    boundary = {k: edges[k] for k in cap["edge_ids"]}
    result = []
    for rim in rims:
        key = rim["edge_id"]
        if key not in boundary or len(boundary) < 2:
            raise ValueError("Missing end-plane boundary")
        x, y, _, r = _circle(boundary[key]["bounds_mm"])
        z0, z1 = walls[rim["face_id"]]["bounds_mm"][2::3]
        height = z1 - z0
        if not math.isfinite(height) or height <= _TOL_MM:
            raise ValueError("Invalid through-hole wall height")
        gaps = [_clearance(x, y, r, edge) for k, edge in boundary.items() if k != key]
        if sum(encloses for _, encloses in gaps) > 1:
            raise ValueError("Multiple circular boundaries enclose one rim")
        gap = min(distance for distance, _ in gaps)
        result.append(dict(rim, wall_height_mm=height, radial_clearance_mm=gap,
                           max_equal_setback_mm=min(height, gap/2)))
    return result
