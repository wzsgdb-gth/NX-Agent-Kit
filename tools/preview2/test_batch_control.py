"""Exercise real batch controls with simulated NX output."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import batch


if __package__:
    from . import cylinder_fixture as fixture
else:
    import cylinder_fixture as fixture


class Controls(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        runner = self.root / "NXBIN/run_journal.exe"
        runner.parent.mkdir()
        runner.write_bytes(b"fixture")
        self.out = self.root / "job"
        self.raw = (HERE / "flanges.json").read_bytes()
        self.launch = self.enterContext(patch.object(batch.build, "launch", side_effect=self.create))
        self.enterContext(patch.object(batch.build, "reopen", side_effect=self.reopen))

    def create(self, root, folder, digest):
        (folder / "model.prt").write_bytes(digest.encode())
        return self.reopen(root, folder / "model.prt")["volume_mm3"]

    def reopen(self, root, source):
        request = (source.parent / "request.json").read_bytes()
        plan = batch.plan.evaluate(request)["plan"]
        expected = plan["expected"]
        return dict(units="mm", solid_count=1, face_count=4 + plan["params"]["count"],
                    volume_mm3=expected["volume_mm3"], bounds=expected["bounds_mm"], cylinders=fixture.for_plan(plan))

    def execute(self):
        return batch.run(self.raw, self.root, self.out, allow_write=True)

    def test_stop_between_jobs(self):
        def stop(*args):
            (self.out / "STOP").touch()
            return self.create(*args)
        self.launch.side_effect = stop
        result = self.execute()
        self.assertEqual(result["status"], "stopped")
        self.assertEqual([row["status"] for row in result["items"]],
                         ["verified", "not_started", "not_started"])
        self.launch.assert_called_once()

    def test_final_recheck_earlier_part(self):
        def modify(root, folder, digest):
            if folder.name == "03":
                (self.out / "01/model.prt").write_bytes(b"modified")
            return self.create(root, folder, digest)
        self.launch.side_effect = modify
        result = self.execute()
        self.assertEqual(result["status"], "uncertain")
        self.assertEqual(result["items"][0]["status"], "uncertain")

    def test_audit_no_replay(self):
        result = self.execute()
        self.assertEqual(result["status"], "verified")
        self.assertEqual(batch.audit(self.out), result)
        (self.out / "03/model.prt").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            batch.audit(self.out)
        self.assertEqual(self.launch.call_count, 3)

    def test_wrong_approval_does_not_create_output(self):
        cmd = [sys.executable, "-I", "-S", "-B", str(HERE / "batch.py"), "run",
               str(HERE / "flanges.json"), "--approve", "0"*64,
               "--root", str(self.root), "--output", str(self.out)]
        proc = subprocess.run(cmd, capture_output=True, timeout=10)
        self.assertEqual(proc.returncode, 2)
        self.assertEqual(json.loads(proc.stdout)["error"], "approval_mismatch")
        self.assertFalse(self.out.exists())
