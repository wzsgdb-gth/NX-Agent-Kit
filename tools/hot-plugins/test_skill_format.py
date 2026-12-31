"""Offline acceptance tests for the read-only skill envelope."""
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import skill_format as skill


class Candidate(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.folder = self.root / "candidate"
        self.folder.mkdir()
        self.meta = dict(name="flange-2", version="1.20.3", source="local", holder="示例",
                         license="MIT", changes="none", capabilities=["read_text"], dependencies=[])
        self.body = "# 示例\n\nRead only.\n".encode()
        self.manifest = self.folder / "skill.json"
        self.text = self.folder / "SKILL.md"
        self.manifest.write_bytes(json.dumps(self.meta).encode())
        self.text.write_bytes(self.body)

    def reject(self):
        with self.assertRaises(ValueError):
            skill.read_candidate(self.folder)

    def test_binding(self):
        meta, body, digest = skill.read_candidate(self.folder)
        self.assertEqual((meta, body), (self.meta, self.body))
        self.assertRegex(digest, r"^[a-f0-9]{64}$")
        self.manifest.write_bytes(json.dumps(meta, ensure_ascii=False, sort_keys=True).encode())
        self.assertEqual(skill.read_candidate(self.folder)[2], digest)
        self.assertNotEqual(skill.fingerprint(meta, body+b"\n"), digest)
        for key in ("license", "holder", "changes", "source", "name", "version"):
            self.assertNotEqual(skill.fingerprint(dict(meta, **{key: meta[key]+"1"}), body), digest)

    def test_schema(self):
        for invalid in ({"name": "A"}, {"name": "0a"}, {"name": "a_b"}, {"name": "x"*49},
                        {"version": "1.0"}, {"version": "1.2.3-beta"}, {"version": "１.2.3"},
                        {"changes": "  "}, {"source": "a\nb"}, {"holder": 1}, {"license": "x"*257},
                        {"dependencies": ["lib"]}, {"dependencies": {}}, {"capabilities": "read_text"},
                        {"capabilities": ["read_text", "write"]}, {"main": "code.py"}):
            with self.subTest(invalid=invalid):
                meta = dict(self.meta, **invalid)
                with self.assertRaises(ValueError):
                    skill.fingerprint(meta, self.body)
                self.manifest.write_bytes(json.dumps(meta).encode())
                self.reject()
        for key in self.meta:
            meta = self.meta.copy()
            del meta[key]
            with self.assertRaises(ValueError):
                skill.fingerprint(meta, self.body)

    def test_single_markdown(self):
        header = b"---\nname: flange\ndescription: Read a flange\n"
        self.text.write_bytes(header + b"version: 2.3.0\n---\nReview")
        meta, body, digest = skill.read_candidate(self.text)
        self.assertEqual((meta["name"], meta["version"]), ("flange", "2.3.0"))
        self.assertEqual(meta["license"], "unspecified")
        self.assertEqual(body, self.text.read_bytes())
        self.assertEqual(digest, skill.fingerprint(meta, body))
        for value in (b"no header", header + b"---\n  ", header + b"name: other\n---\nReview",
                      header + b"version: 1.a\n---\nReview", header + b"---\n" + b"a"*65536,
                      b"---\nname: bad--name\ndescription: ok\n---\nReview",
                      b"---\nname: good\ndescription: !!tag\n---\nReview",
                      b"---\nname: good\ndescription: ''\n---\nReview"):
            with self.subTest(value=value[:90]), self.assertRaises(ValueError):
                self.text.write_bytes(value)
                skill.read_candidate(self.text)
        self.text.write_bytes(body)
        os.link(self.text, self.root / "alias")
        with self.assertRaises(ValueError):
            skill.read_candidate(self.text)

    def test_manifest_bytes(self):
        raw = self.manifest.read_bytes()
        self.manifest.write_bytes(raw.ljust(4096))
        skill.read_candidate(self.folder)
        for data in (b"", b"\xff", b"[]", b'{"name":"other",'+raw[1:], raw.ljust(4097)):
            self.manifest.write_bytes(data)
            self.reject()

    def test_text_bytes(self):
        self.text.write_bytes(b"x"*65536)
        skill.read_candidate(self.folder)
        for body in (b"", b"\xff", b" \r\n", b"x\x00", b"x"*65537, b"\xef\xbb\xbf"):
            self.text.write_bytes(body)
            self.reject()
            with self.assertRaises(ValueError):
                skill.fingerprint(self.meta, body)

    def test_directory(self):
        for path in (Path("candidate"), self.root / ".." / self.root.name / "candidate",
                     self.root / "missing", self.manifest):
            with self.assertRaises(ValueError):
                skill.read_candidate(path)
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
                skill.read_candidate(alias)

    def test_changed_during_read(self):
        original = skill._read
        def change(path, *args):
            result = original(path, *args)
            if path == self.text:
                self.text.write_bytes(b"changed")
            return result
        with patch.object(skill, "_read", change):
            self.reject()


if __name__ == "__main__":
    unittest.main()
