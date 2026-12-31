"""Run with python -I -S -B test_catalog.py. All entries are temporary fixtures."""

import json
from pathlib import Path
import runpy
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


SCRIPT = Path(__file__).with_name("catalog.py")
load = runpy.run_path(str(SCRIPT))["load"]
LINK = "https://github.com/example/adapter/commit/" + "a" * 40


def sample(**overrides):
    return dict({
        "id": "example", "kind": "adapter", "source": LINK,
        "license": "Apache-2.0", "builds": ["1872.1500.0.0"],
        "permissions": ["read-nx"], "credit": None,
        "review": {"status": "accepted", "issue": 1, "date": "2026-12-31"},
    }, **overrides)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.root / "catalog.json"

    def entries(self, *rows):
        self.file.write_text(json.dumps({"schema": 1, "entries": rows}), "utf8")
        return load(self.file)

    def test_current_catalog_valid(self):
        self.assertIsInstance(load(), list)
        self.assertEqual(self.entries(), [])

    def test_reviewed(self):
        for credit in (None, "匿名", "中文昵称", "user-name"):
            row = sample(credit=credit)
            self.assertEqual(self.entries(row), [row])
        self.entries(sample(kind="knowledge", builds=[], permissions=[]))

    def test_invalid_sources(self):
        for link in (LINK[:-1], LINK + "?q", LINK + "#readme", LINK.replace("https", "http"),
                     LINK.replace("github.com", "github.com.example.org"),
                     LINK.replace("github.com", "github.com@localhost"),
                     LINK.replace("adapter", "NX-Agent-Kit"),
                     LINK.replace("example/adapter", "WZSGDB-GTH/nx-agent-kit"),
                     LINK.replace("adapter", "adapter.git"), LINK.replace("adapter", ".."),
                     LINK.replace("commit", "tree"), LINK.split("commit")[0] + "tree/main"):
            with self.subTest(link=link), self.assertRaises(ValueError):
                self.entries(sample(source=link))

    def test_duplicates(self):
        for other in (sample(source=LINK[:-1] + "b"), sample(id="second"),
                      sample(id="second", source=LINK.replace("example", "EXAMPLE"))):
            with self.assertRaises(ValueError):
                self.entries(sample(), other)

    def test_invalid_metadata(self):
        for changes in (dict(review=None), dict(review=dict(sample()["review"], status="pending")),
                        dict(review=dict(sample()["review"], issue=True)),
                        dict(review=dict(sample()["review"], date="2026-02-30")),
                        dict(permissions=["execute"]), dict(permissions=["read-nx", "read-nx"]),
                        dict(credit="https://example.org"), dict(license="https://example.org"),
                        dict(builds=[]), dict(builds=["1872"]), dict(builds=[1]),
                        dict(kind="run"), dict(id="../other"), dict(command="run")):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.entries(sample(**changes))
        item = sample()
        del item["review"]
        with self.assertRaises(ValueError):
            self.entries(item)

    def test_invalid_json(self):
        for raw in (b'{"schema":true,"entries":[]}', b'{"schema":1,"entries":[],"entries":[]}',
                    b'{"schema":1,"entries":[],"extra":1}', b"\xff", b" " * 1048577):
            self.file.write_bytes(raw)
            with self.assertRaises(ValueError):
                load(self.file)

    def test_standalone_cli(self):
        script = self.root / "catalog.py"
        script.write_bytes(SCRIPT.read_bytes())
        def run(*args):
            return subprocess.run([sys.executable, "-I", "-S", "-B", str(script), *args],
                                  capture_output=True, timeout=10)
        self.entries(sample())
        self.assertEqual(json.loads(run("--kind", "adapter", "--build", "1872.1500.0.0").stdout)
                         ["entries"], [sample()])
        self.assertEqual(json.loads(run("--kind", "mcp").stdout)["entries"], [])
        self.assertEqual(json.loads(run("--build", "2612.1700.0.0").stdout)["entries"], [])
        self.assertEqual(run("--build", "1872").returncode, 2)
        self.file.write_text("{}", "utf8")
        self.assertEqual(run("--kind", "skill").returncode, 2)


if __name__ == "__main__":
    unittest.main()
