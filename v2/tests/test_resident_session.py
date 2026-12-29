import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import channel
from resident import session


class Discovery(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "NX1872"
        self.root.mkdir()
        self.expected = session.installation(self.root)
        self.data = {
            "secret": "a" * 64,
            "port": 1872,
            "pid": 42,
            "protocol": 2,
            "installation_id": self.expected,
        }
        self.profile = (
            "res" + hashlib.sha256(bytes.fromhex(self.data["secret"])).hexdigest()[:24]
        )
        self.path = channel.state_path(self.profile)
        self.path.parent.mkdir()
        self.path.write_text(json.dumps(self.data))
        self.live = session.Session(self.root, self.profile)
        self.reply = {
            "profile": self.profile,
            "result": {"connected": True, "session_pid": 42},
        }

    def test_discovery_filters(self):
        for suffix, data in [
            (1, {**self.data, "installation_id": "other"}),
            (2, self.data),
            (3, {"port": 0}),
            (4, {"secret": "b" * 64, "installation_id": self.expected, "port": 3555}),
        ]:
            channel.state_path("res" + str(suffix) * 24).write_text(json.dumps(data))
        with patch.object(session, "exchange") as ex:
            result = session.discover(self.root)
            ex.assert_not_called()
        self.assertEqual(len(result["candidates"]), 2)
        self.assertNotIn(self.data["secret"], json.dumps(result))
        self.assertNotIn(str(self.home), json.dumps(result))
        self.assertFalse(result["heartbeat_checked"])

    def test_handshake_retry_only(self):
        with patch.object(
            session, "exchange", side_effect=[session.ConnectFailed(), self.reply]
        ) as ex:
            self.assertEqual(self.live.ask("nx_status"), self.reply)
            self.assertEqual(ex.call_count, 2)
        for error in [ValueError(), EOFError(), OSError()]:
            with (
                patch.object(session, "exchange", side_effect=error) as ex,
                self.assertRaises(type(error)),
            ):
                try:
                    self.live.ask("nx_status")
                finally:
                    self.assertEqual(ex.call_count, 1)

    def test_no_release_retry(self):
        with patch.object(
            session, "exchange", side_effect=session.ConnectFailed()
        ) as ex:
            with self.assertRaises(session.ConnectFailed):
                self.live.ask("nx_release")
            with self.assertRaises(ValueError):
                self.live.ask("nx_release")
            self.assertEqual(ex.call_count, 1)

    def test_changed_endpoint(self):
        def swap(*args):
            self.path.write_text(json.dumps({**self.data, "port": 2233}))
            raise session.ConnectFailed()

        with patch.object(session, "exchange", side_effect=swap) as ex:
            with self.assertRaisesRegex(ValueError, "endpoint changed"):
                self.live.ask("nx_status")
            self.assertEqual(ex.call_count, 1)

    def test_reject_concurrent_calls_and_mismatches(self):
        with self.live.busy, self.assertRaises(ValueError):
            self.live.ask("nx_status")
        for reply in [
            {"profile": "other"},
            {"profile": self.profile, "result": {"session_pid": 44}},
        ]:
            with (
                patch.object(session, "exchange", return_value=reply),
                self.assertRaises(ValueError),
            ):
                self.live.ask("nx_status")

    def test_no_corrupt_descriptor(self):
        self.path.write_text('{"port":2000,"port":2}')
        with self.assertRaises(ValueError):
            self.live.ask("nx_status")
