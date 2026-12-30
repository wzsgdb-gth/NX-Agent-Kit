import sys
from pathlib import Path
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grant_policy as g


class GrantTests(unittest.TestCase):
    def test_scope_is_exact(self):
        digest = "a" * 64
        rules = g.parse(["a/x@" + digest, "b/y"], g.TOOL)
        self.assertTrue(g.permits(rules, "a/x", digest))
        self.assertFalse(g.permits(rules, "a/y", digest))
        self.assertFalse(g.permits(rules, "a/x", "b" * 64))
        self.assertTrue(g.permits(rules, "b/y", "b" * 64))
        self.assertFalse(g.permits(rules, "b/y", None))
        self.assertFalse(g.permits({}, "a/x", digest))

    def test_reject_conflicting_grants(self):
        pin = "a@" + "a" * 64
        for group in ([pin, "a"], ["a", pin], [pin, pin], ["a", "a"],
                      [pin, "a@" + "b" * 64]):
            with self.subTest(group=group), self.assertRaises(ValueError):
                g.parse(group, g.SKILL)

    def test_invalid_syntax(self):
        for invalid in ("a@", "a@@", "a@1", "a@" + "A" * 64, "a@" + "f" * 65,
                        "a@" + "f" * 64 + "\n", "a/b", " a", 1, None):
            with self.subTest(value=invalid), self.assertRaises(ValueError):
                g.parse([invalid], g.SKILL)
        with self.assertRaises(ValueError):
            g.parse("abc", g.SKILL)

    def test_pins_use_only_selected_catalog(self):
        digest = "f" * 64
        rows = lambda: [dict(name="a", digest=digest), dict(name="b", digest=digest)]
        self.assertEqual(g.pins(["a"], [], rows, self.fail), ["--skill=a@" + digest])
        with self.assertRaises(ValueError):
            g.pins(["a@" + "e" * 64], [], rows, self.fail)
        with self.assertRaises(ValueError):
            g.pins(["a"], [], lambda: rows() * 2, self.fail)


if __name__ == "__main__":
    unittest.main()
