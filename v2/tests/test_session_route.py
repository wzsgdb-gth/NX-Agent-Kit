from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import session_route as route


class SessionRoute(TestCase):
    def setUp(self):
        self.base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.rows = []
        self.processes = []
        for index, folder in enumerate(("NXBIN", "UGII", "NXBIN"), 1):
            root = self.base / str(index)
            exe = root / folder / "ugraf.exe"
            exe.parent.mkdir(parents=True)
            exe.touch()
            self.rows.append(dict(root=str(root), version=str(index),
                                  fingerprint=str(index) * 64, runner_present=True))
            self.processes.append(dict(pid=index, started=str(500 + index), path=str(exe)))
        self.rows.pop()  # third installation is outside this inventory
        self.snapshot = self.enterContext(patch.object(route.target, "_processes"))

    def test_single_process_among_installations(self):
        self.snapshot.return_value = self.processes[1:2]
        row, identity = route.select(self.rows)
        self.assertIs(row, self.rows[1])
        self.assertEqual(identity, dict(pid=2, started="502"))
        self.snapshot.assert_called_once_with()

    def test_explicit_pid_disambiguates_in_one_snapshot(self):
        self.snapshot.return_value = self.processes
        self.assertEqual(route.select(self.rows, 1), (self.rows[0], dict(pid=1, started="501")))
        self.snapshot.assert_called_once_with()
        for pid in (None, 3, 4, 0, -1, True, "1", 2147483648):
            with self.subTest(pid=pid), self.assertRaises(ValueError):
                route.select(self.rows, pid)

    def test_no_implicit_choice_with_unknown_or_multiple_instances(self):
        one, two, unknown = self.processes
        for snapshot in ([], [unknown], [one, unknown], [one, two], [one, dict(one, pid=8)]):
            self.snapshot.return_value = snapshot
            with self.assertRaises(ValueError):
                route.select(self.rows)

    def test_invalid_snapshot_even_when_requested_pid_exists(self):
        one, two, _ = self.processes
        for bad in (dict(two, pid=1), dict(two, started="0"), dict(two, started=502),
                    dict(two, started="3155378976000000000"), dict(two, other=None),
                    dict(two, path="ugraf.exe"), dict(two, pid=True), {}):
            self.snapshot.return_value = [one, bad]
            with self.assertRaises(ValueError):
                route.select(self.rows, 1)
        self.snapshot.side_effect = OSError()
        with self.assertRaises(ValueError):
            route.select(self.rows)

    def test_bad_inventory_and_nonstandard_directory(self):
        self.snapshot.return_value = self.processes[:1]
        for rows in ([], {}, [{}], self.rows * 2, [dict(self.rows[0], executable=self.processes[1]["path"])]):
            with self.assertRaises(ValueError):
                route.select(rows)
        exe = self.base / "1/other/ugraf.exe"
        exe.parent.mkdir()
        exe.touch()
        self.snapshot.return_value = [dict(self.processes[0], path=str(exe))]
        with self.assertRaises(ValueError):
            route.select(self.rows, 1)
