"""WorkBuddy API migration. No user database, real bridge, or NX runtime."""

import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import workbuddy_api as api


class WorkBuddyApi(IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.home / "NX"
        self.xml = self.root / "NXBIN/Managed/NXOpen.xml"
        self.xml.parent.mkdir(parents=True)
        members = "".join(f'<member name="M:Demo.Ex{i}(System.Int32)"/>' for i in range(30))
        self.xml.write_text("<doc><members>" + members + "</members></doc>", encoding="utf8")
        self.db = self.home / "docs.sqlite"

    async def test_installation_mismatch(self):
        with patch.object(api, "build_number", return_value="1872.1500.0.0") as build:
            app = api.create(self.root, self.db)
            key = (await app.call_tool("dev_environment", {}))[1]["selected_id"]
            self.assertEqual(key, f"nx-{api.root_id(self.root)}-1872.1500.0.0")
            for name, kw in (("index", {}), ("search", {"query": "Ex"}),
                             ("detail", {"qualified_name": "Demo.Ex1"}),
                             ("related", {"qualified_name": "Demo.Ex1"})):
                with self.assertRaisesRegex(Exception, "installation_id mismatch"):
                    await app.call_tool("dev_api_" + name, dict(kw, installation_id="other"))
            build.return_value = "1872.1600.0.0"
            with self.assertRaisesRegex(Exception, "installation changed"):
                await app.call_tool("dev_api_index", dict(installation_id=key))
            self.assertFalse(self.db.exists())

    async def test_stdio(self):
        params = StdioServerParameters(
            command=sys.executable, args=["-I", "-B", api.__file__, "--root", str(self.root)],
            env=dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP"), str(self.home)),
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = {t.name: t.inputSchema for t in (await client.list_tools()).tools}
            self.assertEqual(set(tools), {"dev_environment", "dev_api_index", "dev_api_search",
                                          "dev_api_detail", "dev_api_related", "dev_api_examples", "dev_api_errors"})
            self.assertEqual(tools["dev_api_search"]["properties"]["limit"]["default"], 12)
            for name in ("dev_api_examples", "dev_api_errors"):
                self.assertEqual(tools[name]["properties"]["query"]["default"], "")

            async def call(name, **kwargs):
                response = await client.call_tool(name, kwargs)
                self.assertFalse(response.isError, response.content)
                return response.structuredContent

            key = (await call("dev_environment"))["selected_id"]
            self.assertEqual(key, api.root_id(self.root))
            args = dict(installation_id=key)
            for invalid in (dict(args, limit=26), dict(args, path="other.sqlite"), {}):
                response = await client.call_tool("dev_api_search", dict(invalid, query="Ex"))
                self.assertTrue(response.isError)
            self.assertFalse((await call("dev_environment"))["index_exists"])
            matches = await call("dev_api_search", **args, query="Ex")
            self.assertEqual(len(matches["matches"]), 12)
            self.assertFalse(matches["python_verified"])
            report = await call("dev_api_index", **args)
            self.assertEqual(report["symbols"], 30)
            self.assertTrue(Path(report["database"]).is_relative_to(self.home))
            detail = await call("dev_api_detail", **args, qualified_name="Demo.Ex1")
            self.assertEqual(len(detail["matches"]), 1)
            self.assertEqual(detail["matches"][0]["full_name"], "Demo.Ex1")
            related = await call("dev_api_related", **args, qualified_name="Demo.Ex1")
            self.assertEqual(len(related["matches"]), 20)
            self.assertEqual((await call("dev_api_examples"))["examples"], [])
            self.assertEqual((await call("dev_api_errors"))["attempts"], [])
            self.assertFalse((await call("dev_api_examples", query="Create"))["execution_verified"])
            self.assertEqual((await call("dev_api_errors", query="timeout"))["category"], "uncertain")
            self.assertFalse((self.home / ".nxak-v2").exists())
