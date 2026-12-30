"""Offline receipt fixtures. Neither the runner nor the NX opener is invoked."""
import hashlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import dispatch_receipt as receipts


def encode(obj):
    return json.dumps(obj, allow_nan=False).encode()


def request(name="one", height=10):
    return dict(protocol="nxak.plan/1", request_id=name, operation="flange", units="mm",
                target=dict(kind="new_part", revision=0), scope="validate", preview=True,
                params=dict(od=80, id=30, h=height, pcd=60, hole_d=8, count=4))


class Receipt(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.job = self.root / "verified job"
        for command in ("subprocess.run", "subprocess.Popen", "os.system"):
            self.enterContext(patch(command, side_effect=AssertionError("offline only")))
        self.raw = encode(request())
        self.multi = encode(dict(protocol="nxak.batch/1", items=[request(), request("two", 20)]))

    def fixture(self, grouped=False):
        runner = self.root / "NXBIN/run_journal.exe"
        runner.parent.mkdir()
        runner.write_bytes(b"placeholder")

        def launch(root, folder, digest):
            source = (folder / "request.json").read_bytes()
            height = json.loads(source)["params"]["h"]
            (folder / "model.prt").write_bytes(source)
            volume = math.pi * 1311 * height
            (folder / "saved.json").write_bytes(encode(dict(digest=digest, volume_mm3=volume)))
            return volume

        def reopen(root, model):
            h = json.loads(model.read_bytes())["params"]["h"]
            rows = [[0, 0, 80, 0, h, 1], [0, 0, 30, 0, h, -1]]
            rows.extend([x, y, 8, 0, h, -1] for x, y in ((0, 30), (0, -30), (-30, 0), (30, 0)))
            return dict(units="mm", solid_count=1, face_count=8, bounds=[-40, -40, 0, 40, 40, h],
                        volume_mm3=math.pi * 1311 * h, cylinders=rows)

        with patch.object(receipts.build, "launch", launch), patch.object(receipts.build, "reopen", reopen):
            run = receipts.batch.run if grouped else receipts.build.build
            result = run(self.multi if grouped else self.raw, self.root, self.job, allow_write=True)
            self.assertEqual(result["status"], "verified", result)
        runner.unlink()

    def reject(self, raw, folder=None):
        with self.assertRaisesRegex(ValueError, "unverified_dispatch_receipt"):
            receipts.verify(folder or self.job, raw)

    def corrupt(self, name, raw, update):
        path = self.job / name
        before = path.read_bytes()
        obj = json.loads(before)
        update(obj)
        path.write_bytes(encode(obj))
        self.reject(raw)
        path.write_bytes(before)

    def test_verified_read_only(self):
        self.fixture()
        files = {p: p.read_bytes() for p in self.job.iterdir()}
        result = receipts.verify(self.job, self.raw)
        self.assertFalse(result["batch"])
        self.assertFalse(result["nx_started"])
        self.assertFalse(result["retry_allowed"])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["source_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertEqual(result["items"][0]["model_sha256"], hashlib.sha256(self.raw).hexdigest())
        self.assertNotIn(self.job.name, json.dumps(result))
        self.assertEqual(files, {p: p.read_bytes() for p in self.job.iterdir()})

    def test_exact_source(self):
        self.fixture()
        for raw in (self.raw+b" ", self.multi, encode(request("other")), b"{}", b"", None):
            self.reject(raw)
        self.reject(self.raw, Path("relative"))
        (self.job / "request.json").write_bytes(self.raw+b" ")
        self.reject(self.raw)

    def test_original_save_and_reopen(self):
        self.fixture()
        for change in (dict(status="uncertain"), dict(retry_allowed=True), dict(engine="foreground"),
                       dict(request_sha256="f"*64), dict(error="failed")):
            self.corrupt("receipt.json", self.raw, lambda row: row.update(change))
        self.corrupt("receipt.json", self.raw, lambda row: row["measured"]["cylinders"][2].__setitem__(0, 5))
        self.corrupt("saved.json", self.raw, lambda row: row.update(digest="a"*64))
        self.corrupt("saved.json", self.raw, lambda row: row.update(volume_mm3=row["volume_mm3"]+1))
        (self.job / "model.prt").write_bytes(b"replacement")
        self.reject(self.raw)

    def test_verified_batch_and_manifest(self):
        self.fixture(True)
        result = receipts.verify(self.job, self.multi)
        self.assertTrue(result["batch"])
        self.assertEqual(result["count"], 2)
        self.assertEqual([row["request_id"] for row in result["items"]], ["one", "two"])
        self.assertAlmostEqual(result["items"][1]["volume_mm3"], 26220*math.pi)
        self.reject(self.multi+b" ")
        other = json.loads(self.multi)
        other["items"].reverse()
        self.reject(encode(other))
        self.reject(self.raw)
        (self.job / "batch.json").write_bytes(encode(other))
        self.reject(self.multi)

    def test_partial_batch(self):
        self.fixture(True)
        for name, change in (("start.json", dict(status="verified")),
                             ("batch-receipt.json", dict(status="stopped")),
                             ("01-started.json", dict(request_id="two")),
                             ("02-verified.json", dict(model_sha256="0"*64)),
                             ("02/receipt.json", dict(recovery="inspect_job_do_not_replay"))):
            with self.subTest(file=name):
                self.corrupt(name, self.multi, lambda row: row.update(change))
        (self.job / "02/saved.json").unlink()
        self.reject(self.multi)

    def test_change_during_audit(self):
        self.fixture(True)
        check = receipts.batch_audit.verify_item

        def changed(folder, raw, reply):
            check(folder, raw, reply)
            if folder.name == "02":
                (self.job / "01/model.prt").write_bytes(b"changed")

        with patch.object(receipts.batch_audit, "verify_item", changed):
            self.reject(self.multi)


if __name__ == "__main__":
    unittest.main()
