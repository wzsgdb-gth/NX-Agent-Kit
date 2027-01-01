import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import bootstrap


class Launcher(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "鎻掍欢 V2"
        self.root.mkdir()
        self.enterContext(patch.object(bootstrap, "HERE", self.root))
        self.enterContext(patch.object(Path, "home", return_value=self.root))
        self.run = self.enterContext(patch.object(bootstrap, "run"))
        self.env, self.python = bootstrap.location()

    def cli(self, *args):
        with patch.object(sys, "argv", ["bootstrap.py", *map(str, args)]):
            bootstrap.main()

    def test_readonly(self):
        self.cli("check")
        self.assertFalse(self.env.exists())
        self.assertTrue(self.run.call_args.args[0][-1].name == "adapt.py")
        with self.assertRaises(ValueError):
            self.cli("profile")

    def test_manual_environment(self):
        self.env.mkdir()
        with self.assertRaises(ValueError):
            self.cli("install")
        with self.assertRaises(ValueError):
            self.cli("retire")
        self.run.assert_not_called()

    def test_install_will_not_change_foreign_environment(self):
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        (self.env / "pyvenv.cfg").touch()
        with patch.object(sys, "version_info", (3, 12, 0)):
            with self.assertRaisesRegex(ValueError, "not created"):
                self.cli("install")
        self.run.assert_not_called()

    def test_profile(self):
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        self.cli("profile", "--root", self.root)
        cmd = self.run.call_args.args[0]
        self.assertEqual(cmd[0], self.python)
        self.assertEqual(cmd[2:6], ["--root", self.root, "--verify", "--write"])
        self.assertEqual(cmd[-1].parent, self.root / ".nxak-v2")
        self.assertNotIn("--apply", cmd)

    def test_install_and_retire(self):
        def fake(cmd):
            if "venv" in cmd:
                self.python.parent.mkdir(parents=True)
                self.python.touch()
                (self.env / "pyvenv.cfg").touch()

        self.run.side_effect = fake
        with patch.object(sys, "version_info", (3, 12, 0)):
            self.cli("install")
        self.assertTrue(
            any("--require-virtualenv" in c.args[0] for c in self.run.call_args_list)
        )
        self.cli("retire")
        self.assertFalse(self.env.exists())
        self.assertTrue(next(self.root.glob(".venv.retired-*")).is_dir())

    def test_manager_requires_local_venv(self):
        with self.assertRaisesRegex(ValueError, "install V2"):
            self.cli("manager")
        self.run.assert_not_called()
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        self.cli("manager")
        self.run.assert_called_once_with([self.python, self.root / "manager.py"])

    def test_workbuddy_install_is_explicit(self):
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        (self.env / "pyvenv.cfg").touch()
        (self.env / bootstrap.MARKER).write_bytes(b"NXAK2")
        with patch.object(sys, "version_info", (3, 12, 0)), patch.object(sys, "platform", "win32"):
            self.cli("install")
            self.assertFalse(any("psutil==7.2.2" in c.args[0] for c in self.run.call_args_list))
            self.run.reset_mock()
            self.cli("install", "--workbuddy")
            install, = [c.args[0] for c in self.run.call_args_list if "install" in c.args[0]]
            self.assertEqual(install[0], self.python)
            self.assertIn("--require-virtualenv", install)
            self.assertIn("psutil==7.2.2", install)
            self.assertIn("pywin32==312", install)
            self.assertTrue(any("win32gui" in str(c.args[0]) for c in self.run.call_args_list))

    def test_candidate_is_explicit_when_ambiguous(self):
        self.python.parent.mkdir(parents=True)
        self.python.touch()
        rows = [{"root": str(self.root / name), "build": name, "missing": {}, "version_match": True}
                for name in ("1872", "2612")]
        with patch.object(bootstrap.subprocess, "run") as scan:
            scan.return_value.returncode = 2
            scan.return_value.stdout = bootstrap.json.dumps({"status": "ambiguous", "candidates": rows})
            with patch("builtins.input", return_value=""):
                self.cli("candidate")
            self.run.assert_not_called()
            with patch("builtins.input", return_value="0"), self.assertRaises(ValueError):
                self.cli("candidate")
            self.run.assert_not_called()
            with patch("builtins.input", return_value="2"):
                self.cli("candidate")
            args = self.run.call_args.args[0]
            self.assertEqual(args[-3], rows[1]["root"])
            self.assertEqual(args[-1].parent, self.root / ".nxak-v2")

    def test_windows_menu(self):
        text = (
            Path(bootstrap.__file__)
            .with_name("Start-V2.cmd")
            .read_text(encoding="ascii")
        )
        self.assertIn("choice /c 12345678Q", text)
        self.assertIn(
            "if errorlevel 9 goto end\nif errorlevel 8 goto auto\nif errorlevel 7 goto candidate\nif errorlevel 6 goto manager\nif errorlevel 5 goto retire",
            text,
        )
        self.assertIn('set "NXAK_PY=py -3.12"', text)
        self.assertIn('where py.exe >nul 2>&1\nif not errorlevel 1 goto menu', text)
        self.assertIn(r'set NXAK_PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"', text)
        self.assertIn(":manager\n%NXAK_PY% -I bootstrap.py manager\ngoto done", text)
        self.assertIn(r'%NXAK_PY% -I -B auto_setup69.py --menu', text)
        self.assertIn(":profile\n%NXAK_PY% -I -B auto_setup69.py --menu --custom\ngoto done", text)
        self.assertIn(":auto\n%NXAK_PY% -I -B auto_setup69.py --menu\ngoto done", text)
        self.assertEqual(text.count("%NXAK_PY% -I bootstrap.py "), 6)
