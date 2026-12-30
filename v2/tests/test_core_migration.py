from unittest import TestCase
import core_migration as migrate


class CatalogDiff(TestCase):
    def setUp(self):
        self.schema = {"properties": {"x": {}, "y": {}}, "required": ["x"]}
        self.contract = {"ok": True, "roles": {"role": {"tool1": self.schema}}}

    def test_required_changes(self):
        old = {"properties": self.schema["properties"], "required": ["y"]}
        result = migrate.compare([dict(name="tool1", inputSchema=old)], self.contract)
        self.assertFalse(result["cutover_allowed"])
        item = result["tools"]["tool1"]
        self.assertEqual(item["status"], "fields_differ")
        self.assertEqual(item["newly_required"], ["x"])
        self.assertEqual(item["no_longer_required"], ["y"])

    def test_catalog_variants(self):
        result = migrate.compare([dict(tool_id="tool1", input_schema=self.schema),
                                  dict(name="other", description="private")], self.contract)
        self.assertNotIn("private", str(result))
        self.assertEqual(result["same_name"], 1)
        self.assertEqual(result["tools"]["tool1"]["status"], "same_fields_only")
        self.assertEqual(result["tools"]["other"]["status"], "no_exact_name")
        self.assertFalse(result["behavior_verified"])

    def test_ambiguous(self):
        for rows in ([], [{"tool_id": "a", "name":"b"}], [{"name":"x"}]*2,
                     [{"name":"tool1", "inputSchema":{"properties":{}, "required":["x"]}}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                migrate.compare(rows, self.contract)
        with self.assertRaises(ValueError):
            migrate.unique([("a",1),("a",2)])

    def test_deep_differences(self):
        old = {"properties": {"x": {"default": "secret"}, "y": {"items": {"type": "number"}}},
               "required": ["x"]}
        item = migrate.compare([dict(name="tool1", inputSchema=old)], self.contract)["tools"]["tool1"]
        self.assertEqual(item["structure"]["changed_fields"], ["x", "y"])
        self.assertEqual(item["structure"]["default_changes"], ["x"])
        self.assertEqual(item["next_step"], "review_input_changes")
        self.assertNotIn("secret", str(item))

    def test_catalogs_remain_independent(self):
        from io import BytesIO
        from unittest.mock import Mock
        import json
        def catalog(rows):
            path = Mock()
            path.open.return_value = BytesIO(json.dumps(rows).encode())
            return path
        sources = [catalog([dict(name="tool1", inputSchema=spec)]) for spec in
                   (self.schema, dict(self.schema, additionalProperties=False))]
        result = migrate.audit(sources + [catalog(["tool1"])], self.contract)
        self.assertEqual(result["unique_names"], 1)
        self.assertEqual(result["schema_conflicts"], ["tool1"])
        self.assertEqual(result["missing_schema_in_any"], ["tool1"])
        self.assertEqual([r["tools"]["tool1"]["next_step"] for r in result["catalogs"]],
                         ["verify_behavior", "review_input_changes", "capture_input_schema"])
        self.assertEqual(len({r["sha256"] for r in result["catalogs"]}), 3)

    def test_separate_adapters(self):
        specs = migrate.adapters()
        self.assertEqual(len(specs), 3)
        for contract in (None, self.contract):
            result = migrate.report(specs, contract, specs)
            self.assertEqual(result["next_steps"], {"trial_compatible_planner": 2,
                                                     "trial_saved_metric_snapshot": 1})
            self.assertFalse(result["cutover_allowed"])
            self.assertFalse(result["behavior_verified"])
        unknown = migrate.report(migrate.parse(list(specs)), None, specs)
        self.assertEqual(unknown["next_steps"], {"capture_input_schema": 3})

    def test_reject_ambiguous_and_nonfinite(self):
        for rows in (["tool1", {"name": "a"}], ["x", "x"], [{"name":"x", "input_schema":{}}]):
            with self.assertRaises(ValueError):
                migrate.compare(rows, self.contract)
        self.contract["roles"]["second"] = self.contract["roles"]["role"]
        with self.assertRaises(ValueError):
            migrate.compare(["tool1"], self.contract)
        for number in ("1e999", "NaN", "Infinity"):
            with self.assertRaises(ValueError):
                migrate.finite(number)

    def test_boundaries(self):
        from io import BytesIO
        from unittest.mock import Mock
        for data in (b" " * 4194305, b'[{"name":"x","name":"y"}]', b'[{"name":"x","v":NaN}]'):
            path = Mock()
            path.open.return_value = BytesIO(data)
            with self.assertRaises(ValueError):
                migrate.audit([path], None)
        with self.assertRaises(ValueError):
            migrate.audit([None] * 9, None)

    def release(self, policy, observed, inventory=None):
        from io import BytesIO
        from unittest.mock import Mock
        import json
        def path(value):
            obj = Mock()
            obj.open.return_value = BytesIO(json.dumps(value).encode())
            return obj
        return migrate.release_audit(path(inventory or ["tool1", "extra"]), path({"tools": policy}),
                                     path(observed), self.contract)

    def test_release_selects_only_declared_names(self):
        self.contract["roles"]["role"]["extra"] = self.schema
        result = self.release(["tool1"], {"tools": [dict(name="tool1", inputSchema=self.schema)],
                                           "nextCursor": None})
        self.assertEqual(result["release"]["inventory_only"], ["extra"])
        self.assertTrue(result["release"]["ready_for_review"])
        self.assertEqual(result["roles"]["role"], dict(selected=["tool1"], excluded=["extra"],
                                                       only_args=["--only", "tool1"]))
        self.assertEqual(result["native"]["count"], 1)
        self.assertFalse(result["cutover_allowed"])
        self.assertFalse(result["behavior_verified"])

    def test_policy_drift_or_incomplete_listing(self):
        for observed in (["tool1"], [dict(name="extra", inputSchema=self.schema)]):
            result = self.release(["tool1"], observed)
            self.assertFalse(result["release"]["ready_for_review"])
            self.assertNotIn("roles", result)
        for bad in ({"tools": ["tool1"], "nextCursor": "more"},
                    {"tools": ["tool1"], "unknown": True}, {"tools": ["tool1", "tool1"]}):
            with self.assertRaises(ValueError):
                self.release(["tool1"], bad)

    def test_release_missing_in_native(self):
        result = self.release(["extra"], [dict(name="extra", inputSchema=self.schema)])
        self.assertEqual(result["no_native_match"], ["extra"])
        self.assertEqual(result["roles"], {})
