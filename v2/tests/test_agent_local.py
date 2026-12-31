"""Offline coverage of local agent routing, repair, passive checks and explicit heartbeats."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import adapt_local
import agent_local
import agent_store
import bridge_doctor
import bridge_registrations
import bridge_repair


class LocalAgent(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no processes")))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("no sockets")))
        self.root = Path.cwd() / "NX"
        self.roots = [self.root]
        self.store = Path.cwd() / "cache"
        self.slot = self.store / "slot"
        self.dll = str(self.slot / "bridge.dll")
        self.row = dict(root=str(self.root), version="1872", fingerprint="a"*64, runner_present=True)
        self.process = dict(pid=42, started="638000000000000000")
        self.binding = "b"*64
        self.sha = "c"*64
        self.key = "d"*64
        self.profile = "res" + "e"*24
        self.cache = self.enterContext(patch.object(agent_store, "resolve", return_value=self.store))
        self.locate = self.enterContext(patch.object(agent_local, "_locate", return_value=self.slot))
        self.resolve = self.enterContext(patch.object(adapt_local, "resolve", side_effect=self.select))
        self.adapt = self.enterContext(patch.object(adapt_local, "run", autospec=True))
        self.reg = self.enterContext(patch.object(bridge_registrations, "snapshot", return_value=()))
        self.repair = self.enterContext(patch.object(bridge_repair, "repair", side_effect=self.rebuild))
        self.doctor = self.enterContext(patch.object(bridge_doctor, "diagnose", autospec=True, side_effect=self.inspect))

    def select(self, channel, roots, **options):
        self.assertEqual(roots, self.roots)
        background = channel == "background"
        return dict(adapt_local.FLAGS, status="selected", binding=self.binding, channel=channel,
                    process=None if background else self.process, installation=self.row,
                    build_key=None if background else self.key), [self.row]

    def rebuild(self, channel, roots, store, binding, sha256=None, **options):
        self.assertEqual((roots, store, binding), (self.roots, self.store, self.binding))
        artifact = dict(created=channel == "readonly", build_key=self.key, dll=self.dll,
                        dll_sha256=self.sha, build_id="f"*32 if channel == "readonly" else None)
        return dict(bridge_repair.FLAGS, status="prepared", channel=channel, binding=binding,
                    process=self.process, original_store=str(store), store=str(self.slot),
                    artifact=artifact, next_action="diagnose_before_loading")

    def inspect(self, channel, roots, store, binding, sha256, *, heartbeat=False, **options):
        self.assertEqual((roots, binding, sha256), (self.roots, self.binding, self.sha))
        self.assertEqual(store, self.slot)
        result = dict(bridge_doctor.FLAGS, channel=channel, binding=binding, process=self.process,
                      heartbeat_attempted=heartbeat, build_verified=heartbeat, dll_sha256=sha256)
        if heartbeat:
            return dict(result, status=channel + "_verified", next_action="review_request_separately")
        return dict(result, status="no_registration", dll=self.dll,
                    next_action="confirm_idle_session_before_manual_load")

    def foreground(self, channel, **options):
        return agent_local.run(channel, self.roots, store=self.store, pid=42,
                               fingerprint=self.row["fingerprint"], **options)

    def test_prepare_then_passively_check_effective_slot(self):
        for channel in ("readonly", "preview"):
            with self.subTest(channel=channel):
                report = self.foreground(channel)
                self.assertEqual(report["status"], "prepared")
                self.assertEqual(report["store"], str(self.slot))
                self.assertEqual(report["artifact"]["dll"], self.dll)
                self.assertIs(report["artifact"]["created"], channel == "readonly")
                self.assertIs(self.doctor.call_args.kwargs.get("heartbeat", False), False)
                self.assertEqual(self.doctor.call_args.kwargs["expected_profiles"], ())
                self.cache.assert_called_with(self.store, [self.row], create=True)
                self.reg.assert_called_with(self.root, 42)
        self.assertEqual(self.repair.call_count, 2)
        self.assertEqual(self.doctor.call_count, 2)
        self.adapt.assert_not_called()

    def test_started_pin_checked_before_registration_or_cache(self):
        for channel in ("readonly", "preview"):
            for ticks in ("1", "0", 42, "", "001"):
                with self.subTest(channel=channel, ticks=ticks), self.assertRaises(agent_local.Stop):
                    self.foreground(channel, started=ticks)
            with self.assertRaises(agent_local.Stop):
                agent_local.run(channel, [], pid=42, started=self.process["started"])
            with self.assertRaises(agent_local.Stop):
                agent_local.run(channel, [], fingerprint=self.row["fingerprint"], started="123")
        self.reg.assert_not_called()
        self.cache.assert_not_called()
        self.repair.assert_not_called()
        self.doctor.assert_not_called()
        self.assertEqual(self.foreground("readonly", started=self.process["started"])["status"], "prepared")

    def test_existing_grant_never_returns_dll(self):
        self.reg.return_value = (self.profile,)
        for channel in ("readonly", "preview"):
            report = self.foreground(channel)
            self.assertEqual(report["status"], "registered")
            self.assertNotIn('"dll"', json.dumps(report))
            self.assertNotIn(self.profile, json.dumps(report))
        self.repair.assert_not_called()
        self.adapt.assert_not_called()
        self.doctor.assert_not_called()

    def test_pinned_heartbeat_only(self):
        self.reg.return_value = (self.profile,)
        for channel in ("readonly", "preview"):
            report = self.foreground(channel, heartbeat=True, binding=self.binding, sha256=self.sha)
            self.assertEqual(report["status"], channel + "_verified")
            self.assertIs(self.doctor.call_args.kwargs["heartbeat"], True)
            self.assertEqual(self.doctor.call_args.kwargs["expected_profiles"], (self.profile,))
            self.cache.assert_called_with(self.store, [self.row], create=False)
            self.assertEqual(self.locate.call_args.args[1:], (self.store, self.sha))
            self.assertNotIn('"dll"', json.dumps(report))
            self.assertNotIn(self.profile, json.dumps(report))
        self.assertEqual(self.doctor.call_count, 2)
        self.repair.assert_not_called()
        self.adapt.assert_not_called()

    def preview_fixture(self):
        self.reg.return_value = (self.profile,)
        pins = dict(binding=self.binding, sha256=self.sha)
        hb = self.foreground("preview", heartbeat=True, **pins)
        self.assertNotIn(self.profile, json.dumps(hb))
        self.assertRegex(hb["grant_binding"], "^[a-f0-9]{64}$")
        self.enterContext(patch.object(agent_local.bridge_cache, "inspect", return_value={"dll": self.dll}))
        check = self.enterContext(patch.object(agent_local.preview_release, "check", autospec=True))
        check.return_value = dict(sequence=2, remaining=148, bodies=0, consistent_reads=2,
                                  endpoint_removed=True, new_request_rejected=True)
        return check, dict(pins, verify_release=True, grant_binding=hb["grant_binding"], expected_sequence=2)

    def test_end_exact_preview_grant(self):
        check, options = self.preview_fixture()
        self.reg.side_effect = [(self.profile,), ()]
        result = self.foreground("preview", **options)
        check.assert_called_once_with(self.root, 42, self.profile, self.key, 2)
        self.assertEqual(result["status"], "preview_released")
        self.assertEqual(result["observation"], check.return_value)
        self.assertNotIn(self.profile, json.dumps(result))
        self.assertFalse(result["retry_allowed"])
        self.repair.assert_not_called()

    def test_release_cannot_follow_replacement_grant(self):
        check, options = self.preview_fixture()
        self.reg.return_value = ("res" + "1"*24,)
        with self.assertRaisesRegex(agent_local.Stop, "changed_grant"):
            self.foreground("preview", **options)
        check.assert_not_called()
        self.assertEqual(self.doctor.call_count, 1)

    def test_release_invalid_modes_and_pins(self):
        check, options = self.preview_fixture()
        for change in (dict(expected_sequence=True), dict(expected_sequence=256), dict(expected_sequence=-1),
                       dict(expected_sequence=None), dict(grant_binding=None), dict(grant_binding=""),
                       dict(heartbeat=True), dict(verify_release=False), dict(sha256="a"*64)):
            with self.subTest(change=change), self.assertRaises(agent_local.Stop):
                self.foreground("preview", **dict(options, **change))
        with self.assertRaises(agent_local.Stop):
            self.foreground("readonly", **options)
        check.assert_not_called()

    def test_preview_uncertain_never_retries(self):
        check, options = self.preview_fixture()
        valid = check.return_value
        for reply in (ValueError(), dict(valid, bodies=False), dict(valid, remaining=True),
                      dict(valid, sequence=3), dict(valid, endpoint_removed=False),
                      dict(valid, new_request_rejected=1), valid):
            check.reset_mock()
            check.side_effect = [reply]
            self.reg.side_effect = [(self.profile,), (self.profile,) if reply is valid else ()]
            with self.assertRaisesRegex(agent_local.Stop, "do_not_replay"):
                self.foreground("preview", **options)
            check.assert_called_once()
        self.repair.assert_not_called()

    def release_fixture(self):
        self.reg.side_effect = [(self.profile,), ()]
        check = self.enterContext(patch.object(agent_local.lifecycle, "check", autospec=True))
        check.return_value = dict(ok=True, action="release", pid_matched=True, consistent_reads=2,
                                  work_part=True, units="mm", body_count=0, feature_count=0,
                                  endpoint_removed=True, new_request_rejected=True)
        inspect = self.enterContext(patch.object(agent_local.bridge_cache, "inspect",
                                                 return_value=dict(build_id="a"*32)))
        return check, inspect

    def release(self):
        return self.foreground("readonly", verify_release=True, binding=self.binding, sha256=self.sha)

    def test_verify_release_pins_one_readonly_grant(self):
        check, _ = self.release_fixture()
        report = self.release()
        self.assertEqual(report["status"], "readonly_released")
        self.assertIs(report["execution_authorized"], False)
        self.assertIs(report["retry_allowed"], False)
        self.assertNotIn(self.profile, json.dumps(report))
        self.assertNotIn('"dll"', json.dumps(report))
        self.cache.assert_called_with(self.store, [self.row], create=False)
        self.assertEqual(self.doctor.call_args.kwargs["expected_profiles"], (self.profile,))
        self.assertIs(self.doctor.call_args.kwargs["heartbeat"], True)
        check.assert_called_once_with(self.root, 42, "release", build_id="a"*32,
                                      expected_profile=self.profile)
        self.assertEqual(self.reg.call_count, 2)
        self.repair.assert_not_called()
        self.adapt.assert_not_called()

    def test_verify_release_rejects_mixed_requests_or_missing_pins(self):
        check, _ = self.release_fixture()
        full = dict(binding=self.binding, sha256=self.sha)
        for channel, options in (("preview", full), ("background", full),
                                 ("readonly", dict(full, heartbeat=True)), ("readonly", {}),
                                 ("readonly", dict(binding=self.binding)), ("readonly", dict(sha256=self.sha))):
            with self.subTest(channel=channel, options=options), self.assertRaises(ValueError):
                self.foreground(channel, verify_release=True, **options)
        check.assert_not_called()
        self.doctor.assert_not_called()
        self.repair.assert_not_called()

    def test_verify_release_requires_exact_build_id(self):
        check, inspect = self.release_fixture()
        self.reg.side_effect = None
        self.reg.return_value = (self.profile,)
        for value in (None, "", "A"*32, "a"*31, False):
            inspect.return_value = dict(build_id=value)
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.release()
        check.assert_not_called()
        self.repair.assert_not_called()

    def test_verify_release_refuses_failed_heartbeat(self):
        check, _ = self.release_fixture()
        self.doctor.side_effect = None
        self.doctor.return_value = dict(status="unverified", build_verified=False)
        with self.assertRaises(ValueError):
            self.release()
        check.assert_not_called()
        self.repair.assert_not_called()

    def test_verify_release_failure_never_replays(self):
        check, _ = self.release_fixture()
        check.side_effect = ValueError("release unverified")
        with self.assertRaises(ValueError):
            self.release()
        check.assert_called_once()
        self.repair.assert_not_called()

    def test_verify_release_remaining_registration_never_replays(self):
        check, _ = self.release_fixture()
        self.reg.side_effect = [(self.profile,), (self.profile,)]
        with self.assertRaises(ValueError):
            self.release()
        check.assert_called_once()
        self.repair.assert_not_called()

    def test_verify_release_incomplete_receipt_never_replays(self):
        check, _ = self.release_fixture()
        check.return_value["new_request_rejected"] = False
        with self.assertRaises(ValueError):
            self.release()
        check.assert_called_once()
        self.repair.assert_not_called()

    def test_heartbeat_missing_pins(self):
        self.reg.return_value = (self.profile,)
        for options in ({}, dict(binding=self.binding), dict(sha256=self.sha)):
            with self.subTest(options=options), self.assertRaises(ValueError):
                self.foreground("readonly", heartbeat=True, **options)
        self.repair.assert_not_called()
        self.doctor.assert_not_called()
        self.adapt.assert_not_called()

    def test_failed_passive_check_and_failed_heartbeat(self):
        self.doctor.side_effect = None
        self.doctor.return_value = dict(bridge_doctor.FLAGS, status="unverified",
                                        build_verified=False, next_action="rescan")
        with self.assertRaises(ValueError):
            self.foreground("preview")
        self.repair.assert_called_once()
        self.reg.return_value = (self.profile,)
        with self.assertRaises(ValueError):
            self.foreground("preview", heartbeat=True, binding=self.binding, sha256=self.sha)
        self.repair.assert_called_once()
        self.adapt.assert_not_called()

    def test_heartbeat_rejects_missing_or_ambiguous_grant_and_stale_target(self):
        for profiles, binding in (((), self.binding), ((self.profile, "res" + "f"*24), self.binding),
                                  ((self.profile,), "0"*64)):
            self.reg.return_value = profiles
            with self.subTest(profiles=profiles), self.assertRaises(ValueError):
                self.foreground("readonly", heartbeat=True, binding=binding, sha256=self.sha)
        self.cache.assert_not_called()
        self.doctor.assert_not_called()
        self.repair.assert_not_called()

    def test_unrequested_heartbeat_pins(self):
        for pins in (dict(binding=self.binding), dict(sha256=self.sha)):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                self.foreground("preview", **pins)
        self.repair.assert_not_called()
        self.doctor.assert_not_called()

    def test_registration_drift(self):
        self.reg.side_effect = [(self.profile,), ()]
        with self.assertRaises(ValueError):
            self.foreground("preview")
        self.repair.assert_not_called()
        self.doctor.assert_not_called()
        self.adapt.assert_not_called()

    def test_repair_failure_does_not_fall_back(self):
        self.repair.side_effect = ValueError("broken cache")
        with self.assertRaises(ValueError):
            self.foreground("readonly")
        self.repair.assert_called_once()
        self.doctor.assert_not_called()
        self.adapt.assert_not_called()

    def test_mixed_options(self):
        plan = dict(source=Path.cwd() / "plan.json", output=Path.cwd() / "result")
        for channel, options in (("readonly", dict(store=self.store, **plan)),
                                 ("preview", dict(store=self.store, source=plan["source"])),
                                 ("background", dict(store=self.store, **plan)),
                                 ("background", dict(heartbeat=True, binding=self.binding,
                                                     sha256=self.sha, **plan))):
            with self.subTest(channel=channel, options=options), self.assertRaises(ValueError):
                agent_local.run(channel, self.roots, **options)
        self.repair.assert_not_called()
        self.doctor.assert_not_called()
        self.adapt.assert_not_called()


class PinnedLookup(unittest.TestCase):
    def test_only_inspect_matching_slots(self):
        from tempfile import TemporaryDirectory
        from bridge_slots import locations, seal

        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        route = dict(channel="readonly", build_key="a"*64, installation=dict(fingerprint="b"*64))
        partial, wrong, valid, *_ = locations(base, route)
        for folder in (partial, wrong, valid):
            folder.mkdir()
        seal(wrong, route, "c"*64)
        seal(valid, route, "d"*64)
        with patch.object(agent_local.bridge_cache, "inspect") as inspect:
            self.assertEqual(agent_local._locate(route, base, "d"*64), valid)
            inspect.assert_called_once_with(route, valid, "d"*64)
            inspect.side_effect = ValueError()
            with self.assertRaises(ValueError):
                agent_local._locate(route, base, "d"*64)
            inspect.assert_called_with(route, base, "d"*64)
        self.assertFalse(list(partial.iterdir()))

    def test_cli_no_approval_parameter(self):
        import contextlib
        import io
        for args in (["background", "--source", "a", "--output", "b", "--approve", "c"],
                     ["preview", "--source", "a"], ["readonly", "--load"],
                     ["sessions", "--heartbeat"], ["sessions", "--store", "test"]):
            with patch.object(sys, "argv", ["agent_local.py", *args]), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as failed:
                    agent_local.main()
                self.assertEqual(failed.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
