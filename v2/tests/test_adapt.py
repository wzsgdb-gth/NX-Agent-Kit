import ast
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import adapt
import background as bg
import background_journal as bj
import engineering as eng
import solid_ops as ops
import task_journal as tj
from draft_solver import solve
from engineering_tools import submit


class Local(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        patcher = patch.object(Path, "home", return_value=self.home)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.home / "中文目录/Siemens/NX1872"
        self.runner = self.root / "NXBIN/run_journal.exe"
        self.runner.parent.mkdir(parents=True)
        self.runner.touch()
        self.env = {
            "ProgramFiles": str(self.home / "中文目录"),
            "UGII_BASE_DIR": str(self.root),
        }
        self.part = Mock(Tag=42)
        self.session = Mock()
        self.session.Parts.Work = self.session.Parts.Display = self.part
        self.nx = Mock()
        self.part.PartUnits = self.nx.BasePart.Units.Millimeters
        self.part.Bodies = []
        self.key = "a" * 32

    def test_syntax(self):
        for m in (eng, bj):
            ast.parse(
                Path(m.__file__).read_text(encoding="utf8"), feature_version=(3, 7)
            )

    def test_ugii_runner(self):
        alternate = self.root / "UGII/run_journal.exe"
        alternate.parent.mkdir()
        self.runner.rename(alternate)
        self.assertEqual(adapt.discover(env=self.env), [self.root])
        self.assertTrue(adapt.describe(self.root)["runner"])
        self.assertEqual(bg.runner(self.root), alternate)
        self.assertTrue(adapt.config(self.root, background=True))

    def test_discovery(self):
        with (
            patch.dict(os.environ, self.env, clear=True),
            patch.object(adapt, '_registry_roots', return_value=()),
        ):
            self.assertEqual(adapt.discover(), [self.root])
            self.assertEqual(
                adapt.describe(self.root)["directory_version_hint"], "1872"
            )
            other = self.root.parent / "NX2206/NXBIN/ugraf.exe"
            other.parent.mkdir(parents=True)
            other.touch()
            self.assertEqual(adapt.report()["selection"], "ambiguous")
            with self.assertRaises(ValueError):
                adapt.config()
            self.assertEqual(
                set(adapt.config(self.root)["mcpServers"]),
                {"nxak2_runtime", "nxak2_adapt"},
            )

    def test_doc_config(self):
        file = self.root / "NXBIN/Managed/NXOpen.xml"
        file.parent.mkdir()
        file.touch()
        config = adapt.config(self.root, True)["mcpServers"]
        self.assertIn("nxak2_background", config)
        self.assertIn(adapt.identifier(self.root), config["nxak2_api"]["args"][-1])
        self.assertNotIn("nxak2_background", adapt.config(self.root)["mcpServers"])

    def test_live_guard(self):
        with patch.dict(os.environ, self.env):
            caps = eng.capabilities(self.session)
        with patch.object(adapt, "query", return_value={"result": caps}):
            report = adapt.report(self.root, True)
            self.assertTrue(report["session_matches_selection"])
            self.assertEqual(report["verified_actions"], [])
            self.assertIn(
                "nxak2_model",
                adapt.config(self.root, enable=["model"], probe=report)["mcpServers"],
            )
            caps["installation_id"] = "other"
            self.assertFalse(adapt.report(self.root, True)["session_matches_selection"])
            with self.assertRaises(ValueError):
                adapt.config(self.root, enable=["model"], probe=report)

    def test_missing_member(self):
        self.session.Parts.Work = None
        data = eng.capabilities(self.session)
        self.assertIsNone(data["members_present"]["MotionManager"])
        self.assertFalse(data["execution_verified"])

    def test_tree(self):
        leaf = Mock(Tag=2, DisplayName="leaf")
        leaf.GetChildren.return_value = []
        root = Mock(Tag=1, DisplayName="root")
        root.GetChildren.return_value = [leaf]
        self.part.ComponentAssembly.RootComponent = root
        self.assertTrue(eng.tree(self.part, 0)["partial"])
        self.assertEqual(eng.tree(self.part, 1)["components"][1]["parent"], "1")

    def test_motion(self):
        self.part.MotionManager = NS(
            Links=[1], Joints=[], JointDrivers=[], MotionSolutions=[]
        )
        data = eng.read(self.nx, self.session, "nx_motion_preflight")
        self.assertEqual(data["missing"], ["joints", "drivers"])
        self.assertFalse(data["solver_verified"])

    def test_attribute(self):
        self.part.GetUserAttributes.return_value = []
        snap = eng.attributes(self.nx, self.part)["snapshot"]
        self.part.GetStringUserAttribute.return_value = "plate"
        submit("attribute", {"name": "name", "value": "plate"}, snap)
        tj.run(self.nx, self.session, lambda _: True)
        self.part.SetUserAttribute.assert_called_once()

    def test_changed_attribute(self):
        self.part.GetUserAttributes.return_value = []
        snap = eng.attributes(self.nx, self.part)["snapshot"]
        submit("attribute", {"name": "name", "value": "plate"}, snap)
        self.part.GetUserAttributes.return_value = [
            NS(
                Type=self.nx.NXObject.AttributeType.String,
                Title="name",
                StringValue="other",
                Array=False,
            )
        ]
        with self.assertRaises(ValueError):
            tj.run(self.nx, self.session, lambda _: True)
        self.part.SetUserAttribute.assert_not_called()

    def test_datum(self):
        class Datum:
            pass

        self.nx.DatumPlane = Datum
        b = self.part.Features.CreateDatumPlaneBuilder.return_value
        b.Commit.return_value.GetEntities.return_value = [Datum()]
        submit("datum", {"origin": [0, 0, 0], "normal": [0, 0, 2]})
        tj.run(self.nx, self.session, lambda _: True)
        b.Destroy.assert_called_once()
        self.nx.Vector3d.assert_called_with(0, 0, 1)
        with self.assertRaises(ValueError):
            submit("datum", {"origin": [0, 0, 0], "normal": [0, 0, 0]})

    def test_move_and_trim(self):
        class Datum:
            Tag = 11
            Origin = NS(X=0, Y=0, Z=5)
            Normal = NS(X=0, Y=0, Z=1)

        self.part.Datums = [Datum()]
        self.nx.DatumPlane = Datum
        body = Mock(Tag=1, IsSolidBody=True)
        body.GetFaces.return_value = [NS(Tag=2)]
        body.GetEdges.return_value = []
        self.part.Bodies = [body]
        uf = self.nx.UF.UFSession.GetUFSession.return_value
        uf.ModlGeneral.AskBoundingBox.return_value = [0, 0, 0, 10, 10, 10]
        uf.Modeling.AskMassProps3d.return_value = ([6, 1], [])
        snap = ops.inspect(self.nx, self.session, "nx_measure")["snapshot"]
        submit(
            "move",
            {"target": "1", "faces": ["2"], "start": [0, 0, 0], "end": [0, 0, 1]},
            snap,
        )
        with self.assertRaises(RuntimeError):
            tj.run(self.nx, self.session, lambda _: True)
        self.session.UndoToMark.assert_called_once()
        submit("trim", {"target": "1", "tool": "11", "keep": "back"}, snap)
        uf.Modeling.TrimBody.side_effect = lambda *_: setattr(
            uf.Modeling.AskMassProps3d, "return_value", ([4, 0.5], [])
        )
        tj.run(self.nx, self.session, lambda _: True)
        uf.Modeling.TrimBody.assert_called_with(1, 11, 0)

    def test_draft(self):
        v = [{"x": x, "y": y} for x, y in [(0, 0), (40, 0), (40, 30), (0, 30)]]
        item = {
            "lines": [[v[i], v[(i + 1) % 4]] for i in range(4)],
            "circles": [[{"x": 20, "y": 10}, 5]],
            "rules": {
                (i, "vertical_line" if i % 2 else "horizontal_line"): 0.0
                for i in range(4)
            },
        }
        solve(item, (0, "horizontal", 80))
        self.assertEqual(item["lines"][1][1]["x"], 80)
        with self.assertRaises(ValueError):
            solve(item, (2, "horizontal", 40))
        with self.assertRaises(ValueError):
            solve(item, (0, "diameter", 40))
        self.assertEqual(item["circles"][0][1], 5)
        self.assertEqual(item["lines"][1][1]["x"], 80)

    def test_constraint_cannot_flip_loop(self):
        points = [dict(x=x, y=y) for x, y in [(0, 0), (1, 3), (2, 1)]]
        lines = [[p, points[(i + 1) % 3]] for i, p in enumerate(points)]
        item = dict(lines=lines, circles=[])
        for rule in ((0, "horizontal_line", 0), (False, "horizontal", 1)):
            with self.assertRaises(ValueError):
                solve(item, rule)
            self.assertEqual(item, dict(lines=lines, circles=[]))

    def test_worker(self):
        path = bg.folder(self.key)
        path.mkdir(parents=True)
        data = {"l": 10, "w": 20, "h": 30}
        (path / "request.json").write_text(json.dumps(data))
        self.session.Parts.Work = self.session.Parts.Display = None
        block = self.part

        def display(filename, units):
            self.assertEqual(units, self.nx.Part.Units.Millimeters)
            self.session.Parts.Work = self.session.Parts.Display = block
            return block

        self.session.Parts.NewDisplay.side_effect = display
        block.Bodies = [NS(IsSolidBody=True)]
        block.Save.return_value.NumberUnsavedParts = 0

        def pretend(cmd, **kwargs):
            self.assertEqual(cmd[0], str(self.runner))
            self.assertFalse(kwargs.get("shell", False))
            bj.build(self.nx, self.session, kwargs["env"]["NXAK_BLOCK_JOB"])
            (path / "block.prt").write_bytes(b"fixture")

        with patch.object(bg.subprocess, "run", side_effect=pretend):
            bg.worker(self.root, self.key)
        self.assertEqual(bg.status(self.key, True)["dimensions_mm"], data)
        with self.assertRaises(FileExistsError):
            bg.worker(self.root, self.key)

    def test_worker_timeout(self):
        bg.folder(self.key).mkdir(parents=True)
        with patch.object(
            bg.subprocess, "run", side_effect=subprocess.TimeoutExpired("runner", 600)
        ):
            bg.worker(self.root, self.key)
        self.assertEqual(bg.status(self.key)["state"], "interrupted")
        with self.assertRaises(ValueError):
            bg.folder("../fake")

    def test_cli_no_overwrite(self):
        target = self.home / "local.json"
        args = ["adapt.py", "--root", str(self.root), "--write", str(target)]
        with patch("sys.argv", args), patch("sys.stdout"), patch("sys.stderr"):
            adapt.main()
            self.assertEqual(
                set(json.loads(target.read_text(encoding="utf8"))["mcpServers"]),
                {"nxak2_adapt", "nxak2_runtime"},
            )
            target.write_text("existing", encoding="utf8")
            with self.assertRaises(SystemExit):
                adapt.main()
            self.assertEqual(target.read_text(encoding="utf8"), "existing")

    def test_guide_opt_in(self):
        self.assertNotIn("nxak2_guide", adapt.config(self.root)["mcpServers"])
        config = adapt.config(self.root, guide=True)["mcpServers"]
        self.assertEqual(config["nxak2_guide"]["args"][1:], ["guide", "--root", str(self.root)])
        self.assertNotIn("nxak2_background", config)

    def test_partial_motion(self):
        self.part.MotionManager = NS(Links=[1], Joints=[])
        data = eng.read(self.nx, self.session, "nx_motion_preflight")
        self.assertEqual(data["missing"], ["joints"])
        self.assertEqual(data["unavailable"], ["drivers", "solutions"])
        self.assertIsNone(data["drivers"])
