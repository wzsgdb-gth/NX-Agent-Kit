"""Read-only end plane selection in validated single-solid schema 1 snapshots."""

_TOL_MM = 0.001
_FLAT_MM = 1e-7


def select_end_plane(snapshot, side="top"):
    """Select one XY cap at a body Z extreme without inferring its normal.

    All boundary references are local to the snapshot. Their order does not
    identify an outer loop. Schema 1 cannot establish winding or exact area.
    """
    if side not in ("top", "bottom"):
        raise ValueError("Expected top or bottom")
    if snapshot["schema"] != 1 or snapshot["units"] != "mm":
        raise ValueError("Expected schema 1 in mm")
    body = snapshot["bounds_mm"]
    if any(body[i+3] - body[i] <= 2 * _TOL_MM for i in range(3)):
        raise ValueError("Indistinguishable body limits")
    z = body[5 if side == "top" else 2]
    # Include all plausible caps before deciding uniqueness. Do not silently
    # fall back to a lower shoulder or pick the larger of two coplanar patches.
    candidates = [
        face for face in snapshot["faces"]
        if face["kind"] == "plane"
        and all(abs(face["bounds_mm"][i] - z) <= _TOL_MM for i in (2, 5))
    ]
    if len(candidates) != 1:
        raise ValueError(f"Expected one {side} plane, found {len(candidates)}")
    face = candidates[0]
    bounds = face["bounds_mm"]
    if bounds[5] - bounds[2] > _FLAT_MM:
        raise ValueError("End plane is not parallel to XY")
    for i in (0, 1):
        if (bounds[i+3] - bounds[i] <= _TOL_MM or bounds[i] < body[i] - _TOL_MM
                or bounds[i+3] > body[i+3] + _TOL_MM):
            raise ValueError("Degenerate or inconsistent end plane")
    refs = face["edge_ids"]
    if not refs:
        raise ValueError("Missing plane boundary")
    edges = {edge["id"]: edge for edge in snapshot["edges"]}
    boundary = [edges[key]["bounds_mm"] for key in refs]
    if len(refs) < 3 and all(edges[key]["kind"] == "line" for key in refs):
        raise ValueError("Insufficient straight edges for a closed plane")
    for box in boundary:
        if (max(box[3]-box[0], box[4]-box[1]) <= _FLAT_MM
                or any(abs(box[i] - bounds[2]) > _FLAT_MM for i in (2, 5))):
            raise ValueError("Degenerate or off-plane boundary")
    for i in (0, 1):
        if (abs(min(b[i] for b in boundary) - bounds[i]) > _TOL_MM
                or abs(max(b[i+3] for b in boundary) - bounds[i+3]) > _TOL_MM):
            raise ValueError("Boundary does not match plane extents")
    return dict(face_id=face["id"], edge_ids=list(refs), z_mm=bounds[2], side=side)
