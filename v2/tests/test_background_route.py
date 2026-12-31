"""Synthetic multi-installation selection. No OS discovery or process calls."""
from pathlib import Path
import sys
import unittest

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from background_route import select


class BackgroundRoute(unittest.TestCase):
    def setUp(self):
        self.a = dict(root=r"C:\Siemens\NX1872", version="1872.1500", runner_present=True,
                      fingerprint="a"*64)
        self.b = dict(root=r"D:\设计 工具\NX2312", version="2312", runner_present=True,
                      fingerprint="b"*64)
        self.off = dict(self.b, runner_present=False)

    def reject(self, rows, key=None):
        with self.assertRaises(ValueError):
            select(rows, key)

    def test_only_one_eligible(self):
        for rows in ([self.a], [self.a, self.off], [self.off, self.a]):
            chosen = select(rows)
            self.assertEqual(chosen, self.a)
            self.assertIsNot(chosen, self.a)
        self.reject([])
        self.reject([self.off])

    def test_exact_pin_disambiguates(self):
        for rows in ([self.a, self.b], [self.b, self.a]):
            self.reject(rows)
            for row in rows:
                self.assertEqual(select(rows, row["fingerprint"]), row)
        # A version label alone is not a unique installation identity.
        same_version = dict(self.b, version=self.a["version"])
        self.reject([self.a, same_version])
        self.assertEqual(select([self.a, same_version], self.b["fingerprint"]), same_version)

    def test_stale_or_unavailable_pin_never_switches(self):
        self.reject([self.a, self.off], self.off["fingerprint"])
        self.reject([self.a], self.b["fingerprint"])
        self.reject([dict(self.a, fingerprint="f"*64)], self.a["fingerprint"])
        for bad in ("", "a"*63, "a"*65, "A"*64, "x"*64, [], False, b"a"*64):
            self.reject([self.a], bad)

    def test_duplicates_even_when_unavailable(self):
        for duplicate in (dict(self.off, root=self.a["root"]),
                          dict(self.off, root="c:/SIEMENS/NX1872/"),
                          dict(self.off, fingerprint=self.a["fingerprint"]), self.a.copy()):
            self.reject([self.a, duplicate], self.a["fingerprint"])

    def test_validate_even_nonselected_rows(self):
        for rows in (None, {}, "inventory", (self.a,)):
            self.reject(rows)
        invalid = [None, [], {}, dict(self.off, extra=True)]
        invalid.extend({k:v for k,v in self.off.items() if k != field} for field in self.off)
        invalid.extend(dict(self.off, **change) for change in (
            dict(root="relative"), dict(root=r"C:relative"), dict(root=r"\\server\NX"),
            dict(root=r"D:\NX\..\bin"), dict(root=r"C:\NX:stream"), dict(root="D:\x00"),
            dict(root=42), dict(version=None), dict(version="  "), dict(version="ver\n"),
            dict(runner_present=0), dict(runner_present="false"), dict(fingerprint="bad")))
        for row in invalid:
            with self.subTest(row=row):
                self.reject([self.a, row], self.a["fingerprint"])


if __name__ == "__main__":
    unittest.main()
