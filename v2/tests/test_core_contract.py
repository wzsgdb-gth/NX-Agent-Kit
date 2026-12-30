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


class MenuSelection(TestCase):
    def test_invalid_selection_leaves_new_menu_unchanged(self):
        for selection in ([], ["nx_status"]*2, ["nx_status", "other"]):
            server = serve.create("runtime", None, None)
            with self.assertRaises(ValueError):
                serve.restrict(server, selection)
            self.assertEqual(len(asyncio.run(server.list_tools())), 2)

    def test_selected_calls_and_hidden_tool(self):
        server = serve.BoundMenu("trial")
        calls = []

        @server.tool()
        def keep() -> str:
            calls.append("keep")
            return "yes"

        @server.tool()
        def hide() -> str:
            calls.append("hide")
            return "no"

        serve.restrict(server, ["keep"])
        self.assertEqual([t.name for t in asyncio.run(server.list_tools())], ["keep"])
        with self.assertRaises(ValueError):
            asyncio.run(server.call_tool("hide", {}))
        asyncio.run(server.call_tool("keep", {}))
        self.assertEqual(calls, ["keep"])

    def test_stdio_filtered_runtime(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        from datetime import timedelta
        from tempfile import TemporaryDirectory

        async def check(folder):
            params = StdioServerParameters(command=sys.executable, cwd=folder,
                args=["-I", "-B", str(Path(serve.__file__).resolve()), "runtime", "--only", "nx_status"])
            async with stdio_client(params) as streams:
                async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=20)) as client:
                    await client.initialize()
                    self.assertEqual([t.name for t in (await client.list_tools()).tools], ["nx_status"])
                    self.assertTrue((await client.call_tool("nx_part_info", {})).isError)

        with TemporaryDirectory() as folder:
            asyncio.run(check(folder))

    def test_generated_selections_use_native_schema(self):
        import core_migration
        server = serve.create("runtime", None, None)
        native = {t.name: t.inputSchema for t in asyncio.run(server.list_tools())}
        contract = dict(ok=True, roles={"runtime": native})
        result = dict(release=dict(ready_for_review=True), no_native_match=[],
                      native=dict(tools={"nx_status": {}}),
                      roles={"runtime": dict(selected=["nx_status"], only_args=["--only", "nx_status"])})
        self.assertTrue(asyncio.run(core_migration.verify_menus(result, contract)))
        native["nx_status"] = {"properties": {"unexpected": {}}}
        self.assertFalse(asyncio.run(core_migration.verify_menus(result, contract)))
        result["no_native_match"] = ["missing"]
        self.assertFalse(asyncio.run(core_migration.verify_menus(result, contract)))
