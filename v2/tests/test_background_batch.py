import contextlib
import io
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import background as bg
import background_batch as batch

SHAFT = {
    "shape": "shaft",
    "params": {"segments": [{"d": 20, "l": 10}, {"d": 12, "l": 20}]},
}
TASK = "a" * 32


class Batch(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "中文 NX"
        runner = self.root / "NXBIN/run_journal.exe"
        runner.parent.mkdir(parents=True)
        runner.touch()
        self.path = self.home / "jobs.json"
        self.path.write_text(json.dumps([{}, SHAFT]), encoding="utf8")
        self.key = batch.preview(self.path, self.root)["fingerprint"]
        self.enterContext(patch.object(batch, "sys", Mock(platform="win32")))
        self.enterContext(
            patch.object(bg, "sys", Mock(platform="win32", executable=sys.executable))
        )
        self.enterContext(
            patch.object(bg.subprocess, "CREATE_NO_WINDOW", 0, create=True)
        )
        self.launch = self.enterContext(patch.object(bg.subprocess, "Popen"))
        self.enterContext(
            patch.object(
                bg.subprocess, "run", side_effect=AssertionError("unexpected runner")
            )
        )
        self.enterContext(patch.object(batch.time, "sleep"))

    def cli(self, *args, code=0):
        out = io.StringIO()
        with (
            patch("sys.argv", ["batch", *map(str, args)]),
            contextlib.redirect_stdout(out),
        ):
            self.assertEqual(batch.main(), code)
        self.assertNotIn(str(self.home), out.getvalue())
        return json.loads(out.getvalue())

    def execute(self):
        return batch.execute(self.path, self.root, self.key)

    def test_preview(self):
        view = self.cli(self.path)
        self.assertNotEqual(view["fingerprint"], self.key)
        self.assertEqual(view["items"][0]["expected_mm3"], 24000)
        self.assertEqual(
            self.cli(self.path, "--root", self.root)["fingerprint"], self.key
        )
        self.assertFalse((self.home / ".nxak-v2").exists())
        self.launch.assert_not_called()

    def test_preview_without_runner_is_never_executable(self):
        bg.runner(self.root).unlink()
        offline = batch.preview(self.path, self.root)
        self.assertIsNone(offline["runner_binding"])
        self.assertEqual(offline["items"][0]["expected_mm3"], 24000)
        self.cli(self.path, "--root", self.root, "--approve", offline["fingerprint"], code=2)
        self.launch.assert_not_called()
        self.assertFalse(batch.location(offline["fingerprint"]).exists())

    def test_runner_change_invalidates_batch(self):
        bg.runner(self.root).write_bytes(b"changed")
        self.cli(self.path, "--root", self.root, "--approve", self.key, code=2)
        self.launch.assert_not_called()
        self.assertFalse(batch.location(self.key).exists())

    def test_bound_approval(self):
        self.cli(self.path, "--approve", self.key, code=2)
        self.cli(self.path, "--root", self.home, "--approve", self.key, code=2)
        self.path.write_text(json.dumps([SHAFT, {}]))
        self.cli(self.path, "--root", self.root, "--approve", self.key, code=2)
        self.launch.assert_not_called()
        self.assertFalse(batch.location(self.key).exists())

    def test_strict_input(self):
        for raw in (
            '[{"length":30,"length":20}]',
            '[{"height":NaN}]',
            '[{"width":true}]',
            '[{"params":{}}]',
            '[{"output":"private"}]',
            "[]",
            "{}",
            json.dumps([{}] * 13),
            " " * 32769,
        ):
            self.path.write_text(raw, encoding="utf8")
            self.cli(self.path, code=2)
        self.launch.assert_not_called()

    def test_serial_and_deduplicated(self):
        events = []

        def launch(cmd, **kwargs):
            self.assertEqual(cmd[1], "-E")
            self.assertEqual(cmd[-3], bg.runner_binding(bg.runner(self.root)))
            task = cmd[-2]
            events.append(("spawn", task))
            request = bg.shapes.read_json(bg.folder(task) / "request.json")
            self.assertEqual(bg.shapes.digest(request), cmd[-1])

        self.launch.side_effect = launch

        def poll(task, details):
            self.assertTrue(details)
            self.assertEqual(batch.status(self.key)["jobs"][-1]["task_id"], task)
            events.append(("finish", task))
            request = bg.shapes.read_json(bg.folder(task) / "request.json")
            return {
                "task_id": task,
                "state": "completed",
                "shape": request.get("shape", "box"),
                "dimensions_mm": request.get("params", request),
                "artifact_integrity": "matched",
                "artifact_sha256": task * 2,
            }

        with patch.object(bg, "status", side_effect=poll):
            record = self.cli(self.path, "--root", self.root, "--approve", self.key)
        self.assertEqual(record["state"], "completed")
        self.assertEqual([e[0] for e in events], ["spawn", "finish", "spawn", "finish"])
        self.assertEqual(self.cli("--status", self.key)["jobs"], record["jobs"])
        for item in record["jobs"]:
            self.assertEqual(item["artifact_sha256"], item["task_id"] * 2)
        self.cli(self.path, "--root", self.root, "--approve", self.key, code=2)
        self.assertEqual(self.launch.call_count, 2)

    def test_stop(self):
        def poll(key, _details):
            self.assertTrue(self.cli("--stop", self.key)["stop_requested"])
            return {
                "task_id": key,
                "state": "completed",
                "shape": "box",
                "dimensions_mm": {"l": 40, "w": 30, "h": 20},
                "artifact_integrity": "matched",
                "artifact_sha256": "b" * 64,
            }

        with patch.object(bg, "status", side_effect=poll):
            self.assertEqual(self.execute()["state"], "stopped")
        self.assertEqual(self.launch.call_count, 1)
        self.assertEqual(batch.status(self.key)["jobs"][0]["state"], "completed")

    def test_timeout(self):
        with (
            patch.object(batch, "submit", return_value=TASK) as submit,
            patch.object(batch, "DEADLINE", 0),
        ):
            self.assertEqual(self.execute()["state"], "timeout")
        submit.assert_called_once()
        self.assertEqual(batch.status(self.key)["jobs"][0]["task_id"], TASK)

    def test_interruption(self):
        with patch.object(batch, "submit", side_effect=KeyboardInterrupt):
            self.assertEqual(self.execute()["state"], "unknown")
        with self.assertRaises(FileExistsError):
            self.execute()
        self.launch.assert_not_called()

    def test_failed_receipt(self):
        with (
            patch.object(batch, "submit", return_value=TASK) as submit,
            patch.object(
                bg, "status", return_value={"task_id": TASK, "state": "failed"}
            ),
        ):
            self.assertEqual(self.execute()["state"], "failed")
        submit.assert_called_once()
        self.assertEqual(batch.status(self.key)["state"], "failed")

    def test_wait_states(self):
        for state in ("unknown", "interrupted", "failed"):
            with patch.object(
                bg,
                "status",
                side_effect=[
                    {"task_id": TASK, "state": "queued"},
                    {"task_id": TASK, "state": "running"},
                    {"task_id": TASK, "state": state},
                ],
            ):
                self.assertEqual(batch.wait_for_job(TASK, SHAFT), state)

    def test_mismatched_receipt(self):
        with patch.object(
            bg,
            "status",
            return_value={
                "task_id": TASK,
                "state": "completed",
                "shape": "shaft",
                "dimensions_mm": {},
                "artifact_integrity": "matched",
                "artifact_sha256": "b" * 64,
            },
        ):
            self.assertEqual(batch.wait_for_job(TASK, SHAFT), "unknown")

    def test_require_verified_digest(self):
        receipt = {
            "task_id": TASK,
            "state": "completed",
            "shape": "shaft",
            "dimensions_mm": SHAFT["params"],
        }
        for extra in (
            {},
            {"artifact_sha256": "a" * 64},
            {"artifact_integrity": "matched"},
            {"artifact_integrity": "legacy_unverified", "artifact_sha256": "f" * 64},
            *(
                {"artifact_integrity": "matched", "artifact_sha256": digest}
                for digest in (None, 1, "f" * 63, "f" * 65, "A" * 64, "z" * 64)
            ),
        ):
            with self.subTest(extra=extra), patch.object(
                bg, "status", return_value={**receipt, **extra}
            ):
                job = {}
                self.assertEqual(batch.wait_for_job(TASK, SHAFT, job=job), "unknown")
                self.assertNotIn("artifact_sha256", job)

    def test_legacy_completion_stops_batch(self):
        with (
            patch.object(batch, "submit", return_value=TASK) as submit,
            patch.object(
                bg,
                "status",
                return_value={
                    "task_id": TASK,
                    "state": "completed",
                    "shape": "box",
                    "dimensions_mm": {"l": 40, "w": 30, "h": 20},
                    "artifact_integrity": "legacy_unverified",
                },
            ),
        ):
            self.assertEqual(self.execute()["state"], "unknown")
        submit.assert_called_once()
        saved = batch.status(self.key)
        self.assertEqual(saved["state"], "unknown")
        self.assertEqual(len(saved["jobs"]), 1)
        self.assertEqual(saved["jobs"][0]["state"], "unknown")
        self.assertNotIn("artifact_sha256", saved["jobs"][0])

    def test_bad_id(self):
        self.cli("--stop", "../job", code=2)
        self.cli("--status", "a" * 62, code=2)
