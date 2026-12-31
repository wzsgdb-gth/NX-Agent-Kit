"""Local connection lifecycle without opening NX, sockets or a compiler."""
from pathlib import Path
import unittest
from unittest.mock import patch

import bridge_connect68 as app


class Connect(unittest.TestCase):
    def setUp(self):
        def mock(module, name, value):
            return self.enterContext(patch.object(module, name, return_value=value))

        self.root = Path.cwd()
        self.base = self.root / "private"
        self.slot = self.base / "ro-test"
        self.route = dict(status="selected", binding="b"*64, process=dict(pid=41, started="12"),
                          installation=dict(root=str(self.root), fingerprint="f"*64))
        self.scan = mock(app.bridge_assist68, "run", self.route)
        self.reg = mock(app.bridge_registrations, "snapshot", ("local",))
        self.resolve = mock(app.adapt_local, "resolve", (self.route, []))
        self.store = mock(app.agent_store, "resolve", self.base)
        self.slots = mock(app.bridge_slots, "locations", [self.slot])
        mock(app.os.path, "lexists", True)
        mock(app.candidates, "_local", ())
        self.marker = mock(app.bridge_slots, "read", "a"*64)
        self.cache = mock(app.bridge_cache, "inspect", {})
        self.doctor = mock(app.bridge_doctor, "diagnose", dict(status="readonly_verified",
                           build_verified=True, heartbeat_attempted=True))

    def test_no_grant(self):
        self.reg.return_value = ()
        ready = dict(self.route, status="prepared", original_store=str(self.base),
                     artifact=dict(dll_sha256="a"*64))
        self.scan.side_effect = [self.route, ready]
        result = app.run([self.root], store=self.base)
        self.assertFalse(result["connected"])
        self.assertEqual(result["verify_args"], ["--started", "12", "--pid", "41",
                         "--fingerprint", "f"*64, "--store", str(self.base),
                         "--binding", "b"*64, "--sha256", "a"*64, "--root", str(self.root)])
        self.assertEqual(self.scan.call_args.kwargs["binding"], "b"*64)
        self.doctor.assert_not_called()

    def test_pinned_or_automatic(self):
        for args in [{}, dict(pid=41, started="12", fingerprint="f"*64,
                              binding="b"*64, sha256="a"*64)]:
            with self.subTest(args=args):
                result = app.run([], **args)
                self.assertTrue(result["connected"])
                self.assertEqual(result["release_args"][:2], ["readonly", "--verify-and-release"])
                self.assertIn(str(self.base), result["release_args"])
                self.assertNotIn(str(self.slot), result["release_args"])
                self.assertEqual(self.doctor.call_args.kwargs["expected_profiles"], ("local",))
                self.assertTrue(self.doctor.call_args.kwargs["heartbeat"])
                self.store.assert_called_with(None, [], create=False)

    def test_pins_never_rebuild(self):
        self.reg.return_value = ()
        with self.assertRaises(app.agent_local.Stop):
            app.run([], binding="b"*64, sha256="a"*64)
        self.scan.assert_called_once()
        self.doctor.assert_not_called()

    def test_bad_pins(self):
        for opts in [dict(binding="b"*64), dict(sha256="a"*64),
                     dict(binding="c"*64, sha256="a"*64), dict(started="12"),
                     dict(started="13", pid=41, fingerprint="f"*64)]:
            with self.assertRaises(app.agent_local.Stop):
                app.run([], **opts)
        self.reg.assert_not_called()
        self.doctor.assert_not_called()

    def test_no_implicit_target(self):
        self.scan.return_value = dict(status="ambiguous")
        self.assertFalse(app.run([])["connected"])
        self.reg.assert_not_called()

    def test_duplicate_profiles(self):
        self.reg.return_value = ("a", "b")
        with self.assertRaises(app.agent_local.Stop):
            app.run([])
        self.doctor.assert_not_called()

    def test_target_changed(self):
        self.resolve.return_value = dict(self.route, binding="d"*64), []
        with self.assertRaises(app.agent_local.Stop):
            app.run([])
        self.doctor.assert_not_called()

    def test_duplicate_builds_need_explicit_digest(self):
        self.slots.return_value.append(self.base / "ro-other")
        self.marker.side_effect = ["a"*64, "e"*64]*2
        with self.assertRaises(app.agent_local.Stop):
            app.run([])
        self.doctor.assert_not_called()
        self.assertTrue(app.run([], binding="b"*64, sha256="e"*64)["connected"])
        self.assertEqual(self.doctor.call_args.args[2], self.base / "ro-other")

    def test_changed_artifact(self):
        self.cache.side_effect = ValueError()
        with self.assertRaises(app.agent_local.Stop):
            app.run([])
        self.doctor.assert_not_called()

    def test_no_retry_on_heartbeat_failure(self):
        self.doctor.return_value = dict(status="unverified", heartbeat_attempted=True)
        self.assertFalse(app.run([])["connected"])
        self.doctor.assert_called_once()
        self.scan.assert_called_once()
