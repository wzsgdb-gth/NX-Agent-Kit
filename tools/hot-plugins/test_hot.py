import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from inventory import Inventory


class Hot(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.home = self.root / ".local/extensions/hot"
        self.home.mkdir(parents=True)
        self.active = self.home / "active.json"
        self.base = dict(source="fixture", license="MIT", version="1", enabled=True)
        self.mcp = dict(self.base, kind="mcp", tools=["echo", "other"])

    def publish(self, data):
        tmp = self.home / "next.json"
        tmp.write_text(json.dumps(data), encoding="utf8")
        tmp.replace(self.active)

    def test_reject(self):
        inv = Inventory(self.home)
        for key, row in [("nx_runtime", self.mcp), ("../demo", self.mcp),
                         ("demo", dict(self.mcp, command="x")), ("demo", dict(self.mcp, enabled=1)),
                         ("demo", dict(self.mcp, license=""))]:
            self.publish({key: row})
            with self.assertRaises(ValueError):
                inv.snapshot()
        self.active.write_text('{"x":1,"x":2}')
        with self.assertRaisesRegex(ValueError, "duplicate"):
            inv.snapshot()

    def test_no_site_packages(self):
        for rel, modules in [("tools/hot-plugins", "inventory"),
                             ("v2", "core_versions,core_recovery,core_launch,package_v2")]:
            subprocess.run([sys.executable, "-I", "-S", "-B", "-c",
                            "import sys,os;sys.path.insert(0,os.getcwd());import "+modules],
                           cwd=ROOT / rel, check=True)

    async def test_live(self):
        for rel in ["tools/hot-plugins/gateway.py", "tools/hot-plugins/inventory.py",
                    "v2/extensions.py", "v2/resource_index.py", "tools/mcp-manager/manage.py"]:
            target = self.root / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / rel, target)
        fake = self.root / "demo.py"
        fake.write_text("""from mcp.server.fastmcp import FastMCP
m=FastMCP("fixture")
@m.tool()
def echo(word:str)->dict[str,object]:
    return {"word":word}
m.run(transport="stdio")
""")
        config = self.root / ".local/mcp-manager/servers.json"
        config.parent.mkdir()
        cfg = dict(command=sys.executable, args=[str(fake)], allow=["echo"], enabled=True)
        config.write_text(json.dumps({"demo": cfg}))
        skill = self.home / "fit/SKILL.md"
        skill.parent.mkdir()
        skill.write_bytes(b"manual")
        rev = hashlib.sha256(skill.read_bytes()).hexdigest()
        data = {"fit": dict(self.base, kind="skill", sha256=rev), "demo": self.mcp}
        params = StdioServerParameters(command=sys.executable, args=[
            "-I", "-B", str(self.root / "tools/hot-plugins/gateway.py"), "--allow", "demo/echo"])
        async with stdio_client(params) as (r, w), ClientSession(r, w) as session:
            await session.initialize()
            async def run(name, fail=False, **kwargs):
                result = await session.call_tool(name, kwargs)
                self.assertEqual(result.isError, fail, str(result.content)[:250])
                return result.structuredContent
            self.assertEqual((await run("hot_list"))["plugins"], {})
            self.publish(data)
            self.assertEqual((await run("hot_list"))["plugins"]["demo"]["tools"], ["echo"])
            args = dict(key="fit", revision=rev)
            self.assertEqual((await run("hot_skill", **args))["text"], "manual")
            skill.write_bytes(b"changed")
            await run("hot_skill", True, **args)
            data["fit"]["sha256"] = hashlib.sha256(skill.read_bytes()).hexdigest()
            self.publish(data)
            await run("hot_skill", True, **args)
            args["revision"] = data["fit"]["sha256"]
            self.assertEqual((await run("hot_skill", **args))["text"], "changed")
            self.publish({"demo": self.mcp})
            await run("hot_skill", True, **args)
            call = dict(key="demo", tool="echo", version="1")
            await run("hot_schema", True, **dict(call, tool="other"))
            await run("hot_schema", True, **dict(call, version="2"))
            self.assertEqual((await run("hot_schema", **call))["data"]["name"], "echo")
            call["arguments"] = {"word": "ok"}
            result = await run("hot_call", **call)
            self.assertEqual(result["data"]["structuredContent"]["word"], "ok")
            config.write_text(json.dumps({"demo": dict(cfg, enabled=False)}))
            await run("hot_call", True, **call)
            config.write_text(json.dumps({"demo": cfg}))
            self.publish({"demo": dict(self.mcp, enabled=False)})
            await run("hot_call", True, **call)
            self.publish(data)
            self.assertFalse((await run("hot_call", **call))["automatic_retry"])
            self.active.unlink()
            await run("hot_call", True, **call)


if __name__ == "__main__":
    unittest.main()
