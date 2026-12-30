"""Offline contract for one fixed, rollback-only P9 flange preview."""
import json
import math
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, Mock, call

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import front


class FakeWriter(front.PreviewWriter):
    """Public Writer API only. No socket, CLI, NX or filesystem side effects."""
    def __init__(self):
        self.live = self
        self.pinned = {"protocol": 2}
        self.profile = "res" + "b" * 24
        self.before = dict(connected=True, work_part=True, writer="p9-v2", preview_only=True, hole_measurement=True,
                           session_pid=7201, work_part_tag="12345", seq=7,
                           locked=False, remaining=143, bodies=0, undo=False)
        self.after = dict(self.before, seq=8, remaining=142)
        self.step = dict(shape="flange", tag="87654", bounds_mm=[-40,-40,0,40,40,10],
                         cylinders=[[0,0,80,0,10,1], [0,0,30,0,10,-1],
                                    [30,0,8,0,10,-1], [0,30,8,0,10,-1],
                                    [-30,0,8,0,10,-1], [0,-30,8,0,10,-1]],
                         volume_mm3=13110 * math.pi)
        self.outcome = dict(state="rolled_back_preview", bodies=0, steps=[self.step])
        self.submissions = []
        self.lookups = []
        self.status_calls = 0

    def ask(self, method):
        if method != "nx_status":
            raise AssertionError("expected status only")
        self.status_calls += 1
        return {"result": (self.after if self.submissions else self.before).copy()}

    def submit(self, key, seq, mode, steps):
        self.submissions.append((key, seq, mode, steps))
        return dict(id=key, seq=seq, state="submitted")

    def recover(self, seq):
        self.lookups.append(seq)
        return {"id": self.submissions[0][0], "seq": seq, **self.outcome}


class PreviewBuildIdentity(unittest.TestCase):
    def setUp(self):
        self.key = "a1"*32
        self.status = FakeWriter().before
        self.writer = object.__new__(front.PreviewWriter)
        self.writer.live = Mock(pinned={"protocol": 2})
        self.writer.profile = "res" + "b"*24
        self.writer.folder = MagicMock()
        self.writer.expected_preview_key = self.key

    def test_part_changed_on_final_read(self):
        self.writer.live.ask.side_effect = [
            {"result": state, "preview_key": self.key}
            for state in (self.status, dict(self.status, work_part_tag="8888"))]
        answer = front.preview((HERE / "flange.json").read_bytes(), self.writer, allow_preview=True)
        self.assertEqual(answer["status"], "uncertain")
        self.assertEqual(self.writer.live.ask.call_count, 2)
        self.assertEqual(self.writer.folder.mock_calls, [])
        self.assertIsNone(self.writer.publication_status)

    def test_only_outer_reply_can_identify_build(self):
        for reply in ({"result": dict(self.status, preview_key=self.key)},
                      {"result": self.status, "preview_key": self.key, "error": "expired"},
                      {"result": self.status, "preview_key": self.key.upper()},
                      {"result": self.status, "preview_key": True}):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                self.writer.live.ask.return_value = reply
                self.writer.status()

    def test_submit_rechecks_build_before_reserving_id(self):
        for fields in ({}, {"preview_key": "b"*64}, {"preview_key": self.key, "error": "expired"}):
            with self.subTest(fields=fields):
                ask = self.writer.live.ask
                ask.reset_mock()
                ask.side_effect = [{"result": self.status, "preview_key": self.key},
                                   {"result": self.status, **fields}]
                self.assertEqual(self.writer.status(), self.status)
                with self.assertRaises(ValueError):
                    self.writer.submit("a"*32, 7, "preview", [{"shape": "flange"}])
                self.assertEqual(ask.call_args_list, [call("nx_status")]*2)
                self.assertEqual(self.writer.folder.mock_calls, [])


class ForegroundPreview(unittest.TestCase):
    def setUp(self):
        self.raw = (HERE / "flange.json").read_bytes()

    def check(self, writer, status, *, timeout=15):
        result = front.preview(self.raw, writer, allow_preview=True, timeout=timeout)
        self.assertEqual(result["status"], status, result)
        self.assertIs(result["retry_allowed"], False)
        self.assertEqual(result["request_id"], json.loads(self.raw)["request_id"])
        json.dumps(result, allow_nan=False)
        if status == "rejected":
            self.assertEqual(writer.submissions, [])
            self.assertEqual(writer.lookups, [])
        else:
            self.assertEqual(len(writer.submissions), 1)
            key, seq, mode, steps = writer.submissions[0]
            self.assertRegex(key, r"^[a-f0-9]{32}$")
            self.assertEqual((seq, mode, steps), (7, "preview", [{"shape": "flange"}]))
            self.assertTrue(all(i == 7 for i in writer.lookups))
        return result

    def test_single_fixed_preview_and_rollback(self):
        writer = FakeWriter()
        result = self.check(writer, "rolled_back")
        self.assertEqual(writer.lookups, [7])
        self.assertGreaterEqual(writer.status_calls, 2)
        self.assertEqual(result["measured"]["bounds_mm"], writer.step["bounds_mm"])
        self.assertEqual(result["measured"]["cylinders"], writer.step["cylinders"])
        self.assertAlmostEqual(result["measured"]["volume_mm3"], writer.step["volume_mm3"])

    def test_explicit_grant_required(self):
        for kwargs in ({}, {"allow_preview": False}, {"allow_preview": 1},
                       {"allow_preview": "true"}):
            with self.subTest(kwargs=kwargs):
                writer = FakeWriter()
                result = front.preview(self.raw, writer, **kwargs)
                self.assertEqual(result["status"], "rejected")
                self.assertIs(result["retry_allowed"], False)
                self.assertEqual(writer.submissions, [])
                self.assertEqual(writer.lookups, [])

    def test_wrong_plan_cannot_fall_back(self):
        data = json.loads(self.raw)
        data["params"]["od"] = 90
        for raw in (json.dumps(data).encode(), b"{}", b"bad"):
            with self.subTest(raw=raw):
                writer = FakeWriter()
                result = front.preview(raw, writer, allow_preview=True)
                self.assertEqual(result["status"], "rejected")
                self.assertEqual(writer.submissions, [])

    def test_require_preview_only_bridge(self):
        for flag in (None, False, 1, "true"):
            with self.subTest(flag=flag):
                writer = FakeWriter()
                if flag is None:
                    del writer.before["preview_only"]
                else:
                    writer.before["preview_only"] = flag
                self.check(writer, "rejected")
        writer = FakeWriter()
        writer.pinned["protocol"] = 1
        self.check(writer, "rejected")

    def test_legacy_bridge_never_submits(self):
        writer = FakeWriter()
        del writer.before["hole_measurement"]
        self.check(writer, "rejected")

    def test_invalid_initial_state(self):
        for change in (dict(connected=False), dict(work_part=False), dict(locked=True),
                       dict(remaining=0), dict(bodies=1), dict(writer="p9-v1"),
                       dict(seq=256), dict(seq=True), dict(work_part_tag="")):
            with self.subTest(change=change):
                writer = FakeWriter()
                writer.before.update(change)
                self.check(writer, "rejected")

    def test_target_or_budget_changed_after_submit(self):
        for change in (dict(hole_measurement=False), dict(preview_only=False), dict(work_part_tag="4321"), dict(session_pid=7202),
                       dict(work_part=False), dict(locked=True), dict(bodies=1),
                       dict(seq=9), dict(remaining=143), dict(remaining=141)):
            with self.subTest(change=change):
                writer = FakeWriter()
                writer.after.update(change)
                self.check(writer, "uncertain")

    def test_invalid_or_mismatched_receipt(self):
        for change in (dict(id="not-the-request"), dict(seq=3), dict(state="completed"),
                       dict(state="rollback_uncertain"), dict(bodies=1), dict(steps=[]),
                       dict(manual_review=True), dict(locked=True)):
            with self.subTest(change=change):
                writer = FakeWriter()
                writer.outcome.update(change)
                self.check(writer, "uncertain")

    def test_invalid_step(self):
        for change in (dict(cylinders=[]), dict(shape="shaft"), dict(volume_mm3=1), dict(volume_mm3=float("nan")),
                       dict(bounds_mm=[0,-40,0,80,40,10]), dict(bounds_mm=[-40,-40,0])):
            with self.subTest(change=change):
                writer = FakeWriter()
                writer.step.update(change)
                self.check(writer, "uncertain")
        writer = FakeWriter()
        writer.outcome["steps"].append(writer.step.copy())
        self.check(writer, "uncertain")

    def test_submission_failure_does_not_republish(self):
        writer = FakeWriter()
        submit = writer.submit
        def interrupted(*args, **kwargs):
            submit(*args, **kwargs)
            raise OSError("ambiguous publication")
        writer.submit = interrupted
        self.check(writer, "uncertain")

    def test_unconfirmed_deadline(self):
        writer = FakeWriter()
        writer.outcome = dict(state="unconfirmed", stop_requested=False)
        self.check(writer, "uncertain", timeout=1)
        self.assertTrue(writer.lookups)


if __name__ == "__main__":
    unittest.main()
