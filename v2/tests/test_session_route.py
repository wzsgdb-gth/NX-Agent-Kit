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

    def test_sessions_include_unmatched_process_without_exposing_path(self):
        self.snapshot.return_value = self.processes
        result = route.sessions(self.rows)
        self.snapshot.assert_called_once_with()
        self.assertIsInstance(result, list)
        self.assertCountEqual(result, [
            (self.rows[0], dict(pid=1, started="501")),
            (self.rows[1], dict(pid=2, started="502")),
            (None, dict(pid=3, started="503")),
        ])
        self.snapshot.return_value = []
        self.assertEqual(route.sessions(self.rows), [])
        with self.assertRaises(ValueError):
            route.select(self.rows, fingerprint=self.rows[0]["fingerprint"])

    def test_fingerprint_selects_one_running_installation(self):
        self.snapshot.return_value = self.processes
        pin = self.rows[1]["fingerprint"]
        row, identity = route.select(self.rows, fingerprint=pin)
        self.snapshot.assert_called_once_with()
        self.assertIs(row, self.rows[1])
        self.assertEqual(identity, dict(pid=2, started="502"))
        self.snapshot.return_value = self.processes[:1]
        with self.assertRaises(ValueError):
            route.select(self.rows, fingerprint=pin)

    def test_same_installation_needs_pid_even_with_fingerprint(self):
        first = self.processes[0]
        self.snapshot.return_value = [first, dict(first, pid=8, started="777")]
        pin = self.rows[0]["fingerprint"]
        with self.assertRaises(ValueError):
            route.select(self.rows, fingerprint=pin)
        self.assertEqual(route.select(self.rows, 8, fingerprint=pin),
                         (self.rows[0], dict(pid=8, started="777")))

    def test_pid_and_fingerprint_must_agree(self):
        self.snapshot.return_value = self.processes
        pin = self.rows[0]["fingerprint"]
        for pid in (2, 3, 4, True):
            with self.subTest(pid=pid), self.assertRaises(ValueError):
                route.select(self.rows, pid, fingerprint=pin)

    def test_duplicate_fingerprints_even_if_only_one_is_running(self):
        self.snapshot.return_value = self.processes[:1]
        pin = self.rows[0]["fingerprint"]
        rows = [self.rows[0], dict(self.rows[1], fingerprint=pin)]
        with self.assertRaises(ValueError):
            route.sessions(rows)
        with self.assertRaises(ValueError):
            route.select(rows, 1, fingerprint=pin)

    def test_invalid_fingerprint_or_invalid_unselected_process(self):
        self.snapshot.return_value = self.processes[:1]
        for pin in ("", "a" * 63, "A" * 64, "1" * 64 + "\n", 1, True, {}, "f" * 64):
            with self.subTest(pin=pin), self.assertRaises(ValueError):
                route.select(self.rows, fingerprint=pin)
        self.snapshot.return_value = [self.processes[0], dict(self.processes[2], started="0")]
        with self.assertRaises(ValueError):
            route.sessions(self.rows)
        with self.assertRaises(ValueError):
            route.select(self.rows, fingerprint=self.rows[0]["fingerprint"])
