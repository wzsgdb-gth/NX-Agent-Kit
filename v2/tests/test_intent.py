from copy import deepcopy
from unittest import TestCase
from unittest.mock import patch

from p9.intent import resolve_live_selection, resolve_selection


RIM = dict(kind="hole_rims", diameter_mm=8, expected_count=1, side="top")
PLANE = dict(kind="end_plane", side="bottom")


def plate():
    return {
        "schema": 1, "units": "mm", "bounds_mm": [-20, -20, 0, 20, 20, 10],
        "faces": [
            dict(id="f1", kind="plane", bounds_mm=[-20, -20, 0, 20, 20, 0], edge_ids=["e1", "e3"]),
            dict(id="f2", kind="plane", bounds_mm=[-20, -20, 10, 20, 20, 10], edge_ids=["e2", "e4"]),
            dict(id="f3", kind="cylinder", bounds_mm=[-4, -4, 0, 4, 4, 10],
                 axis=[0, 0, 1], radius_mm=4, internal=True, edge_ids=["e1", "e2"]),
            dict(id="f4", kind="cylinder", bounds_mm=[-20, -20, 0, 20, 20, 10],
                 axis=[0, 0, 1], radius_mm=20, internal=False, edge_ids=["e3", "e4"]),
        ],
        "edges": [
            dict(id="e3", kind="circle", bounds_mm=[-20, -20, 0, 20, 20, 0]),
            dict(id="e4", kind="circle", bounds_mm=[-20, -20, 10, 20, 20, 10]),
            dict(id="e1", kind="circle", bounds_mm=[-4, -4, 0, 4, 4, 0]),
            dict(id="e2", kind="circle", bounds_mm=[-4, -4, 10, 4, 4, 10]),
        ],
    }


class IntentTests(TestCase):
    def test_select_and_recompute_after_renumbering(self):
        data = plate()
        original = deepcopy(data)
        result = resolve_selection(data, RIM)
        self.assertEqual(original, data)
        self.assertEqual(set(result), {"fingerprint", "items"})
        self.assertEqual(result["items"][0]["edge_id"], "e2")
        data["edges"][-1]["id"] = "e9"
        data["faces"][1]["edge_ids"] = ["e9", "e4"]
        data["faces"][2]["edge_ids"] = ["e1", "e9"]
        updated = resolve_selection(data, RIM, result["fingerprint"])
        self.assertEqual(updated["items"][0]["edge_id"], "e9")

    def test_live_selection_uses_current_geometry(self):
        data = plate()
        expected = "d29141d2ab1de4f3dee3f3348578e618fc6b1f977582e3f0d11f8558f1b21d26"
        for side, key in (("top", "e2"), ("bottom", "e1")):
            intent = dict(RIM, side=side)
            result = resolve_live_selection(data, intent, expected)
            self.assertEqual(result, resolve_selection(data, intent))
            self.assertEqual(result["items"][0]["edge_id"], key)

    def test_live_selection_rejects_missing_or_stale_reference(self):
        data = plate()
        for bad in (None, False, 12, "", "0"*64):
            with self.assertRaisesRegex(ValueError, "fingerprint"):
                resolve_live_selection(data, RIM, bad)
        with self.assertRaises(TypeError):
            resolve_live_selection(data, RIM)
        expected = resolve_selection(data, RIM)["fingerprint"]
        for intent in (None, 42, PLANE, {"tag": 1}, dict(RIM, tag=1),
                       dict(RIM, edge_id="e2"), dict(RIM, side="middle"),
                       dict(kind="hole_rims", diameter_mm=8, expected_count=1)):
            with self.subTest(intent=intent), self.assertRaises(ValueError):
                resolve_live_selection(data, intent, expected)

    def test_python37_selection_dependencies(self):
        import ast
        import math
        import sys
        from pathlib import Path

        if sys.version_info >= (3, 8):
            for name in ("intent", "topology_schema", "fingerprint", "plane", "selection"):
                path = Path(__file__).resolve().parents[1] / "p9" / (name + ".py")
                ast.parse(path.read_text(encoding="utf8"), feature_version=7)
        hypot = math.hypot
        with patch("math.hypot", lambda x, y: hypot(x, y)):
            resolve_selection(plate(), RIM)

    def test_end_plane(self):
        data = plate()
        fingerprint = resolve_selection(data, RIM)["fingerprint"]
        result = resolve_selection(data, PLANE, fingerprint)
        self.assertEqual(result["fingerprint"], fingerprint)
        self.assertEqual([item["face_id"] for item in result["items"]], ["f1"])

    def test_stale_fingerprint_before_selection(self):
        data = plate()
        previous = resolve_selection(data, RIM)["fingerprint"]
        for item in [data["faces"][2], *data["edges"][-2:]]:
            item["bounds_mm"][0] += 1
            item["bounds_mm"][3] += 1
        with patch("p9.intent.select_hole_rims") as select:
            for stale in (previous, "", False, 123):
                with self.assertRaisesRegex(ValueError, "fingerprint"):
                    resolve_selection(data, RIM, stale)
            select.assert_not_called()

    def test_invalid_snapshot_before_fingerprint(self):
        with patch("p9.intent.geometry_fingerprint") as fingerprint:
            with self.assertRaises(ValueError):
                resolve_selection({}, RIM)
            fingerprint.assert_not_called()

    def test_reject_tag_and_invalid_intents(self):
        for intent in (
            None, [], {}, dict(kind="end_plane"), dict(kind="tag", side="top"),
            dict(RIM, side="left"), dict(PLANE, side=None), dict(RIM, tag=44),
            dict(PLANE, face_id="f2"), dict(RIM, edge_id="e2"), dict(PLANE, diameter_mm=8),
            dict(RIM, expected_count=True), dict(RIM, diameter_mm="8"),
            dict(kind="hole_rims", side="bottom", diameter_mm=8),
        ):
            with self.subTest(intent=intent), self.assertRaises(ValueError):
                resolve_selection(plate(), intent)
