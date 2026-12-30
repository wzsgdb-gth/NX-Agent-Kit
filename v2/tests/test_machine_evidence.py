"""Exercise the optional offline background evidence check with a stubbed inventory."""
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import machine_plan


class MachineEvidence(unittest.TestCase):
    def setUp(self):
        self.root = Path.cwd() / "NX 1872"
        self.output = Path.cwd() / "saved job"
        self.approval = "a" * 64
        self.args = ["--approval", self.approval, "--output", str(self.output)]
        self.row = dict(root=str(self.root), version="1872.1500",
                        fingerprint="b" * 64, runner_present=True)
        self.scan = self.enterContext(patch.object(machine_plan.compat_inventory, "scan"))
        self.scan.return_value = [dict(self.row, extra="omit")]
        self.review = Mock(return_value=dict(status="historical_verified", items=[dict(count=2)]))
        self.enterContext(patch.dict(sys.modules, background_ready=SimpleNamespace(review=self.review),
                                     preview_build=SimpleNamespace(identity=lambda row: "c" * 64)))
        for name in ("subprocess.run", "subprocess.Popen", "os.system"):
            self.enterContext(patch(name, side_effect=AssertionError("offline only")))

    def cli(self, args, expected):
        stream = io.StringIO()
        with patch.object(sys, "argv", ["machine_plan.py", *args]), patch.object(sys, "stdout", stream):
            self.assertEqual(machine_plan.main(), expected)
        return json.loads(stream.getvalue())

    def test_no_evidence_by_default(self):
        report = self.cli([], 0)
        self.assertNotIn("evidence", report["installations"][0]["background"])
        self.review.assert_not_called()

    def test_review_one_installation_once(self):
        report = self.cli(["--root", str(self.root), *self.args], 0)
        background = report["installations"][0]["background"]
        self.assertEqual(background["status"], "runner_present")
        self.assertEqual(background["evidence"], self.review.return_value)
        self.assertFalse(report["execution_authorized"])
        self.assertFalse(report["nx_started"])
        self.assertFalse(report["license_checked"])
        self.review.assert_called_once_with(self.row, self.output, self.approval)
        self.assertEqual(self.scan.call_count, 2)

    def test_pair_absolute_and_digest_required(self):
        for args in (self.args[:2], self.args[2:], [*self.args[:3], "relative"],
                     ["--approval", "g"*64, *self.args[2:]], ["--approval", "a"*63, *self.args[2:]]):
            with self.subTest(args=args):
                self.assertEqual(self.cli(args, 2)["status"], "rejected")
        self.review.assert_not_called()
        self.scan.assert_not_called()

    def test_missing_or_ambiguous(self):
        for rows in ([], [self.row, dict(self.row, root=str(self.root.parent / "other"))]):
            self.scan.return_value = rows
            self.assertEqual(self.cli(self.args, 2)["status"], "rejected")
        self.review.assert_not_called()

    def test_only_historical_verified_is_success(self):
        for response in ({}, dict(status="verified"), dict(status="unavailable", error="no_receipt"),
                         dict(status="uncertain"), dict(status="rejected")):
            with self.subTest(response=response):
                self.review.return_value = response
                report = self.cli(self.args, 2)
                self.assertEqual(report["installations"][0]["background"]["evidence"], response)

    def test_changed_during_review(self):
        self.scan.side_effect = [[self.row], [dict(self.row, fingerprint="d"*64)]]
        report = self.cli(self.args, 2)
        self.review.assert_called_once()
        self.assertNotIn("installations", report)

    def test_failure_does_not_expose_private_details(self):
        self.review.side_effect = ValueError("private detail")
        report = self.cli(self.args, 2)
        self.assertNotIn("private detail", json.dumps(report))
        self.assertNotIn(self.approval, json.dumps(report))


if __name__ == "__main__":
    unittest.main()
