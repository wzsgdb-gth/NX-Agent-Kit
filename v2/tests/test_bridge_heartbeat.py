"""Offline heartbeat tests using real Session validation and a simulated exchange."""
import hashlib
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import bridge_heartbeat as heartbeat


class Heartbeat(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("offline only")))
        session = heartbeat.session
        self.endpoint = dict(port=12345, secret="1"*64, protocol=2, pid=73,
                             installation_id=session.installation(self.root))
        self.profile = "res"+hashlib.sha256(bytes.fromhex(self.endpoint["secret"])).hexdigest()[:24]
        self.path = session.channel.state_path(self.profile)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.endpoint))
        self.key = "b"*32
        self.preview_key = "a"*64
        self.readonly = dict(connected=True, session_pid=73, bridge_build=self.key,
                             work_part=True, work_part_tag="62", units="mm")
        self.preview = dict(connected=True, session_pid=73, work_part=True, work_part_tag="77",
                            writer="p9-v2", preview_only=True, shaft_measurement=True,
                            hole_measurement=True, remaining=150, bodies=0, undo=False, locked=False, seq=0)
        self.calls = []
        self.answers = []
        self.enterContext(patch.object(session, "exchange", side_effect=self.exchange))

    def exchange(self, endpoint, method):
        self.assertEqual(endpoint, self.endpoint)
        self.assertEqual(method, "nx_status")
        self.calls.append(method)
        reply = self.answers.pop(0)
        if callable(reply):
            reply = reply()
        return dict(profile=self.profile, **reply)

    def check(self, channel, key):
        return heartbeat.check(self.root, 73, self.profile, channel, key)

    def reject(self, channel, key):
        with self.assertRaisesRegex(ValueError, "^bridge_heartbeat_unverified$"):
            self.check(channel, key)

    def test_readonly_with_and_without_part(self):
        for status in (self.readonly, dict(self.readonly, work_part=False, work_part_tag=None, units=None)):
            self.calls.clear()
            self.answers = [dict(result=status)]*2
            self.assertEqual(self.check("readonly", self.key),
                             {"status": "readonly_verified", "build_verified": True})
            self.assertEqual(self.calls, ["nx_status"]*2)

    def test_preview_compatible_and_pinned(self):
        for key, observed in ((None, None), (None, self.preview_key), (self.preview_key, self.preview_key)):
            self.calls.clear()
            reply = dict(result=self.preview)
            if observed:
                reply["preview_key"] = observed
            self.answers = [reply]*2
            self.assertEqual(self.check("preview", key), {
                "status": "preview_verified" if key else "preview_compatible",
                "build_verified": bool(key)})
            self.assertEqual(self.calls, ["nx_status"]*2)

    def test_preview_key_must_match_both_envelopes(self):
        valid = dict(result=self.preview, preview_key=self.preview_key)
        for bad in (dict(result=self.preview), dict(result=self.preview, preview_key="b"*64),
                    dict(result=dict(self.preview, preview_key=self.preview_key))):
            for replies in ([bad, valid], [valid, bad]):
                self.answers = replies
                self.reject("preview", self.preview_key)

    def test_invalid_selection_no_request(self):
        for channel, key in (("readonly", None), ("readonly", self.preview_key),
                             ("preview", self.key), ("preview", "A"*64), ("unknown", None)):
            self.reject(channel, key)
        for update in (dict(pid=72), dict(protocol=1), dict(installation_id="other")):
            self.path.write_text(json.dumps(dict(self.endpoint, **update)))
            self.reject("readonly", self.key)
        self.assertEqual(self.calls, [])

    def test_reject_other_channel_and_unstamped_readonly(self):
        legacy = self.readonly.copy()
        del legacy["bridge_build"]
        for status in (legacy, self.preview, dict(self.readonly, bridge_build="d"*32),
                       dict(self.readonly, work_part=False), dict(self.readonly, session_pid=73.0)):
            self.answers = [dict(result=status)]*2
            self.reject("readonly", self.key)
        old = self.preview.copy()
        del old["shaft_measurement"]
        for status in (self.readonly, old, dict(self.preview, locked=True),
                       dict(self.preview, bodies=1), dict(self.preview, remaining=0)):
            self.answers = [dict(result=status)]*2
            self.reject("preview", None)

    def test_heartbeat_change(self):
        self.answers = [dict(result=self.readonly), dict(result=dict(self.readonly, work_part_tag="88"))]
        self.reject("readonly", self.key)
        self.answers = [dict(result=self.preview), dict(result=dict(self.preview, seq=1, remaining=149))]
        self.reject("preview", None)

    def test_endpoint_change_after_second_exchange(self):
        def change():
            self.path.write_text(json.dumps(dict(self.endpoint, port=34567)))
            return dict(result=self.readonly)

        self.answers = [dict(result=self.readonly), change]
        self.reject("readonly", self.key)
        self.assertEqual(self.calls, ["nx_status"]*2)

    def test_protocol_error_sanitized(self):
        def fail():
            raise OSError(self.endpoint["secret"])

        self.answers = [fail]
        self.reject("readonly", self.key)
        self.assertEqual(self.calls, ["nx_status"])


if __name__ == "__main__":
    unittest.main()
