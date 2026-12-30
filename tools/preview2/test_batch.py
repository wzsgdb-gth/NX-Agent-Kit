"""Preview 03.4 offline batch tests. Only execution and reopening are simulated."""
import hashlib
import json
import math
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import batch
import build


def encode(data):
    return json.dumps(data, allow_nan=False, separators=(",", ":")).encode("utf8")


def requests(n):
    sample = json.loads((HERE / "flange.json").read_bytes())
    return [dict(sample, request_id="job-" + str(i), params=dict(sample["params"], h=10+i))
            for i in range(n)]


def raw(items):
    return encode({"protocol": "nxak.batch/1", "items": items})


if __package__:
    from . import cylinder_fixture as fixture
else:
    import cylinder_fixture as fixture


class Batch(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base / "NX 1872"
        self.runner = self.root / "NXBIN/run_journal.exe"
        self.runner.parent.mkdir(parents=True)
        self.runner.write_bytes(b"not an executable")
        self.output = self.base / "批处理 01"
        self.events = []
        self.launch = self.enterContext(patch.object(build, "launch", side_effect=self.generate))
        self.reopen = self.enterContext(patch.object(build, "reopen", side_effect=self.measure))

    def generate(self, root, output, digest):
        self.assertEqual(root, self.root)
        data = (output / "request.json").read_bytes()
        self.assertEqual(digest, hashlib.sha256(data).hexdigest())
        item = json.loads(data)
        self.events.append(("launch", output.name, item["request_id"]))
        with (output / "model.prt").open("xb") as part:
            part.write(data)
        return math.pi * 1311 * item["params"]["h"]

    def measure(self, root, source):
        self.assertEqual(root, self.root)
        self.assertEqual(source.name, "model.prt")
        item = json.loads(source.read_bytes())
        self.events.append(("reopen", source.parent.name, item["request_id"]))
        height = item["params"]["h"]
        return dict(units="mm", solid_count=1, face_count=8, cylinders=fixture.cylinders(height), bounds=[-40,-40,0,40,40,height],
                    volume_mm3=math.pi * 1311 * height)

    def execute(self, data):
        return batch.run(data, self.root, self.output, allow_write=True)

    def check(self, result, status, states=None):
        encode(result)
        self.assertEqual(result["status"], status, result)
        self.assertIs(result["retry_allowed"], False)
        self.assertIsInstance(result["items"], list)
        if states is not None:
            self.assertEqual([r["status"] for r in result["items"]], states)
            self.assertEqual([r["request_id"] for r in result["items"]],
                             ["job-" + str(i) for i in range(len(states))])

    def rejected(self, result):
        self.check(result, "rejected")
        self.launch.assert_not_called()
        self.reopen.assert_not_called()

    def test_ugii_only_batch(self):
        (self.root / "NXBIN").rename(self.root / "UGII")
        self.check(self.execute(raw(requests(2))), "verified", ["verified", "verified"])

    def test_new_preferred_runner_stops_batch(self):
        (self.root / "NXBIN").rename(self.root / "UGII")
        record = batch.record

        def switch(path, data):
            record(path, data)
            if path.name == "01-verified.json":
                self.runner.parent.mkdir()
                self.runner.write_bytes(b"not an executable")

        with patch.object(batch, "record", side_effect=switch):
            result = self.execute(raw(requests(2)))
        self.check(result, "uncertain", ["verified", "not_started"])
        self.assertEqual(result["error"], "batch_or_runner_changed")
        self.assertFalse((self.output / "02-started.json").exists())
        self.launch.assert_called_once()

    def test_single_and_maximum_batch_serial_order(self):
        for n in (1, 12):
            with self.subTest(n=n):
                self.output = self.base / ("batch" + str(n))
                self.events.clear()
                items = requests(n)
                self.check(self.execute(raw(items)), "verified", ["verified"]*n)
                self.assertEqual(self.events, [
                    (phase, f"{i+1:02d}", item["request_id"])
                    for i, item in enumerate(items)
                    for phase in ("launch", "reopen")])
                for i, item in enumerate(items):
                    folder = self.output / f"{i+1:02d}"
                    self.assertEqual(json.loads((folder / "model.prt").read_bytes()), item)
                    self.assertEqual(json.loads((folder / "receipt.json").read_bytes())["status"],
                                     "verified")

    def test_no_implicit_authorization(self):
        data = raw(requests(2))
        self.rejected(batch.run(data, self.root, self.output))
        for grant in (1, "true", None):
            self.rejected(batch.run(data, self.root, self.output, allow_write=grant))
        self.assertFalse(self.output.exists())

    def test_reject_duplicate_id_even_if_dimensions_differ(self):
        items = requests(3)
        items[-1]["request_id"] = items[0]["request_id"]
        self.rejected(self.execute(raw(items)))
        self.assertFalse(self.output.exists())

    def test_preflight_last_item_before_any_build(self):
        for change in ({"params": {}}, {"scope": "write"}, {"engine": "foreground"},
                       {"preview": False}, {"operation": "save"}):
            with self.subTest(change=change):
                items = requests(3)
                items[-1].update(change)
                self.rejected(self.execute(raw(items)))
                self.assertFalse(self.output.exists())

    def test_reject_invalid_batch(self):
        for data in (raw([]), raw(requests(13)), raw({}), raw([None]), b"not JSON",
                     encode(requests(1)[0]), encode(dict(protocol="wrong", items=requests(1))),
                     encode(dict(protocol="nxak.batch/1", items=requests(1), authorized=True)),
                     raw(requests(1)).replace(b'"items":', b'"items":[],"items":')):
            with self.subTest(data=data[:80]):
                self.rejected(self.execute(data))
                self.assertFalse(self.output.exists())

    def test_output_must_be_new_absolute_directory(self):
        self.output.mkdir()
        data = raw(requests(1))
        for target in (self.output, self.base / "missing" / "new", Path("relative")):
            self.rejected(batch.run(data, self.root, target, allow_write=True))
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertFalse((self.base / "missing").exists())

    def test_no_reuse_after_success(self):
        data = raw(requests(2))
        self.check(self.execute(data), "verified", ["verified", "verified"])
        before = self.files()
        self.check(self.execute(data), "rejected")
        self.assertEqual(self.files(), before)
        self.assertEqual(self.launch.call_count, 2)
        self.assertEqual(self.reopen.call_count, 2)

    def files(self):
        return {p: p.read_bytes() for p in self.output.rglob("*") if p.is_file()}

    def check_interrupted(self, reopened):
        items = requests(3)
        data = raw(items)
        self.check(self.execute(data), "uncertain", ["verified", "uncertain", "not_started"])
        first = self.output / "01"
        self.assertEqual(json.loads((first / "model.prt").read_bytes()), items[0])
        self.assertEqual(json.loads((first / "receipt.json").read_bytes())["status"], "verified")
        self.assertTrue((self.output / "02/model.prt").is_file())
        self.assertFalse((self.output / "03").exists())
        before = self.files()
        self.check(self.execute(data), "rejected")
        self.assertEqual(self.files(), before)
        self.assertEqual(self.launch.call_count, 2)
        self.assertEqual(self.reopen.call_count, reopened)

    def test_timeout_stops_batch(self):
        def timeout(root, output, digest):
            volume = self.generate(root, output, digest)
            if output.name == "02":
                raise subprocess.TimeoutExpired("fixture", 180)
            return volume
        self.launch.side_effect = timeout
        self.check_interrupted(1)

    def test_geometry_mismatch_stops_batch(self):
        def mismatch(root, source):
            result = self.measure(root, source)
            if source.parent.name == "02":
                result["face_count"] = 4
            return result
        self.reopen.side_effect = mismatch
        self.check_interrupted(2)

    def test_reopen_failure_stops_batch(self):
        def fail(root, source):
            if source.parent.name == "02":
                raise OSError("fixture failed to reopen")
            return self.measure(root, source)
        self.reopen.side_effect = fail
        self.check_interrupted(2)


if __name__ == "__main__":
    unittest.main()
