import asyncio
import hashlib
import json
import shutil
import sys
import tempfile
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import extensions as ext
import resource_index as ri

MANAGER = ext.REPO / "tools/mcp-manager/manage.py"


class Resources(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.lib = ri.Library(self.root)
        self.data = self.root / "resources/skills"
        self.source = self.data / "Demo/skills/fit/SKILL.md"
        self.source.parent.mkdir(parents=True)
        self.text = "# Fit\n" + "尺寸链" * 800 + "\n## End\nend"
        self.source.write_bytes(self.text.encode())
        ref = self.source.parent / "references/case.md"
        ref.parent.mkdir()
        ref.write_bytes(b"# Reference")
        records = self.data / "Demo/catalog/sources.json"
        records.parent.mkdir()
        records.write_bytes(b"[]")
        self.topics = self.data / "topics.tsv"
        self.topics.write_bytes(
            "fit\t公差配合 尺寸链\tDemo/skills/fit/SKILL.md\n".encode()
        )
        package = {
            "upstream": "https://github.com/Demo/repo/tree/" + ("a" * 40),
            "sha256": {
                str(f.relative_to(self.data / "Demo").as_posix()): hashlib.sha256(
                    f.read_bytes()
                ).hexdigest()
                for f in (self.source, ref, records)
            },
        }
        (self.data / "manifest.json").write_text(json.dumps([package]), encoding="utf8")
        self.local = self.root / ".local/extensions"
        (self.local / "knowledge").mkdir(parents=True)
        self.note = self.local / "knowledge/shop.md"
        self.note.write_text("# workshop\nprivate body", encoding="utf8")
        self.index = self.local / "knowledge.json"
        self.index.write_text(
            json.dumps(
                [
                    {
                        "id": "shop",
                        "tags": "尺寸链",
                        "source": "test",
                        "version": "1",
                        "skill": "fit",
                    }
                ]
            ),
            encoding="utf8",
        )

    def test_search_no_content(self):
        mgr = Mock()
        with patch.object(ri, "blob", wraps=ri.blob) as blob:
            data = ext.search(self.lib, mgr, "尺寸链", "skill")
            self.assertEqual(data["matches"][0]["resource_id"], "skill:fit")
            self.assertEqual(blob.call_count, 1)
            self.assertEqual(blob.call_args.args[1], "resources/skills/topics.tsv")
            mgr.find.assert_not_called()
        self.assertNotIn("private body", str(ext.search(self.lib, mgr, "fit", "local")))

    def test_paging_and_reference(self):
        info = self.lib.read("skill:fit")
        self.assertEqual(info["references"], ["references/case.md"])
        self.assertNotIn("excerpt", info)
        first = self.lib.read("skill:fit", offset=0)
        second = self.lib.read(
            "skill:fit", offset=first["next_offset"], revision=first["revision"]
        )
        self.assertEqual(len(first["excerpt"]), 1500)
        self.assertEqual(first["excerpt"] + second["excerpt"], self.text)
        self.assertIsNone(second["next_offset"])
        ref = self.lib.read("skill:fit", reference=info["references"][0], offset=0)
        self.assertEqual(ref["excerpt"], "# Reference")

    def test_changed_content(self):
        self.source.write_bytes(self.text.replace("\n", "\r\n").encode())
        self.lib.read("skill:fit")
        self.source.write_bytes(b"unlisted revision")
        with self.assertRaises(ValueError):
            self.lib.read("skill:fit")
        rev = self.lib.read("local:shop")["revision"]
        self.note.write_text("new revision")
        with self.assertRaises(ValueError):
            self.lib.read("local:shop", offset=1, revision=rev)

    def test_local_metadata_only(self):
        self.assertEqual(self.lib.read("local:shop")["skill"], "fit")
        self.index.write_text("broken")
        mgr = Mock()
        mgr.find.return_value = [("dimsift", "尺寸链", {"enabled": False})]
        result = ext.search(self.lib, mgr, "尺寸链", "all")
        self.assertEqual(set(result["unavailable"]), {"record", "local"})
        self.assertEqual(len(result["matches"]), 2)

    def test_path_checks(self):
        for ref in (
            "../LICENSE",
            "references/../../a.md",
            "references/missing.md",
            "SKILL.md",
        ):
            with self.assertRaises(ValueError):
                self.lib.read("skill:fit", ref)
        self.topics.write_text("fit\ttag\t../outside.md")
        with self.assertRaises(ValueError):
            self.lib.topics()

    def test_hardlinked_note(self):
        self.note.unlink()
        self.note.hardlink_to(self.source)
        self.assertTrue(self.note.samefile(self.source))
        with self.assertRaisesRegex(ValueError, "redirected resource"):
            self.lib.read("local:shop")

    def test_redirected_notes_directory(self):
        original = self.note.parent
        target = self.root / "other"
        original.rename(target)
        if sys.platform == "win32":
            import _winapi

            _winapi.CreateJunction(str(target), str(original))
        else:
            original.symlink_to(target, target_is_directory=True)
        self.assertTrue(self.note.samefile(target / self.note.name))
        with self.assertRaisesRegex(ValueError, "redirected resource"):
            self.lib.read("local:shop")

    def test_symbolic_link_note(self):
        self.note.unlink()
        try:
            self.note.symlink_to(self.source)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
            self.skipTest("Windows denied symbolic link creation (1314)")
        with self.assertRaises(ValueError):
            self.lib.read("local:shop")

    def test_limits(self):
        mgr = Mock()
        mgr.find.return_value = [("s" + str(i), "尺寸链", {}) for i in range(5)]
        result = ext.search(self.lib, mgr, "尺寸链", "mcp")
        self.assertTrue(result["more"])
        self.assertEqual(len(result["matches"]), 3)
        for query in ("", "  ", "x" * 101):
            with self.assertRaises(ValueError):
                ext.search(self.lib, mgr, query, "all")

    def test_gates(self):
        for backend in ("nx_runtime", "nx_api", "nxak2_runtime", "../../bad"):
            with self.assertRaises(ValueError):
                ext.Manager(self.root, sys.executable, backend)
        mgr = ext.Manager(self.root, sys.executable, "demo", ["allowed"])
        with patch.object(mgr, "invoke") as invoke:
            with self.assertRaises(ValueError):
                mgr.call("other", {})
            with self.assertRaises(ValueError):
                mgr.call("allowed", {"x": "a" * 32769})
            invoke.assert_not_called()
            mgr.call("allowed", {"x": 3})
            invoke.assert_called_once()
            self.assertFalse(Path(invoke.call_args.args[-1]).exists())

    def test_stdio(self):
        (self.root / "v2").mkdir()
        for file in ("extensions.py", "resource_index.py"):
            shutil.copy(ext.REPO / "v2" / file, self.root / "v2" / file)

        async def run():
            params = StdioServerParameters(
                command=sys.executable, args=[str(self.root / "v2" / "extensions.py")]
            )
            async with (
                stdio_client(params) as streams,
                ClientSession(*streams) as client,
            ):
                await client.initialize()
                self.assertEqual(len((await client.list_tools()).tools), 2)
                data = await client.call_tool(
                    "nx_resource_search", {"query": "尺寸链", "kind": "skill"}
                )
                key = data.structuredContent["matches"][0]["resource_id"]
                text = await client.call_tool(
                    "nx_resource_read", {"resource_id": key, "offset": 0}
                )
                self.assertEqual(len(text.structuredContent["excerpt"]), 1500)
                self.assertTrue(
                    (
                        await client.call_tool(
                            "nx_resource_read", {"resource_id": "local:../bad"}
                        )
                    ).isError
                )

        asyncio.run(run())

    def test_opt_in_menus(self):
        async def run():
            for backend, allow, count in [
                (None, [], 2),
                ("demo", [], 3),
                ("demo", ["example"], 4),
            ]:
                tools = await ext.create(
                    self.root, sys.executable, backend, allow
                ).list_tools()
                self.assertEqual(len(tools), count)

        asyncio.run(run())

    @skipUnless(MANAGER.is_file(), "repository manager optional")
    def test_manager_with_local_stub(self):
        script = self.root / "tools/mcp-manager/manage.py"
        script.parent.mkdir(parents=True)
        shutil.copy(MANAGER, script)
        fake = self.root / "echo.py"
        fake.write_text("""from mcp.server.fastmcp import FastMCP
m=FastMCP("fixture")
@m.tool()
def echo(word:str)->dict[str,object]:
    return {"word":word}
m.run(transport="stdio")
""")
        conf = self.root / ".local/mcp-manager/servers.json"
        conf.parent.mkdir(parents=True)
        data = {
            "demo": {
                "command": sys.executable,
                "args": [str(fake)],
                "tags": "sample",
                "enabled": False,
                "allow": ["echo"],
            }
        }
        conf.write_text(json.dumps(data))
        manager = ext.Manager(
            self.root, sys.executable, "demo", ["echo", "not_allowed"]
        )
        self.assertFalse(manager.find("sample")[0][2]["enabled"])
        with self.assertRaises(RuntimeError):
            manager.inspect(None, "", 0)
        data["demo"]["enabled"] = True
        conf.write_text(json.dumps(data))
        self.assertEqual(manager.inspect(None, "ech", 0)["tools"], ["echo"])
        self.assertEqual(manager.inspect("echo", "", 0)["name"], "echo")
        self.assertEqual(
            manager.call("echo", {"word": "pass"})["structuredContent"]["word"], "pass"
        )
        with self.assertRaises(RuntimeError):
            manager.call("not_allowed", {})

    def test_long_result_is_local_only(self):
        script = self.root / "tools/mcp-manager/manage.py"
        script.parent.mkdir(parents=True)
        script.touch()
        mgr = ext.Manager(self.root, sys.executable, "demo", ["echo"])
        path = self.root / ".local/mcp-manager" / ("a" * 32 + ".json")
        path.parent.mkdir()
        raw = json.dumps({"text": "x" * 2600})
        path.write_text(raw)
        reply = Mock(
            returncode=0, stdout=json.dumps({"full_local_file": str(path)}).encode()
        )
        with patch("extensions.subprocess.run", return_value=reply) as invoke:
            first = mgr.call("echo", {})
            last = mgr.result_page(
                first["result_id"], first["next_offset"], first["revision"]
            )
            self.assertEqual(first["excerpt"] + last["excerpt"], raw)
            path.write_text("changed")
            with self.assertRaises(ValueError):
                mgr.result_page(first["result_id"], 0, None)
            with self.assertRaises(ValueError):
                mgr.result_page("../outside", 0, None)
            invoke.assert_called_once()

    def test_detached_catalog(self):
        # Exercise the optional legacy metadata reader with a generated fixture.
        root = self.data / "TKSBG/catalog"
        root.mkdir(parents=True)
        row = {"id": "demo-1", "title": "fixture", "kind": "test"}
        data = json.dumps([row]).encode()
        (root / "sources.json").write_bytes(data)
        manifest = self.data / "manifest.json"
        entries = json.loads(manifest.read_bytes())
        entries.append({"upstream": "https://github.com/TKSBG/example",
                        "sha256": {"catalog/sources.json": hashlib.sha256(data).hexdigest()}})
        manifest.write_bytes(json.dumps(entries).encode())
        key = ext.search(self.lib, None, "demo-1", "record")["matches"][0]["resource_id"]
        self.assertEqual(key, "record:demo-1")
        self.assertTrue(self.lib.read(key)["citation_only"])
        self.data.rename(self.root / "detached")
        result = ext.search(self.lib, None, "demo-1", "record")
        self.assertEqual(result["unavailable"], ["record"])
        self.assertFalse(result["matches"])
