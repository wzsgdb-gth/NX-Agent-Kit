"""Offline process snapshots against actual local installation fingerprints."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import bridge_route68 as route


class BridgeRoute(TestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.roots = [home / "NX 1872", home / "NX 2612"]
        self.exes = [self.roots[0] / "UGII/ugraf.exe", self.roots[1] / "NXBIN/ugraf.exe"]
        for exe in self.exes:
            exe.parent.mkdir(parents=True)
            exe.write_bytes(b"NX")
        self.first = dict(pid=12, started="101", path=str(self.exes[0]))
        self.second = dict(pid=13, started="102", path=str(self.exes[1]))
        self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no launches")))
        self.enterContext(patch.object(route.model.dispatch.compat_inventory, "_discover",
                                       side_effect=self.discover))
        self.procs = self.enterContext(patch.object(route.session_route.target, "_processes",
                                                    return_value=[self.first]))

    def discover(self, roots):
        return [dict(root=str(exe.parent.parent), executable=str(exe), product_version=version,
                     runner_present=False)
                for exe, version in zip(self.exes, ("1872", "2612"))
                if not roots or exe.parent.parent in roots]

    def reject(self, status, roots=None, **kwargs):
        report = route.inspect(roots or [], **kwargs)
        self.assertEqual(report["status"], status)
        for field in ("installation", "process", "binding"):
            self.assertNotIn(field, report)
        self.assertFalse(report["automatic_load"] or report["execution_authorized"])

    def test_single_and_restart(self):
        result = route.inspect([])
        self.assertEqual(result["status"], "selected")
        self.assertEqual(result["installation"]["executable"], self.first["path"])
        self.assertEqual(result["process"], dict(pid=12, started="101"))
        self.procs.assert_called_once()
        self.assertEqual(route.inspect([], binding=result["binding"]), result)
        self.first["started"] = "105"
        self.reject("stale", binding=result["binding"])
        self.procs.return_value = []
        self.reject("stale", binding=result["binding"])
        self.reject("offline")

    def test_distinguish_versions_and_reject_conflicts(self):
        self.procs.return_value = [self.second, self.first]
        self.reject("ambiguous")
        result = route.inspect([], pid=13)
        self.assertEqual([c["pid"] for c in result["candidates"]], [12, 13])
        self.assertEqual(result["installation"]["version"], "2612")
        fp = result["installation"]["fingerprint"]
        self.assertEqual(route.inspect([], fingerprint=fp), result)
        self.reject("unknown", pid=12, fingerprint=fp)
        self.reject("unknown", pid=42)
        self.reject("ambiguous", roots=self.roots[:1])
        self.reject("unknown", roots=self.roots[:1], pid=13)

    def test_same_installation_requires_pid(self):
        original = route.inspect([])
        self.procs.return_value.append(dict(self.first, pid=33))
        self.reject("stale", binding=original["binding"])
        fp = original["installation"]["fingerprint"]
        self.reject("ambiguous", fingerprint=fp)
        self.assertEqual(route.inspect([], pid=33, fingerprint=fp)["process"]["pid"], 33)

    def test_changed_installation(self):
        old = route.inspect([])
        (self.exes[0].parent / "NXOpen.dll").write_bytes(b"changed")
        self.reject("stale", binding=old["binding"])
        self.reject("unknown", fingerprint=old["installation"]["fingerprint"])

    def test_invalid_inputs_are_not_probed(self):
        for args in (dict(pid=True), dict(pid=0), dict(binding=""), dict(fingerprint=1)):
            self.reject("invalid", **args)
        self.procs.assert_not_called()

    def test_bad_snapshots_fail_closed(self):
        self.procs.return_value = [self.first, self.first]
        self.reject("invalid")
        self.procs.return_value = [dict(self.first, path=str(self.roots[0] / "ugraf.exe"))]
        self.reject("invalid")
        self.procs.side_effect = OSError("no access")
        self.reject("invalid")
