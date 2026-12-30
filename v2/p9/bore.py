"""Classify simple axial holes on a validated, single-solid mm snapshot."""
from collections import defaultdict
import math

from p9.selection import _matches, _rim_z, _TOL_MM


def _caps(face, edges, adjacent, limits):
    """Return the flat cap at each end of a complete, unsplit bore wall."""
    x, y, z, X, Y, Z = face["bounds_mm"]
    dx, dy, dz = face["axis"]
    d = face["radius_mm"] * 2
    if (not dz or math.hypot(dx, dy) > 1e-8 * abs(dz)
            or len(face["edge_ids"]) != 2 or Z-z <= 2*_TOL_MM
            or z < limits[0]-_TOL_MM or Z > limits[1]+_TOL_MM
            or not _matches([X-x, Y-y], [d, d])):
        return None
    caps = {}
    for key in face["edge_ids"]:
        level = _rim_z(face, edges[key], adjacent[key], (z, Z))
        if level is None or level in caps:
            return None
        caps[level] = next(f for f in adjacent[key] if f["kind"] == "plane")
    return caps[z], caps[Z]


def _same_footprint(a, b):
    return _matches([a[i] for i in (0, 1, 3, 4)], [b[i] for i in (0, 1, 3, 4)])


def _center(face):
    x, y, _, X, Y, _ = face["bounds_mm"]
    return [(x+X)/2, (y+Y)/2]


def classify_bores(snapshot):
    """Group supported through, flat blind and flat-shoulder through counterbores."""
    limits = snapshot["bounds_mm"][2::3]
    edges = {edge["id"]: edge for edge in snapshot["edges"]}
    adjacent = defaultdict(list)
    walls = {}
    for face in snapshot["faces"]:
        for key in face["edge_ids"]:
            adjacent[key].append(face)
        if face["kind"] == "cylinder" and face["internal"]:
            walls[face["id"]] = face

    classified = []
    pending = defaultdict(list)

    def add(kind, *faces):
        classified.append(dict(kind=kind, face_ids=[f["id"] for f in faces]))

    for wall in walls.values():
        caps = _caps(wall, edges, adjacent, limits)
        if not caps:
            add("unsupported", wall)
            continue
        ends = wall["bounds_mm"][2::3]
        openings = [i for i in (0, 1) if abs(ends[i]-limits[i]) <= _TOL_MM]
        if len(openings) == 2:
            add("through", wall)
        elif not openings:
            add("unsupported", wall)
        else:
            side = openings[0]
            cap = caps[1-side]
            if len(cap["edge_ids"]) == 1 and _same_footprint(cap["bounds_mm"], wall["bounds_mm"]):
                add("blind", wall)
            elif len(cap["edge_ids"]) == 2:
                pending[cap["id"]].append((wall, side, cap))
            else:
                add("unsupported", wall)

    # Pair only opposite openings sharing one annular shoulder, never by XY alone.
    for group in pending.values():
        if len(group) == 2:
            (large, a, shoulder), (small, b, _) = sorted(
                group, key=lambda record: -record[0]["radius_mm"])
            if (a != b and large["radius_mm"] - small["radius_mm"] > _TOL_MM
                    and _matches(_center(large), _center(small))
                    and _same_footprint(large["bounds_mm"], shoulder["bounds_mm"])):
                add("counterbore", large, small)
                continue
        for wall, _, _ in group:
            add("unsupported", wall)
    return sorted(classified, key=lambda row: _center(walls[row["face_ids"][0]]))
