"""Exercise the stamped bridge recipe with fake compiler output and process selection."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import readonly_ready as ready


class ReadOnlyReady(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = base / "NX 1872"
        self.store = base / "bridges"
        self.store.mkdir()
        self.files = []
        for name in ("NXBIN/ugraf.exe", "system/csc.exe", "managed/NXOpen.dll",
                     "managed/NXOpen.Utilities.dll", "sources/Bridge.cs", "sources/NxPlugin.cs"):
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(name.encode())
            self.files.append(path)
        self.row = dict(root=str(self.root), version="1872.1500", fingerprint="a"*64, runner_present=True)
        bridge = ready.bridge
        self.enterContext(patch.object(bridge.compiler, "inputs", return_value=self.files))
        self.scan = self.enterContext(patch.object(bridge.local.compat_inventory, "scan", return_value=[self.row]))
        self.select = self.enterContext(patch.object(bridge.target, "select", return_value=None))
        self.enterContext(patch.object(bridge.session, "discover", side_effect=AssertionError("no grants")))
        self.enterContext(patch.object(bridge.lifecycle, "check", side_effect=AssertionError("no bridge")))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline only")))
        self.compiler = self.enterContext(patch("subprocess.run", side_effect=self.compile))
        self.key = ready.identity(self.row)

    def compile(self, args, **options):
        self.assertEqual(args[0], str(self.files[1]))
        self.assertIn("/define:NXAK_STAMP", args)
        dll, = [Path(a[5:]) for a in args if a.startswith("/out:")]
        self.assertEqual(dll.parent, options["cwd"])
        dll.write_bytes(b"fixture")
        return subprocess.CompletedProcess(args, 0)

    def prepare(self):
        return ready.prepare(self.row, self.store, self.key)

    def test_compile_then_reuse_and_pid(self):
        self.select.return_value = dict(pid=42, started="123")
        result = ready.prepare(self.row, self.store, self.key, pid=42)
        self.assertTrue(result["created"])
        self.assertFalse(result["automatic_load"])
        self.assertEqual(result["build_key"], self.key)
        self.assertEqual(result["dll_sha256"], hashlib.sha256(b"fixture").hexdigest())
        dll = Path(result["dll"])
        self.assertEqual(dll.parent.parent, self.store / ("ro-" + self.key))
        self.assertEqual(ready.prepare(self.row, self.store, self.key, pid=42), dict(result, created=False))
        self.compiler.assert_called_once()
        self.assertTrue(all(c.args[1] == 42 for c in self.select.call_args_list))

    def test_fingerprint_changes_even_when_compiler_inputs_identical(self):
        first = self.prepare()
        self.row["fingerprint"] = "b"*64
        self.assertNotEqual(ready.identity(self.row), self.key)
        with self.assertRaises(ValueError):
            self.prepare()
        self.key = ready.identity(self.row)
        self.assertNotEqual(self.prepare()["dll"], first["dll"])
        self.assertEqual(self.compiler.call_count, 2)

    def test_corrupt_candidate_never_replaced(self):
        dll = Path(self.prepare()["dll"])
        for path in (dll, dll.parent / "BuildStamp.cs", dll.parent / "build.json",
                     dll.parent.parent / "candidate.json"):
            original = path.read_bytes()
            path.write_bytes(b"changed")
            with self.subTest(path=path.name), self.assertRaises(ValueError):
                self.prepare()
            self.assertEqual(path.read_bytes(), b"changed")
            path.write_bytes(original)
        (dll.parent / "other.dll").touch()
        with self.assertRaises(ValueError):
            self.prepare()
        self.compiler.assert_called_once()

    def test_stale_marker_and_input(self):
        dll = Path(self.prepare()["dll"])
        marker = dll.parent.parent / "candidate.json"
        old = marker.read_bytes()
        marker.write_text(json.dumps(dict(json.loads(old), build_key="b"*64)))
        with self.assertRaises(ValueError):
            self.prepare()
        marker.write_bytes(old)
        self.files[-1].write_bytes(b"modified source")
        with self.assertRaises(ValueError):
            self.prepare()
        self.compiler.assert_called_once()

    def test_no_partial_rebuild(self):
        folder = self.store / ("ro-" + self.key)
        folder.mkdir()
        with self.assertRaises(ValueError):
            self.prepare()
        self.compiler.assert_not_called()

    def test_invalid_stores_and_keys(self):
        for store in (Path("relative"), self.root, self.root / "NXBIN", self.store / "..",
                      self.store / "missing", Path("//server/share/not-local")):
            with self.subTest(store=store), self.assertRaises(ValueError):
                ready.prepare(self.row, store, self.key)
        for key in (None, "a", "0"*64, "X"*64):
            with self.assertRaises(ValueError):
                ready.prepare(self.row, self.store, key)
        self.compiler.assert_not_called()
        self.assertEqual(list(self.store.iterdir()), [])

    def test_hardlinked_payload(self):
        dll = Path(self.prepare()["dll"])
        os.link(dll, self.store / "alias")
        with self.assertRaises(ValueError):
            self.prepare()
        self.compiler.assert_called_once()

    def test_changed_during_compile(self):
        def update(*args, **kwargs):
            result = self.compile(*args, **kwargs)
            self.files[-1].write_bytes(b"changed")
            return result

        self.compiler.side_effect = update
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertFalse((self.store / ("ro-" + self.key) / "candidate.json").exists())

    def test_session_changed(self):
        self.select.side_effect = [dict(pid=42, started="1"), dict(pid=42, started="2")]
        with self.assertRaises(ValueError):
            self.prepare()


class ManagedLayouts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.dict(os.environ, SystemRoot=str(self.root)))
        self.probe = ready.bridge.compiler
        self.nx = self.root / "NXBIN/ugraf.exe"
        self.ug = self.root / "UGII/ugraf.exe"
        for item in (self.nx, self.ug, self.root / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"):
            item.parent.mkdir(parents=True)
            item.write_bytes(b"test")
        self.names = ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll")

    def add(self, exe, names):
        folder = exe.parent / "managed"
        folder.mkdir(exist_ok=True)
        for name in names:
            (folder / name).write_bytes(name.encode())
        return [folder / name for name in names]

    def test_dual_layout_uses_executable_side(self):
        for exe in (self.nx, self.ug):
            self.add(exe, self.names)
        with self.assertRaises(ValueError):
            self.probe.managed(self.root)
        for exe in (self.nx, self.ug):
            row = dict(root=str(self.root), executable=str(exe))
            expected = [exe.parent / "managed" / name for name in self.names]
            self.assertEqual(self.probe.inputs(row, stamped=True)[2:4], expected[:2])
            self.assertEqual(self.probe.inputs(row, measure=True)[2:5], expected)

    def test_stamped_compiler_binds_selected_layout(self):
        self.add(self.nx, self.names)
        for exe, macro in ((self.nx, "NXAK_NXBIN"), (self.ug, "NXAK_UGII")):
            row = dict(root=str(self.root), executable=str(exe), product_version="1872")
            def compile(args, **kwargs):
                self.assertIn("/define:" + macro, args)
                self.assertEqual(sum(arg.startswith("/define:") for arg in args), 2)
                dll, = [Path(arg[5:]) for arg in args if arg.startswith("/out:")]
                dll.write_bytes(b"fixture")
                return subprocess.CompletedProcess(args, 0)
            with patch.object(self.probe.subprocess, "run", side_effect=compile) as run:
                self.probe.build(row, self.root / "output", stamped=True)
                run.assert_called_once()

    def test_only_other_side_has_assemblies(self):
        refs = self.add(self.nx, self.names)
        self.assertEqual(self.probe.managed(self.root, executable=self.ug, require_uf=True), refs[:2])
        self.assertEqual(self.probe.managed(self.root), refs[:2])

    def test_partial_local_references_never_borrow(self):
        self.add(self.nx, self.names)
        self.add(self.ug, self.names[:1])
        with self.assertRaises(ValueError):
            self.probe.managed(self.root, executable=self.ug)
        self.add(self.ug, self.names[1:2])
        row = dict(root=str(self.root), executable=str(self.ug))
        self.assertEqual(self.probe.inputs(row)[2].parent, self.ug.parent / "managed")
        with self.assertRaises(ValueError):
            self.probe.inputs(row, measure=True)

    def test_reject_foreign_or_nonstandard_executable(self):
        self.add(self.nx, self.names)
        for path in (self.root / "other/NXBIN/ugraf.exe", self.root / "custom/ugraf.exe",
                     self.nx.with_name("other.exe")):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            with self.assertRaises(ValueError):
                self.probe.managed(self.root, executable=path)
        for invalid in ("NXBIN/ugraf.exe", self.root / "NXBIN/../UGII/ugraf.exe", 42):
            with self.assertRaises(ValueError):
                self.probe.managed(self.root, executable=invalid)


if __name__ == "__main__":
    unittest.main()
