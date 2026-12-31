"""Use an isolated home directory with local synthetic batch evidence."""
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

if __package__:
    from . import batch_receipt as audit
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import batch_receipt as audit


KEY = "aa"*32


def save(path, data):
    path.write_text(json.dumps(data), encoding="utf8")


class BatchReceipt(unittest.TestCase):
    def setUp(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        base = home / ".nxak-v2"
        self.folder = base / "batches" / KEY
        self.folder.mkdir(parents=True)
        self.progress = self.folder / "progress.json"
        self.stop = self.folder / "stop"
        self.shapes = ["box", "shaft", "flange"]
        self.rows, self.jobs, self.files = [], [], []
        for i, shape in enumerate(self.shapes, 1):
            key = str(i)*32
            path = base / "jobs" / key
            path.mkdir(parents=True)
            prt = path / ("block.prt" if i == 1 else "model.prt")
            self.files.append(prt)
            prt.write_bytes(shape.encode())
            digest = hashlib.sha256(prt.read_bytes()).hexdigest()
            row = dict(shape=shape, task_id=key, artifact_sha256=digest)
            self.rows.append(row)
            self.jobs.append(dict(row, index=i, state="completed"))
            save(path / "status.json", dict(state="completed", shape=shape, artifact_sha256=digest))
        self.data = dict(fingerprint=KEY, state="completed", count=3, jobs=self.jobs)
        save(self.progress, self.data)

    def reject(self, stopped=False):
        with self.assertRaises(ValueError):
            audit.read_batch(KEY, self.shapes, stopped)

    def test_complete(self):
        self.assertEqual(audit.read_batch(KEY, self.shapes), self.rows)
        self.stop.touch()
        self.reject()

    def test_stop_requires_exact_prefix_and_marker(self):
        self.data["state"] = "stopped"
        save(self.progress, self.data)
        self.stop.touch()
        self.reject(True)
        save(self.progress, dict(self.data, jobs=self.jobs[:1]))
        self.assertEqual(audit.read_batch(KEY, self.shapes, True), self.rows[:1])
        self.reject()
        self.stop.unlink()
        self.reject(True)
        self.stop.mkdir()
        self.reject(True)

    def test_progress_and_order(self):
        for change in (dict(fingerprint="bb"*32), dict(count=2), dict(state="running"),
                       dict(jobs=self.jobs[::-1]), dict(jobs=self.jobs[:-1])):
            save(self.progress, dict(self.data, **change))
            self.reject()
        save(self.progress, self.data)
        self.shapes.reverse()
        self.reject()

    def test_malformed_job(self):
        for change in (dict(index=True), dict(index=2), dict(task_id="../"),
                       dict(state="waiting"), dict(artifact_sha256="b"*64)):
            jobs = [dict(self.jobs[0], **change)] + self.jobs[1:]
            save(self.progress, dict(self.data, jobs=jobs))
            self.reject()
        del self.jobs[0]["artifact_sha256"]
        save(self.progress, self.data)
        self.reject()

    def test_duplicate_id_with_matching_shape_and_digest(self):
        self.shapes[2] = "box"
        self.jobs[2] = dict(self.jobs[0], index=3)
        save(self.progress, self.data)
        self.reject()

    def test_status_mismatch(self):
        path = self.files[1].parent / "status.json"
        original = json.loads(path.read_bytes())
        for change in (dict(state="failed"), dict(shape="box"), dict(artifact_sha256="a"*64),
                       dict(task_id="c"*32)):
            save(path, dict(original, **change))
            self.reject()
        del original["artifact_sha256"]
        save(path, original)
        self.reject()

    def test_duplicate_json_and_size(self):
        raw = self.progress.read_bytes()
        for bad in (b'{"state":"completed",'+raw[1:], raw.ljust(32769), b"null", b""):
            self.progress.write_bytes(bad)
            self.reject()

    def test_artifact_replacement(self):
        path = self.files[0]
        path.write_bytes(b"other PRT")
        self.reject()
        path.unlink()
        self.reject()

    def test_linked_file(self):
        os.link(self.files[-1], self.folder / "alias")
        self.reject()

    def test_changed_during_review(self):
        original = audit._read
        def read(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path == self.files[-1]:
                self.files[0].write_bytes(b"changed")
            return result
        with patch.object(audit, "_read", read):
            self.reject()

    def test_bad_arguments(self):
        for key, shapes, flag in ((KEY.upper(), self.shapes, False), (KEY, [], False),
                                  (KEY, ["unknown"], False), (KEY, ["box"], True),
                                  (KEY, self.shapes, 1), (KEY, self.shapes*5, False)):
            with self.assertRaises(ValueError):
                audit.read_batch(key, shapes, flag)


if __name__ == "__main__":
    unittest.main()
