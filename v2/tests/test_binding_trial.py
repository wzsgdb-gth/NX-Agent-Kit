import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import binding_repair as repair
from binding_trial import trial


class BindingTrial(TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.folder = Path(temp).resolve()
        self.root = self.folder / "NX"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        self.enterContext(patch.object(Path, "home", side_effect=AssertionError))
        self.evidence = {
            "source": "NXOpen.Python.inspect.signature.v1",
            "installation_id": repair.identity(self.root),
            "method": "SetUserAttribute",
            "parameters": [
                ["Title", "POSITIONAL_ONLY"],
                ["Index", "POSITIONAL_OR_KEYWORD"],
                ["Value", "POSITIONAL_OR_KEYWORD"],
            ],
        }

    def test_independent_trials_and_restored_bytes(self):
        for _ in range(2):
            result = trial(self.root, self.evidence, self.folder)
            self.assertTrue(result["order_verified"])
            self.assertTrue(result["reverse_rejected"])
            self.assertTrue(result["original_unchanged"])
            self.assertTrue(result["restored_local_copy"])
            self.assertFalse(result["nx_executed"])
            self.assertNotIn(str(self.folder), json.dumps(result))
        dirs = list(self.folder.glob("binding-trial-*"))
        self.assertEqual(len(dirs), 2)
        for work in dirs:
            source = (work / "wrapper.py").read_bytes()
            self.assertIn(b"tITLE=value0, iNDEX=value1, vALUE=value2", source)
            self.assertEqual(next(work.glob("*/candidate.py")).read_bytes(), source)
            self.assertEqual(next(work.glob("*/original.bin")).read_bytes(), source)
            self.assertEqual(json.loads((work / "signature.json").read_bytes()), self.evidence)

    def test_single_keyword_case_variant(self):
        for name in ("Feature", "IF", "TrueValue", "X"):
            proof = dict(self.evidence, parameters=[[name, "POSITIONAL_OR_KEYWORD"]])
            result = trial(self.root, proof, self.folder)
            self.assertIsNone(result["reverse_rejected"])
            self.assertEqual(result["parameter_count"], 1)

    def test_invalid_evidence_before_writing(self):
        for change in (
            dict(parameters=[]),
            dict(method="Delete"),
            dict(installation_id="other"),
            dict(parameters=[["args", "VAR_POSITIONAL"]]),
            dict(parameters=[["X", "POSITIONAL_ONLY"], ["x", "POSITIONAL_ONLY"]]),
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                trial(self.root, dict(self.evidence, **change), self.folder)
        self.assertEqual(list(self.folder.iterdir()), [self.root])

    def test_catches_incorrect_positional_order(self):
        prepare = repair.prepare

        def wrong(*args, **kwargs):
            plan = prepare(*args, **kwargs)
            plan["candidate"] = plan["candidate"].replace(
                "SetUserAttribute(value0, value1", "SetUserAttribute(value1, value0"
            )
            return plan

        with patch.object(repair, "prepare", side_effect=wrong):
            with self.assertRaisesRegex(ValueError, "argument order"):
                trial(self.root, self.evidence, self.folder)

    def test_false_restore_receipt_rejected(self):
        with patch.object(repair, "rollback", return_value={"restored_local_copy": True}):
            with self.assertRaisesRegex(ValueError, "rollback"):
                trial(self.root, self.evidence, self.folder)

    def test_missing_store(self):
        with self.assertRaises(ValueError):
            trial(self.root, self.evidence, self.folder / "missing")
        with self.assertRaises(ValueError):
            repair.rollback("a" * 64, store=Path("relative"))
