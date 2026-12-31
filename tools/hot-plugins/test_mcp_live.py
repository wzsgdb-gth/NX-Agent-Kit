"""Exercise the packaged volume server through a live MCP session."""
from contextlib import asynccontextmanager
from datetime import timedelta
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mcp_store


class McpLive(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.store = root / "MCP store"
        self.folder = root / "volume candidate"
        self.store.mkdir()
        self.folder.mkdir()
        for name in ("plugin.json", "server.py"):
            shutil.copyfile(HERE / "sample-volume" / name, self.folder / name)
        self.manifest = self.folder / "plugin.json"
        self.meta = json.loads(self.manifest.read_bytes())

    @asynccontextmanager
    async def host(self, *, allow=False, extra=()):
        args = ["-I", "-B", str(HERE / "mcp_host.py"), "--store", str(self.store)]
        if allow:
            args.extend(["--allow", "volume/cylinder_volume"])
        for grant in extra:
            args.extend(["--allow", grant])
        params = StdioServerParameters(command=sys.executable, args=args,
                                      cwd=str(self.store.parent))
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=45)) as client:
                await client.initialize()
                yield client

    async def listing(self, client, version=None, digest=None):
        result = await client.call_tool("nxak_list", {})
        self.assertFalse(result.isError, result.content)
        data = result.structuredContent
        self.assertIs(data["untrusted"], True)
        items = data["items"]
        self.assertIsInstance(items, list)
        expected = [] if version is None else [("volume", version, digest, "cylinder_volume")]
        self.assertEqual([(r["name"], r["version"], r["digest"], r["tool"]) for r in items],
                         expected)

    async def volume(self, client, digest, *, denied=False, tool="cylinder_volume"):
        result = await client.call_tool("nxak_call", {
            "name": "volume", "tool": tool, "digest": digest,
            "arguments": {"diameter_mm": 12, "height_mm": 7}})
        self.assertIs(result.isError, denied, result.content)
        if denied:
            return
        data = result.structuredContent
        self.assertIs(data["untrusted"], True)
        self.assertIs(data["retry_allowed"], False)
        self.assertIsInstance(data["text"], str)
        self.assertAlmostEqual(json.loads(data["text"])["volume_mm3"], 252 * math.pi, places=5)

    async def test_local_dependencies_snapshot(self):
        async with self.host(allow=True) as client:
            old = mcp_store.stage(self.store, self.folder)
            mcp_store.enable(self.store, "volume", old)
            self.manifest.write_bytes(json.dumps(dict(self.meta, local_modules=["nx_shape", "nx_consts"])).encode())
            script = self.folder / "server.py"
            script.write_bytes(b"from nx_shape import area\n" + script.read_bytes().replace(
                b"math.pi * radius * radius", b"area(radius)"))
            (self.folder / "nx_shape.py").write_bytes(
                b"import nx_consts\ndef area(r): return nx_consts.PI * r * r\n")
            constants = self.folder / "nx_consts.py"
            constants.write_bytes(b"from math import pi as PI\n")
            new = mcp_store.stage(self.store, self.folder)
            review = mcp_store.inspect(self.store, "volume", new)
            self.assertEqual(review["sources"]["nx_consts.py"], "from math import pi as PI\n")
            constants.write_bytes(b"raise RuntimeError\n")
            mcp_store.enable(self.store, "volume", new)
            await self.volume(client, new)
            await self.volume(client, old, denied=True)
            broken = mcp_store.stage(self.store, self.folder)
            with self.assertRaises(ValueError):
                mcp_store.enable(self.store, "volume", broken)
            await self.volume(client, new)
            mcp_store.rollback(self.store, "volume")
            await self.volume(client, old)
            await self.volume(client, new, denied=True)

    async def test_multi_tool_revisions(self):
        async with self.host(extra=["volume/alternate"]) as client:
            old = mcp_store.stage(self.store, self.folder)
            mcp_store.enable(self.store, "volume", old)
            await self.listing(client)
            script = self.folder / "server.py"
            text = script.read_text(encoding="utf8")
            self.manifest.write_bytes(json.dumps(dict(self.meta, additional_tools=["alternate"])).encode())
            # Candidate claims an extra tool which is not yet advertised.
            bad = mcp_store.stage(self.store, self.folder)
            with self.assertRaises(ValueError):
                mcp_store.enable(self.store, "volume", bad)
            self.assertEqual(mcp_store.catalog(self.store)[0]["digest"], old)
            revised = text.replace('[TOOL]', '[dict(TOOL, name="alternate"), TOOL]').replace(
                '!= TOOL["name"]', 'not in ("alternate", TOOL["name"])')
            script.write_bytes(revised.encode())
            new = mcp_store.stage(self.store, self.folder)
            mcp_store.enable(self.store, "volume", new)
            self.assertEqual([row["tool"] for row in mcp_store.catalog(self.store)],
                             ["cylinder_volume", "alternate"])
            result = await client.call_tool("nxak_list", {})
            self.assertEqual([row["tool"] for row in result.structuredContent["items"]], ["alternate"])
            schema = await client.call_tool("nxak_schema", dict(name="volume", tool="alternate", digest=new))
            self.assertEqual(schema.structuredContent["inputSchema"]["type"], "object")
            await self.volume(client, new, denied=True)
            await self.volume(client, new, tool="alternate")
            for change in ('name="hidden"', 'name="cylinder_volume"', 'name="alternate", inputSchema={}'):
                script.write_bytes(revised.replace('name="alternate"', change).encode())
                changed = mcp_store.stage(self.store, self.folder)
                with self.assertRaises(ValueError):
                    mcp_store.enable(self.store, "volume", changed)
            await self.volume(client, new, tool="alternate")
            mcp_store.rollback(self.store, "volume")
            await self.listing(client)
            await self.volume(client, new, tool="alternate", denied=True)
            mcp_store.rollback(self.store, "volume")
            await self.volume(client, new, tool="alternate")
            mcp_store.disable(self.store, "volume")
            mcp_store.remove(self.store, "volume")
            await self.listing(client)
            await self.volume(client, new, tool="alternate", denied=True)

    async def test_no_session_grant_even_when_enabled(self):
        digest = mcp_store.stage(self.store, self.folder)
        mcp_store.enable(self.store, "volume", digest)
        async with self.host() as client:
            await self.listing(client)
            await self.volume(client, digest, denied=True)

    async def test_same_session_upgrade_rollback_disable_remove(self):
        async with self.host(allow=True) as client:
            await self.listing(client)
            old = mcp_store.stage(self.store, self.folder)
            await self.listing(client)
            await self.volume(client, old, denied=True)
            mcp_store.enable(self.store, "volume", old)
            version = self.meta["version"]
            await self.listing(client, version, old)
            schema = await client.call_tool("nxak_schema", dict(name="volume", tool="cylinder_volume", digest=old))
            self.assertFalse(schema.isError)
            self.assertEqual(schema.structuredContent["inputSchema"]["required"], ["diameter_mm", "height_mm"])
            await self.volume(client, old, denied=True, tool="other")
            await self.volume(client, old)

            updated = str(int(version.split(".")[0]) + 1) + ".0.0"
            self.manifest.write_bytes(json.dumps(dict(self.meta, version=updated)).encode())
            new = mcp_store.stage(self.store, self.folder)
            self.assertNotEqual(new, old)
            await self.listing(client, version, old)
            await self.volume(client, new, denied=True)
            mcp_store.enable(self.store, "volume", new)
            await self.listing(client, updated, new)
            await self.volume(client, old, denied=True)
            await self.volume(client, new)

            mcp_store.rollback(self.store, "volume")
            await self.listing(client, version, old)
            await self.volume(client, new, denied=True)
            await self.volume(client, old)
            mcp_store.disable(self.store, "volume")
            await self.listing(client)
            await self.volume(client, old, denied=True)
            mcp_store.remove(self.store, "volume")
            await self.listing(client)
            for digest in (old, new):
                await self.volume(client, digest, denied=True)


if __name__ == "__main__":
    unittest.main()
