"""Offline signature probe tests. Never launch NX."""

import ast
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import Mock, patch

import binding_repair as binding
import signature_journal as journal


class SignatureJournal(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.folder / "installation"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        self.enterContext(patch.dict(os.environ, UGII_BASE_DIR=str(self.root)))
        self.output = self.folder / "signatures.json"
        self.calls = []

        def target(feature):
            self.calls.append(feature)

        def ambiguous(*args):
            self.calls.append(args)

        self.part = NS(
            PartUnits="mm",
            Features=NS(
                CreateBlockFeatureBuilder=target,
                CreateExtrudeBuilder=ambiguous,
                CreateMoveFaceBuilder=None,
            ),
            Sketches=NS(CreateNewSketchInPlaceBuilder=target),
            SetUserAttribute=target,
            GetUserAttributes=target,
        )

        def create(path, units):
            self.assertEqual(units, "mm")
            self.assertEqual(Path(path).parent, self.folder)
            self.parts.Work = self.parts.Display = self.part
            return self.part

        self.parts = NS(Work=None, Display=None, NewDisplay=Mock(side_effect=create))
        unit = NS(Units=NS(Millimeters="mm"))
        self.nx = NS(
            Session=NS(GetSession=lambda: NS(Parts=self.parts)),
            Part=unit,
            BasePart=unit,
        )

    def run_probe(self):
        with patch.object(binding, "capture", side_effect=AssertionError):
            journal._run(self.nx, binding, self.folder)
        self.assertEqual(self.calls, [])
        self.assertFalse(list(self.folder.glob("*.prt")))
        return json.loads(self.output.read_bytes())

    def test_all_members_and_validated_evidence(self):
        data = self.run_probe()
        self.assertEqual(data["installation_id"], binding.identity(self.root))
        self.assertEqual(data["embedded_python"], sys.version.split()[0])
        self.assertEqual(set(data["methods"]), set(binding.METHODS))
        self.assertNotIn(str(self.folder), str(data))
        statuses = {
            "Features.CreateExtrudeBuilder": "unsupported",
            "Features.CreateMoveFaceBuilder": "not_callable",
            "Features.CreateDatumPlaneBuilder": "missing",
        }
        for name, row in data["methods"].items():
            if name in statuses:
                self.assertEqual(row, {"status": statuses[name]})
            else:
                self.assertEqual(row["status"], "valid")
                self.assertEqual(row["evidence"]["method"], name)
                self.assertEqual(str(binding.signature(row["evidence"], self.root)), "(feature)")

    def test_unavailable_is_redacted(self):
        with patch.object(journal.inspect, "signature", side_effect=ValueError("secret")):
            data = self.run_probe()
        self.assertNotIn("secret", str(data))
        self.assertEqual(data["methods"]["SetUserAttribute"], {"status": "no_signature"})

    def test_no_existing_part(self):
        for attribute in ("Work", "Display"):
            with patch.object(self.parts, attribute, object()), self.assertRaises(RuntimeError):
                self.run_probe()
        self.parts.NewDisplay.assert_not_called()
        self.assertFalse(self.output.exists())

    def test_no_overwrite(self):
        self.output.write_bytes(b"existing")
        with self.assertRaises(ValueError):
            self.run_probe()
        self.parts.NewDisplay.assert_not_called()
        self.assertEqual(self.output.read_bytes(), b"existing")

    def test_wrong_units(self):
        self.part.PartUnits = "inch"
        with self.assertRaises(RuntimeError):
            self.run_probe()
        self.assertFalse(self.output.exists())

    def test_adjacent_source(self):
        source = self.folder / "signature_journal.py"
        for module in (journal, binding):
            file = Path(module.__file__)
            ast.parse(file.read_bytes(), feature_version=(3, 7))
            shutil.copyfile(file, self.folder / file.name)
        with patch.dict(sys.modules, NXOpen=self.nx), patch.object(journal, "__file__", str(source)):
            journal.main()
        self.assertEqual(self.calls, [])
        self.assertTrue(self.output.is_file())
