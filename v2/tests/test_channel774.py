"""Submission, binding and receipt checks for the NX embedded runtime selector."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import background as bg
from catalog import Catalog
from serve import create


class Channels(TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(bg, "_home", home))
        self.root = home / "NX"
        self.exe = self.root / "NXBIN/run_journal.exe"
        self.exe.parent.mkdir(parents=True)
        self.exe.touch()
        self.dll = self.exe.with_name("python35.dll")
        self.dll.touch()
        refs = self.exe.parent / "managed"
        refs.mkdir()
        for name in ("NXOpen.dll", "NXOpen.Utilities.dll", "NXOpen.UF.dll"):
            (refs / name).touch()
        self.key = "4" * 32
        self.data = dict(l=20, w=12, h=5)
        self.path = bg.folder(self.key)
        self.path.mkdir(parents=True)
        (self.path / "request.json").write_text(json.dumps(self.data))
        self.pin = bg.runner_binding(self.exe)

    def run_job(self, **changes):
        def fake(exe, path, env, digest):
            self.assertEqual(exe, self.exe)
            self.assertEqual(path, self.path)
            self.assertEqual(env["NXAK_REQUEST_DIGEST"], digest)
            (path / ("model.prt" if "shape" in self.data else "block.prt")).write_bytes(b"fixture")
            proof = dict(request=self.data, channel="csharp", reopened=True, volume_mm3=1200)
            proof.update(changes)
            (path / "saved.json").write_text(json.dumps(proof))

        with patch("csharp774.run", side_effect=fake) as cs, patch("subprocess.run") as py:
            bg.worker(self.root, self.key, bg.shapes.digest(self.data), self.pin)
            py.assert_not_called()
            return cs.call_count

    def test_legacy_managed(self):
        runtime = Catalog(self.root, self.root / "index").environment()["box_runtime"]
        self.assertEqual(runtime["channel"], "csharp")
        self.assertFalse(runtime["execution_verified"])
        self.assertEqual(self.run_job(), 1)
        result = bg.status(self.key, True)
        self.assertEqual(result["artifact_integrity"], "matched")
        self.assertTrue(result["reopened"])
        self.assertEqual(result["expected_mm3"], 1200)
        proof = self.path / "saved.json"
        proof.write_text(json.dumps(dict(json.loads(proof.read_text()), reopened=False)))
        with self.assertRaises(ValueError):
            bg.status(self.key, True)

    def test_discovery_and_primitive_choices(self):
        import adapt
        selected = adapt.describe(self.root)["box_runtime"]
        for shape in ("box", "sphere", "cylinder", "cone"):
            self.assertIn(shape, selected["csharp_shapes"])
            self.assertEqual(bg._channel(self.root, shape), "csharp")
        self.dll.rename(self.dll.with_name("python312.dll"))
        for shape in ("box", "sphere", "cylinder", "cone"):
            self.assertEqual(bg._channel(self.root, shape), "python")
            self.assertEqual(bg._channel(self.root, shape, "csharp"), "csharp")

    def test_runner_switch_does_not_retry(self):
        self.dll.rename(self.dll.with_name("python37.dll"))
        self.assertEqual(self.run_job(), 0)
        self.assertEqual(bg.status(self.key)["stage"], "runner")

    def test_legacy_cylinder_receipt(self):
        self.data = dict(shape="cylinder", params=dict(d=6, h=8))
        (self.path / "request.json").write_text(json.dumps(self.data))
        volume = bg.shapes.recipe(self.data)[2]
        self.assertEqual(self.run_job(volume_mm3=volume), 1)
        result = bg.status(self.key, True)
        self.assertTrue(result["relative_path"].endswith("/model.prt"))
        self.assertEqual(result["channel"], "csharp")
        self.assertEqual(result["volume_mm3"], volume)

    def test_bad_volume_no_python_retry(self):
        self.assertEqual(self.run_job(volume_mm3=1234), 1)
        self.assertEqual(bg.status(self.key)["stage"], "receipt")

    def test_failure_no_python_retry(self):
        with patch("csharp774.run", side_effect=RuntimeError), patch("subprocess.run") as py:
            bg.worker(self.root, self.key, bg.shapes.digest(self.data), self.pin)
            py.assert_not_called()
        self.assertEqual(bg.status(self.key)["state"], "failed")

    def test_reject_before_launch(self):
        submit = create("background", self.root, None)._tool_manager.get_tool("nx_background_submit").fn
        with patch("subprocess.Popen") as spawn:
            with self.assertRaisesRegex(ValueError, "unsupported_embedded_python"):
                submit(shape="flange", params=dict(od=80, id=30, h=10, pcd=60, hole_d=8, count=4))
            with self.assertRaises(ValueError):
                submit(shape="tube", params=dict(od=10, id=5, h=10), engine="csharp")
            self.exe.with_name("python37.dll").touch()
            for engine in ("auto", "csharp"):
                with self.assertRaises(ValueError):
                    submit(engine=engine)
            spawn.assert_not_called()
