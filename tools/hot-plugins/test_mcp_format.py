"""Offline acceptance tests for the MCP candidate envelope."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mcp_format as plugin


class Candidate(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder = self.root / "candidate"
        self.folder.mkdir()
        self.meta = dict(name="flange-2", version="1.20.3", source="local", holder="示例",
                         license="MIT", changes="none", capabilities=["stdio_tool"], dependencies=[], tool="volume_2")
        self.body = b"raise RuntimeError(123)\n"
        self.manifest = self.folder / "plugin.json"
        self.text = self.folder / "server.py"
        self.manifest.write_bytes(json.dumps(self.meta).encode())
        self.text.write_bytes(self.body)

    def reject(self):
        with self.assertRaises(ValueError):
            plugin.read_candidate(self.folder)

    def test_multi_tool_manifest(self):
        names = ["other_" + str(i) for i in range(15)]
        digest = plugin.fingerprint(dict(self.meta, additional_tools=names), self.body)
        self.assertNotEqual(digest, plugin.fingerprint(self.meta, self.body))
        for invalid in (names + ["extra"], ["volume_2"], ["other", "other"], ["!"], [False], "x", None):
            with self.assertRaises(ValueError):
                plugin.fingerprint(dict(self.meta, additional_tools=invalid), self.body)

    def test_flat_snapshot(self):
        self.text.write_bytes(b"import local_shape\n")
        meta = dict(self.meta, local_modules=["local_shape"])
        self.manifest.write_bytes(json.dumps(meta).encode())
        self.reject()  # missing file
        helper = self.folder / "local_shape.py"
        code = b"\xef\xbb\xbfimport math\r\nPI = math.pi\r\n"
        helper.write_bytes(code)
        _, body, digest = plugin.read_candidate(self.folder)
        self.assertEqual(plugin.sources(body), {"server.py": self.text.read_bytes(), "local_shape.py": code})
        helper.write_bytes(code + b"\n")
        self.assertNotEqual(plugin.read_candidate(self.folder)[2], digest)
        with self.assertRaises(ValueError):
            plugin.fingerprint(self.meta, body)
        with self.assertRaises(ValueError):
            plugin.fingerprint(meta, self.text.read_bytes())
        self.manifest.write_bytes(json.dumps(self.meta).encode())
        self.reject()  # undeclared file

    def test_flat_module_names(self):
        for names in ([], ["server"], ["json"], ["local_shape"]*2, ["../foo"], ["a.b"],
                      ["a/b"], ["foo.py"], ["nul"], ["aux"], ["sys"], ["and"], ["Mixed"],
                      ["sitecustomize"], ["x"+str(i) for i in range(9)]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                plugin._modules({"local_modules": names})
        for key in ("../foo.py", "json.py", "d/e.py", "lib.so"):
            with self.assertRaises(ValueError):
                plugin.sources(plugin._pack({"server.py": "pass", key: "pass"}))

    def test_flat_helper_recheck(self):
        self.manifest.write_bytes(json.dumps(dict(self.meta, local_modules=["local_shape"])).encode())
        helper = self.folder / "local_shape.py"
        self.text.write_bytes(b"from local_shape import volume")
        for code in (b"import missing", b"from .other import f", b"pass\x00", b"# coding: latin-1\npass",
                     b"if", b"\xff", b"x"*65535):
            helper.write_bytes(code)
            self.reject()
        helper.write_bytes(b"def volume(): return 1")
        self.text.write_bytes(b"import local_shape.other")
        self.reject()
        self.text.write_bytes(b"import local_shape")
        os.link(helper, self.root / "alias")
        self.reject()

    def test_binding(self):
        meta, body, digest = plugin.read_candidate(self.folder)
        self.assertEqual((meta, body), (self.meta, self.body))
        self.assertRegex(digest, r"^[a-f0-9]{64}$")
        self.manifest.write_bytes(json.dumps(meta, ensure_ascii=False, sort_keys=True).encode())
        self.assertEqual(plugin.read_candidate(self.folder)[2], digest)
        self.assertNotEqual(plugin.fingerprint(meta, body+b"\n"), digest)
        for key in ("license", "holder", "changes", "source", "name", "version", "tool"):
            self.assertNotEqual(plugin.fingerprint(dict(meta, **{key: meta[key]+"1"}), body), digest)

    def test_schema(self):
        for invalid in ({"name": "A"}, {"name": "0a"}, {"name": "a_b"}, {"name": "x"*49},
                        {"version": "1.0"}, {"version": "1.2.3-beta"}, {"version": "１.2.3"},
                        {"changes": "  "}, {"source": "a\nb"}, {"holder": 1}, {"license": "x"*257},
                        {"dependencies": ["lib"]}, {"dependencies": {}}, {"capabilities": "read_text"},
                        {"capabilities": ["read_text", "write"]}, {"main": "code.py"},
                        {"tool":"Bad"}, {"tool":"this-tool"}, {"tool":"x"*65}):
            with self.subTest(invalid=invalid):
                meta = dict(self.meta, **invalid)
                with self.assertRaises(ValueError):
                    plugin.fingerprint(meta, self.body)
                self.manifest.write_bytes(json.dumps(meta).encode())
                self.reject()
        for key in self.meta:
            meta = self.meta.copy()
            del meta[key]
            with self.assertRaises(ValueError):
                plugin.fingerprint(meta, self.body)

    def test_manifest_bytes(self):
        raw = self.manifest.read_bytes()
        self.manifest.write_bytes(raw.ljust(4096))
        plugin.read_candidate(self.folder)
        for data in (b"", b"\xff", b"[]", b'{"name":"other",'+raw[1:], raw.ljust(4097)):
            self.manifest.write_bytes(data)
            self.reject()

    def test_text_bytes(self):
        self.text.write_bytes(b"x"*65536)
        plugin.read_candidate(self.folder)
        for body in (b"", b"\xff", b" \r\n", b"x\x00", b"x"*65537, b"\xef\xbb\xbf"):
            self.text.write_bytes(body)
            self.reject()
            with self.assertRaises(ValueError):
                plugin.fingerprint(self.meta, body)

    def test_python_syntax_and_direct_dependencies(self):
        for body in (b"if", b"# empty", b"return 2", b"import thirdparty",
                     b"from .foo import bar", b"from external.pkg import x",
                     b"# coding: latin-1\nx = 1", b"import os, thirdparty"):
            with self.subTest(body=body), self.assertRaises(ValueError):
                plugin.fingerprint(self.meta, body)
        plugin.fingerprint(self.meta, b"# coding: utf-8\nimport math\nfrom json import loads")

    def test_sample(self):
        meta, _, digest = plugin.read_candidate(Path(__file__).resolve().parent / "sample-volume")
        self.assertEqual((meta["name"], meta["tool"]), ("volume", "cylinder_volume"))
        self.assertRegex(digest, "^[a-f0-9]{64}$")

    def test_directory(self):
        for path in (Path("candidate"), self.root / ".." / self.root.name / "candidate",
                     self.root / "missing", self.manifest):
            with self.assertRaises(ValueError):
                plugin.read_candidate(path)
        extra = self.folder / "extra"
        extra.mkdir()
        self.reject()
        extra.rmdir()
        self.text.rename(self.folder / "other.md")
        self.reject()
        (self.folder / "other.md").unlink()
        self.reject()
        self.text.mkdir()
        self.reject()

    def test_hardlink(self):
        os.link(self.text, self.root / "alias")
        self.reject()

    def test_linked_directory(self):
        alias = self.root / "alias"
        try:
            alias.symlink_to(self.folder, target_is_directory=True)
        except OSError as exc:
            if getattr(exc, "winerror", None) != 1314:
                raise
            # Simulate a junction on Windows without symlink creation privileges.
            original = Path.lstat
            def redirected(path):
                info = original(path)
                if path == self.folder:
                    from types import SimpleNamespace
                    return SimpleNamespace(st_file_attributes=0x400)
                return info
            with patch.object(Path, "lstat", redirected):
                self.reject()
        else:
            with self.assertRaises(ValueError):
                plugin.read_candidate(alias)

    def test_changed_during_read(self):
        original = plugin._read
        def change(path, *args):
            result = original(path, *args)
            if path == self.text:
                self.text.write_bytes(b"changed")
            return result
        with patch.object(plugin, "_read", change):
            self.reject()


if __name__ == "__main__":
    unittest.main()
