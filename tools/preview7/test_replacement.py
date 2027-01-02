import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import replacement_inventory as inv
import replacement_jobs as jobs


class Replacement(unittest.TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.key = "a" * 32
        self.folder = self.base / "background_tasks" / self.key
        self.folder.mkdir(parents=True)
        self.state = self.folder / "state.json"

    def test_inventory(self):
        data = inv.run(inv.ROOT / "docs/tools.json")
        import audit_workbuddy_inputs as audit
        import migration_schema
        import workbuddy_api
        from verify_workbuddy import API
        additions = {"dev_api_search": ("kind", "all"), "dev_api_detail": ("compare_version", "")}
        self.assertEqual(set(data["offline_api_matches"]), set(API) - additions.keys())
        actual = audit.registered(workbuddy_api.create(inv.ROOT / "v2", self.base / "unused.sqlite"))
        for name, (field, default) in additions.items():
            schema = dict(actual[name])
            schema["properties"] = dict(schema["properties"])
            self.assertNotIn(field, schema["required"])
            optional = schema["properties"].pop(field)
            self.assertEqual((optional["type"], optional["default"]), ("string", default))
            self.assertTrue(migration_schema.compare(API[name], schema)["equal"], name)
        self.assertEqual(len(data["offline_runtime_matches"]), 7)
        self.assertEqual(data["runtime_catalog"], 126)
        self.assertGreaterEqual(data["matching_inputs"], 108)
        for name in ("nx_legacy_chamfer", "nx_legacy_hole", "nx_mirror_body"):
            self.assertIn("workbuddy_runtime", data["tools"][name]["matching_inputs"])
            self.assertTrue(data["tools"][name]["semantic_review"])
        for name in ("nx_legacy_extrude", "nx_legacy_revolve", "nx_vpulley", "nx_legacy_shell",
                     "nx_pattern", "nx_loft", "nx_thicken", "nx_sketch_add_constraint", "nx_sketch_add_dimension"):
            self.assertIn("workbuddy_runtime", data["tools"][name]["matching_inputs"])
            self.assertTrue(data["tools"][name]["semantic_review"])
        for name in ("nx_undo", "nx_legacy_undo"):
            self.assertIn(name, data["unmatched_inputs"])
        self.assertFalse(data["behavior_verified"] or data["cutover_allowed"])
        self.assertEqual(data["tools"]["nx_box"]["semantic_review"], "create_only_no_target")
        self.assertEqual(data["tools"]["nx_exec"]["scope"], "disabled_by_default")
        self.assertEqual(data["tools"]["nx_create_dimension"]["scope"], "handler_unconfirmed")
        self.assertEqual(data["tools"]["nx_shell"]["scope"], "probe_rejected")

    def test_changed_baseline(self):
        self.state.write_bytes(b"[]")
        with self.assertRaises(ValueError):
            inv.run(self.state)

    def test_untrusted_status(self):
        for text in ('{}', '{"status":"failed","status":"succeeded"}', 'bad',
                     json.dumps(dict(task_id="b"*32, status="failed")),
                     json.dumps(dict(task_id=self.key, status="succeeded"))):
            self.state.write_text(text)
            self.assertEqual(jobs.scan(self.base), {"unknown": 1})

    def test_outstanding(self):
        for state in ("running", "queued", "interrupted", "failed"):
            self.state.write_text(json.dumps(dict(task_id=self.key, status=state)))
            report = jobs.preflight(dict(user=self.base, plugin=self.base / "missing"))
            self.assertEqual("user" in report["retain_query_routes"], state != "failed")
            self.assertIn("plugin", report["retain_query_routes"])
            self.assertFalse(report["retry_allowed"] or report["cutover_allowed"])
            self.assertNotIn(self.key, str(report))

    def test_success_requires_reopen(self):
        self.state.write_text(json.dumps(dict(task_id=self.key, status="succeeded", geometry_verified=True)))
        self.assertEqual(jobs.scan(self.base), {"unknown": 1})
        (self.folder / "result.json").write_bytes(b'{"reopened_verified":true}')
        self.assertEqual(jobs.scan(self.base), {"succeeded": 1})

    def test_receipt_binding(self):
        result = dict(task_id=self.key, state="completed", artifact_integrity="matched",
                      shape="flange", dimensions_mm=jobs.model.FLANGE, volume_mm3=123,
                      artifact_sha256="f"*64, relative_path="jobs/" + self.key + "/model.prt")
        with patch.object(jobs.model, "evidence", return_value=(None, None, "model.prt", 123)):
            args = ("nxak2-background", self.key, result, self.base, "flange")
            self.assertFalse(jobs.check_fixture(*args)["reopen_report_matched"])
            with self.assertRaises(ValueError):
                jobs.check_fixture("nxak2-runtime", *args[1:])
            for change in (dict(state="queued"), dict(task_id="b"*32), dict(relative_path="../x"),
                           dict(volume_mm3=122), dict(artifact_integrity="legacy_unverified")):
                with self.assertRaises(ValueError):
                    jobs.check_fixture(args[0], self.key, result | change, self.base, "flange")
            with self.assertRaises(ValueError):
                jobs.check_fixture(*args, inspection=dict(scope="reopened_copy", task_id="b"*32))
