"""Read-only checks of interruption records in a simulated user profile."""
from pathlib import Path
import json
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import repair


class Records(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.enterContext(patch("subprocess.run", side_effect=AssertionError("no runner")))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no worker")))
        self.base = home / ".nxak-v2"
        self.key = "3"*32
        self.status = self.base / "jobs" / self.key / "status.json"
        self.status.parent.mkdir(parents=True)

    def observe(self, expected):
        data = repair.records.job(self.key, summary=True)
        self.assertEqual(data["state"], expected)
        self.assertTrue(data["manual_review"])
        self.assertFalse(data["retry_allowed"])
        self.assertNotIn(self.key, json.dumps(data))

    def test_no_job_replay(self):
        self.observe("missing_status")
        for state, age, expected in [
            ("running", 20, "running"), ("queued", 800, "unknown"),
            ("running", -100, "unknown"), ("completed", 0, "completion_reported"),
            ("interrupted", 0, "interrupted"), ("failed", 0, "failed")]:
            raw = json.dumps({"state": state, "time": time.time()-age}).encode()
            self.status.write_bytes(raw)
            self.observe(expected)
            self.assertEqual(self.status.read_bytes(), raw)

    def test_unknown_record(self):
        for raw in [b'{"state":"completed","state":"running"}', b'{"state":"queued"}',
                    b'{"state":"running","time":true}', b"x"*32769]:
            self.status.write_bytes(raw)
            self.observe("unverified")

    def test_claimed_vs_changed(self):
        profile = "res" + "f"*24
        folder = self.base / ("p9-" + profile)
        folder.mkdir()
        (folder / "1.reserved").write_text(self.key)
        (folder / (self.key + ".index")).write_text("1")
        (folder / "1.claimed").touch()
        def check(state):
            result = repair.records.p9(profile, 1, self.key)
            self.assertEqual(result["state"], state)
            self.assertFalse(result["retry_allowed"])
            self.assertNotIn(self.key, json.dumps(result))
        check("claimed")
        (folder / "1.json").write_text(json.dumps(
            {"id":self.key, "seq":1, "outcome":{"state":"rollback_uncertain"}}))
        check("rollback_uncertain")
        self.assertTrue((folder / "1.claimed").exists())


if __name__ == "__main__":
    unittest.main()
