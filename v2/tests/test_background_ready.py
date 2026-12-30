"""End to end history checks. Only the actual NX worker calls are simulated."""
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import background_ready as ready
import model


class BackgroundHistory(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.base))
        self.root = self.base / "NX"
        folder = self.root / "NXBIN"
        folder.mkdir(parents=True)
        for name in ("ugraf.exe", "run_journal.exe"):
            (folder / name).write_bytes(b"fixture")
        self.job = self.base / "historical job"
        inventory = model.dispatch.compat_inventory
        self.enterContext(patch.object(inventory, "_discover", return_value=[
            dict(root=str(self.root), product_version="1872", runner_present=True,
                 executable=str(folder / "ugraf.exe"))]))
        self.row, = inventory.scan([self.root])
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("offline only")))

    def create(self, batch=False):
        def launch(root, folder, digest):
            (folder / "model.prt").write_bytes(b"fixture")
            volume = math.pi * 13110
            (folder / "saved.json").write_bytes(model.encode(dict(digest=digest, volume_mm3=volume)))
            return volume

        measured = dict(units="mm", solid_count=1, face_count=8, bounds=[-40,-40,0,40,40,10],
                        volume_mm3=math.pi * 13110,
                        cylinders=[[0,0,80,0,10,1],[0,0,30,0,10,-1]] +
                        [[x,y,8,0,10,-1] for x,y in [(0,30),(0,-30),(30,0),(-30,0)]])
        raw = (model.dispatch.HERE / "flange.json").read_bytes()
        if batch:
            raw = model.encode(dict(protocol="nxak.batch/1", items=[json.loads(raw)]))
        self.key = model.submit(raw, "create", self.root, output=self.job)["approval"]
        with patch.object(model.dispatch.build, "launch", launch), patch.object(
                model.dispatch.build, "reopen", return_value=measured):
            reply = model.submit(raw, "create", self.root, output=self.job, approval=self.key)
        self.assertEqual(reply["status"], "verified", reply)
        self.enterContext(patch.object(model, "submit", side_effect=AssertionError("no replay")))

    def review(self):
        result = ready.review(self.row, self.job, self.key)
        self.assertFalse(result["nx_started"] or result["execution_authorized"] or result["retry_allowed"])
        return result

    def test_single(self):
        self.create()
        history = self.review()
        self.assertEqual(history["status"], "historical_verified")
        self.assertEqual(history["operations"], ["flange"])
        self.assertFalse(history["sample_batch"])
        (self.job / "model.prt").write_bytes(b"different")
        self.assertNotEqual(self.review()["status"], "historical_verified")

    def test_batch_missing_outcome(self):
        self.create(True)
        self.assertEqual(self.review()["status"], "historical_verified")
        (model.location(self.key) / "outcome.json").unlink()
        result = self.review()
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(result["progress"]["items"][0]["status"], "verified")

    def test_stale_installation(self):
        self.create()
        (self.root / "NXBIN/run_journal.exe").write_bytes(b"changed")
        self.assertEqual(self.review()["status"], "unverified")

    def test_wrong_outcome_even_with_updated_checksum(self):
        self.create()
        path = model.location(self.key) / "outcome.json"
        data = model.read(path)
        data["record"]["dispatch"]["root"] = "different"
        data["sha256"] = model.digest(model.encode(data["record"]))
        path.write_bytes(model.encode(data))
        self.assertEqual(self.review()["status"], "incomplete")

    def test_trial_no_write_without_exact_approval(self):
        result = ready.trial(self.row, self.job)
        self.assertEqual(result["status"], "prepared")
        self.assertEqual(len(result["plan"]["request_ids"]), 3)
        self.assertEqual(ready.trial(self.row, self.job, "f"*64)["status"], "rejected")
        self.assertFalse(self.job.exists())
        with self.assertRaises(ValueError):
            ready.trial(self.row, self.root / "inside")
