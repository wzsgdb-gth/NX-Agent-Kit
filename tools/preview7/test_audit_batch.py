import sys
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import audit_batch as audit


class Audit(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))

    def test_preview_and_mismatch_never_launch(self):
        with patch.object(audit.batch, "execute") as execute:
            for case, shapes in audit.PLANS.items():
                result = audit.run(self.home, case)
                self.assertEqual([i["request"]["shape"] for i in result["items"]], shapes)
                with self.assertRaises(ValueError):
                    audit.run(self.home, case, "a")
            execute.assert_not_called()

    def test_wait_until_progress_exists(self):
        calls = []
        key = "a"*64
        folder = audit.batch.location(key)
        folder.mkdir(parents=True)
        state = {"state": "waiting", "jobs": [{"task_id": "first"}]}
        class Clock:
            def wait(self, timeout):
                calls.append(1)
                if len(calls) == 2:
                    (folder / "progress.json").touch()
                return len(calls) > 2
        events = []
        with patch.object(audit.batch, "status", side_effect=[state, dict(state, stop_requested=True)]) as status, \
                patch.object(audit.batch.background, "status", return_value={"state":"running"}):
            audit.watch(key, Clock(), events)
        self.assertEqual(events, ["first"])
        self.assertEqual(status.call_count, 2)
        self.assertEqual(len(calls), 2)

    def test_failed_monitor_disallows_next_item(self):
        key = audit.run(self.home, "stop")["fingerprint"]
        def simulate(path, root, digest, verify_completed):
            verify_completed({"task_id": "x"})
            self.fail("continued without confirmed stop")
        with patch.object(audit, "watch"), patch.object(audit.batch, "execute", side_effect=simulate), \
                self.assertRaisesRegex(ValueError, "monitor"):
            audit.run(self.home, "stop", key)

    def test_serial_measurement_failure_stops_dispatch(self):
        # Bind preview and dispatch to the same inert file. Submission remains mocked.
        runner = self.home / "NXBIN" / "run_journal.exe"
        runner.parent.mkdir()
        runner.write_bytes(b"offline fixture")
        self.enterContext(patch.object(audit.batch.background, "runner", return_value=runner))
        key = audit.run(self.home, "serial")["fingerprint"]
        def finish(task, request, job):
            job["artifact_sha256"] = "a"*64
            return "completed"
        with patch.object(audit.batch.sys, "platform", "win32"), \
                patch.object(audit.batch, "submit", return_value="b"*32) as send, \
                patch.object(audit.batch, "wait_for_job", side_effect=finish), \
                patch.object(audit, "item", side_effect=ValueError), self.assertRaises(ValueError):
            audit.run(self.home, "serial", key)
        send.assert_called_once()
        self.assertEqual(audit.batch.status(key)["state"], "unknown")
