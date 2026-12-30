"""Resolve unambiguous Z-through-hole rims in a validated single-solid snapshot."""
import math
from collections import defaultdict

_TOL_MM = 0.001


def _matches(actual, expected):
    return len(actual) == len(expected) and all(
        abs(a - b) <= _TOL_MM for a, b in zip(actual, expected)
    )


def _rim_z(face, edge, adjacent, z_limits):
    """Require an unsplit ring shared with one flat cap at a body extreme."""
    if edge["kind"] != "circle" or len(adjacent) != 2:
        return None
    planes = [f for f in adjacent if f["kind"] == "plane"]
    if len(planes) != 1:
        return None
    px, py, pz, qx, qy, qz = planes[0]["bounds_mm"]
    x0, y0, _, x1, y1, _ = face["bounds_mm"]
    if (px > x0 + _TOL_MM or py > y0 + _TOL_MM
            or qx < x1 - _TOL_MM or qy < y1 - _TOL_MM):
        return None
    for z in z_limits:
        if _matches([pz, qz], [z, z]) and _matches(
            edge["bounds_mm"], [x0, y0, z, x1, y1, z]
        ):
            return z
    return None


def select_hole_rims(snapshot, diameter_mm, expected_count, side="top"):
    """Return snapshot-local rim IDs in X/Y order. Never guess among equal bores."""
    try:
        valid = (type(diameter_mm) in (float, int) and diameter_mm > 0
                 and math.isfinite(diameter_mm))
    except OverflowError:
        valid = False
    if not valid:
        raise ValueError("Expected a positive finite diameter in mm")
    if type(expected_count) is not int or expected_count < 1 or side not in ("top", "bottom"):
        raise ValueError("Expected a positive hole count and top or bottom")
    if snapshot["schema"] != 1 or snapshot["units"] != "mm":
        raise ValueError("Expected schema 1 in mm")
    z0, z1 = snapshot["bounds_mm"][2::3]
    if z1 - z0 <= 2 * _TOL_MM:
        raise ValueError("Indistinguishable end planes")
    edges = {edge["id"]: edge for edge in snapshot["edges"]}
    adjacent = defaultdict(list)
    for face in snapshot["faces"]:
        for key in face["edge_ids"]:
            adjacent[key].append(face)

    result = []
    target_z = z1 if side == "top" else z0
    for face in snapshot["faces"]:
        if face["kind"] != "cylinder" or face["internal"] is not True:
            continue
        diameter = 2 * face["radius_mm"]
        if abs(diameter - diameter_mm) > _TOL_MM:
            continue
        dx, dy, dz = face["axis"]
        if not dz or math.hypot(dx, dy) > 1e-8 * abs(dz):
            continue
        x0, y0, low, x1, y1, high = face["bounds_mm"]
        if not _matches([x1 - x0, y1 - y0, low, high], [diameter, diameter, z0, z1]):
            continue
        # A circular arc can have a full circle's bounding box. Reject split
        # walls and slots rather than selecting a single arc on a partial bore.
        if len(face["edge_ids"]) != 2:
            continue
        rims = {_rim_z(face, edges[key], adjacent[key], (z0, z1)): key
                for key in face["edge_ids"]}
        if set(rims) != {z0, z1}:
            continue
        center = [(x0 + x1) / 2, (y0 + y1) / 2, target_z]
        if any(_matches(center, item["center_mm"]) for item in result):
            raise ValueError("Ambiguous coincident hole centers")
        result.append(dict(face_id=face["id"], edge_id=rims[target_z],
                           center_mm=center, diameter_mm=diameter))

    if len(result) != expected_count:
        raise ValueError(f"Expected {expected_count} through holes, resolved {len(result)}")
    return sorted(result, key=lambda item: tuple(round(x, 6) for x in item["center_mm"]))
