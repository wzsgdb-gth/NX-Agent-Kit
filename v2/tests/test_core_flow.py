"""End-to-end local control flow with only NX discovery and the two NX runs simulated."""
import json
import math
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

import background_ready as ready
import model


def measurements(key):
    # Independent geometry for the three shipped sample parts.
    if key == "shaft-three":
        walls = [[0, 0, 14, 0, 12, 1], [0, 0, 24, 12, 22, 1], [0, 0, 14, 22, 38, 1]]
        bounds, faces = [0, -12, -12, 38, 12, 12], 7
        volume = math.pi * (49 * 28 + 144 * 10)
    elif key == "flange-80":
        walls = [[0, 0, 80, 0, 10, 1], [0, 0, 30, 0, 10, -1]]
        walls += [[x, y, 8, 0, 10, -1] for x, y in ((30, 0), (-30, 0), (0, 30), (0, -30))]
        bounds, faces, volume = [-40, -40, 0, 40, 40, 10], 8, 13110 * math.pi
    elif key == "shaft-inch":
        walls = [[0, 0, 12.7, 0, 25.4, 1], [0, 0, 19.05, 25.4, 38.1, 1]]
        bounds, faces = [0, -9.525, -9.525, 38.1, 9.525, 9.525], 5
        volume = math.pi * (6.35**2 * 25.4 + 9.525**2 * 12.7)
    else:
        raise AssertionError("unexpected request")
    return dict(units="mm", solid_count=1, bounds=bounds, cylinders=walls,
                face_count=faces, volume_mm3=volume)


class CoreFlow(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "Test NX"
        self.output = self.home / "输出"
        binaries = self.root / "NXBIN"
        binaries.mkdir(parents=True)
        for name in ("ugraf.exe", "run_journal.exe", "python37.dll"):
            (binaries / name).write_bytes(b"not executable")
        inventory = model.dispatch.compat_inventory
        self.enterContext(patch.object(inventory, "_discover", return_value=[
            dict(root=str(self.root), product_version="1872.1500", runner_present=True,
                 executable=str(binaries / "ugraf.exe"))]))
        self.enterContext(patch("socket.socket.connect", side_effect=AssertionError("offline only")))
        self.enterContext(patch("socket.create_connection", side_effect=AssertionError("offline only")))
        self.blocked = self.enterContext(patch("subprocess.Popen", side_effect=AssertionError("no NX")))
        self.row, = inventory.scan([self.root])
        self.raw = ready.SAMPLE.read_bytes().replace(b"\r\n", b"\n")
        self.events = []
        self.interrupt = False
        build = model.dispatch.build
        self.enterContext(patch.object(build, "launch", side_effect=self.launch))
        self.enterContext(patch.object(build, "reopen", side_effect=self.reopen))
        prepared = self.submit()
        self.assertEqual(prepared["status"], "prepared")
        self.assertIs(prepared["execution_authorized"], False)
        self.assertFalse(self.output.exists())
        self.key = prepared["approval"]
        self.assertFalse(model.location(self.key).exists())

    def tearDown(self):
        self.blocked.assert_not_called()

    def launch(self, root, folder, digest):
        self.assertEqual(root, self.root)
        self.assertTrue((model.location(self.key) / "claim.json").is_file())
        request = (folder / "request.json").read_bytes()
        self.assertEqual(model.digest(request), digest)
        key = json.loads(request)["request_id"]
        self.events.append(("launch", key))
        (folder / "model.prt").write_bytes(key.encode("ascii"))
        volume = measurements(key)["volume_mm3"]
        (folder / "saved.json").write_bytes(model.encode(dict(digest=digest, volume_mm3=volume)))
        return volume

    def reopen(self, root, part, *, shaft=False):
        self.assertEqual(root, self.root)
        key = part.read_text(encoding="ascii")
        self.events.append(("reopen", key))
        self.assertEqual(shaft, key.startswith("shaft"))
        if self.interrupt and key == "flange-80":
            raise KeyboardInterrupt
        return measurements(key)

    def submit(self, key=None):
        return model.submit(self.raw, "create", self.root, output=self.output, approval=key)

    def review(self):
        report = ready.review(self.row, self.output, self.key)
        self.assertIs(report["historical_only"], True)
        for flag in ("nx_started", "execution_authorized", "retry_allowed"):
            self.assertIs(report[flag], False)
        return report

    def test_wrong_approval_or_changed_installation_never_claims(self):
        wrong = ("a" if self.key[0] != "a" else "b") + self.key[1:]
        self.assertEqual(self.submit(wrong)["error"], "approval_mismatch")
        (self.root / "NXBIN/python37.dll").write_bytes(b"changed")
        self.assertEqual(self.submit(self.key)["error"], "approval_mismatch")
        self.assertFalse(self.output.exists())
        self.assertFalse(model.location(self.key).exists())
        self.assertFalse(model.location(wrong).exists())
        self.assertEqual(self.events, [])

    def test_commit_audit_and_no_replay(self):
        outcome = self.submit(self.key)
        self.assertEqual(outcome["status"], "verified", outcome)
        expected = ["shaft-three", "flange-80", "shaft-inch"]
        events = [(action, name) for name in expected for action in ("launch", "reopen")]
        self.assertEqual(self.events, events)
        audit = model.dispatch_receipt.verify(self.output, self.raw)
        self.assertEqual(outcome["audit"], audit)
        self.assertEqual([item["request_id"] for item in audit["items"]], expected)
        self.assertEqual(model.status(self.key)["outcome"], outcome)
        history = self.review()
        self.assertEqual(history["status"], "historical_verified")
        self.assertTrue(history["sample_batch"])
        self.assertEqual(history["operations"], ["shaft", "flange", "shaft"])
        self.assertEqual(self.submit(self.key)["status"], "already_claimed")
        (self.output / "02/model.prt").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            model.dispatch_receipt.verify(self.output, self.raw)
        self.assertEqual(self.review()["status"], "incomplete")
        self.assertEqual(self.submit(self.key)["status"], "already_claimed")
        self.assertEqual(self.events, events)

    def test_record_path_aliases(self):
        folder = model.location(self.key)
        with patch.object(Path, "resolve", return_value=folder.with_name("other")):
            with self.assertRaises(ValueError):
                model.location(self.key)
        if sys.platform == "win32":
            extended = Path("\\\\?\\" + str(folder))
            with patch.object(Path, "resolve", return_value=extended):
                self.assertEqual(model.location(self.key), folder)
            with patch.object(Path, "resolve", return_value=extended.with_name("other")):
                with self.assertRaises(ValueError):
                    model.location(self.key)

    def test_concurrent_claim_only_one_execution(self):
        start = Barrier(2, timeout=10)

        def contend():
            start.wait()
            return self.submit(self.key)

        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(contend) for _ in range(2)]
            replies = [future.result(timeout=20) for future in futures]
        winner, = [r for r in replies if r["status"] == "verified"]
        loser, = [r for r in replies if r is not winner]
        # A contender may see the new output before it reaches exclusive claim creation.
        if loser["status"] == "rejected":
            self.assertEqual(loser["error"], "choose_new_directory")
        else:
            self.assertEqual(loser["status"], "already_claimed")
        self.assertEqual(model.status(self.key)["outcome"], winner)
        self.assertEqual(self.review()["status"], "historical_verified")
        self.assertEqual(self.events, [(action, name) for name in ("shaft-three", "flange-80", "shaft-inch")
                                       for action in ("launch", "reopen")])

    def test_interrupted_reopen_preserves_partial_progress(self):
        self.interrupt = True
        self.assertEqual(self.submit(self.key)["status"], "uncertain")
        events = [(action, name) for name in ("shaft-three", "flange-80") for action in ("launch", "reopen")]
        self.assertEqual(self.events, events)
        self.assertTrue((self.output / "02/model.prt").is_file())
        self.assertFalse((self.output / "03-started.json").exists())
        self.assertFalse((model.location(self.key) / "outcome.json").exists())
        self.assertEqual(model.status(self.key)["status"], "uncertain")
        self.interrupt = False
        history = self.review()
        self.assertEqual(history["status"], "incomplete")
        self.assertEqual([i["status"] for i in history["progress"]["items"]],
                         ["verified", "possibly_executed", "no_record"])
        self.assertEqual(self.submit(self.key)["status"], "already_claimed")
        self.assertEqual(self.events, events)
        self.assertFalse((model.location(self.key) / "outcome.json").exists())


if __name__ == "__main__":
    unittest.main()
