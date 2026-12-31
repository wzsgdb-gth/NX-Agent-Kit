"""One real stdio connection for both plugin registries, isolated from user state."""
from datetime import timedelta
import json
import math
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

V2 = Path(__file__).resolve().parents[1]
HOT = V2.parent / "tools/hot-plugins"
sys.path.insert(0, str(HOT))
import mcp_store
import skill_store


class PluginsLive(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base / "plugin store"
        self.skills = self.root / "skills"
        self.mcp = self.root / "mcp"
        self.skills.mkdir(parents=True)
        self.mcp.mkdir()
        self.flange = base / "skill candidate"
        self.volume = base / "tool candidate"
        for source, folder, names in (
            ("sample-flange", self.flange, ("skill.json", "SKILL.md")),
            ("sample-volume", self.volume, ("plugin.json", "server.py")),
        ):
            folder.mkdir()
            for name in names:
                shutil.copyfile(HOT / source / name, folder / name)

    def stage(self, version, text):
        for manifest in (self.flange / "skill.json", self.volume / "plugin.json"):
            meta = json.loads(manifest.read_bytes())
            meta.update(version=version, changes="Integration fixture " + version)
            manifest.write_bytes(json.dumps(meta).encode())
        (self.flange / "SKILL.md").write_bytes(text.encode())
        skill = skill_store.stage(self.skills, self.flange)
        tool = mcp_store.stage(self.mcp, self.volume)
        return skill, tool

    def enable(self, skill, tool):
        skill_store.enable(self.skills, "flange-review", skill)
        mcp_store.enable(self.mcp, "volume", tool)

    async def invoke(self, endpoint, denied=False, **arguments):
        result = await self.client.call_tool(endpoint, arguments)
        self.assertIs(result.isError, denied, result.content)
        if not denied:
            self.assertIsInstance(result.structuredContent, dict)
            return result.structuredContent

    async def catalog(self, skill=None, tool=None):
        skills = await self.invoke("nxak_skill_list")
        tools = await self.invoke("nxak_list")
        self.assertEqual([(r["name"], r["digest"]) for r in skills["items"]],
                         [("flange-review", skill)] if skill else [])
        self.assertEqual([(r["name"], r["tool"], r["digest"]) for r in tools["items"]],
                         [("volume", "cylinder_volume", tool)] if tool else [])
        self.assertIs(tools["untrusted"], True)

    async def page(self, digest, expected=None, offset=0, limit=128):
        result = await self.invoke("nxak_skill_read", denied=expected is None,
                                   name="flange-review", digest=digest, offset=offset, limit=limit)
        if expected is not None:
            self.assertIs(result["untrusted"], True)
            self.assertEqual(result["digest"], digest)
            self.assertEqual(result["text"], expected[offset:offset + limit])
            end = offset + limit
            self.assertEqual(result["next_offset"], end if end < len(expected) else None)

    async def cylinder(self, digest, denied=False):
        result = await self.invoke("nxak_call", denied=denied, name="volume",
                                   tool="cylinder_volume", digest=digest,
                                   arguments=dict(diameter_mm=12, height_mm=7))
        if not denied:
            self.assertIs(result["untrusted"], True)
            self.assertIs(result["retry_allowed"], False)
            self.assertAlmostEqual(json.loads(result["text"])["volume_mm3"], 252 * math.pi)

    async def test_default_denies_enabled_plugins(self):
        skill, tool = self.stage("1.0.0", "private")
        self.enable(skill, tool)
        params = StdioServerParameters(command=sys.executable, args=[
            "-I", "-B", str(V2 / "plugins.py"), "--root", str(self.root), "serve"])
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=45)) as client:
                self.client = client
                await client.initialize()
                await self.catalog()
                await self.page(skill)
                await self.cylinder(tool, denied=True)

    async def test_digest_pinned_session(self):
        text = "Reviewed flange revision"
        skill, tool = self.stage("1.0.0", text)
        self.enable(skill, tool)
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-B", str(V2 / "plugins.py"), "--root", str(self.root), "serve",
                  "--allow", "volume/cylinder_volume@" + tool, "--skill", "flange-review@" + skill],
            cwd=str(self.root.parent),
        )

        async def check_pair(page, backend, allowed):
            await self.page(page, text if allowed else None)
            await self.invoke("nxak_schema", denied=not allowed, name="volume",
                              tool="cylinder_volume", digest=backend)
            await self.cylinder(backend, denied=not allowed)

        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=45)) as client:
                self.client = client
                await client.initialize()
                await self.catalog(skill, tool)
                await check_pair(skill, tool, True)

                new, updated = self.stage("2.0.0", "Revised flange")
                self.assertNotEqual(skill, new)
                self.assertNotEqual(tool, updated)
                self.enable(new, updated)
                await self.catalog()
                await check_pair(skill, tool, False)
                await check_pair(new, updated, False)

                skill_store.rollback(self.skills, "flange-review")
                mcp_store.rollback(self.mcp, "volume")
                await self.catalog(skill, tool)
                await check_pair(skill, tool, True)

                skill_store.disable(self.skills, "flange-review")
                mcp_store.disable(self.mcp, "volume")
                await self.catalog()
                await check_pair(skill, tool, False)

    async def test_dependency_rechecked_on_same_connection(self):
        body = ("---\nname: flange-review\ndescription: Review flange\n"
                "nxak-requires: volume/cylinder_volume\n---\nUse the cylinder tool.")
        path = self.root.parent / "SKILL.md"
        path.write_bytes(body.encode())
        skill = skill_store.stage(self.skills, path)
        tool = mcp_store.stage(self.mcp, self.volume)
        skill_store.enable(self.skills, "flange-review", skill)
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-B", str(V2 / "plugins.py"), "--root", str(self.root), "serve",
                  "--allow", "volume/cylinder_volume", "--skill", "flange-review"],
            cwd=str(self.root.parent))
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            self.client = client
            await client.initialize()
            await self.catalog()
            await self.page(skill)
            mcp_store.enable(self.mcp, "volume", tool)
            await self.catalog(skill, tool)
            await self.page(skill, body)
            mcp_store.disable(self.mcp, "volume")
            await self.catalog()
            await self.page(skill, offset=1)
            mcp_store.enable(self.mcp, "volume", tool)
            await self.page(skill, body)

    async def test_shared_connection_hot_switch(self):
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-B", str(V2 / "plugins.py"), "--root", str(self.root), "serve",
                  "--allow", "volume/cylinder_volume", "--skill", "flange-review"],
            cwd=str(self.root.parent),
        )
        async with stdio_client(params) as (reader, writer):
            async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=45)) as client:
                self.client = client
                await client.initialize()
                self.assertEqual({t.name for t in (await client.list_tools()).tools},
                                 {"nxak_list", "nxak_schema", "nxak_call",
                                  "nxak_skill_list", "nxak_skill_read"})
                await self.catalog()
                first, second = "法兰复核 v1", "法兰复核 v2：检查孔距"
                old, tool = self.stage("1.0.0", first)
                await self.catalog()
                await self.page(old)
                await self.cylinder(tool, denied=True)
                self.enable(old, tool)
                await self.catalog(old, tool)
                await self.page(old, first, limit=3)
                schema = await self.invoke("nxak_schema", name="volume", tool="cylinder_volume",
                                           digest=tool)
                self.assertIs(schema["untrusted"], True)
                self.assertEqual(set(schema["inputSchema"]["required"]), {"diameter_mm", "height_mm"})
                await self.cylinder(tool)

                new, updated = self.stage("2.0.0", second)
                self.assertNotEqual(old, new)
                self.assertNotEqual(tool, updated)
                await self.catalog(old, tool)
                await self.page(old, first, offset=3)
                self.enable(new, updated)
                await self.catalog(new, updated)
                await self.page(old, offset=3)
                await self.cylinder(tool, denied=True)
                await self.page(new, second)
                await self.cylinder(updated)

                skill_store.rollback(self.skills, "flange-review")
                mcp_store.rollback(self.mcp, "volume")
                await self.catalog(old, tool)
                await self.page(old, first)
                await self.cylinder(tool)
                await self.page(new)
                await self.cylinder(updated, denied=True)
                self.enable(new, updated)
                skill_store.disable(self.skills, "flange-review")
                await self.catalog(tool=updated)
                await self.page(new)
                await self.cylinder(updated)
                mcp_store.disable(self.mcp, "volume")
                await self.catalog()
                await self.cylinder(updated, denied=True)
                await self.invoke("nxak_schema", denied=True, name="volume",
                                  tool="cylinder_volume", digest=updated)


if __name__ == "__main__":
    unittest.main()
