"""Offline loader checks. NX is neither started nor contacted."""
import base64
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import loader68 as loader


class Journal(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.home / "NX"
        self.store = self.home / "cache"
        self.root.mkdir()
        self.store.mkdir()
        self.slot = self.store / ("ro-" + "c"*16 + "-1")
        self.row = dict(root=str(self.root), fingerprint="a"*64,
                        executable=str(self.root / "NXBIN/ugraf.exe"))
        self.route = dict(process=dict(pid=12, started="639342757666041179"),
                          installation=self.row, binding="b"*64, build_key="c"*64,
                          status="selected", channel="readonly")
        self.artifact = dict(dll=str(self.slot / "NxakReadOnly.dll"), dll_sha256="d"*64)
        self.ready = dict(self.route, status="prepared", store=str(self.slot),
                          original_store=str(self.store), artifact=dict(self.artifact),
                          execution_authorized=False, connected=False)
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no launches")))
        self.resolve = self.enterContext(patch.object(loader.adapt_local, "resolve",
                                          return_value=(self.route, [self.row])))
        self.marker = self.enterContext(patch.object(loader.bridge_slots, "read", return_value="d"*64))
        self.reg = self.enterContext(patch.object(loader.bridge_registrations, "snapshot", return_value=()))
        self.cache = self.enterContext(patch.object(loader.bridge_cache, "inspect", return_value=self.artifact))

    def test_ascii_journal(self):
        result = loader.attach([], self.ready)
        src = Path(result["journal"]).read_bytes()
        self.assertEqual(hashlib.sha256(src).hexdigest(), result["journal_sha256"])
        code = src.decode("ascii")
        self.assertEqual(code.count(".Execute("), 1)
        self.assertIn('"NxakReadOnly", "Main"', code)
        self.assertIn("proc.Id <> 12", code)
        self.assertIn("639342757666041179L", code)
        self.assertIn("FileMode.CreateNew", code)
        self.assertIn("DateTime.UtcNow.Ticks", code)
        self.assertIn("d"*64, code)
        self.assertIn(loader._encoded(self.artifact["dll"]), code)
        self.assertFalse(result["connected"])
        self.assertFalse(result["execution_authorized"])

    def test_non_ascii_is_data(self):
        name = chr(0x4e2d) + chr(0x6587) + '"\nEnd Sub'
        code = loader._source(self.route, name, "d"*64, "once")
        self.assertIn(base64.b64encode(name.encode()), code)
        self.assertNotIn(name.encode(), code)

    def test_reject_disguised_report(self):
        for change in [dict(channel="preview"), dict(status="registered"), dict(connected=True),
                       dict(binding="e"*64), dict(artifact=dict(self.artifact, dll="other.dll")),
                       dict(artifact=dict(self.artifact, dll_sha256="f"*64))]:
            with self.assertRaises(ValueError):
                loader.attach([], dict(self.ready, **change))
        self.assertFalse(list(self.store.iterdir()))

    def test_reject_grant_at_last_check(self):
        self.reg.side_effect = [(), ("active",)]
        with self.assertRaises(ValueError):
            loader.attach([], self.ready)
        self.assertFalse(list(self.store.rglob("*.vb")))

    def test_changed_process(self):
        self.resolve.side_effect = [(self.route, [self.row]), (dict(self.route, binding="new"), [self.row])]
        with self.assertRaises(ValueError):
            loader.attach([], self.ready)
        self.assertFalse(list(self.store.rglob("*.vb")))

    def test_no_journal_for_connected_or_ambiguous(self):
        for status in ("readonly_verified", "ambiguous", "offline"):
            report = dict(status=status)
            with patch.object(loader.bridge_connect68, "run", return_value=report):
                self.assertIs(loader.prepare([]), report)
        self.resolve.assert_not_called()
