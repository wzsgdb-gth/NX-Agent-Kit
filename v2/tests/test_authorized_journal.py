import ast
import asyncio
import json
import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import authorized_journal as aj
import execution_modes as modes
import task_journal as tasks


class Authorized(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "NX1872"
        self.enterContext(patch.dict(os.environ, {"UGII_BASE_DIR": str(self.root)}))
        exe = self.root / "NXBIN/ugraf.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.session = Mock()
        self.nx = Mock()
        self.part = Mock(
            Tag=42, PartUnits=self.nx.BasePart.Units.Millimeters, Bodies=[]
        )
        self.session.Parts.Work = self.session.Parts.Display = self.part
        self.caps = {
            "session_pid": os.getpid(),
            "work_part_tag": "42",
            "work_part": True,
            "installation_id": modes.installation_id(self.root),
        }
        self.enterContext(
            patch.object(modes.channel, "query", return_value={"result": self.caps})
        )
        self.source = self.home / "plan.json"
        self.ops = [
            {"op": "sphere", "params": {"d": 20, "center": [0, 0, 0]}},
            {"op": "box", "params": {"origin": [30, 0, 0], "l": 3, "w": 4, "h": 5}},
        ]
        self.source.write_text(json.dumps({"ops": self.ops}))
        self.apply = self.enterContext(patch.object(aj.production, "apply"))
        self.approve = Mock(return_value=True)
        self.pending = tasks.ticket()

    def stage(self, resident=None):
        digest = modes.inspect_plan(self.root, self.source, resident)["digest"]
        grant = modes.issue(self.root, self.source, digest, resident)
        self.server = modes.create(self.root, "batch", grant, resident)
        response = asyncio.run(self.server.call_tool("stage_reviewed_batch", {}))[1]
        self.assertEqual(response["journal"], "authorized_journal.py")
        self.task = response["task_id"]
        self.stamp = modes.grant_path(grant).parent / (self.task + ".staged")

    def play(self):
        return aj.run(self.nx, self.session, self.approve)

    def test_syntax(self):
        ast.parse(Path(aj.__file__).read_text(encoding="utf8"), feature_version=(3, 7))

    def test_complete_and_once(self):
        self.stage()
        raw = self.pending.read_bytes()
        with self.assertRaises(ValueError):
            tasks.run(self.nx, self.session, self.approve)
        self.assertEqual(self.play(), {"state": "completed", "verified_steps": 2})
        self.assertEqual(tasks.task_status(self.task)["verified_steps"], 2)
        self.approve.assert_called_once()
        self.assertEqual(
            json.loads(self.approve.call_args.args[1])["params"]["ops"], self.ops
        )
        self.pending.write_bytes(raw)
        with self.assertRaises(FileExistsError):
            self.play()
        self.assertEqual(self.apply.call_count, 2)
        self.session.UndoToMark.assert_not_called()

    def test_unknown_source(self):
        job = {
            "op": "production",
            "kind": "script",
            "params": {"part": "42", "ops": self.ops},
        }
        tasks.stage(job)
        with self.assertRaises(ValueError):
            self.play()
        self.assertTrue(self.pending.exists())
        self.approve.assert_not_called()

    def test_tamper(self):
        self.stage()
        data = json.loads(self.pending.read_bytes())
        data["job"]["params"]["ops"][0]["params"]["d"] = 30
        self.pending.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.play()
        self.approve.assert_not_called()

    def test_missing_approval(self):
        self.stage()
        self.stamp.unlink()
        with self.assertRaises(ValueError):
            self.play()
        self.assertTrue(self.pending.exists())

    def test_decline(self):
        self.stage()
        self.approve.return_value = False
        self.assertEqual(self.play()["state"], "cancelled")
        self.apply.assert_not_called()
        self.session.SetUndoMark.assert_not_called()

    def test_expired(self):
        self.stage()
        with patch.object(aj.time, "time", return_value=time.time() + 901):
            self.assertEqual(self.play()["state"], "expired")
        self.approve.assert_not_called()

    def test_wrong_process(self):
        self.caps["session_pid"] += 1
        self.stage()
        self.assertEqual(self.play()["reason"], "wrong_session")
        self.apply.assert_not_called()

    def test_wrong_installation(self):
        self.stage()
        with patch.dict(os.environ, {"UGII_BASE_DIR": str(self.home)}):
            self.assertEqual(self.play()["state"], "failed")
        self.approve.assert_not_called()

    def test_work_changed(self):
        self.stage()

        def change(*_):
            self.part.Tag = 44
            return True

        self.approve.side_effect = change
        self.assertEqual(self.play()["reason"], "wrong_part")
        self.apply.assert_not_called()

    def test_revoke(self):
        self.stage()
        aj.control(self.task, "revoke")
        self.assertEqual(self.play()["reason"], "revoked")
        self.approve.assert_not_called()

    def test_stop_after_one(self):
        self.stage()
        self.apply.side_effect = lambda *_: aj.control(self.task, "stop")
        result = self.play()
        self.assertEqual(result["state"], "rolled_back")
        self.assertEqual(result["reason"], "stopped")
        self.assertEqual(aj.control(self.task, "status"), result)
        self.apply.assert_called_once()
        self.session.UndoToMark.assert_called_once()

    def test_failure(self):
        self.stage()
        self.apply.side_effect = [None, RuntimeError("secret")]
        result = self.play()
        self.assertEqual(result["state"], "rolled_back")
        self.assertEqual(result["failed_item"], 2)
        self.assertNotIn("secret", json.dumps(result))
        self.session.UndoToMark.assert_called_once()

    def test_undo_uncertain(self):
        self.stage()
        self.apply.side_effect = RuntimeError()
        self.session.UndoToMark.side_effect = RuntimeError()
        self.assertEqual(self.play()["state"], "rollback_uncertain")
        self.session.UndoToMark.assert_called_once()

    def test_resident(self):
        with patch.object(
            modes.resident_client,
            "ask",
            return_value={"result": dict(self.caps, connected=True)},
        ):
            self.stage("res" + "a" * 24)
        self.assertEqual(self.play()["state"], "completed")
