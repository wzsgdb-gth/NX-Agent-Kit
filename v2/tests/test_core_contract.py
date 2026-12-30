import asyncio
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest import TestCase

import core_contract as contract
import serve


class ContractTests(TestCase):
    def test_offline_inventory(self):
        result = subprocess.run(
            [sys.executable, str(Path(contract.__file__).resolve())],
            capture_output=True, check=True, timeout=60,
        )
        report = json.loads(result.stdout)
        self.assertTrue(report["ok"])
        self.assertFalse(report["behavior_verified"])
        self.assertEqual(report["role_count"], len(serve.ROLES))
        self.assertEqual(report["tool_count"], contract.V1_COUNT + len(contract.ADDITIONS))
        self.assertEqual(report["matched_count"], contract.V1_COUNT)
        self.assertEqual(set(report["v2_only"]), set(contract.ADDITIONS))
        self.assertEqual(report["parameter_changes"]["nx_save_part"]["added_required"], ["path"])
        self.assertIn("path", report["roles"]["files"]["nx_save_part"]["properties"])
        self.assertEqual(report["parameter_change_count"], len(report["parameter_changes"]))

    def test_unknown_role_and_duplicate_registration(self):
        with self.assertRaisesRegex(ValueError, "unknown server"):
            serve.create("unexpected", None, None)
        app = serve.BoundMenu("contracts")

        def echo(value: str) -> str:
            return value

        app.add_tool(echo)
        with self.assertRaisesRegex(ValueError, "Duplicate tool"):
            app.tool(name="echo")(echo)

    def test_migration_input(self):
        row = "| `example` | role | x, y | files · test |"
        self.assertEqual(contract.migration(row)["example"], ("files", {"x", "y"}))
        for invalid in (row+"\n"+row, row.replace("x, y", "x, x"), row.replace("x, y", "")):
            with self.assertRaises(ValueError):
                contract.migration(invalid)

    def test_structural_failures_accumulate(self):
        class Stub:
            async def list_tools(self):
                return [SimpleNamespace(name="example", inputSchema={
                    "type": "object", "properties": {}, "required": ["unknown"]
                })]

        def create(role, root, db):
            if role == "bad":
                raise RuntimeError("not part of the JSON output")
            return Stub()

        report = asyncio.run(contract.audit(
            ("first", "second", "first", "bad"), create,
            "| first | 2 |\n| missing | 1 |",
            "| `absent` | example | name | first · test |",
        ))
        self.assertFalse(report["ok"])
        for error in ("duplicate_role", "role_mismatch:missing", "role_mismatch:second",
                      "role_count_mismatch:first", "duplicate_tool:example",
                      "invalid_schema:example", "registration_failed:bad:RuntimeError",
                      "tool_mismatch:absent", "tool_mismatch:example"):
            self.assertIn(error, report["errors"])
        self.assertNotIn("not part", json.dumps(report))
