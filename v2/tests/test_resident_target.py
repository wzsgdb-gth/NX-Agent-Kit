import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from resident import target


class Target(TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.root = Path(temp).resolve() / "NX 版本"
        self.exe = self.root / "NXBIN/ugraf.exe"
        self.exe.parent.mkdir(parents=True)
        self.exe.write_bytes(b"fixture")
        self.row = dict(root=str(self.root), version="1", runner_present=True, fingerprint="a"*64)
        self.first = dict(pid=103, path=str(self.exe), started="639999999999999999")
        self.second = dict(self.first, pid=104)
        self.enterContext(patch.object(target, "_powershell", return_value="powershell.exe"))
        self.run = self.enterContext(patch.object(subprocess, "run"))

    def respond(self, processes):
        data = json.dumps(processes, ensure_ascii=False).encode("utf-8-sig")
        self.run.return_value = subprocess.CompletedProcess([], 0, data, b"")

    def test_none_requires_no_pid(self):
        self.respond([])
        self.assertIsNone(target.select(self.row))
        with self.assertRaises(ValueError):
            target.select(self.row, 103)
        cmd = self.run.call_args.args[0]
        self.assertIn("-NoProfile", cmd)
        self.assertIn("-NonInteractive", cmd)
        self.assertIn("Get-Process -Name ugraf", cmd[-1])
        self.assertNotIn("WindowTitle", cmd[-1])
        self.assertNotIn(str(self.root), cmd[-1])
        self.assertEqual(self.run.call_args.kwargs["creationflags"],
                         getattr(subprocess, "CREATE_NO_WINDOW", 0))

    def test_both_layouts_and_reused_pid(self):
        self.respond([self.first])
        first = target.select(self.row)
        self.assertEqual(first, dict(pid=103, started=self.first["started"]))
        legacy = self.root / "UGII/ugraf.exe"
        legacy.parent.mkdir()
        self.exe.rename(legacy)
        self.respond([dict(self.first, path=str(legacy), started="640000000000000000")])
        self.assertNotEqual(target.select(self.row, 103), first)

    def test_selected_executable_is_binding(self):
        legacy = self.root / "UGII/ugraf.exe"
        legacy.parent.mkdir()
        legacy.touch()
        extra = dict(self.second, path=str(legacy))
        self.respond([extra, self.first])
        row = dict(self.row, executable=str(self.exe))
        self.assertEqual(target.select(row)["pid"], 103)
        self.assertEqual(target.select(self.row, 104, with_executable=True),
                         dict(pid=104, started=extra["started"], executable=str(legacy)))
        self.assertEqual(target.select(dict(row, executable=str(legacy)))["pid"], 104)
        with self.assertRaises(ValueError):
            target.select(row, 104)
        self.respond([extra])
        with self.assertRaises(ValueError):
            target.select(row)
        with self.assertRaises(ValueError):
            target.select(dict(row, executable=None))

    def test_limited_identity_is_checked_and_errors_are_not_ignored(self):
        self.respond([{"pid": 103}, {"pid": 104}])
        with patch.object(target, "_identity", side_effect=[self.first, self.second]):
            self.assertEqual(target.select(self.row, 104)["started"], self.second["started"])
        with patch.object(target, "_identity", side_effect=[self.first, PermissionError()]):
            with self.assertRaises(ValueError):
                target.select(self.row, 103)
        self.respond([{"pid": False}])
        with self.assertRaises(ValueError):
            target.select(self.row)

    def test_multiple_processes(self):
        self.respond([self.first, self.second])
        with self.assertRaises(ValueError):
            target.select(self.row)
        self.assertEqual(target.select(self.row, 104)["pid"], 104)
        with self.assertRaises(ValueError):
            target.select(self.row, 105)

    def test_other_installation(self):
        other = self.root.parent / "NX 2/NXBIN/ugraf.exe"
        other.parent.mkdir(parents=True)
        other.touch()
        proc = dict(self.second, path=str(other))
        self.respond([proc, self.first])
        self.assertEqual(target.select(self.row)["pid"], 103)
        with self.assertRaises(ValueError):
            target.select(self.row, 104)
        self.respond([proc])
        with self.assertRaises(ValueError):
            target.select(self.row)

    def test_invalid_snapshot(self):
        for data in (None, {}, [self.first, self.first], [dict(self.first, pid=True)],
                     [self.first, dict(self.second, path=None)], [dict(self.first, extra="x")],
                     [dict(self.first, path=str(self.root / "UGII/ugraf.exe"))],
                     [dict(self.first, started=123)], [dict(self.first, started="0")],
                     [dict(self.first, started="3155378976000000000")]):
            self.respond(data)
            with self.subTest(data=data), self.assertRaises(ValueError):
                target.select(self.row)

    def test_invalid_request(self):
        for pid in (True, 0, -1, 2**32, "103"):
            with self.assertRaises(ValueError):
                target.select(self.row, pid)
        for row in ({}, dict(root="."), dict(root=str(self.root.parent)), None):
            with self.assertRaises(ValueError):
                target.select(row)
        self.run.assert_not_called()

    def test_process_errors_are_not_empty_inventory(self):
        for error in (FileNotFoundError(), subprocess.TimeoutExpired("ps", 15),
                      subprocess.CalledProcessError(1, "ps")):
            self.run.side_effect = error
            with self.assertRaises(ValueError):
                target.select(self.row)
        self.run.side_effect = None
        for data, err in ((b"", b""), (b"[]", b"error"), (b'[{"pid":1,"pid":2}]', b"")):
            self.run.return_value = subprocess.CompletedProcess([], 0, data, err)
            with self.assertRaises(ValueError):
                target.select(self.row)
