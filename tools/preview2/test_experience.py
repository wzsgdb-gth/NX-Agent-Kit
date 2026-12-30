"""Offline Preview 02.4. Never start NX or use a real profile."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import experience as xp
import local_profile as lp
import test_local_profile as fixtures


class Experience(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.LocalProfile()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.a, self.b = self.fx.a, self.fx.b
        self.store = self.fx.store
        self.rev = self.fx.enable(self.a)
        self.record = self.store / "experience" / (self.rev + ".json")
        self.probe = self.enterContext(patch.object(lp.diag, "background_probe"))
        self.probe.return_value = dict(execution="empty_session_verified", license="session_only",
                                       embedded_python=[3, 7, 1], next_action="modeling_not_tested")

    def connected(self, row, pid, conflict=None):
        report = self.fx.inspect(row, pid, conflict)
        report["foreground"].update(connected=True, read_grant="confirmed", work_part=True,
                                    body_count=127, units="mm", units_api="verified",
                                    bodies_api="verified", next_action="read_only_ready",
                                    work_part_tag="private-tag", session_pid=pid, profile="private-grant")
        return report

    def snapshot(self):
        return {p: (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.store.rglob("*") if p.is_file()}

    def test_recall_does_not_observe_or_start_background(self):
        self.fx.diag.side_effect = self.connected
        before = self.snapshot()
        result = xp.recall(self.store)
        self.assertEqual(result["revision"], self.rev)
        self.assertTrue(result["live_part_read_verified"])
        self.assertNotIn("foreground", result["history"])
        self.assertEqual(self.snapshot(), before)
        xp.observe(self.store)
        self.probe.assert_not_called()

    def test_history_does_not_restore_grant(self):
        self.fx.diag.side_effect = self.connected
        result = xp.observe(self.store)
        self.assertTrue(result["live_part_read_verified"])
        self.assertIn("foreground", result["history"])
        self.assertNotIn("background", result["history"])
        self.fx.diag.side_effect = self.fx.inspect
        before = self.snapshot()
        recalled = xp.recall(self.store)
        self.assertFalse(recalled["live_part_read_verified"])
        self.assertEqual(recalled["history"], result["history"])
        self.assertEqual(before, self.snapshot())
        self.probe.assert_not_called()

    def test_persist_only_portable_evidence(self):
        self.fx.diag.side_effect = self.connected
        xp.observe(self.store, background_root=self.a)
        raw = json.dumps(json.loads(self.record.read_bytes()), ensure_ascii=False)
        for value in ("private-tag", "private-grant", "body_count", "work_part_tag",
                      "session_pid", "read_grant", self.a.parent.name):
            self.assertNotIn(value, raw)

    def test_documentation_is_not_probe_evidence(self):
        def documented(*args, **kwargs):
            report = self.fx.inspect(*args, **kwargs)
            report["documentation"] = {"Part.Bodies":"documented", "BasePart.PartUnits":"documented"}
            return report
        self.fx.diag.side_effect = documented
        result = xp.observe(self.store)
        self.assertFalse(result["live_part_read_verified"])
        self.assertNotIn("foreground", result["history"])
        self.assertNotIn("background", result["history"])
        self.probe.assert_not_called()

    def test_explicit_empty_session_only(self):
        result = xp.observe(self.store, background_root=self.a)
        self.probe.assert_called_once_with(self.a)
        self.assertIn("background", result["history"])
        self.assertNotIn("foreground", result["history"])
        self.assertFalse(result["live_part_read_verified"])
        self.assertEqual(xp.recall(self.store)["history"], result["history"])
        self.probe.assert_called_once_with(self.a)

    def test_wrong_or_relative_root_declined(self):
        before = self.snapshot()
        for root in (self.b, Path("relative")):
            with self.subTest(root=root), self.assertRaises(ValueError):
                xp.observe(self.store, background_root=root)
        self.probe.assert_not_called()
        self.assertEqual(before, self.snapshot())

    def test_failed_probe_does_not_create_success(self):
        self.probe.return_value = {"execution":"runner_error", "next_action":"inspect_runner_no_auto_retry"}
        result = xp.observe(self.store, background_root=self.a)
        self.assertNotIn("background", result["history"])
        self.probe.assert_called_once_with(self.a)

    def test_failed_checks_keep_last_success(self):
        self.fx.diag.side_effect = self.connected
        history = xp.observe(self.store, background_root=self.a)["history"]
        self.fx.diag.side_effect = self.fx.inspect
        self.probe.return_value = {"execution":"timeout", "next_action":"inspect_runner_no_auto_retry"}
        result = xp.observe(self.store, background_root=self.a)
        self.assertFalse(result["live_part_read_verified"])
        for scope in ("foreground", "background"):
            self.assertEqual(history[scope], result["history"][scope])
            self.assertEqual(history[scope], xp.recall(self.store)["history"][scope])

    def test_probe_cannot_span_installation_change(self):
        def change(root):
            (root / "NXBIN/run_journal.exe").write_text("replacement")
            return self.probe.return_value
        self.probe.side_effect = change
        with self.assertRaises(ValueError):
            xp.observe(self.store, background_root=self.a)
        self.assertFalse(self.record.exists())

    def test_refresh_foreground_after_wait(self):
        self.fx.diag.side_effect = self.connected
        def revoke(root):
            self.fx.diag.side_effect = self.fx.inspect
            return self.probe.return_value
        self.probe.side_effect = revoke
        result = xp.observe(self.store, background_root=self.a)
        self.assertFalse(result["live_part_read_verified"])
        self.assertEqual(result["recorded"], ["background"])

    def test_find_matches_only_exact_previous_installation(self):
        xp.observe(self.store, background_root=self.a)
        second = self.fx.enable(self.b)
        result = xp.find(self.store, self.a)
        self.assertEqual(result["revision"], self.rev)
        self.assertEqual(result["next_action"], "review_candidate")
        self.assertIn("background", result["history"])
        self.assertEqual(lp.pointer(self.store)[0], second)
        self.fx.versions[self.a] = "1872.1501"
        self.assertEqual(xp.find(self.store,self.a)["next_action"], "prepare_profile")
        self.probe.assert_called_once()

    def test_document_changed(self):
        xp.observe(self.store, background_root=self.a)
        (self.a / "NXBIN/managed/NXOpen.xml").write_bytes(b"changed")
        result = xp.recall(self.store)
        self.assertEqual(result["history_lookup"], "changed")
        self.assertEqual(result["history"], {})

    def test_corrupt_record_stops_before_probe(self):
        xp.observe(self.store, background_root=self.a)
        data = json.loads(self.record.read_bytes())
        data["history"]["background"]["embedded_python"][0] = 99
        self.record.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            xp.observe(self.store,background_root=self.a)
        self.probe.assert_called_once()

    def test_build_change_prevents_reuse(self):
        self.fx.diag.side_effect = self.connected
        xp.observe(self.store)
        self.fx.versions[self.a] = "1872.1501"
        for operation in (xp.recall, xp.observe):
            with self.subTest(operation=operation.__name__), self.assertRaises(ValueError):
                operation(self.store)
        self.fx.diag.side_effect = self.fx.inspect
        self.assertNotEqual(self.rev, self.fx.enable(self.a))
        self.assertNotIn("foreground", xp.recall(self.store)["history"])

    def test_installations_have_distinct_history(self):
        first = xp.observe(self.store, background_root=self.a)
        second = self.fx.enable(self.b)
        self.assertEqual(xp.recall(self.store)["revision"], second)
        self.assertNotIn("background", xp.recall(self.store)["history"])
        self.fx.diag.side_effect = self.connected
        self.assertIn("foreground", xp.observe(self.store)["history"])
        lp.rollback(self.store)
        self.assertEqual(xp.recall(self.store)["history"], first["history"])
        self.probe.assert_called_once_with(self.a)


if __name__ == "__main__":
    unittest.main()
