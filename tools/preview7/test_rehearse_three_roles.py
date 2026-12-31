"""Three-role migration exercises with an inert synthetic V1 source."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rehearse_three_roles as module
import test_workbuddy_cutover as fixtures


class ThreeRoles(unittest.TestCase):
    def setUp(self):
        fixtures.Cutover.setUp(self)
        if not str(self.base).isascii():
            self.skipTest("Dedicated background home requires ASCII")
        for name in ("serve.py", "workbuddy_queries.py", "workbuddy_edit.py"):
            (self.package / "v2" / name).touch()
        (self.base / "background-home").mkdir()
        self.source = self.base / "mcp.json"
        self.source.write_bytes(self.raw)

    def test_private_rehearsal_preserves_source(self):
        with patch.object(module, "probe", side_effect=AssertionError):
            result = module.rehearse(self.source, self.package, self.root)
        self.assertEqual(self.source.read_bytes(), self.raw)
        self.assertTrue(result["rollback_byte_exact"] and result["conflict_preserved"])
        self.assertTrue(result["rollback_idempotent"])
        self.assertFalse(result["cutover_allowed"] or result["stdio_verified"])
        self.assertNotIn("sentinel", str(result))

    def test_routes_and_environment(self):
        data = module.candidate(self.raw, self.package, self.root)["mcpServers"]
        self.assertEqual(data["other"], self.services["other"])
        self.assertEqual(data["nx_runtime"]["env"], {})
        bg = data[module.BG]
        self.assertEqual(bg["args"][3:], ["background", "--root", str(self.root)])
        self.assertEqual(bg["env"]["USERPROFILE"], str(self.base / "background-home"))
        self.assertNotIn("private", bg["env"])

    def test_reject_collisions(self):
        for key in (module.BG, "NXAK2_BACKGROUND", "NX-API"):
            raw = module.cut.encode({"mcpServers": {**self.services, key: {}}})
            with self.assertRaises(ValueError):
                module.candidate(raw, self.package, self.root)

    def test_missing_edit_module(self):
        (self.package / "v2/workbuddy_edit.py").unlink()
        with self.assertRaises(ValueError):
            module.rehearse(self.source, self.package, self.root)
        self.assertEqual(self.source.read_bytes(), self.raw)

    def test_wrong_root(self):
        with self.assertRaises(ValueError):
            module.rehearse(self.source, self.package, self.base)
        self.assertEqual(self.source.read_bytes(), self.raw)
