import contextlib
import io
import json
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import validation_report as report


class ValidationReport(TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(TemporaryDirectory()))
        self.file = self.folder / "验收.json"
        self.enterContext(patch.dict(os.environ, {"CI": "", "GITHUB_ACTIONS": ""}))

    def fixture(self):
        # Synthetic input only exercises the rules, never produces a field report.
        data = report.template()
        data["operator_confirmed_live"] = True
        data["environment"].update(
            source="windows_nx1872_live",
            date="2026-12-30",
            commit="a" * 40,
            windows="Windows 11 26100.1",
            nx_build="1872.0.1",
            external_python="3.12.1",
            embedded_python="3.7.1",
            client="Synthetic",
        )
        for case, item in data["cases"].items():
            item["status"] = "passed"
            item["evidence_ids"] = ["EV-" + case + "-01"]
            item["checks"] = dict.fromkeys(item["checks"], True)
            for key in item["measurements"]:
                target = report.TARGETS[case].get(key, 0.01)
                item["measurements"][key] = (
                    target.start if isinstance(target, range) else target
                )
        return data

    def cli(self, arg, expected=0):
        output = io.StringIO()
        with (
            patch("sys.argv", ["report", arg, str(self.file)]),
            contextlib.redirect_stdout(output),
        ):
            self.assertEqual(report.main(), expected)
        self.assertNotIn(str(self.folder), output.getvalue())
        return json.loads(output.getvalue())

    def test_template(self):
        self.assertEqual(self.cli("--init")["untested"], 12)
        data = json.loads(self.file.read_bytes())
        self.assertEqual(list(data["cases"]), list("ABCDEFGHIJKL"))
        self.assertTrue(all(v["status"] == "untested" for v in data["cases"].values()))
        before = self.file.read_bytes()
        self.assertEqual(self.cli("--init", 2)["status"], "invalid")
        self.assertEqual(
            self.cli("--check", 1)["reported_states"]["untested"], list("ABCDEFGHIJKL")
        )
        self.assertEqual(self.file.read_bytes(), before)

    def test_complete_is_only_ready_for_review(self):
        self.file.write_text(json.dumps(self.fixture()), encoding="utf-8-sig")
        result = self.cli("--check")
        self.assertEqual(result["status"], "ready_for_review")
        self.assertFalse(result["hardware_verified"])

    def test_ci(self):
        for name in ("CI", "GITHUB_ACTIONS"):
            with patch.dict(os.environ, {name: "true"}):
                result = report.validate(self.fixture())
                self.assertIn("offline_ci", result["environment_issues"])
                self.assertEqual(result["status"], "incomplete")

    def test_environment(self):
        data = self.fixture()
        data["operator_confirmed_live"] = 1
        data["environment"].update(
            date="2026-02-30", source="offline", nx_build="2312.0"
        )
        self.assertCountEqual(
            report.validate(data)["environment_issues"],
            ["operator_confirmed_live", "source", "nx_build", "date"],
        )

    def test_redaction(self):
        data = self.fixture()
        data["cases"]["A"]["evidence_ids"] = ["C:/PRIVATE/user"]
        self.file.write_text(json.dumps(data))
        self.assertNotIn("PRIVATE", str(self.cli("--check", 2)))

    def test_failure_and_missing_evidence(self):
        data = self.fixture()
        data["cases"]["B"]["status"] = "failed"
        data["cases"]["C"]["status"] = "blocked"
        data["cases"]["D"]["evidence_ids"] = []
        data["cases"]["H"]["checks"]["stop_verified"] = False
        data["cases"]["I"]["measurements"]["jobs_started_after_stop"] = 1
        result = report.validate(data)
        self.assertEqual(set(result["case_issues"]), set("BCDHI"))
        self.assertEqual(result["reported_states"]["blocked"], ["C"])

    def test_volume(self):
        data = self.fixture()
        values = data["cases"]["L"]["measurements"]
        self.assertAlmostEqual(values["plate_mm3"], (6000 - 64 * math.pi) * 20)
        self.assertAlmostEqual(values["extrude_mm3"], (2400 - 25 * math.pi) * 15)
        self.assertAlmostEqual(values["revolve_mm3"], 9000 * math.pi)
        self.assertAlmostEqual(values["arc_mm3"], 2700 * math.pi)
        values["plate_mm3"] *= 1.0009
        values["extrude_mm3"] *= 0.998
        self.assertEqual(
            report.validate(data)["case_issues"]["L"], ["measurements.extrude_mm3"]
        )

    def test_dimensions(self):
        data = self.fixture()
        data["cases"]["C"]["measurements"].update(resolution_mm=10, width_mm=31)
        data["cases"]["F"]["measurements"]["bolt_holes"] = 4.1
        data["cases"]["A"]["measurements"]["files"] = 0
        self.assertEqual(set(report.validate(data)["case_issues"]), set("ACF"))

    def test_not_numeric(self):
        for value in (True, math.inf, -math.inf, math.nan, "20"):
            data = self.fixture()
            data["cases"]["C"]["measurements"]["length_mm"] = value
            self.file.write_text(json.dumps(data))
            self.assertEqual(self.cli("--check", 2)["status"], "invalid")

    def test_format(self):
        data = self.fixture()
        del data["cases"]["K"]
        for raw in (json.dumps(data), '{"A":1,"A":2}', " " * 65537):
            self.file.write_text(raw)
            self.assertEqual(self.cli("--check", 2)["status"], "invalid")
