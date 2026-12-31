"""Check each fixed integration fixture offline without starting NX."""
import ast
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_file_cycle as cycle
import verify_pulley663 as wheel
from verify_profile663 import Profile
from verify_rollback663 import Rollback
from verify_shell663 import LegacyShell
from verify_workbuddy_edit import LISTEN


class ModelFixtures(unittest.TestCase):
    def test_journals(self):
        cases = [wheel, Profile(False), Profile(True), Rollback(False),
                 LegacyShell(LISTEN, False), LegacyShell(LISTEN, True)]
        for case in cases:
            with self.subTest(case=case):
                template = case.journal(cycle.JOURNAL)
                template.encode("ascii")
                ast.parse(template, feature_version=(3, 7))
                self.assertIn("run_staged(folder, 1, job,", template)
                self.assertIn('perform("export_step")', template)
                args = ["--model"]
                calls = list(cycle.SESSION_CALLS)
                calls.insert(1, ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])))
                case.configure(args, calls, set())
                if hasattr(case, "replacement"):
                    self.assertIn("--legacy-model", args)
                    self.assertEqual(len(calls), 9)
                    self.assertNotEqual(calls[1][0], "nx_box")
                else:
                    self.assertIn("--edit", args)
                    self.assertEqual(len(calls), 10)
                    self.assertIn(calls[2][0], case.dynamic)
