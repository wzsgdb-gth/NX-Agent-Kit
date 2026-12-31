import ast
import asyncio
import hashlib
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import background as bg
import background_journal as bj
import background_shapes as s
from serve import create

FLANGE = {
    "shape": "flange",
    "params": {"od": 80, "id": 30, "h": 10, "pcd": 60, "hole_d": 8, "count": 4},
}
SHAFT = {
    "shape": "shaft",
    "params": {"segments": [{"d": 20, "l": 10}, {"d": 12, "l": 20}]},
}


class Recipes(TestCase):
    def test_embedded(self):
        for module in (s, bj):
            ast.parse(
                Path(module.__file__).read_text(encoding="utf8"), feature_version=(3, 7)
            )

    def test_volumes(self):
        for request, multiple in [
            (FLANGE, 13110),
            (SHAFT, 1720),
            ({"shape": "sphere", "params": {"d": 6}}, 36),
            ({"shape": "cylinder", "params": {"d": 6, "h": 8}}, 72),
            ({"shape": "tube", "params": {"od": 10, "id": 6, "h": 8}}, 128),
            ({"shape": "cone", "params": {"d1": 6, "d2": 0, "h": 8}}, 24),
        ]:
            with self.subTest(request=request):
                self.assertAlmostEqual(s.recipe(request)[2], multiple * math.pi)
        pulley = {
            "outer_d": 80,
            "bore": 20,
            "grooves": 2,
            "angle": 40,
            "depth": 4,
            "pitch": 12,
            "margin": 3,
        }
        self.assertGreater(s.recipe({"shape": "vpulley", "params": pulley})[2], 0)
        self.assertEqual(s.recipe({"l": 40, "w": 30, "h": 20})[2], 24000)

    def test_invalid_geometry(self):
        for update in (
            {"count": True},
            {"count": 33},
            {"count": 32},
            {"h": float("nan")},
            {"pcd": 72},
            {"pcd": 38},
            {"h": 100000},
            {"id": -1},
            {"output": "x"},
        ):
            with self.subTest(update=update), self.assertRaises(ValueError):
                s.recipe(
                    {"shape": "flange", "params": dict(FLANGE["params"], **update)}
                )
        for shape, params in [
            ("script", {}),
            ("batch", {}),
            ("sphere", {"d": True}),
            ("cylinder", {"d": 6, "h": 8, "dir": [1, 0, 0]}),
            ("shaft", {"segments": [{"d": 20, "l": 10}] * 2}),
        ]:
            with self.subTest(shape=shape), self.assertRaises(ValueError):
                s.recipe({"shape": shape, "params": params})

    def test_flange_remeasures(self):
        reports = [
            {
                "bodies": [
                    {"id": str(i + 1), "volume_mm3": (13750 - i * 160) * math.pi}
                ],
                "snapshot": str(i),
            }
            for i in range(5)
        ]
        with (
            patch.object(s.production, "apply") as make,
            patch.object(s.ops, "inspect", side_effect=reports),
            patch.object(s.ops, "apply") as drill,
        ):
            self.assertAlmostEqual(s.execute(None, None, FLANGE), 13110 * math.pi)
        self.assertEqual(make.call_args.args[-1]["kind"], "tube")
        self.assertEqual(drill.call_count, 4)
        for i, call in enumerate(drill.call_args_list):
            item = call.args[-1]
            self.assertEqual(item["snapshot"], str(i))
            self.assertEqual(item["params"]["target"], str(i + 1))
            self.assertEqual(item["params"]["depth"], 12)

    def test_bad_volume_rejected(self):
        with (
            patch.object(s.production, "apply"),
            patch.object(
                s.ops, "inspect", return_value={"bodies": [{"volume_mm3": 10}]}
            ),
            self.assertRaises(ValueError),
        ):
            s.execute(None, None, SHAFT)


class KeyedPulley(TestCase):
    base = dict(pitch_d=140, bore=42, grooves=7, angle=34,
                hub_d=90, hub_w=150, key_w=12, key_h=4.3)
    holes = dict(light_holes=6, light_r=53, light_d=8)
    params = dict(base, **holes)
    expected = 1766591.20434614 - 6 * math.pi * 16 * 139

    def test_profile(self):
        for params, volume in [(self.base, 1766591.20434614), (self.params, self.expected)]:
            job, cuts, expected = s.recipe(dict(shape="keyed_pulley", params=params))
            self.assertEqual(job, dict(op="production", kind="keyed_pulley", params=params))
            self.assertEqual(cuts, [])
            self.assertAlmostEqual(expected, volume, places=5)

    def test_reject_before_build(self):
        for update in (dict(light_r=53), dict(light_holes=6), dict(origin=[0, 0, 0]),
                       dict(hub_w=138), dict(grooves=True), dict(key_h=80),
                       dict(**self.holes, path="pulley.prt"), dict(light_holes=6, light_r=46, light_d=8)):
            with self.subTest(update=update), self.assertRaises(ValueError):
                s.recipe(dict(shape="keyed_pulley", params=dict(self.base, **update)))
        with self.assertRaises(ValueError):
            s.recipe(dict(shape="vpulley", params=self.params))

    def faces(self):
        return ([(17,)] * 14
                + [(22, [0, y, 0], [0, 1, 0]) for y in (-6, 6)]
                + [(22, [0, 0, 24.3], [0, 0, 1]), (16, [0, 0, 0], [1, 0, 0], None, 21)]
                + [(16, [0, y, z], [1, 0, 0], None, 4)
                   for y, z in ((53, 0), (-53, 0), (26.5, 45.8993), (26.5, -45.8993),
                                (-26.5, 45.8993), (-26.5, -45.8993))])

    def test_reject_malformed_geometry(self):
        faces = self.faces()
        s._check_pulley(faces[:-6], self.base)
        for altered in (faces[1:], faces[:-1], faces[:14] + faces[15:], faces[:-1] + [faces[-2]],
                        faces[:-1] + [(16, faces[-1][1], [0, 0, 1], None, 4)],
                        faces[:-1] + [(16, faces[-1][1], [1, 0, 0], None, 5)]):
            with self.assertRaises(RuntimeError):
                s._check_pulley(altered, self.params)

    def test_execute_checks_faces(self):
        nx, session, body = Mock(), Mock(), Mock()
        faces = self.faces()
        body.GetFaces.return_value = [Mock(Tag=i) for i in range(len(faces))]
        session.Parts.Work.Bodies = [body]
        uf = nx.UF.UFSession.GetUFSession.return_value
        uf.Modeling.AskFaceData.side_effect = faces.__getitem__
        request = dict(shape="keyed_pulley", params=self.params)
        with (patch.object(s.production, "apply") as make,
              patch.object(s.ops, "inspect", return_value={"bodies": [{"volume_mm3": self.expected}]})):
            self.assertEqual(s.execute(nx, session, request), self.expected)
            make.assert_called_once_with(s.ops, nx, session, s.recipe(request)[0])
            self.assertEqual(uf.Modeling.AskFaceData.call_count, len(faces))


class Worker(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "测试 NX"
        runner = self.root / "NXBIN/run_journal.exe"
        runner.parent.mkdir(parents=True)
        runner.touch()
        self.key = "3" * 32
        self.folder = bg.folder(self.key)
        self.folder.mkdir(parents=True)
        self.path = self.folder / "request.json"
        self.path.write_text(json.dumps(SHAFT), encoding="utf8")

    def test_mcp(self):
        server = create("background", self.root, None)
        with (
            patch.object(bg.sys, "platform", "win32"),
            patch.object(bg.subprocess, "CREATE_NO_WINDOW", 0, create=True),
            patch.object(bg.subprocess, "Popen") as launch,
        ):
            for request in (SHAFT, FLANGE, {}):
                reply = asyncio.run(server.call_tool("nx_background_submit", request))[
                    1
                ]
                data = s.read_json(bg.folder(reply["task_id"]) / "request.json")
                self.assertEqual(data, request or {"l": 40, "w": 30, "h": 20})
                self.assertEqual(launch.call_args.args[0][-1], s.digest(data))
            self.assertEqual(launch.call_count, 3)
            for request in (dict(SHAFT, length=100), {"params": {}}, {"height": True}):
                with self.assertRaises(ToolError):
                    asyncio.run(server.call_tool("nx_background_submit", request))
            self.assertEqual(launch.call_count, 3)

    def test_worker_refuses_swapped_runner(self):
        exe = bg.runner(self.root)
        pin = bg.runner_binding(exe)
        alternate = self.root / "UGII/run_journal.exe"
        alternate.parent.mkdir()
        exe.rename(alternate)
        self.assertEqual(bg.runner(self.root), alternate)
        with patch.object(bg.subprocess, "run") as launch:
            bg.worker(self.root, self.key, s.digest(SHAFT), pin)
            launch.assert_not_called()
        self.assertEqual(bg.status(self.key)["stage"], "runner")

    def test_tamper(self):
        with patch.object(bg.subprocess, "run") as launch:
            bg.worker(self.root, self.key, s.digest(FLANGE))
            launch.assert_not_called()
        self.assertEqual(bg.status(self.key)["stage"], "request")

    def test_nested_duplicate(self):
        self.path.write_text('{"params":{"id":1,"id":2}}')
        with self.assertRaises(ValueError):
            s.read_json(self.path)

    def test_receipt_mismatch(self):
        def fake(*_, **kwargs):
            (self.folder / "saved.json").write_text(
                json.dumps({"request": SHAFT, "volume_mm3": 1})
            )
            (self.folder / "model.prt").write_bytes(b"fixture")

        with patch.object(bg.subprocess, "run", side_effect=fake):
            bg.worker(self.root, self.key, s.digest(SHAFT))
        self.assertEqual(
            bg.status(self.key, True),
            {"task_id": self.key, "state": "failed", "stage": "receipt"},
        )

    def test_completed_block_binds_bytes_and_receipt(self):
        box = {"l": 10, "w": 20, "h": 30}
        self.path.write_text(json.dumps(box))
        saved = self.folder / "saved.json"
        saved.write_text(json.dumps({"request": box}))
        model = self.folder / "block.prt"
        model.write_bytes(b"original")
        with patch.object(bg.subprocess, "run"):
            bg.worker(self.root, self.key, s.digest(box))
        self.assertEqual(bg.status(self.key, True)["artifact_integrity"], "matched")
        model.write_bytes(b"modified")
        self.assertEqual(bg.status(self.key)["state"], "completed")
        with self.assertRaisesRegex(ValueError, "artifact changed"):
            bg.status(self.key, True)
        model.write_bytes(b"original")
        saved.write_text(json.dumps({"request": dict(box, l=11)}))
        with self.assertRaisesRegex(ValueError, "receipt changed"):
            bg.status(self.key, True)

    def test_legacy_artifact_is_not_retroactively_verified(self):
        bg.write(self.folder, "completed", dimensions_mm={"l": 10, "w": 20, "h": 30})
        (self.folder / "block.prt").write_bytes(b"fixture")
        result = bg.status(self.key, True)
        self.assertEqual(result["artifact_integrity"], "legacy_unverified")
        self.assertNotIn("artifact_sha256", result)
        self.assertEqual(result["relative_path"], "jobs/" + self.key + "/block.prt")

    def test_worker_and_journal(self):
        nx = Mock()
        session = Mock()
        session.Parts.Work = None
        part = Mock(Tag=15, Bodies=[Mock(IsSolidBody=True)])
        part.Save.return_value.NumberUnsavedParts = 0

        def display(*_):
            session.Parts.Work = part
            session.Parts.Display = part
            return part

        session.Parts.NewDisplay.side_effect = display

        def run(*_, **kwargs):
            with patch.dict(bj.os.environ, kwargs["env"]):
                bj.build(nx, session, self.key)
            (self.folder / "model.prt").write_bytes(b"fixture")

        with (
            patch.object(bj, "geometry", return_value=s),
            patch.object(s, "execute", return_value=1720 * math.pi),
            patch.object(bg.subprocess, "run", side_effect=run),
        ):
            bg.worker(self.root, self.key, s.digest(SHAFT))
        details = bg.status(self.key, True)
        self.assertEqual(details["shape"], "shaft")
        self.assertAlmostEqual(details["volume_mm3"], details["expected_mm3"])
        self.assertEqual(details["relative_path"], "jobs/" + self.key + "/model.prt")
        self.assertEqual(details["artifact_integrity"], "matched")
        self.assertEqual(details["artifact_sha256"], hashlib.sha256(b"fixture").hexdigest())
        part.Save.return_value.Dispose.assert_called_once()
        (self.folder / "model.prt").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "artifact changed"):
            bg.status(self.key, True)
        (self.folder / "model.prt").unlink()
        with self.assertRaises(ValueError):
            bg.status(self.key, True)
