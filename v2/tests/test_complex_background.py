import asyncio
import json
import math
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import background as bg
import background_batch as batch
import background_journal as bj
import background_shapes as s
from serve import create

RECT = [[0, 2], [10, 2], [10, 4], [0, 4]]
PLATE = {
    "l": 100,
    "w": 60,
    "h": 20,
    "holes": [[12, 12, 8], [88, 12, 8], [88, 48, 8], [12, 48, 8]],
}
REV = {"vertices": RECT, "axis_start": [0, 0], "axis_end": [1, 0], "angle": 360}
ARC = {
    "center": [0, 0],
    "radius": 10,
    "start_deg": 0,
    "end_deg": 90,
    "closure": "sector",
    "distance": 3,
}
EXTRUDE = {"vertices": [[0, 0], [20, 0], [0, 20]], "distance": 10, "holes": [[4, 4, 2]]}
EXAMPLES = [
    {"shape": k, "params": v}
    for k, v in [
        ("plate", PLATE),
        ("revolve", REV),
        ("arc_extrude", ARC),
        ("extrude", EXTRUDE),
    ]
]


class Profiles(TestCase):
    def recipe(self, shape, args):
        return s.recipe({"shape": shape, "params": args})

    def test_four_holes(self):
        job, cuts, expected = self.recipe("plate", PLATE)
        self.assertEqual(len(job["circles"]), 4)
        self.assertEqual(cuts, [])
        self.assertAlmostEqual(expected, 120000 - 1280 * math.pi)

    def test_extrude(self):
        for points in (EXTRUDE["vertices"], EXTRUDE["vertices"][::-1]):
            job, _, volume = self.recipe(
                "extrude", dict(EXTRUDE, vertices=points, offset=5, reverse=True)
            )
            self.assertEqual(job["offset"], 5)
            self.assertIs(job["reverse"], True)
            self.assertAlmostEqual(volume, (200 - math.pi) * 10)

    def test_u_extrusion_only(self):
        path = [[0, 0], [20, 0], [20, 15], [14, 15], [14, 5], [6, 5], [6, 15], [0, 15]]
        for vertices in (path, path[::-1]):
            args = dict(vertices=vertices, holes=[[3, 5, 2]], distance=5)
            volume = self.recipe("extrude", args)[2]
            self.assertAlmostEqual(volume, (220 - math.pi) * 5)
            with self.assertRaises(ValueError):
                self.recipe("revolve", dict(REV, vertices=vertices))
            for hole in ([10, 10, 1], [5, 10, 2], [5, 4, 3]):
                with self.assertRaises(ValueError):
                    self.recipe("extrude", dict(args, holes=[hole]))

    def test_rotary(self):
        job, _, expected = self.recipe("revolve", REV)
        self.assertEqual(job["op"], "revolve")
        self.assertAlmostEqual(expected, 120 * math.pi)
        self.assertAlmostEqual(
            self.recipe("revolve", dict(REV, reverse=True, angle=90))[2], 30 * math.pi
        )

    def test_arc(self):
        self.assertAlmostEqual(self.recipe("arc_extrude", ARC)[2], 75 * math.pi)
        self.assertAlmostEqual(
            self.recipe("arc_extrude", dict(ARC, closure="chord"))[2],
            75 * math.pi - 150,
        )

    def test_bad_profiles(self):
        for shape, params in [
            ("plate", dict(PLATE, holes=[[4, 4, 8]])),
            ("plate", dict(PLATE, holes=[[6, 6, 4], [8, 6, 4]])),
            ("plate", dict(PLATE, holes=[[2, 2, 1]] * 33)),
            ("plate", dict(PLATE, holes=[[2, 2]])),
            ("extrude", dict(EXTRUDE, vertices=[[0, 0], [10, 10], [10, 0], [0, 10]])),
            (
                "extrude",
                dict(EXTRUDE, vertices=[[0, 0], [10, 0], [5, 2], [10, 10], [0, 10]], holes=[[8, 2, 1]]),
            ),
            ("extrude", dict(EXTRUDE, vertices=[[0, 0], [1, 1], [2, 2]])),
            ("extrude", dict(EXTRUDE, reverse=1)),
            ("extrude", dict(EXTRUDE, distance=float("nan"))),
            ("extrude", dict(EXTRUDE, vertices=[[0, 0], [10, 0], [0, 10], [0, 0]])),
            ("revolve", dict(REV, axis_start=[0, 3], axis_end=[1, 3])),
            ("revolve", dict(REV, axis_end=[0, 0])),
            ("revolve", dict(REV, angle=361)),
            ("revolve", dict(REV, holes=[])),
            ("arc_extrude", dict(ARC, end_deg=360)),
            ("arc_extrude", dict(ARC, closure="open")),
            ("arc_extrude", dict(ARC, offset=-1)),
            ("plate", dict(PLATE, script="run")),
            ("plate", dict(PLATE, h=True)),
        ]:
            with (
                self.subTest(shape=shape, params=params),
                self.assertRaises(ValueError),
            ):
                self.recipe(shape, params)

    def test_preview(self):
        home = Path(self.enterContext(TemporaryDirectory()))
        path = home / "plan.json"
        path.write_text(json.dumps(EXAMPLES))
        plan = batch.preview(path)
        self.assertEqual([item["request"] for item in plan["items"]], EXAMPLES)
        self.assertAlmostEqual(plan["items"][1]["expected_mm3"], 120 * math.pi)

    def test_no_save_on_wrong_volume(self):
        nx = Mock()
        session = Mock()
        session.Parts.Work = session.Parts.Display = Mock(
            Tag=42, Bodies=[], PartUnits=nx.BasePart.Units.Millimeters
        )
        with (
            patch.object(s.journal, "solid") as model,
            patch.object(
                s.ops, "inspect", return_value={"bodies": [{"volume_mm3": 10}]}
            ),
            self.assertRaises(ValueError),
        ):
            s.execute(nx, session, EXAMPLES[0])
        model.assert_called_once()
        session.Parts.Work.Save.assert_not_called()

    def test_nonempty_part_rejected(self):
        nx = Mock()
        session = Mock()
        session.Parts.Work = session.Parts.Display = Mock(
            Tag=42, Bodies=[Mock()], PartUnits=nx.BasePart.Units.Millimeters
        )
        with patch.object(s.journal, "solid") as model, self.assertRaises(ValueError):
            s.execute(nx, session, EXAMPLES[0])
        model.assert_not_called()


class ProfileJob(TestCase):
    def test_submit_worker_and_receipt(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        root = home / "NX"
        (root / "NXBIN").mkdir(parents=True)
        (root / "NXBIN/run_journal.exe").touch()
        server = create("background", root, None)
        nx = Mock()
        session = Mock()
        expected = 120000 - 1280 * math.pi

        def create_part(*_):
            part = Mock(Tag=42, Bodies=[], PartUnits=nx.BasePart.Units.Millimeters)
            part.Save.return_value.NumberUnsavedParts = 0
            session.Parts.Work = session.Parts.Display = part
            return part

        session.Parts.Work = None
        session.Parts.NewDisplay.side_effect = create_part

        def build(_nx, part, job):
            self.assertEqual(len(job["circles"]), 4)
            part.Bodies = [Mock(IsSolidBody=True)]

        def runner(cmd, **kwargs):
            with patch.dict(bj.os.environ, kwargs["env"]):
                bj.build(nx, session, kwargs["env"]["NXAK_BLOCK_JOB"])
            (kwargs["cwd"] / "model.prt").write_bytes(b"mock")

        with (
            patch.object(bg, "sys", Mock(platform="win32", executable=sys.executable)),
            patch.object(bg.subprocess, "CREATE_NO_WINDOW", 0, create=True),
            patch.object(bg.subprocess, "Popen") as launch,
        ):
            result = asyncio.run(server.call_tool("nx_background_submit", EXAMPLES[0]))[
                1
            ]
        key = result["task_id"]
        with (
            patch.object(bg.subprocess, "run", side_effect=runner),
            patch.object(bj, "geometry", return_value=s),
            patch.object(s.journal, "solid", side_effect=build),
            patch.object(
                s.ops, "inspect", return_value={"bodies": [{"volume_mm3": expected}]}
            ),
        ):
            bg.worker(root, key, launch.call_args.args[0][-1])
        result = bg.status(key, True)
        self.assertEqual(result["shape"], "plate")
        self.assertAlmostEqual(result["expected_mm3"], expected)
        self.assertAlmostEqual(result["volume_mm3"], expected)
        self.assertEqual(result["dimensions_mm"], PLATE)
        self.assertEqual(batch.wait_for_job(key, EXAMPLES[0]), "completed")
