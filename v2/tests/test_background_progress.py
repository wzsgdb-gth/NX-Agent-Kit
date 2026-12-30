"""Synthetic, isolated on-disk evidence. No dispatcher or NX process."""
import hashlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import background_progress as progress


def encode(data):
    return json.dumps(data, allow_nan=False).encode()


def request(key):
    return dict(protocol="nxak.plan/1", request_id=key, operation="shaft", units="mm",
                target=dict(kind="new_part", revision=0), scope="validate", preview=True,
                params={"segments": [{"d": 20, "l": 10}, {"d": 12, "l": 20}]})


class Progress(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.folder = self.home / "private-output"
        self.raw = encode(request("single"))
        self.batch = encode(dict(protocol="nxak.batch/1", items=[request(k) for k in "abc"]))
        for command in ("subprocess.Popen", "subprocess.run", "os.system"):
            self.enterContext(patch(command, side_effect=AssertionError("offline only")))
        for obj, name in ((progress.receipts.build, "build"), (progress.receipts.batch, "run")):
            self.enterContext(patch.object(obj, name, side_effect=AssertionError("no dispatch")))

    def start(self):
        self.folder.mkdir()
        self.sources, self.summary = progress.receipts.batch.summary(self.batch)
        (self.folder / "batch.json").write_bytes(self.batch)
        self.summary.update(status="uncertain", error="staging_failed")
        (self.folder / "start.json").write_bytes(encode(self.summary))

    def job(self, index=None, *, finish=True):
        path = self.folder
        raw = self.raw
        if index is not None:
            item = self.summary["items"][index]
            label = item["folder"]
            path = path / label
            raw = self.sources[index]
            (self.folder / (label+"-started.json")).write_bytes(encode({"request_id": item["request_id"]}))
        path.mkdir()
        (path / "request.json").write_bytes(raw)
        (path / "model.prt").write_bytes(b"fake part")
        digest = hashlib.sha256(raw).hexdigest()
        model = hashlib.sha256(b"fake part").hexdigest()
        volume = 1720*math.pi
        measured = dict(units="mm", solid_count=1, bounds=[0,-10,-10,30,10,10],
                        volume_mm3=volume, face_count=5,
                        cylinders=[[0,0,20,0,10,1], [0,0,12,10,30,1]])
        (path / "saved.json").write_bytes(encode(dict(digest=digest, volume_mm3=volume)))
        reply = dict(protocol="nxak.build/1", engine="background", status="verified",
                     request_id=json.loads(raw)["request_id"], retry_allowed=False,
                     changes=["job_directory","model.prt"], error=None, recovery="none",
                     request_sha256=digest, model_sha256=model, measured=measured)
        (path / "receipt.json").write_bytes(encode(reply))
        if index is not None and finish:
            item.update(status="verified", model_sha256=model)
            (self.folder / (label+"-verified.json")).write_bytes(encode(item))

    def check(self, raw, *states):
        def snapshot():
            return {p: p.read_bytes() for p in self.home.rglob("*") if p.is_file()}
        before = snapshot()
        result = progress.describe(raw, self.folder)
        self.assertEqual(result["status"], "partial_evidence")
        self.assertFalse(result["retry_allowed"])
        self.assertFalse(result["nx_started"])
        self.assertEqual([item["status"] for item in result["items"]], list(states))
        self.assertTrue(all(item["retry_allowed"] is False for item in result["items"]))
        self.assertNotIn(self.folder.name, json.dumps(result))
        self.assertEqual(snapshot(), before)

    def reject(self, raw):
        with self.assertRaisesRegex(ValueError, "^invalid_background_progress$"):
            progress.describe(raw, self.folder)

    def test_missing_or_empty(self):
        self.check(self.raw, "no_record")
        self.check(self.batch, *(["no_record"]*3))
        self.folder.mkdir()
        self.check(self.raw, "possibly_executed")

    def test_single(self):
        self.job()
        self.check(self.raw, "verified")
        self.reject(self.raw + b" ")
        (self.folder / "model.prt").write_bytes(b"changed")
        self.check(self.raw, "possibly_executed")
        (self.folder / "receipt.json").unlink()
        self.check(self.raw, "possibly_executed")

    def test_interrupted_batch(self):
        self.start()
        self.job(0)
        (self.folder / "02-started.json").write_bytes(encode({"request_id":"b"}))
        self.check(self.batch, "verified", "possibly_executed", "no_record")
        self.reject(self.raw)
        self.reject(self.batch + b" ")

    def test_missing_completion_marker(self):
        self.start()
        self.job(0, finish=False)
        self.check(self.batch, "possibly_executed", "no_record", "no_record")

    def test_no_whole_batch_verdict(self):
        self.start()
        for index in range(3):
            self.job(index)
        self.check(self.batch, "verified", "verified", "verified")
        (self.folder / "01/saved.json").unlink()
        self.check(self.batch, "possibly_executed", "verified", "verified")

    def test_bad_start_or_marker(self):
        self.start()
        self.job(0)
        for name in ("start.json", "01-started.json", "01-verified.json", "01/request.json"):
            path = self.folder / name
            raw = path.read_bytes()
            path.write_bytes(b"{}")
            self.reject(self.batch)
            path.write_bytes(raw)

    def test_stop_and_contradiction(self):
        self.start()
        self.job(0)
        self.summary.update(status="stopped", error="stop_requested")
        path = self.folder / "batch-receipt.json"
        path.write_bytes(encode(self.summary))
        self.check(self.batch, "verified", "no_record", "no_record")
        self.summary["items"][2]["status"] = "verified"
        path.write_bytes(encode(self.summary))
        self.reject(self.batch)

    def test_out_of_order(self):
        self.start()
        self.job(1)
        self.reject(self.batch)

    def test_verify_again(self):
        self.start()
        self.job(0)
        self.job(1)
        original = progress.receipts.verify
        def drift(path, source):
            report = original(path, source)
            if path.name == "02":
                (self.folder / "01/model.prt").write_bytes(b"changed")
            return report
        with patch.object(progress.receipts, "verify", side_effect=drift):
            self.reject(self.batch)

    def test_invalid_source(self):
        self.reject(b"{}")
        with self.assertRaises(ValueError):
            progress.describe(self.raw, Path("relative"))


if __name__ == "__main__":
    main()
