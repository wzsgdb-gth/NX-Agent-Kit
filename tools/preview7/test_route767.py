"""Offline failure modes for the read-only dual-build check."""
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify_route767 as check

sys.path.insert(0, str(HERE.parents[1] / "v2"))
import background_route


class Route767(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(root=str(HERE / version), version=version, runner_present=True,
                          fingerprint=char*64) for version, char in (("1872", "1"), ("2612", "2"))]

    def test_actual_selector(self):
        check.check_routes(self.rows, background_route.select)

    def test_refuse_fallback(self):
        def fallback(rows, fingerprint=None):
            if not fingerprint:
                raise ValueError("choose")
            return next((r for r in rows if r["fingerprint"] == fingerprint), rows[0])

        with self.assertRaises(RuntimeError):
            check.check_routes(self.rows, fallback)
        with self.assertRaises(RuntimeError):
            check.check_routes(self.rows, lambda rows, fingerprint=None: rows[0])

    def test_refuse_unstable_route(self):
        def first(rows, fingerprint=None):
            background_route.select(rows, fingerprint)
            return rows[0]

        with self.assertRaises(RuntimeError):
            check.check_routes(self.rows, first)

    def test_refuse_duplicate_or_missing_runner(self):
        for rows in ([self.rows[0]], [self.rows[0]]*2,
                     [self.rows[0], dict(self.rows[1], runner_present=False)]):
            with self.assertRaises(RuntimeError):
                check.check_routes(rows, background_route.select)

    def test_cross_configuration(self):
        root = Path(self.rows[0]["root"])
        servers = {"nxak2_"+role: dict(args=[role, "--root", str(root)])
                   for role in ("adapt", "runtime", "background")}
        check.check_config(dict(mcpServers=servers), root)
        servers["nxak2_background"]["args"][-1] = self.rows[1]["root"]
        with self.assertRaises(RuntimeError):
            check.check_config(dict(mcpServers=servers), root)

    def test_rejection_does_not_mask_io(self):
        with self.assertRaises(OSError):
            check.reject(lambda: (_ for _ in ()).throw(OSError("unavailable")))
