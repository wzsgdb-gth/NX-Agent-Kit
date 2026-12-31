"""Source identity, edit scope, second process and failure behavior."""
import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import subprocess

import background as bg
import edit703


class EditCopy(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(bg, "job_home", return_value=self.home))
        self.key = "a"*32
        directory = bg.folder(self.key)
        directory.mkdir(parents=True)
        self.source = directory / "model.prt"
        self.source.write_bytes(b"master")
        self.sha = bg.artifact(directory, "model.prt")
        self.base = {"length":80, "width":50, "height":12}
        self.p = dict(kind="native_sketch", base=self.base, changes={"width":56},
                      source_task_id=self.key, source_sha256=self.sha)
        request = dict(shape="native_sketch", params=self.base)
        (directory / "saved.json").write_text(json.dumps(dict(request=request, volume_mm3=48000)))
        bg.write(directory, "completed", shape=request["shape"], dimensions_mm=self.base,
                 artifact_sha256=self.sha, volume_mm3=48000)
        self.out = bg.folder("b"*32)
        self.out.mkdir()
        self.enterContext(patch.object(bg, "runner_binding", return_value="pinned"))

    def test_compatible_and_preserves_template(self):
        ast.parse(Path(edit703.__file__).read_text("utf8"), feature_version=(3, 7))
        job, cuts, volume = bg.shapes.recipe(dict(shape="native_edit", params=self.p))
        self.assertEqual((job["op"], cuts, volume), ("native_edit", [], 53760))
        self.assertEqual(bg._edit_source(self.p), self.source)
        self.assertEqual(self.base["width"], 50)

    def test_reject_forged_requests(self):
        for override in (dict(kind="native_edit"), dict(source_task_id="../bad"),
                         dict(source_sha256="d"*64), dict(path="not-allowed"),
                         dict(base=dict(self.base, height=11)),
                         *[dict(changes=d) for d in ({}, {"width":50}, {"width":"1+2"},
                                 {"height":False}, {"height":-1}, {"mid":4})]):
            with self.subTest(override=override), self.assertRaises(ValueError):
                bg._edit_source(dict(self.p, **override))
        self.source.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            bg._edit_source(self.p)

    def _run(self, action):
        with patch.object(bg.subprocess, "run", side_effect=action):
            bg._edit_worker(self.out, "exe", "job", {}, "pinned", self.p)

    def test_verify_is_required(self):
        seen = []
        def action(cmd, **kwargs):
            phase = kwargs["env"]["NXAK_EDIT_PHASE"]
            seen.append(phase)
            copy = self.out / "editing.prt"
            self.assertFalse(self.source.samefile(copy))
            self.assertFalse((self.out / "model.prt").exists())
            if phase == "edit":
                copy.write_bytes(b"edited")
            else:
                self.assertEqual(copy.read_bytes(), b"edited")
        self._run(action)
        self.assertEqual(seen, ["edit", "verify"])
        self.assertEqual(self.source.read_bytes(), b"master")
        self.assertEqual((self.out / "model.prt").read_bytes(), b"edited")

    def test_interrupted_verification_no_model(self):
        def action(cmd, **kwargs):
            if kwargs["env"]["NXAK_EDIT_PHASE"] == "edit":
                (self.out / "editing.prt").write_bytes(b"edited")
            else:
                raise subprocess.TimeoutExpired("NX", 290)
        with self.assertRaises(subprocess.TimeoutExpired):
            self._run(action)
        self.assertFalse((self.out / "model.prt").exists())
        self.assertEqual(self.source.read_bytes(), b"master")

    def test_verify_must_not_write(self):
        def action(cmd, **kwargs):
            (self.out / "editing.prt").write_bytes(kwargs["env"]["NXAK_EDIT_PHASE"].encode())
        with self.assertRaises(ValueError):
            self._run(action)
        self.assertFalse((self.out / "model.prt").exists())
