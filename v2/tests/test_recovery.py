import contextlib
import io
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import AsyncMock, patch

import adapt
import doctor
import recovery


class Recovery(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        exe = self.root / "NXBIN/ugraf.exe"
        exe.parent.mkdir()
        exe.touch()
        self.expected = adapt.config(self.root)
        self.path = self.root / "中文.json"
        self.doc = {
            "pref": True,
            "mcpServers": {
                "nx_resources_local": {"env": {"TOKEN": "PRIVATE"}},
                "nxak2_runtime": {"command": "NEVER_RUN"},
                "nxak2_other": {"disabled": True},
            },
        }
        self.before = json.dumps(self.doc, indent=3).encode("utf-8-sig")
        self.path.write_bytes(self.before)
        self.args = ["--root", self.root, "--repair", self.path]

    def cli(self, *args, fail=False):
        buf = io.StringIO()
        with (
            patch.object(sys, "argv", ["adapt.py", *map(str, args)]),
            contextlib.redirect_stdout(buf),
        ):
            if fail:
                with self.assertRaises(SystemExit) as err:
                    adapt.main()
                self.assertEqual(err.exception.code, 2)
            else:
                adapt.main()
        for item in ("PRIVATE", "NEVER_RUN", "nx_resources_local", "nxak2_other"):
            self.assertNotIn(item, buf.getvalue())
        return json.loads(buf.getvalue())

    def test_preview(self):
        with patch.object(doctor, "verify") as verify:
            result = self.cli(*self.args)["repair"]
            verify.assert_not_called()
        self.assertEqual(result["change"], ["nxak2_runtime"])
        self.assertIn("nxak2_adapt", result["add"])
        self.assertFalse((self.root / ".nxak-v2/recovery").exists())
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_real_stdio_and_offline_restore(self):
        result = self.cli(*self.args, "--apply")
        self.assertTrue(result["verification"]["ok"])
        self.assertEqual(result["repair"]["status"], "applied")
        self.doc["mcpServers"].update(self.expected["mcpServers"])
        self.assertEqual(recovery.decode(self.path.read_bytes()), self.doc)
        self.assertEqual(
            self.cli(*self.args, "--apply")["repair"],
            {"status": "unchanged", "add": [], "change": [], "untouched": 4},
        )
        with patch.object(adapt, "report", side_effect=AssertionError):
            self.cli(
                "--rollback", self.path, "--backup-id", result["repair"]["backup_id"]
            )
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_failed_verification(self):
        with patch.object(
            doctor, "verify", new=AsyncMock(return_value={"ok": False})
        ) as v:
            self.cli(*self.args, "--apply", fail=True)
            v.assert_awaited_once_with(self.expected)
        self.assertEqual(self.path.read_bytes(), self.before)
        self.assertFalse((self.root / ".nxak-v2/recovery").exists())

    def test_invalid(self):
        for raw in [
            '{"mcpServers":{},"mcpServers":{}}',
            '{"mcpServers":{},"x":NaN}',
            '{"mcpServers":{"nxak2_runtime":{"disabled":true}}}',
            '{"mcpServers":{"nxak2_runtime":{"env":{}}}}',
            "{}",
            " " * 1048577,
        ]:
            self.path.write_bytes(raw.encode())
            with self.assertRaises(ValueError):
                recovery.plan(self.path, self.expected)

    def test_automatic_restore(self):
        info, tx = recovery.plan(self.path, self.expected)
        with (
            patch.object(recovery, "readback", return_value=False),
            self.assertRaises(ValueError),
        ):
            recovery.apply(info, tx)
        self.assertEqual(info["status"], "auto_restored")
        self.assertEqual(self.path.read_bytes(), self.before)

    def test_racing_writer(self):
        info, tx = recovery.plan(self.path, self.expected)
        self.path.write_bytes(b"edited")
        with self.assertRaises(ValueError):
            recovery.apply(info, tx)
        self.assertEqual(self.path.read_bytes(), b"edited")

    def test_changed_after_replace(self):
        info, tx = recovery.plan(self.path, self.expected)

        def concurrent(*args):
            self.path.write_bytes(b"edited")
            return False

        with (
            patch.object(recovery, "readback", side_effect=concurrent),
            self.assertRaises(ValueError),
        ):
            recovery.apply(info, tx)
        self.assertEqual(info["status"], "recovery_required")
        self.assertEqual(self.path.read_bytes(), b"edited")

    def test_invalid_restore(self):
        info, tx = recovery.plan(self.path, self.expected)
        recovery.apply(info, tx)
        key = info["backup_id"]
        other = self.root / "other.json"
        other.write_bytes(tx[2])
        for p, k in [(other, key), (self.path, "../" + key)]:
            with self.assertRaises(ValueError):
                recovery.rollback(p, k)
        (recovery.directory() / key).write_bytes(b"damaged")
        self.cli("--rollback", self.path, "--backup-id", key, fail=True)
        self.assertEqual(self.path.read_bytes(), tx[2])

    def test_replace_denied(self):
        info, tx = recovery.plan(self.path, self.expected)
        with (
            patch.object(recovery.os, "replace", side_effect=PermissionError),
            self.assertRaises(PermissionError),
        ):
            recovery.apply(info, tx)
        self.assertEqual(info["status"], "not_applied")
        self.assertEqual(self.path.read_bytes(), self.before)
        self.assertEqual([p for p in self.root.iterdir() if p.is_file()], [self.path])

    def test_hard_link(self):
        alias = self.root / "linked.json"
        alias.hardlink_to(self.path)
        with self.assertRaises(ValueError):
            recovery.plan(self.path, self.expected)

    def test_merged_size_limit(self):
        raw = b'{"mcpServers":{},"padding":""}'
        self.path.write_bytes(raw[:-2] + b"x" * (recovery.LIMIT - len(raw)) + raw[-2:])
        with self.assertRaisesRegex(ValueError, "merged profile"):
            recovery.plan(self.path, self.expected)

    def test_repair_again_after_restore(self):
        for _ in range(2):
            info, tx = recovery.plan(self.path, self.expected)
            recovery.apply(info, tx)
            recovery.rollback(self.path, info["backup_id"])
        self.assertEqual(len(list(recovery.directory().iterdir())), 1)
