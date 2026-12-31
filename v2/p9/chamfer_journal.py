"""NX 1872 Python 3.7, isolated copy only. Never save the preview."""
import json
import math
import os
from pathlib import Path
import sys


class Denied(ValueError):
    pass


def preview(nx, session, part, body, uf, request):
    from p9.topology_journal import extract
    from p9.intent import resolve_live_selection
    from p9.edge_analysis import analyze_rims
    from p9.fingerprint import geometry_fingerprint
    from p9.bore import classify_bores
    import solid_ops

    size = request["setback_mm"]
    if type(size) not in (int, float) or not .01 <= size <= 10:
        raise ValueError("Invalid setback")
    intent = request["intent"]
    edge_map = {}
    original = extract(nx, uf, body, edge_map)
    if geometry_fingerprint(original) != request["fingerprint"]:
        raise Denied("stale_fingerprint")
    try:
        resolved = resolve_live_selection(original, intent, request["fingerprint"])
        side = intent["side"]
        rims = analyze_rims(original, intent["diameter_mm"], intent["expected_count"], side)
    except ValueError as exc:
        raise Denied("selection_or_clearance") from exc
    if any(size + .001 >= r["max_equal_setback_mm"] for r in rims):
        raise Denied("selection_or_clearance")
    selected = [edge_map[item["edge_id"]] for item in resolved["items"]]
    before = solid_ops.measure(uf, body)["volume_mm3"]
    existing = sum(face["kind"] == "cone" for face in original["faces"])
    mark = session.SetUndoMark(nx.Session.MarkVisibility.Visible, "NXAK chamfer preview")
    try:
        solid_ops.finish_edges(nx, part, selected, "chamfer", size)
        changed, = list(part.Bodies)
        after = solid_ops.measure(uf, changed)["volume_mm3"]
        actual = extract(nx, uf, changed)
        if sum(f["kind"] == "cone" for f in actual["faces"]) != existing + len(rims):
            raise ValueError("Unexpected cone count")
        walls = {f["id"]: f["bounds_mm"] for f in actual["faces"]}
        entries = [row for row in classify_bores(actual) if row["kind"] == "conical_entry"
                   and row["entry_side"] == side]
        expected = 0.
        for rim in rims:
            x, y, _ = rim["center_mm"]
            diameter = rim["diameter_mm"]
            expected += math.pi * size**2 * (diameter/2 + size/3)
            matches = []
            for item in entries:
                a, b, _, A, B, _ = walls[item["face_ids"][0]]
                if (abs((a+A)/2-x) <= .001 and abs((b+B)/2-y) <= .001
                        and abs(item["diameter_mm"] - diameter) <= .001
                        and abs(item["mouth_diameter_mm"] - diameter - 2*size) <= .001
                        and abs(item["depth_mm"] - size) <= .001
                        and abs(item["included_angle_deg"]-90) <= .01):
                    matches.append(item)
            if len(matches) != 1:
                raise ValueError("Unexpected chamfer geometry")
        if not math.isclose(before-after, expected, rel_tol=.001, abs_tol=.00001):
            raise ValueError("Unexpected removed volume")
    finally:
        session.UndoToMark(mark, None)

    restored, = list(part.Bodies)
    snapshot = extract(nx, uf, restored)
    volume = solid_ops.measure(uf, restored)["volume_mm3"]
    if (geometry_fingerprint(snapshot) != resolved["fingerprint"]
            or not math.isclose(before, volume, rel_tol=1e-10)):
        raise ValueError("Rollback not confirmed")
    return dict(snapshot=snapshot, volume_mm3=volume,
                preview=dict(state="rolled_back_preview", count=len(rims), side=side,
                             setback_mm=size, removed_mm3=before-after, expected_mm3=expected,
                             min_clearance_mm=min(r["radial_clearance_mm"] for r in rims)))


def main():
    import NXOpen
    import NXOpen.Features
    import NXOpen.UF
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from p9.topology_journal import open_copy

    request = json.loads(os.environ["NXAK_CHAMFER_PREVIEW"])
    folder, session, part, body, uf = open_copy()
    try:
        data = preview(NXOpen, session, part, body, uf, request)
    except Denied as exc:
        data = {"denied": str(exc)}
    with (folder / "inspection.json").open("x", encoding="utf8") as out:
        json.dump(data, out, allow_nan=False)


if __name__ == "__main__":
    main()
