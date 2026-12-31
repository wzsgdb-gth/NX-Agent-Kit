"""No NX or GUI: journal eligibility, isolation and two-phase publishing."""
import ast
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import part_copy703 as cli
import part_journal703 as journal


class Eligibility(TestCase):
    def test_journal_syntax_and_dimension_rules(self):
        ast.parse(Path(journal.__file__).read_bytes(), feature_version=(3, 7))
        journal.validate({"轮毂厚度": 14, "width": -2}, 300)
        for changes, volume in [
            ({}, 1), ({"x": True}, 1), ({"x": "2"}, 1), ({"p18": 4}, 1),
            ({"x": 3.1234567}, 2), ({"x": float("nan")}, 2), ({"x": 1}, 0),
            ({"x": 5}, True), ({"x": 5}, float("inf")), ({"x=y": 1}, 10)
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                journal.validate(changes, volume)

    def test_excludes_auto_names_locks_and_formulas(self):
        mm = NS(Tag=1)
        base = dict(Name="OuterDiameter", RightHandSide="1.2e+1", NumberValue=12, Type="Number",
                    IsInterpartExpression=False, IsNoEdit=False, IsUserLocked=False, Units=mm,
                    IsNoUpdate=False, IsGeometricExpression=False, IsMeasurementExpression=False,
                    IsRightHandSideLockedFromEdit=False, GetOwningFeature=lambda: None)
        self.assertTrue(journal.editable(NS(**base), mm))
        for change in [dict(RightHandSide="diameter"), dict(RightHandSide="6+6"),
                       dict(Units=NS(Tag=2)), dict(Type="String"), dict(Name="p6"),
                       dict(IsMeasurementExpression=True), dict(IsInterpartExpression=True),
                       dict(IsNoUpdate=True), dict(IsUserLocked=True), dict(IsNoEdit=True),
                       dict(IsRightHandSideLockedFromEdit=True), dict(NumberValue=14),
                       dict(GetOwningFeature=lambda: object())]:
            with self.subTest(change=change):
                self.assertFalse(journal.editable(NS(**dict(base, **change)), mm))

    def test_filter_assembly_and_multiple_bodies(self):
        part = Mock(PartUnits="mm")
        nx = Mock()
        nx.BasePart.Units.Millimeters = "mm"
        session = NS(Parts=NS(Work=part, Display=part))
        path = Path(journal.__file__).resolve()
        part.FullPath = str(path)
        with self.assertRaisesRegex(ValueError, "standalone"):
            journal.measure(nx, session, part, path)

        class Parts(list):
            pass

        session.Parts = Parts([part])
        session.Parts.Work = session.Parts.Display = part
        part.ComponentAssembly.RootComponent = None
        part.GetInterpartParents.return_value = []
        part.Expressions.GetInterpartReferences.return_value = []
        for bodies in ([], [NS(IsSolidBody=False)], [object(), object()]):
            part.Bodies = bodies
            with self.assertRaisesRegex(ValueError, "solid"):
                journal.measure(nx, session, part, path)
        part.GetInterpartParents.return_value = [object()]
        with self.assertRaisesRegex(ValueError, "standalone"):
            journal.measure(nx, session, part, path)


class Copy(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.home / "nx"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/run_journal.exe").touch()
        self.source = self.home / "原零件.prt"
        self.source.write_bytes(b"original")
        self.sha = journal.digest(self.source)
        self.work = self.home / "work"
        self.calls = []
        self.problem = None
        self.enterContext(patch.object(cli.subprocess, "run", side_effect=self.fake))
        self.enterContext(patch.object(cli.nx_process, "environment", return_value={}))

    def fake(self, cmd, **kw):
        env = kw["env"]
        path = Path(env["NXAK_COPY_LAB"]) / "input.prt"
        self.assertEqual(cmd[1], str(cli.HERE / "part_journal703.py"))
        self.assertNotIn(str(self.source), repr(env))
        self.assertFalse(path.samefile(self.source))
        self.assertEqual(journal.digest(path), env["NXAK_COPY_DIGEST"])
        phase = env["NXAK_COPY_PHASE"]
        self.calls.append(phase)
        if phase == "edit":
            path.write_bytes(b"saved")
        if phase == "verify" and self.problem == "failed":
            return NS(returncode=1)
        if phase == "verify" and self.problem == "source":
            self.source.write_bytes(b"external change")
        if phase == "verify" and self.problem == "overwrite":
            (self.work / "model.prt").write_bytes(b"keep")
        value = 12 if phase == "inspect" else 16
        vol = 150 if phase == "verify" and self.problem == "volume" else 300
        report = dict(volume_mm3=vol, bounds_mm=[0, 0, 0, 20, 30, value],
                      fixed_sha256="a"*64, editable_mm={"width": value})
        (kw["cwd"] / "receipt.json").write_text(json.dumps(report), encoding="utf8")
        return NS(returncode=0)

    def edit(self):
        return cli.process(self.root, self.source, self.work, {"width": 16}, self.sha, 300)

    def test_inspect(self):
        result = cli.process(self.root, self.source, self.work)
        self.assertEqual(result["source_sha256"], self.sha)
        self.assertEqual(result["editable_mm"], {"width": 12})
        self.assertEqual(self.calls, ["inspect"])
        self.assertFalse(list(self.work.rglob("*.prt")))
        self.assertEqual(self.source.read_bytes(), b"original")

    def test_successful_publication(self):
        result = self.edit()
        self.assertEqual(self.calls, ["edit", "verify"])
        self.assertEqual(result["artifact_sha256"], journal.digest(self.work / "model.prt"))
        self.assertEqual((self.work / "model.prt").read_bytes(), b"saved")
        self.assertEqual(self.source.read_bytes(), b"original")

    def test_rejected_copies(self):
        for issue in ("failed", "volume", "overwrite", "source"):
            self.problem = issue
            self.work = self.home / issue
            with self.subTest(issue=issue), self.assertRaises((ValueError, RuntimeError, FileExistsError)):
                self.edit()
            if issue == "overwrite":
                self.assertEqual((self.work / "model.prt").read_bytes(), b"keep")
            else:
                self.assertFalse((self.work / "model.prt").exists())
            self.assertFalse((self.work / "result.json").exists())

    def test_denied_before_open(self):
        self.sha = "b"*64
        with self.assertRaisesRegex(ValueError, "digest"):
            self.edit()
        with self.assertRaises(FileExistsError):
            self.edit()
        (self.home / "alias.prt").hardlink_to(self.source)
        with self.assertRaisesRegex(ValueError, "private"):
            cli.process(self.root, self.source, self.home / "other")
        self.assertEqual(self.calls, [])
