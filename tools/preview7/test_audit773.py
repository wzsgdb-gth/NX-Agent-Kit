"""Offline coverage, contract drift and submit-service separation."""
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit773


class Audit773(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = audit773.run()

    def test_exact_catalog_line_endings(self):
        lf = (audit773.legacy.ROOT / "docs/tools.json").read_bytes().replace(b"\r\n", b"\n")
        crlf = lf.replace(b"\n", b"\r\n")
        with TemporaryDirectory() as directory:
            catalog = Path(directory) / "tools.json"
            for data, expected in [(lf, audit773.legacy.BASELINE_LF), (crlf, audit773.legacy.BASELINE)]:
                with self.subTest(digest=expected):
                    self.assertEqual(sha256(data).hexdigest(), expected)
                    catalog.write_bytes(data)
                    report = audit773._audit_catalog(catalog)
                    self.assertEqual(report["summary"]["catalog_sha256"], expected)
                    self.assertEqual(report["tools"], self.report["tools"])
            for data in (lf.replace(b"\n", b"\r\n", 1), lf + b" ", crlf + b" "):
                catalog.write_bytes(data)
                with self.assertRaisesRegex(ValueError, "reconcile changed V1 catalog"):
                    audit773._audit_catalog(catalog)

    def test_legacy_adapters_cover_only_prior_input_gaps(self):
        data = self.report["summary"]
        self.assertEqual(data["optional_matches"], 18)
        self.assertEqual(data["remaining_after_adapters"], [])
        self.assertEqual(data["runtime_equal_including_optional"], 126)
        self.assertFalse(data["behavior_verified"])
        self.assertEqual({k for k, row in self.report["tools"].items()
                          if row.get("optional_input_adapter")}, set(data["unmatched"]))

    def test_pinned_baseline_and_offline_scope(self):
        data = self.report["summary"]
        self.assertEqual((data["v1_runtime"], data["v1_api"]), (126, 7))
        self.assertEqual(len(self.report["tools"]), 133)
        self.assertEqual((data["native_roles"], data["native_registrations"]), (32, 151))
        self.assertFalse(data["visible_verified"] or data["behavior_verified"])
        self.assertEqual((data["compact_tools"], data["compact_v1_runtime_names"]), (13, 4))
        self.assertEqual((data["native_api_equal"], data["workbuddy_api_equal"]), (1, 5))
        self.assertEqual((data["native_runtime_equal"], data["workbuddy_runtime_equal"],
                          data["runtime_equal_any"]), (38, 97, 108))
        self.assertEqual(data["unmatched_by_role"], dict(drafting=4, drawings=3, motion=5,
                                                         scripts=3, batch=1, session=2))

    def test_do_not_route_on_short_name(self):
        submit = self.report["summary"]["submit"]
        self.assertEqual(submit["workbuddy_runtime_fields"], ["height", "length", "width"])
        self.assertTrue({"params", "shape"} <= set(submit["background_fields"]))
        self.assertEqual(len(set(submit["shapes"])), 29)
        self.assertEqual(set(submit["shapes"][23:]), {
            "surface_patch", "face_offset", "heal_hole", "surface_thicken", "surface_trim", "surface_sew"})
        self.assertIn("flange", submit["shapes"])
        rows = self.report["tools"]
        self.assertIn("shape", rows["nx_background_submit"]["native_diff"]["added"])
        self.assertIn("task_id", rows["nx_undo"]["native_diff"]["newly_required"])
        self.assertIn("nx_motion_joint", self.report["summary"]["unmatched"])

    def test_missing_duplicate_or_misplaced_tool(self):
        for menus, compact in [({}, {}), ({"a": {"x": {}}, "b": {"x": {}}}, {}),
                               ({"a": {"x": {}}}, {"nxak2_b": ["x"]}),
                               ({"a": {"x": {}}}, {"nxak2_a": ["x", "x"]})]:
            with self.subTest(menus=menus, compact=compact), self.assertRaises(ValueError):
                audit773.compare({"x": {}}, menus, {}, compact, None)

    def test_standalone_schema_is_not_a_service(self):
        previous = dict(x=dict(scope="test", semantic_review=None,
                               matching_inputs=["standalone_adapter"]))
        def changed(*_):
            return {"structure": {"equal": False}}
        row = audit773.compare({"x": {}}, {"a": {"x": {}}}, previous, {}, changed)["x"]
        self.assertEqual(row["runtime_matching_paths"], [])
        previous["x"]["matching_inputs"].append("native")
        with self.assertRaises(ValueError):
            audit773.compare({"x": {}}, {"a": {"x": {}}}, previous, {}, changed)


if __name__ == "__main__":
    unittest.main()
