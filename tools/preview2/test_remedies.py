"""Offline diagnostic guidance regressions. No NX or live grants required."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from remedies import instructions


class Remedies(unittest.TestCase):
    def setUp(self):
        self.front = dict(next_action="check_read_only_grant", read_grant="unconfirmed")
        self.back = dict(runner_present=True, execution="not_run", license="unverified")

    def advice(self):
        return instructions(dict(foreground=self.front, background=self.back))

    def test_foreground_routing(self):
        for action in ("check_read_only_grant", "update_read_only_bridge",
                       "resolve_session_mismatch", "recheck_session_and_part",
                       "select_session", "start_matching_nx", "open_test_part"):
            self.front["next_action"] = action
            front, back = self.advice()
            self.assertEqual((front["scope"], front["code"]), ("foreground", action))
            self.assertEqual((back["scope"], back["code"]), ("background", "not_run"))

    def test_discovery(self):
        self.assertEqual(instructions({"next_action": "select_installation"})[0]["code"],
                         "select_installation")

    def test_missing_or_redirected_runner(self):
        self.back["runner_present"] = False
        self.assertEqual(self.advice()[1]["code"], "check_runner_path")
        self.back.update(runner_present=True, next_action="check_runner_path")
        self.assertEqual(self.advice()[1]["code"], "check_runner_path")

    def test_background_failures(self):
        for error in ("timeout", "runner_error", "unconfirmed"):
            self.back.update(execution=error, next_action="inspect_runner_no_auto_retry")
            action = self.advice()[1]
            self.assertEqual(action["code"], error)
            self.assertIn("不要自动重试", action["message"])

    def test_empty_session(self):
        self.back.update(execution="empty_session_verified", license="session_only")
        fg, bg = self.advice()
        self.assertEqual(fg["code"], "check_read_only_grant")
        self.assertEqual(bg["code"], "empty_session_verified")
        self.assertIn("建模许可", bg["message"])
        self.assertIn("待核实", bg["message"])

    def test_readiness_needs_evidence(self):
        self.front.update(next_action="read_only_ready", connected=True, work_part=True,
                          units="mm", units_api="verified", bodies_api="verified", body_count=0)
        self.assertEqual(self.advice()[0]["code"], "manual_review")
        self.front["read_grant"] = "confirmed"
        self.assertEqual(self.advice()[0]["code"], "read_only_ready")
        self.front["body_count"] = False
        self.assertEqual(self.advice()[0]["code"], "manual_review")

    def test_unknown_does_not_echo_data(self):
        for report in [None, {}, {"schema": 2}, {"next_action": ["private"]},
                       {"foreground": None, "background": {"execution": "private"}}]:
            result = instructions(report)
            self.assertNotIn("private", str(result))
            for item in result:
                self.assertEqual(set(item), {"code", "scope", "message"})
                self.assertEqual(item["code"], "manual_review")


if __name__ == "__main__":
    unittest.main()
