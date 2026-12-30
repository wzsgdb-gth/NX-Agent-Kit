import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_job as job


class AcceptanceJob(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.key = "b"*32
        self.folder = home / ".nxak-v2/jobs" / self.key
        self.folder.mkdir(parents=True)
        self.source = self.folder / "block.prt"
        self.source.write_bytes(b"test")
        self.digest = hashlib.sha256(b"test").hexdigest()
        params = job.FIXTURES["block"]
        self.write("request", params)
        self.write("saved", {"request": params})
        self.write("status", dict(state="completed", artifact_sha256=self.digest,
                                  dimensions_mm=params, shape="box"))
        self.capture = self.enterContext(patch.object(job.mp, "capture", return_value=(
            job.mp._snapshot(self.source), {"body": {"volume_mm3": 24000, "area_mm2": 5200},
                "geometry": {"bounds": [0,0,0,40,30,20], "cylinders": [], "planes": 6}})))

    def write(self, name, data):
        (self.folder / (name + ".json")).write_text(json.dumps(data))

    def verify(self):
        return job.verify(self.folder, self.key, "block", self.digest)

    def test_match(self):
        self.assertTrue(self.verify()["verified"])
        self.capture.assert_called_once_with(self.folder, self.source, fixture="block")

    def test_changed_artifact(self):
        self.source.write_bytes(b"changed")
        with self.assertRaises(ValueError):
            self.verify()
        self.capture.assert_not_called()

    def test_changed_request_or_receipt(self):
        for name in ("request", "saved"):
            path = self.folder / (name + ".json")
            previous = path.read_bytes()
            self.write(name, {"request": {"l": 1}})
            with self.assertRaises(ValueError):
                self.verify()
            path.write_bytes(previous)
        self.capture.assert_not_called()

    def test_changed_during_capture(self):
        def change(*args, **kwargs):
            self.source.write_bytes(b"changed")
            return self.capture.return_value
        self.capture.side_effect = change
        with self.assertRaises(ValueError):
            self.verify()

    def test_untrusted_id(self):
        for key in ("../jobs", "a"*31, "z"*32):
            with self.assertRaises(ValueError):
                job.verify(self.folder, key, "block", self.digest)
        self.capture.assert_not_called()
