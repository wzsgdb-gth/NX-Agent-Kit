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


class ArrayPlate(TestCase):
    base = dict(l=100, w=60, h=20, rows=2, cols=2, pitch_x=76, pitch_y=36, hole_d=8, chamfer=1)

    def recipe(self, **updates):
        return s.recipe(dict(shape="array_plate", params=dict(self.base, **updates)))

    def test_centered_volume(self):
        for r in (0, 5):
            job, cuts, expected = self.recipe(corner_r=r)
            self.assertEqual(cuts, [])
            self.assertEqual(job["circles"], [[dict(x=x, y=y), 8] for x in (12, 88) for y in (12, 48)])
            self.assertAlmostEqual(expected, 120000 - 4*math.pi*(16*20+4+1/3) - (4-math.pi)*r*r*20)
        self.assertEqual(self.recipe(), self.recipe(corner_r=0))

    def test_single_axis_and_max_count(self):
        column, _, _ = self.recipe(cols=1, pitch_x=0)
        self.assertEqual(column["circles"], [[dict(x=50, y=y), 8] for y in (12, 48)])
        grid, _, _ = self.recipe(rows=4, cols=8, pitch_x=12, pitch_y=12)
        self.assertEqual(len(grid["circles"]), 32)

    def test_invalid(self):
        for params in (dict(rows=True), dict(cols=2.), dict(cols=1), dict(rows=0),
                       dict(rows=1, cols=1, pitch_x=0, pitch_y=0), dict(cols=17),
                       dict(pitch_x=10), dict(pitch_y=48), dict(chamfer=0), dict(chamfer=11),
                       dict(chamfer=True), dict(h=1), dict(hole_d=float("nan")),
                       dict(corner_r=float("inf")), dict(corner_r=30), dict(corner_r=True),
                       dict(corner_r=25, pitch_x=86, pitch_y=46), dict(filename="out.prt")):
            with self.subTest(params=params), self.assertRaises(ValueError):
                self.recipe(**params)

    def test_unique_corner_edges(self):
        edges = [dict(kind="line", id=k, bounds_mm=[x,y,0,x,y,20])
                 for k, (x,y) in enumerate([(0,0), (100,0), (0,60), (100,60)])]
        self.assertEqual(s._corners(dict(edges=edges), self.base), [0,2,1,3])
        for invalid in (edges[:-1], edges + [edges[0]], [dict(e, kind="circle") for e in edges]):
            with self.assertRaises(ValueError):
                s._corners(dict(edges=invalid), self.base)

    def test_chamfer_and_blend_in_order(self):
        nx, session = Mock(), Mock()
        session.Parts.Work.Bodies = [Mock()]
        p = dict(self.base, corner_r=5)
        job, _, volume = self.recipe(**p)
        rims = [dict(edge_id=i, max_equal_setback_mm=4) for i in range(4)]
        corners = [dict(kind="line", id=k, bounds_mm=[x,y,0,x,y,20])
                   for k, (x,y) in enumerate([(0,0), (0,60), (100,0), (100,60)])]
        entries = [dict(kind="conical_entry", face_ids=[i], entry_side="top", diameter_mm=8,
                        mouth_diameter_mm=10, depth_mm=1, included_angle_deg=90) for i in range(4)]
        faces = [dict(kind="cylinder", internal=True, id=i,
                      bounds_mm=[c["x"]-4,c["y"]-4,0,c["x"]+4,c["y"]+4,19])
                 for i, (c, _) in enumerate(job["circles"])]
        faces += [dict(kind="cone", id=i, bounds_mm=[]) for i in range(4,8)]
        faces += [dict(kind="cylinder", internal=False, radius_mm=5, id=i,
                       bounds_mm=[]) for i in range(8,12)]

        def extract(nx, uf, body, edge_map=None):
            if edge_map is not None:
                edge_map.update({i: i for i in range(4)})
            return dict(faces=faces, edges=corners)

        with (
            patch("p9.topology_journal.extract", side_effect=extract),
            patch("p9.edge_analysis.analyze_rims", return_value=rims),
            patch("p9.bore.classify_bores", return_value=entries),
            patch.object(s.ops, "finish_edges") as finish,
            patch.object(s.ops, "measure", return_value=dict(volume_mm3=volume)),
        ):
            s._finish_array(nx, session, job, p, volume)
            self.assertEqual([call.args[-2:] for call in finish.call_args_list],
                             [("chamfer", 1), ("blend", 5)])
            with self.assertRaises(ValueError):
                s._finish_array(nx, session, job, p, volume+1)
            entries[0]["mouth_diameter_mm"] = 11
            with self.assertRaises(ValueError):
                s._finish_array(nx, session, job, p, volume)
            rims[0]["max_equal_setback_mm"] = 1
            finish.reset_mock()
            with self.assertRaises(ValueError):
                s._finish_array(nx, session, job, p, volume)
            finish.assert_not_called()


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

    def test_measured_block_rejects_downgrade_and_changed_evidence(self):
        box = dict(l=20., w=12., h=5.)
        volume = 1200.0000000000002
        bounds = [0., 0., 0., 20., 12., 5.]
        self.path.write_text(json.dumps(box))
        (self.folder / "block.prt").write_bytes(b"fixture")
        sha = bg.artifact(self.folder, "block.prt")
        saved = self.folder / "saved.json"
        reopened = self.folder / "reopened.json"
        receipt = dict(request=box, volume_mm3=volume)
        row = dict(bounds_mm=bounds, area_mm2=800., volume_mm3=volume, face_count=6, edge_count=12)
        proof = dict(block=row, sha256=sha, request_digest=s.digest(box))
        saved.write_text(json.dumps(receipt))
        reopened.write_text(json.dumps(proof))
        status = dict(shape="box", dimensions_mm=box, artifact_sha256=sha, channel="python",
                      reopened=True, reopened_mm3=volume, volume_mm3=volume, expected_mm3=1200.,
                      bounds_mm=bounds)
        bg.write(self.folder, "completed", **status)
        result = bg.status(self.key, True)
        self.assertIs(result["reopened"], True)
        self.assertAlmostEqual(result["reopened_mm3"], 1200.)
        for key in ("channel", "artifact_sha256", "bounds_mm", "expected_mm3",
                    "volume_mm3", "reopened", "reopened_mm3"):
            changed = dict(status)
            del changed[key]
            bg.write(self.folder, "completed", **changed)
            with self.subTest(removed=key), self.assertRaises(ValueError):
                bg.status(self.key, True)
        for update in (dict(channel="csharp"), dict(channel="other"), dict(reopened=1),
                       dict(bounds_mm=[False] + bounds[1:]), dict(volume_mm3=1199)):
            bg.write(self.folder, "completed", **dict(status, **update))
            with self.subTest(update=update), self.assertRaises(ValueError):
                bg.status(self.key, True)
        bg.write(self.folder, "completed", **status)
        for change in (dict(sha256="0"*64), dict(request_digest="0"*64), dict(block=None),
                       dict(block=dict(row, face_count=6.0)), dict(block=dict(row, edge_count=11)),
                       dict(block=dict(row, area_mm2=900)), dict(block=dict(row, volume_mm3=1199)),
                       dict(block=dict(row, bounds_mm=[0, 0, 0, 12, 20, 5]))):
            reopened.write_text(json.dumps(dict(proof, **change)))
            with self.subTest(change=change), self.assertRaises(ValueError):
                bg.status(self.key, True)
        reopened.write_text(json.dumps(proof))
        self.path.write_text(json.dumps(dict(box, h=9)))
        with self.assertRaises(ValueError):
            bg.status(self.key, True)
        self.path.write_text(json.dumps(box))
        saved.write_text(json.dumps(dict(request=box)))
        with self.assertRaises(ValueError):
            bg.status(self.key, True)
        saved.write_text(json.dumps(receipt))
        reopened.unlink()
        with self.assertRaises(ValueError):
            bg.status(self.key, True)
        # Even after deleting both status fields and the reopen file, the
        # measured receipt must prevent a fallback to pre-07.76 behavior.
        bg.write(self.folder, "completed", shape="box", dimensions_mm=box, artifact_sha256=sha)
        with self.assertRaises(ValueError):
            bg.status(self.key, True)
        saved.write_text(json.dumps(dict(receipt, channel="csharp", reopened=True)))
        with self.assertRaises(ValueError):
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


class CompoundFailures(TestCase):
    def test_ledger_failure_never_starts_worker(self):
        with TemporaryDirectory() as base:
            folder = Path(base).resolve()
            exe = folder / "NXBIN/run_journal.exe"
            exe.parent.mkdir()
            exe.write_bytes(b"stub")
            calls = {}
            menu = Mock()
            menu.tool.return_value = lambda fn: calls.update({fn.__name__: fn})
            save = Mock(side_effect=ValueError("not committed"))
            bg.register(menu, folder, before_launch=save)
            with patch.object(bg, "_home", folder), patch.object(bg, "runner", return_value=exe), \
                    patch.object(bg.sys, "platform", "win32"), patch.object(bg.subprocess, "Popen") as spawn:
                with self.assertRaises(ValueError):
                    calls["nx_background_submit"]()
                spawn.assert_not_called()
                key, digest = save.call_args.args
                self.assertEqual(bg.status(key)["stage"], "launch")
                self.assertEqual(digest, s.digest(s.read_json(bg.folder(key) / "request.json")))

    def test_failed_step_is_advisory_only(self):
        with TemporaryDirectory() as base, patch.object(bg, "_home", Path(base).resolve()):
            key = "a" * 32
            path = bg.folder(key)
            path.mkdir(parents=True)
            bg.write(path, "failed", stage="runner")
            diagnostic = path / "geometry_failure.json"
            diagnostic.write_text('{"step":3,"error":"private"}')
            self.assertEqual(bg.status(key), dict(task_id=key, state="failed", stage="runner",
                                                  failed_operation=3, retry_allowed=False))
            for raw in ('{"step":true}', '{"step":-1}', '{'):
                diagnostic.write_text(raw)
                self.assertNotIn("failed_operation", bg.status(key))
