import asyncio
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import channel
from engineering import installation_id
from resident import client


class Resident(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.profile = "res" + "a" * 24
        self.root = self.home / "中文 NX1872"
        self.root.mkdir()

    def test_scoping(self):
        with patch.object(channel, "query") as query:
            for profile, method in [
                ("default", "nx_status"),
                (self.profile, "nx_new_part"),
                ("../../bad", "nx_release"),
            ]:
                with self.assertRaises(ValueError):
                    client.ask(self.root, profile, method)
            query.assert_not_called()
            path = channel.state_path(self.profile)
            path.parent.mkdir()
            path.touch()
            client.ask(self.root, self.profile, "nx_status")
            query.assert_called_once_with(
                path, "nx_status", expected=installation_id(self.root)
            )

    def test_isolated_menu(self):
        tools = asyncio.run(client.create(self.root, self.profile).list_tools())
        self.assertEqual(
            {t.name for t in tools},
            {"resident_status", "resident_part_info", "resident_release"},
        )

    @skipUnless(sys.platform == "win32", "Windows .NET Framework bridge test")
    def test_transport(self):
        src = Path(__file__).resolve().parents[1] / "resident"
        csc = (
            Path(os.environ["WINDIR"]) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"
        )
        exe = self.home / "offline.exe"
        subprocess.run(
            [
                str(csc),
                "/nologo",
                "/out:" + str(exe),
                str(src / "Bridge.cs"),
                str(src / "Offline.cs"),
            ],
            check=True,
            timeout=45,
        )
        with subprocess.Popen(
            [str(exe), str(self.home), str(self.root)],
            stdout=subprocess.PIPE,
            text=True,
        ) as proc:
            try:
                profile = proc.stdout.readline().strip()
                path = channel.state_path(profile)
                self.assertTrue(
                    client.ask(self.root, profile, "nx_status")["result"]["connected"]
                )
                self.assertIn("error", channel.query(path, "nx_new_part"))
                with self.assertRaises(ValueError):
                    client.ask(self.home, profile, "nx_status")
                self.assertEqual(
                    client.ask(self.root, profile, "nx_part_info")["result"][
                        "body_count"
                    ],
                    7,
                )
                self.assertTrue(
                    client.ask(self.root, profile, "nx_status")["result"]["connected"]
                )
                self.assertTrue(
                    client.ask(self.root, profile, "nx_release")["result"][
                        "release_requested"
                    ]
                )
                self.assertEqual(proc.wait(timeout=5), 0)
                self.assertFalse(path.exists())
            finally:
                if proc.poll() is None:
                    proc.kill()
