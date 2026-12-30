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
