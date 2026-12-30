"""Synthetic resident descriptors, mocked exchange and clock. No NX or network."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from resident import lifecycle as life


class Lifecycle(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "NX"
        self.root.mkdir()
        self.pid = 123
        self.path = self.publish("a", self.pid)
        self.calls = []
        self.status = dict(connected=True, work_part=True, work_part_tag="32",
                           session_pid=self.pid, units="mm")
        self.info = dict(connected=True, work_part=True, work_part_tag="32",
                         body_count=1, feature_count=11)
        self.enterContext(patch.object(life.session, "exchange", side_effect=self.exchange))
        self.clock = self.enterContext(patch.object(life, "time"))
        self.now = 7
        self.clock.monotonic.side_effect = lambda: self.now
        self.clock.sleep.side_effect = self.sleep
        self.enterContext(patch.object(life, "_age", side_effect=lambda path: self.now))

    def publish(self, char, pid):
        key = char * 64
        profile = "res" + hashlib.sha256(bytes.fromhex(key)).hexdigest()[:24]
        path = life.session.channel.state_path(profile)
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(dict(protocol=2, pid=pid, port=2345, secret=key,
                                        installation_id=life.session.installation(self.root))))
        return path

    def sleep(self, n):
        self.now += n
        if self.now >= 900:
            self.path.unlink(missing_ok=True)

    def exchange(self, data, method):
        self.calls.append(method)
        self.assertEqual(data["pid"], self.pid)
        if method == "nx_status":
            result = self.status.copy()
        elif method == "nx_part_info":
            result = self.info.copy()
        elif method == "nx_release":
            self.path.unlink()
            result = dict(release_requested=True, model_modified=False)
        else:
            self.fail(method)
        return dict(profile=self.path.stem[5:], result=result)

    def test_check(self):
        self.publish("b", self.pid + 1)
        result = life.check(self.root, self.pid)
        self.assertEqual(result["feature_count"], 11)
        self.assertEqual(self.calls, ["nx_status", "nx_part_info"] * 2)
        self.assertTrue(self.path.exists())
        for private in (str(self.root), self.path.stem[5:], "a"*64, str(self.pid), "2345"):
            self.assertNotIn(private, str(result))

    def test_optional_build(self):
        build = "de01" * 8
        with self.assertRaises(ValueError):
            life.check(self.root, self.pid, "release", build_id=build)
        self.status.update(bridge_build=build)
        self.assertTrue(life.check(self.root, self.pid)["work_part"])
        result = life.check(self.root, self.pid, build_id=build)
        self.assertTrue(result["ok"])
        self.assertNotIn(build, str(result))
        with self.assertRaises(ValueError):
            life.check(self.root, self.pid, "release", build_id="b" * 32)
        self.assertNotIn("nx_release", self.calls)

    def test_invalid_build(self):
        for value in ("", "a"*31, "a"*33, "A"*32, "z"*32, 1, False):
            with self.assertRaises(ValueError):
                life.check(self.root, self.pid, "release", build_id=value)
        self.assertEqual(self.calls, [])
        for value in (None, "A"*32, "a"*30, 42):
            self.status.update(bridge_build=value)
            with self.assertRaises(ValueError):
                life.check(self.root, self.pid, "release")
        self.assertNotIn("nx_release", self.calls)

    def test_build_must_stay_stable(self):
        def change(data, method):
            reply = self.exchange(data, method)
            self.status["bridge_build"] = "f" * 32
            return reply

        with patch.object(life.session, "exchange", side_effect=change), self.assertRaises(ValueError):
            life.check(self.root, self.pid, "release")
        self.assertNotIn("nx_release", self.calls)

    def test_no_work_part(self):
        build = "a"*32
        self.status.update(work_part=False, work_part_tag=None, units=None, bridge_build=build)
        for action in ("check", "release", "expiry"):
            self.calls.clear()
            self.publish("a", self.pid)
            result = life.check(self.root, self.pid, action, build_id=build)
            self.assertIs(result["work_part"], False)
            for key in ("units", "body_count", "feature_count"):
                self.assertIsNone(result[key])
            expected = ["nx_status"] * (3 if action == "expiry" else 2)
            if action == "release":
                expected.append("nx_release")
            self.assertEqual(self.calls, expected)
            if action != "check":
                self.assertTrue(result["new_request_rejected"])

    def test_inconsistent_no_work_part(self):
        self.status.update(work_part=False, work_part_tag=None, units=None, bridge_build="a"*32)
        for bad in (dict(units="mm"), dict(work_part_tag="1"), dict(work_part=0),
                    dict(writer="p9-v2")):
            with patch.dict(self.status, bad), self.assertRaises(ValueError):
                life.check(self.root, self.pid, "release", build_id="a"*32)
        self.assertNotIn("nx_release", self.calls)
        self.assertNotIn("nx_part_info", self.calls)

    def test_release(self):
        result = life.check(self.root, self.pid, "release")
        self.assertTrue(result["endpoint_removed"] and result["new_request_rejected"])
        self.assertEqual(self.calls, ["nx_status", "nx_part_info"] * 2 + ["nx_release"])

    def test_expected_profile_must_match_before_connection(self):
        profile = self.path.stem[5:]
        with patch.object(life.session, "Session") as client:
            for value in ("res" + "b" * 24, profile.upper(), "", False, 0, [profile]):
                with self.assertRaisesRegex(ValueError, "^resident_lifecycle_unverified$"):
                    life.check(self.root, self.pid, "release", expected_profile=value)
            client.assert_not_called()
        self.assertEqual(self.calls, [])
        self.assertTrue(self.path.exists())

    def test_expected_profile_and_build_release_once(self):
        build = "d" * 32
        self.status.update(bridge_build=build)
        profile = self.path.stem[5:]
        result = life.check(self.root, self.pid, "release", expected_profile=profile, build_id=build)
        self.assertTrue(result["endpoint_removed"] and result["new_request_rejected"])
        self.assertEqual(self.calls, ["nx_status", "nx_part_info"] * 2 + ["nx_release"])
        self.assertNotIn(profile, str(result))
        self.assertNotIn(build, str(result))

    def test_changed_endpoint_stops_before_release_request(self):
        profile = self.path.stem[5:]
        original = life.session.Session.ask
        attempts = []

        def record(client, method):
            attempts.append(method)
            result = original(client, method)
            if len(attempts) == 4:
                descriptor = json.loads(self.path.read_bytes())
                descriptor["port"] += 1
                self.path.write_text(json.dumps(descriptor))
            return result

        with patch.object(life.session.Session, "ask", record), self.assertRaises(ValueError):
            life.check(self.root, self.pid, "release", expected_profile=profile)
        self.assertEqual(attempts, ["nx_status", "nx_part_info"] * 2)
        self.assertEqual(self.calls, attempts)
        self.assertTrue(self.path.exists())

    def test_mixed_replies_never_confirm_release_or_trigger_retry(self):
        for method in ("nx_status", "nx_part_info", "nx_release"):
            for marker in ("error", "preview_key"):
                self.calls.clear()
                self.publish("a", self.pid)

                def mixed(data, request):
                    reply = self.exchange(data, request)
                    if request == method:
                        reply[marker] = None
                    return reply

                with self.subTest(method=method, marker=marker), patch.object(
                        life.session, "exchange", side_effect=mixed), self.assertRaises(ValueError):
                    life.check(self.root, self.pid, "release")
                self.assertEqual(self.calls.count("nx_release"), int(method == "nx_release"))
                self.assertEqual(self.calls[-1], method)

    def test_boundary(self):
        result = life.check(self.root, self.pid, "expiry")
        self.assertEqual(result["available_at_s"], 875)
        self.assertEqual(result["checked_after_s"], 904)
        self.assertTrue(result["new_request_rejected"])
        self.assertNotIn("nx_release", self.calls)

    def test_expiry_never_follows_replacement(self):
        def substitute(n):
            self.now += n
            self.path.unlink()
            self.publish("b", self.pid)

        self.clock.sleep.side_effect = substitute
        with self.assertRaises(ValueError):
            life.check(self.root, self.pid, "expiry")
        self.assertEqual(len(self.calls), 4)

    def test_unexpired_or_late(self):
        self.clock.sleep.side_effect = lambda n: setattr(self, "now", self.now + n)
        for now in (7, 897):
            self.now = now
            with self.assertRaises(ValueError):
                life.check(self.root, self.pid, "expiry")
        self.assertNotIn("nx_release", self.calls)

    def test_ambiguous_missing_partial(self):
        for pid in (0, True, self.pid + 1):
            with self.assertRaises(ValueError):
                life.check(self.root, pid)
        with patch.object(life.session, "discover", return_value={"partial": True}):
            with self.assertRaises(ValueError):
                life.check(self.root, self.pid)
        self.publish("b", self.pid)
        with self.assertRaises(ValueError):
            life.check(self.root, self.pid, "release")
        self.assertEqual(self.calls, [])

    def test_unsafe_status_and_counts(self):
        for obj, patch_data in (
            (self.status, dict(session_pid=456)), (self.status, dict(writer="p9-v2")),
            (self.status, dict(work_part=False)), (self.info, dict(work_part_tag="33")),
            (self.info, dict(body_count=False)), (self.info, dict(feature_count=-1)),
        ):
            with patch.dict(obj, patch_data), self.assertRaises(ValueError):
                life.check(self.root, self.pid, "release")
        self.assertNotIn("nx_release", self.calls)

    def test_changed_second_read(self):
        def change(data, method):
            reply = self.exchange(data, method)
            self.info["body_count"] += 1
            return reply

        with patch.object(life.session, "exchange", side_effect=change), self.assertRaises(ValueError):
            life.check(self.root, self.pid, "release")
        self.assertNotIn("nx_release", self.calls)

    def test_redacted_cli(self):
        for argv in (["--pid", "private"], ["--root", str(self.root), "--pid", "456", "--action", "check"]):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(life.main(argv), 2)
            self.assertEqual(json.loads(out.getvalue()), {"ok": False, "error": "resident_lifecycle_unverified"})
