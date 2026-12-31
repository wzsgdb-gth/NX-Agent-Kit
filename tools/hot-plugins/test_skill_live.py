"""Exercise externally managed skill snapshots against a single live stdio host."""
import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from skill_store import stage, enable, disable, rollback, remove, inspect as inspect_snapshot


class SkillLive(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.store = root / "skill store"
        self.source = root / "candidate"
        self.store.mkdir()
        self.source.mkdir()
        self.host = await asyncio.create_subprocess_exec(
            sys.executable, "-I", "-S", "-B", str(HERE / "skill_host.py"),
            "--store", str(self.store), cwd=root,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE)
        self.addAsyncCleanup(self.stop_host)

    async def stop_host(self):
        self.host.stdin.close()
        try:
            await asyncio.wait_for(self.host.wait(), 5)
        finally:
            if self.host.returncode is None:
                self.host.kill()
                await self.host.wait()
        self.assertEqual(self.host.returncode, 0)

    def candidate(self, version, text):
        meta = dict(name="flange", version=version, source="local test fixture",
                    holder="NXAK tests", license="MIT", changes="Fixture " + version,
                    capabilities=["read_text"], dependencies=[])
        (self.source / "skill.json").write_bytes(json.dumps(meta).encode())
        (self.source / "SKILL.md").write_bytes(text.encode())
        digest = stage(self.store, self.source)
        self.assertIsInstance(digest, str)
        self.assertTrue(digest)
        return digest

    async def request(self, op, ok=True, **fields):
        self.assertIsNone(self.host.returncode)
        self.host.stdin.write(json.dumps(dict(op=op, **fields)).encode() + b"\n")
        await asyncio.wait_for(self.host.stdin.drain(), 5)
        raw = await asyncio.wait_for(self.host.stdout.readline(), 10)
        self.assertTrue(raw, "skill host closed stdout")
        reply = json.loads(raw)
        self.assertIs(reply["ok"], ok, reply)
        return reply

    async def listing(self, version=None, digest=None):
        items = (await self.request("list"))["items"]
        self.assertIsInstance(items, list)
        expected = [] if version is None else [("flange", version, digest)]
        self.assertEqual([(i["name"], i["version"], i["digest"]) for i in items], expected)

    async def read(self, digest, expected=None, offset=0, limit=100):
        reply = await self.request("read", ok=expected is not None, name="flange",
                                   digest=digest, offset=offset, limit=limit)
        if expected is None:
            self.assertNotIn("text", reply)
            return
        self.assertIs(reply["untrusted"], True)
        self.assertEqual(reply["digest"], digest)
        self.assertEqual(reply["text"], expected)
        self.assertIn("next_offset", reply)
        return reply["next_offset"]

    async def test_bundle_hot_switch(self):
        (self.source / "SKILL.md").write_bytes(
            b"---\nname: flange\ndescription: check\nnxak-requires: gear/calculate\n---\nReview")
        refs = self.source / "references"
        refs.mkdir()
        file = refs / "size.md"
        file.write_bytes(b"Old revision")
        old = stage(self.store, self.source)
        before = inspect_snapshot(self.store, "flange", old)
        self.assertIn("Old revision", before["text"])
        self.assertEqual(before["meta"]["dependencies"], ["gear/calculate"])
        enable(self.store, "flange", old)
        file.write_bytes(b"New revision")
        new = stage(self.store, self.source)
        after = inspect_snapshot(self.store, "flange", new)
        self.assertNotEqual(old, new)
        self.assertIn("New revision", after["text"])
        file.unlink()
        await self.read(old, before["text"], limit=4096)
        enable(self.store, "flange", new)
        await self.read(old)
        await self.read(new, after["text"], limit=4096)
        rollback(self.store, "flange")
        await self.read(new)
        await self.read(old, before["text"], limit=4096)
        disable(self.store, "flange")
        await self.read(old)

    async def test_external_markdown_hot_switch(self):
        entry = self.source / "SKILL.md"
        first = "---\nname: flange\ndescription: Check shape\n---\n法兰"
        entry.write_bytes(first.encode())
        old = stage(self.store, entry)
        await self.listing()
        enable(self.store, "flange", old)
        await self.listing("0.0.0", old)
        await self.read(old, first)
        second = first.replace("name: flange", "name: flange\nversion: 1.2.3") + " revision"
        entry.write_bytes(second.encode())
        new = stage(self.store, entry)
        await self.read(old, first)
        enable(self.store, "flange", new)
        await self.listing("1.2.3", new)
        await self.read(old)
        await self.read(new, second)
        rollback(self.store, "flange")
        await self.read(new)
        await self.read(old, first)
        disable(self.store, "flange")
        await self.listing()
        await self.read(old)
        remove(self.store, "flange")
        await self.listing()

    async def test_live_upgrade_rollback_disable_and_remove(self):
        await self.listing()
        first = "# 法兰\nFirst reviewed revision."
        second = "# Flange\nSecond reviewed revision."
        old = self.candidate("1.0.0", first)
        await self.listing()
        await self.read(old)
        enable(self.store, "flange", old)
        await self.listing("1.0.0", old)
        await self.read(old, first)
        with self.assertRaises(ValueError):
            remove(self.store, "flange")

        new = self.candidate("2.0.0", second)
        self.assertNotEqual(old, new)
        await self.listing("1.0.0", old)
        await self.read(old, first)
        await self.read(new)
        enable(self.store, "flange", new)
        await self.listing("2.0.0", new)
        await self.read(old)
        await self.read(new, second)

        rollback(self.store, "flange")
        await self.listing("1.0.0", old)
        await self.read(new)
        await self.read(old, first)
        disable(self.store, "flange")
        await self.listing()
        await self.read(old)
        enable(self.store, "flange", old)
        await self.read(old, first)
        disable(self.store, "flange")
        remove(self.store, "flange")
        await self.listing()
        for digest in (old, new):
            await self.read(digest)
            with self.assertRaises(ValueError):
                enable(self.store, "flange", digest)

    async def test_source_changes_cannot_replace_reviewed_snapshot(self):
        text = "Approved revision with a second page."
        digest = self.candidate("1.0.0", text)
        (self.source / "SKILL.md").write_bytes(b"Unreviewed replacement")
        (self.source / "skill.json").write_bytes(b"{}")
        reviewed = inspect_snapshot(self.store, "flange", digest)
        self.assertEqual(reviewed["text"], text)
        self.assertEqual(reviewed["meta"]["version"], "1.0.0")
        self.assertEqual(reviewed["digest"], digest)
        self.assertIs(reviewed["untrusted"], True)
        enable(self.store, "flange", digest)
        await self.listing("1.0.0", digest)
        cursor = await self.read(digest, text[:8], limit=8)
        self.assertEqual(cursor, 8)
        for filename in ("SKILL.md", "skill.json"):
            (self.source / filename).unlink()
        await self.read(digest, text[8:], offset=cursor)
        await self.read(digest, text)


if __name__ == "__main__":
    unittest.main()
