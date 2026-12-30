"""Synthetic 07.6 observations only. No live bridge or installation needed."""
from pathlib import Path
from unittest import TestCase

from resident.observations import summarize


class Observations(TestCase):
    def setUp(self):
        build = "b" * 32
        self.args = dict(version="1872.1500", fingerprint="a"*64, installation_id="c"*16,
                         build_id=build, dll=Path(__file__).resolve().with_name("NxakReadOnly_"+build+".dll"))

    def report(self, action="check"):
        obs = dict(action=action, ok=True, pid_matched=True, consistent_reads=2, work_part=True,
                   units="mm", body_count=0, feature_count=0)
        if action != "check":
            obs.update(endpoint_removed=True, new_request_rejected=True)
        if action == "expiry":
            obs.update(available_at_s=875.12, checked_after_s=904.01)
        row = dict(self.args, protocol="nxak.local-bridge/1", status="observed",
                   process=dict(pid=12345, started="639341875761169547"),
                   observation=obs, action=action, write_authorized=False, automatic_retry=False,
                   next_action="none" if action == "check" else "grant_ended")
        row["dll"] = str(row["dll"])
        return row

    def reject(self, *rows):
        with self.assertRaisesRegex(ValueError, "^invalid_bridge_observation$"):
            summarize(list(rows), **self.args)

    def test_empty_and_historical_only(self):
        self.assertEqual(summarize([], **self.args), dict(historical_only=True, observed_actions=[],
                                                          release_verified=False, expiry_verified=False))
        rows = [self.report(action) for action in ("release", "check", "check", "expiry")]
        self.assertEqual(summarize(rows, **self.args), dict(historical_only=True,
                         observed_actions=["check", "release", "expiry"],
                         release_verified=True, expiry_verified=True))
        result = summarize(rows[:2], **self.args)
        self.assertTrue(result["release_verified"])
        self.assertFalse(result["expiry_verified"])

    def test_empty_session(self):
        row = self.report("release")
        row["observation"].update(work_part=False, units=None, body_count=None, feature_count=None)
        self.assertEqual(summarize([row], **self.args)["observed_actions"], ["release"])
        for key, value in (("units", "in"), ("body_count", 0), ("feature_count", 0), ("work_part", 0)):
            self.reject(dict(row, observation=dict(row["observation"], **{key: value})))

    def test_candidate(self):
        for key, value in (("version", ""), ("fingerprint", "x"*64), ("installation_id", "a"*15),
                           ("build_id", "C"*32), ("dll", Path("x.dll"))):
            with self.assertRaises(ValueError):
                summarize([], **dict(self.args, **{key: value}))
        with self.assertRaises(ValueError):
            summarize(None, **self.args)

    def test_binding(self):
        row = self.report()
        for key, value in (("version", "12"), ("fingerprint", "f"*64), ("installation_id", "d"*16),
                           ("build_id", "d"*32), ("dll", "other"), ("write_authorized", 0),
                           ("automatic_retry", True), ("status", "candidate_matches"),
                           ("next_action", "grant_ended"), ("protocol", "nxak.local-bridge/2"),
                           ("action", "review"), ("extra", 1)):
            with self.subTest(key=key):
                self.reject(dict(row, **{key: value}))
        for key in row:
            self.reject({k: v for k, v in row.items() if k != key})

    def test_process_lifetime(self):
        initial = self.report()
        for proc in (None, {}, dict(pid=1, started="2", extra=True), dict(pid=False, started="2"),
                     dict(pid=2**31, started="1"), dict(pid=1, started="0"), dict(pid=1, started=123),
                     dict(pid=1, started="3155378976000000000")):
            self.reject(dict(initial, process=proc))
        for change in (dict(pid=99), dict(started="639341875761169548")):
            self.reject(initial, dict(self.report("release"), process=dict(initial["process"], **change)))

    def test_observation(self):
        for key, value in (("ok", 1), ("action", "release"), ("consistent_reads", 2.0),
                           ("pid_matched", False), ("units", "cm"), ("body_count", True),
                           ("feature_count", 10001), ("extra", 1), ("body_count", -1),
                           ("available_at_s", 900), ("available_at_s", 873.9),
                           ("checked_after_s", float("nan")), ("checked_after_s", 902),
                           ("checked_after_s", 911), ("endpoint_removed", False),
                           ("new_request_rejected", 1)):
            with self.subTest(key=key):
                row = self.report("expiry")
                row["observation"][key] = value
                self.reject(row)
        for action in ("check", "release", "expiry"):
            for key in self.report(action)["observation"]:
                row = self.report(action)
                del row["observation"][key]
                self.reject(row)
