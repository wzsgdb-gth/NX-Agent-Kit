"""Preview grant shutdown with temporary registrations, scripted exchange and virtual time."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import preview_release as release
from resident import session


class PreviewRelease(TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        self.root = home / "NX"
        self.root.mkdir()
        self.pid = 705
        self.key = "ac" * 32
        self.profile = self.register("a")
        self.path = session.channel.state_path(self.profile)
        (self.path.parent / ("p9-" + self.profile)).mkdir()
        self.status = dict(connected=True, work_part=True, work_part_tag="314",
                           writer="p9-v2", preview_only=True, hole_measurement=True,
                           shaft_measurement=True, session_pid=self.pid, seq=2,
                           remaining=148, bodies=0, locked=False, undo=False)
        self.second = {}
        self.reply = dict(result=dict(release_requested=True, model_modified=False))
        self.calls = []
        self.enterContext(patch.object(session, "exchange", side_effect=self.exchange))
        self.clock = self.enterContext(patch.object(release, "time"))
        self.now = 0
        self.clock.monotonic.side_effect = lambda: self.now
        self.clock.sleep.side_effect = self.sleep
        self.remove_at = 0.1

    def register(self, digit):
        value = digit * 64
        profile = "res" + hashlib.sha256(bytes.fromhex(value)).hexdigest()[:24]
        path = session.channel.state_path(profile)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict(protocol=2, pid=self.pid, port=2345, secret=value,
                                        installation_id=session.installation(self.root))))
        return profile

    def exchange(self, descriptor, method):
        self.calls.append(method)
        if method == "nx_status":
            reply = dict(profile=self.profile, preview_key=self.key, result=self.status.copy())
            if len(self.calls) == 2:
                reply.update(self.second)
            return reply
        self.assertEqual(method, "nx_release")
        if isinstance(self.reply, Exception):
            raise self.reply
        # Until the old entry disappears a strict directory scan cannot be trusted.
        self.path.write_bytes(b"")
        return dict(profile=self.profile, **self.reply)

    def sleep(self, seconds):
        self.now += seconds
        if self.now >= self.remove_at:
            self.path.unlink(missing_ok=True)

    def check(self, sequence=2):
        return release.check(self.root, self.pid, self.profile, self.key, sequence)

    def test_wait_for_removal_then_probe_original_descriptor(self):
        with patch.object(release.lifecycle, "_removed", wraps=release.lifecycle._removed) as removed:
            self.assertEqual(self.check(), dict(sequence=2, remaining=148, bodies=0,
                             consistent_reads=2, endpoint_removed=True, new_request_rejected=True))
            removed.assert_called_once()
            root, live = removed.call_args.args
            self.assertEqual((root, live.profile), (self.root, self.profile))
            self.assertTrue(live.closed)
            self.assertEqual(live.pinned["pid"], self.pid)
        self.assertFalse(self.path.exists())
        self.assertGreaterEqual(self.now, self.remove_at)
        self.assertEqual(self.calls, ["nx_status", "nx_status", "nx_release"])

    def test_exhausted_budget_still_releasable(self):
        self.status.update(seq=255, remaining=0)
        self.assertEqual(self.check(255)["remaining"], 0)
        self.assertEqual(self.calls.count("nx_release"), 1)

    def test_release_before_first_preview(self):
        self.status.update(seq=0, remaining=150)
        self.assertEqual(self.check(0)["sequence"], 0)

    def test_stale_or_invalid_sequence(self):
        for value in (1, 3, 2.0, True, "2", None, -1, 256):
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.check(value)
        self.assertNotIn("nx_release", self.calls)

    def test_changed_status_or_build(self):
        for change in (dict(result=dict(self.status, work_part_tag="315")),
                       dict(result=dict(self.status, seq=3, remaining=147)),
                       dict(preview_key="b" * 64), dict(preview_key=None)):
            self.calls.clear()
            self.second = change
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.check()
            self.assertEqual(self.calls, ["nx_status", "nx_status"])

    def test_ineligible_state(self):
        for field, value in (("bodies", 1), ("locked", True), ("undo", True),
                             ("shaft_measurement", False), ("remaining", False)):
            with self.subTest(field=field), patch.dict(self.status, {field: value}), self.assertRaises(ValueError):
                self.check()
        self.assertNotIn("nx_release", self.calls)

    def test_ambiguous_registration(self):
        self.register("b")
        with self.assertRaises(ValueError):
            self.check()
        self.assertNotIn("nx_release", self.calls)

    def test_no_replay_on_uncertain_or_malformed_receipt(self):
        for reply in (session.ConnectFailed(), TimeoutError(), dict(error="denied"),
                      dict(preview_key=self.key, result=dict(release_requested=True, model_modified=False)),
                      dict(result=dict(release_requested=True, model_modified=True)),
                      dict(result=dict(release_requested=1, model_modified=False))):
            self.calls.clear()
            self.register("a")
            self.reply = reply
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                self.check()
            self.assertEqual(self.calls.count("nx_release"), 1)

    def test_timeout_no_replay(self):
        self.remove_at = 60
        with self.assertRaises(ValueError):
            self.check()
        self.assertTrue(self.path.exists())
        self.assertAlmostEqual(self.now, 5, delta=0.1)
        self.assertEqual(self.calls.count("nx_release"), 1)

    def test_new_grant_on_same_pid_during_removal(self):
        def replace(seconds):
            self.sleep(seconds)
            if not self.path.exists():
                self.register("b")

        self.clock.sleep.side_effect = replace
        with self.assertRaises(ValueError):
            self.check()
        self.assertFalse(self.path.exists())
        self.assertEqual(self.calls.count("nx_release"), 1)

    def test_unverified_probe_never_success(self):
        with patch.object(release.lifecycle, "_removed", side_effect=ValueError), self.assertRaises(ValueError):
            self.check()
        self.assertEqual(self.calls.count("nx_release"), 1)
