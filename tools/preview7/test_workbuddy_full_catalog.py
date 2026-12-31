from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_full_catalog as catalog


def line(role, count, session="private", second=10):
    return (f'[2026/12/31 13:04:{second}.001] [Info] [pid=55] [CapabilityPreparation] '
            f'catalog session={session} {{"server":"nxak2-{role}","tools":{count}}}').encode()


class ClientTools(unittest.TestCase):
    def test_single_snapshot(self):
        rows = [line("api", 7), line("runtime", 40), line("background", 7)]
        result = catalog.latest(rows)
        self.assertTrue(result["menu_matches"])
        self.assertNotIn("private", str(result))
        self.assertFalse(catalog.latest(rows + [line("api", 0, second=11)])["menu_matches"])

    def test_reject_mixed_preparations(self):
        for row in (line("background", 7, "other"), line("background", 7, second=20)):
            self.assertFalse(catalog.latest([line("api", 7), line("runtime", 40), row])["menu_matches"])

    def test_skip_unrelated_and_echoed_text(self):
        row = line("background", 7)
        self.assertFalse(catalog.latest([b"echo " + row, row + b" text", line("other", 3)])["observed"])
