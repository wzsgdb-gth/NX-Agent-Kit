import ast
import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import background as bg
from p9 import inspect_job as inspect
from p9 import topology_journal
from serve import create


class InspectJob(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "nx"
        exe = self.root / "NXBIN/run_journal.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.key = "c" * 32
        self.job = bg.folder(self.key)
        self.job.mkdir(parents=True)
        self.original = self.job / "block.prt"
        self.original.write_bytes(b"original")
        self.digest = bg.artifact(self.job, "block.prt")
        self.dimensions = dict(l=40, w=30, h=20)
        (self.job / "saved.json").write_text(json.dumps({"request": self.dimensions}))
        bg.write(self.job, "completed", shape="box", dimensions_mm=self.dimensions,
                 artifact_sha256=self.digest)
        self.snap = dict(schema=1, units="mm", bounds_mm=[0, 0, 0, 40, 30, 20],
                         faces=[dict(id="f1", kind="other", bounds_mm=[0, 0, 0, 40, 30, 20],
                                     edge_ids=[])], edges=[])
        self.data = dict(snapshot=self.snap, volume_mm3=24000)

    def run_copy(self, cmd, **kwargs):
        directory = kwargs["cwd"]
        self.assertEqual(Path(cmd[1]).name, "topology_journal.py")
        self.assertNotEqual(directory, self.job)
        self.assertEqual(kwargs["env"]["NXAK_INSPECT_DIGEST"], self.digest)
        self.assertEqual((directory / "input.prt").read_bytes(), b"original")
        self.assertFalse(os.path.samefile(directory / "input.prt", self.original))
        (directory / "inspection.json").write_text(json.dumps(self.data))

    def test_tool_inspects_only_a_copy(self):
        server = create("background", self.root, None)
        with patch.object(inspect.subprocess, "run", side_effect=self.run_copy):
            result = asyncio.run(server.call_tool("nx_background_inspect", {"task_id": self.key}))[1]
        self.assertEqual(result["scope"], "reopened_copy")
        self.assertEqual(result["volume_mm3"], 24000)
        self.assertNotIn("rims", result)
        self.assertFalse(list(self.job.parent.parent.glob("inspect-*")))
        self.assertEqual(self.original.read_bytes(), b"original")

    def test_unsupported_input_before_launch(self):
        with patch.object(inspect.subprocess, "run") as launch:
            for args in [(8, None), (None, 4), (True, 1), (8, 0), (8, 33),
                         (float("nan"), 4), (8, 4, "left")]:
                with self.assertRaises(ValueError):
                    inspect.inspect_job(self.root, self.key, *args)
            with self.assertRaises(ValueError):
                inspect.inspect_job(self.root, "../model.prt")
            bg.write(self.job, "completed", shape="box", dimensions_mm=self.dimensions)
            with self.assertRaises(ValueError):
                inspect.inspect_job(self.root, self.key)
            launch.assert_not_called()

    def test_source_changed_during_inspection(self):
        def changed(*args, **kwargs):
            self.run_copy(*args, **kwargs)
            self.original.write_bytes(b"modified")

        with patch.object(inspect.subprocess, "run", side_effect=changed):
            with self.assertRaisesRegex(ValueError, "artifact changed"):
                inspect.inspect_job(self.root, self.key)

    def test_missing_or_invalid_output(self):
        with patch.object(inspect.subprocess, "run"):
            with self.assertRaisesRegex(ValueError, "Missing inspection"):
                inspect.inspect_job(self.root, self.key)
        with patch.object(inspect.subprocess, "run", side_effect=self.run_copy):
            self.data["volume_mm3"] = 1
            with self.assertRaisesRegex(ValueError, "volume"):
                inspect.inspect_job(self.root, self.key)
            self.snap["units"] = "inch"
            with self.assertRaisesRegex(ValueError, "millimeter"):
                inspect.inspect_job(self.root, self.key)
        self.assertFalse(list(self.job.parent.parent.glob("inspect-*")))

    def test_nx_journal_compatible(self):
        ast.parse(Path(topology_journal.__file__).read_text(encoding="utf8"),
                  feature_version=(3, 7))

    def test_comparison_uses_coordinates_instead_of_local_ids(self):
        def report(xs):
            return dict(bounds_mm=[0, 0, 0, 100, 60, 20], fingerprint=str(sorted(xs)),
                        volume_mm3=100, rims=[
                            dict(edge_id="e"+str(i), center_mm=[x, 30, 20])
                            for i, x in enumerate(xs)])

        delta = inspect._changes(report([20, 80]), report([80.0001, 25]))
        self.assertTrue(delta["fingerprint_changed"])
        self.assertFalse(delta["bounds_changed"])
        self.assertEqual(delta["unchanged_centers"], 1)
        self.assertEqual(delta["removed_centers_mm"], [[20, 30, 20]])
        self.assertEqual(delta["added_centers_mm"], [[25, 30, 20]])
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            inspect._changes(report([20, 80]), report([19.9992, 20.0008]))

    def test_both_sources_checked_before_and_after(self):
        with patch.object(inspect, "inspect_job") as launch:
            with self.assertRaises(ValueError):
                inspect.compare_holes(self.root, self.key, self.key, 8, 4)
            with self.assertRaises(ValueError):
                inspect.compare_holes(self.root, self.key, "d" * 32, 8, 4)
            launch.assert_not_called()
            original = {"artifact_integrity": "matched", "artifact_sha256": self.digest}
            changed = dict(original, artifact_sha256="different")
            with patch.object(bg, "status", side_effect=[original, original, changed, original]):
                with self.assertRaisesRegex(ValueError, "Input changed"):
                    inspect.compare_holes(self.root, self.key, "d" * 32, 8, 4)

    def test_edge_length_excludes_trimmed_arc_with_full_bounds(self):
        from types import SimpleNamespace as Obj
        nx = Obj(Edge=Obj(EdgeType=Obj(Linear=1, Circular=2)),
                 Face=Obj(FaceType=Obj(Planar=1, Cylindrical=2)))
        edge = Obj(Tag=1, SolidEdgeType=2, GetLength=lambda: 22.0)
        face = Obj(Tag=2, SolidFaceType=1, GetEdges=lambda: [edge])
        body = Obj(Tag=3, GetFaces=lambda: [face], GetEdges=lambda: [edge])
        uf = Obj(ModlGeneral=Obj(AskBoundingBox=lambda tag: [-4, -4, 0, 4, 4, 0]))
        self.assertEqual(topology_journal.extract(nx, uf, body)["edges"][0]["kind"], "other")
        edge.GetLength = lambda: 8 * 3.141592653589793
        self.assertEqual(topology_journal.extract(nx, uf, body)["edges"][0]["kind"], "circle")

    def test_select_reopens_and_refuses_an_old_fingerprint(self):
        from p9.fingerprint import geometry_fingerprint

        server = create("background", self.root, None)
        expected = geometry_fingerprint(self.snap)
        request = dict(task_id=self.key, expected_fingerprint=expected,
                       intent=dict(kind="end_plane", side="top"))
        self.snap["faces"][0].update(kind="plane", bounds_mm=[0, 0, 20, 40, 30, 20])
        from mcp.server.fastmcp.exceptions import ToolError
        with patch.object(inspect.subprocess, "run", side_effect=self.run_copy):
            with self.assertRaisesRegex(ToolError, "fingerprint mismatch"):
                asyncio.run(server.call_tool("nx_background_select", request))

    def test_mixed_fixture_uses_embedded_python_syntax(self):
        from p9 import bore_fixture

        ast.parse(Path(bore_fixture.__file__).read_text(encoding="utf8"),
                  feature_version=(3, 7))
