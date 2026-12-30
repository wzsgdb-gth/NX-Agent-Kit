"""Resolve read-only geometry intent against one validated snapshot."""

from p9.fingerprint import geometry_fingerprint
from p9.plane import select_end_plane
from p9.selection import select_hole_rims
from p9.topology_schema import validate_snapshot


def resolve_selection(snapshot, intent, expected_fingerprint=None):
    """Recompute local IDs from geometry, refusing stale selection requests."""
    validate_snapshot(snapshot)
    fingerprint = geometry_fingerprint(snapshot)
    if expected_fingerprint is not None and (
        type(expected_fingerprint) is not str or expected_fingerprint != fingerprint
    ):
        raise ValueError("Snapshot fingerprint mismatch. Inspect geometry again.")

    if type(intent) is not dict or type(intent.get("kind")) is not str:
        raise ValueError("Expected a selection intent")
    side = intent.get("side")
    if type(side) is not str or side not in ("top", "bottom"):
        raise ValueError("Explicit top or bottom side required")

    if intent["kind"] == "hole_rims" and intent.keys() == {
        "kind", "side", "diameter_mm", "expected_count"
    }:
        if (type(intent["expected_count"]) is not int or not 1 <= intent["expected_count"] <= 32
                or type(intent["diameter_mm"]) not in (float, int)
                or not 0 < intent["diameter_mm"] <= 1e6):
            raise ValueError("Expected a positive diameter and 1..32 holes")
        items = select_hole_rims(snapshot, intent["diameter_mm"], intent["expected_count"], side)
    elif intent["kind"] == "end_plane" and intent.keys() == {"kind", "side"}:
        items = [select_end_plane(snapshot, side)]
    else:
        raise ValueError("Unsupported selection intent or unexpected fields")
    return {"fingerprint": fingerprint, "items": items}


def resolve_live_selection(snapshot, intent, expected_fingerprint):
    """Require an inspected fingerprint and a geometric hole-rim request."""
    if expected_fingerprint is None:
        raise ValueError("Live selection requires an expected fingerprint")
    if type(intent) is not dict or intent.get("kind") != "hole_rims":
        raise ValueError("Live selection supports hole_rims only")
    return resolve_selection(snapshot, intent, expected_fingerprint)
