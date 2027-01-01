# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import json
import math
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import recover_job775 as cli


class RecoveryJob(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.key, self.new = "a"*32, "b"*32
        self.pin = "c"*64
        self.enterContext(patch.object(cli.bg, "job_home", return_value=Path(temp.name).resolve()))
        self.enterContext(patch.object(cli.bg, "runner", return_value="fake"))
        self.enterContext(patch.object(cli.bg, "runner_binding", return_value=self.pin))
        self.launch = self.enterContext(patch.object(cli.bg, "register", side_effect=self.register))
        self.survey = self.enterContext(patch.object(cli, "survey_job", side_effect=self.inspect))
        self.job = cli.bg.folder(self.key)
        self.job.mkdir(parents=True)
        (self.job / "started").touch()
        self.volume = 40*40*12-12*math.pi*9
        self.request = dict(shape="compound", params=dict(expected_mm3=self.volume, steps=[
            dict(op="box", l=40, w=40, h=12),
            dict(op="cylinder", mode="subtract", origin=[20, 20, 0], d=6, h=12)]))
        self.status = dict(stage="runner", channel="csharp", diagnostic="runner_failed",
                           request_digest=cli.shapes.digest(self.request), runner_pin=self.pin)
        cli.bg.write(self.job, "failed", **self.status)
        (self.job / "request.json").write_text(json.dumps(self.request))
        (self.job / "geometry_failure.json").write_text('{"step":2}')
        self.change = None
        self.outcome = "completed"

    def register(self, server, root, expected_runner, before_launch):
        self.assertEqual(expected_runner, self.pin)

        def submit(*, engine, **request):
            self.assertEqual(engine, "csharp")
            folder = cli.bg.folder(self.new)
            folder.mkdir()
            (folder / "request.json").write_text(json.dumps(request))
            if self.change:
                self.change()
            before_launch(self.new, cli.shapes.digest(request))
            if self.outcome == "completed":
                (folder / "model.prt").write_bytes(b"mock")
                receipt = dict(request=request, volume_mm3=self.volume, channel="csharp", reopened=True)
                (folder / "saved.json").write_text(json.dumps(receipt))
                cli.bg.write(folder, "completed", channel="csharp", shape="compound",
                             artifact_sha256=cli.bg.artifact(folder, "model.prt"),
                             dimensions_mm=request["params"], volume_mm3=self.volume)
            else:
                cli.bg.write(folder, self.outcome, stage="runner")
            return dict(state="queued", task_id=self.new)
        return submit

    def inspect(self, root, key):
        return dict(task_id=key, artifact_sha256=cli.bg.artifact(cli.bg.folder(key), "model.prt"),
                    artifact_integrity="matched", measurements=dict(body_count=1, consistency_faults=0,
                                                                    volume_mm3=self.volume))

    def review(self, approve=None):
        return cli.recover("fake", self.key, approve)

    def test_read_only(self):
        files = {p: p.read_bytes() for p in self.job.parent.rglob("*") if p.is_file()}
        out = self.review()
        self.assertEqual(out["original"]["failed_operation"], 2)
        self.assertFalse(out["submitted"])
        with self.assertRaises(ValueError):
            self.review("wrong")
        self.assertEqual(files, {p: p.read_bytes() for p in self.job.parent.rglob("*") if p.is_file()})
        self.launch.assert_not_called()
        self.survey.assert_not_called()

    def test_strict_source(self):
        for name in ("saved.json", "MODEL.PRT", "csharp.json", "recovery_source.json"):
            p = self.job / name
            p.touch()
            with self.assertRaises(ValueError):
                self.review()
            p.unlink()
        for changes in (dict(runner_pin="e"*64), dict(request_digest="e"*64), dict(channel="python"),
                        dict(stage="receipt"), dict(diagnostic="license_server_unreachable")):
            cli.bg.write(self.job, "failed", **dict(self.status, **changes))
            with self.assertRaises(ValueError):
                self.review()
        cli.bg.write(self.job, "interrupted", **self.status)
        with self.assertRaises(ValueError):
            self.review()
        self.launch.assert_not_called()

    def test_before_launch_recheck(self):
        token = self.review()["approval_digest"]
        self.change = lambda: (self.job / "model.prt").touch()
        with self.assertRaises(ValueError):
            self.review(token)
        self.survey.assert_not_called()

    def test_single_use(self):
        token = self.review()["approval_digest"]
        result = self.review(token)
        self.assertTrue(result["survey_verified"])
        self.assertFalse(result["drawing_verified"])
        self.assertEqual(result["new_status"]["state"], "completed")
        self.assertEqual(result["original"]["state"], "failed")
        with self.assertRaises(FileExistsError):
            self.review(token)
        self.launch.assert_called_once()
        self.survey.assert_called_once()

    def test_no_repeat_after_interruption(self):
        self.outcome = "interrupted"
        token = self.review()["approval_digest"]
        result = self.review(token)
        self.assertFalse(result["survey_verified"])
        self.assertEqual(result["new_status"]["state"], "interrupted")
        self.survey.assert_not_called()
        with self.assertRaises(FileExistsError):
            self.review(token)

    def test_mismatched_survey(self):
        def mismatch(root, key):
            report = self.inspect(root, key)
            report["measurements"]["volume_mm3"] = 1
            return report
        self.survey.side_effect = mismatch
        result = self.review(self.review()["approval_digest"])
        self.assertFalse(result["survey_verified"])
        self.assertEqual(result["new_status"]["state"], "completed")
        self.assertEqual(result["diagnostic"], "result_or_survey_unverified")
