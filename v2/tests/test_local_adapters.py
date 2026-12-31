import contextlib
import io
import json
import subprocess
import sys
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import patch

import adapt
import local_adapters as adapters


class Profiles(TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "NX1872"
        self.other = self.home / "NX新"
        for root in (self.root, self.other):
            (root / "NXBIN").mkdir(parents=True)
            (root / "NXBIN/ugraf.exe").touch()
        self.live = {
            "installation_id": adapt.identifier(self.root),
            "version_env": "1872",
            "work_part": True,
            "members_present": {name: True for name in adapt.REQUIRED["sketch"]},
        }
        self.query = self.enterContext(
            patch.object(adapt, "query", return_value={"result": self.live})
        )

    def cli(self, *args, root=None, role="sketch", fail=False):
        out, err = io.StringIO(), io.StringIO()
        argv = [
            "local_adapters.py",
            "--root",
            str(root or self.root),
            "--role",
            role,
            *map(str, args),
        ]
        with (
            patch.object(sys, "argv", argv),
            contextlib.redirect_stdout(out),
            contextlib.redirect_stderr(err),
        ):
            if fail:
                with self.assertRaises(SystemExit) as e:
                    adapters.main()
                self.assertEqual(e.exception.code, 2)
                self.assertNotIn(str(self.home), err.getvalue())
                self.assertEqual(out.getvalue(), "")
                return
            adapters.main()
        return json.loads(out.getvalue())

    def test_no_side_effects(self):
        data = self.cli("plan", "--compare-root", self.other)
        self.assertFalse(data["candidate"])
        self.assertNotIn(str(self.home), str(data))
        self.assertEqual(data["reference_xml"], "no_xml")
        self.assertIsNone(self.cli("status")["active"])
        self.query.assert_not_called()
        self.assertFalse((self.home / ".nxak-v2").exists())

    def test_blocked_plans(self):
        self.cli("save")
        self.cli("record", 1, "success", fail=True)
        self.live["members_present"][adapt.REQUIRED["sketch"][0]] = False
        result = self.cli("save", "--live")
        self.assertEqual(result["steps"][0]["lookup"], "CreateExtrudeBuilder")
        self.assertFalse(result["candidate"])
        self.cli("record", 2, "failure")
        self.cli("enable", 2, fail=True)
        self.assertEqual(self.cli("plan", "--live")["experience"][0]["failures"], 1)

    def activate(self, *options):
        version = self.cli("save", "--live", *options)["version"]
        self.cli("enable", version, fail=True)
        self.cli("record", version, "success")
        self.assertEqual(self.cli("enable", version)["active"], version)
        return version

    @patch("adapt.dc_mcp._build", return_value="1872.1500.0.0")
    @patch("local_adapters.webbrowser.open", return_value=True)
    def test_share(self, browser, build):
        from urllib.parse import parse_qs, urlsplit

        self.cli("share", fail=True)
        self.activate("--guide")
        self.live["private_log"] = "sensitive"
        preview = self.cli("share")
        for value in (str(self.home), self.live["installation_id"], "sensitive"):
            self.assertNotIn(value, str(preview))
        self.assertFalse(preview["execution_verified"])
        digest = preview["preview_sha256"]
        source = "https://github.com/example/adapter/commit/" + "a" * 40
        self.cli("share", "--source", source + "?private", fail=True)
        self.cli("share", "--source", source, "--open", digest, fail=True)
        self.live["work_part"] = False
        self.cli("share", "--open", digest, fail=True)
        self.live["work_part"] = True
        browser.assert_not_called()
        self.cli("share", "--open", digest)
        browser.assert_called_once()
        url = urlsplit(browser.call_args.args[0])
        self.assertEqual(url.netloc, "github.com")
        self.assertEqual(url.path, "/wzsgdb-gth/NX-Agent-Kit/issues/new")
        self.assertEqual(parse_qs(url.query)["body"], [preview["body"]])
        self.cli("record", 1, "failure")
        self.cli("share", "--open", digest, fail=True)
        browser.assert_called_once()

    @patch("adapt.dc_mcp._build", return_value="1872.1500.0.0")
    @patch("local_adapters.webbrowser.open", return_value=True)
    @skipUnless(shutil.which("git"), "Git required")
    def test_source_review(self, browser, build):
        self.activate()
        repo = self.home / "example"
        repo.mkdir()

        def git(*args):
            return subprocess.check_output(["git", "-C", str(repo), *args], env=adapters.git_environment()).decode().strip()

        def commit():
            git("add", ".")
            git("-c", "user.name=test", "-c", "user.email=test@example.org",
                "-c", "commit.gpgsign=false", "commit", "-qm", "test")
            return ["--repo", repo, "--source",
                    "https://github.com/example/adapter/commit/" + git("rev-parse", "HEAD")]

        git("init", "-q")
        code = repo / "adapter.py"
        code.write_text("def adapt(version): return {'version': version}", encoding="utf8")
        self.cli("share", *commit(), fail=True)
        (repo / "LICENSE").write_text("Example", encoding="utf8")
        good = commit()
        result = self.cli("share", *good)
        self.assertNotIn("def adapt", str(result))
        self.assertNotIn(str(repo), str(result))
        self.cli("share", *good, "--open", "wrong", fail=True)
        code.write_text("def broken(", encoding="utf8")
        self.cli("share", *commit(), fail=True)
        self.cli("share", *good, "--open", result["preview_sha256"], fail=True)
        code.write_text("pass", encoding="utf8")
        (repo / "private.prt").write_bytes(b"part")
        self.cli("share", *commit(), fail=True)
        browser.assert_not_called()

    @patch("adapt.dc_mcp._build", return_value="1872.1500.0.0")
    @patch("local_adapters.webbrowser.open")
    @patch("community_upload.upload")
    @patch("local_adapters.read_snapshot")
    def test_publish_requires_matching_review(self, snapshot, upload, browser, build):
        self.activate()
        files = {"LICENSE": b"Example", "adapter.py": b"BUILD = 1872"}
        snapshot.return_value = ("a" * 40, files)
        target = "example/nx-adapter-1872"
        args = ("share", "--repo", self.home, "--target", target)
        preview = self.cli(*args)
        self.assertFalse(preview["uploaded"])
        digest = preview["publish_sha256"]
        self.cli(*args, "--open", digest, fail=True)
        self.cli(*args[:-1], "example/different", "--publish", digest, fail=True)
        snapshot.return_value = ("b" * 40, files)
        self.cli(*args, "--publish", digest, fail=True)
        snapshot.return_value = ("a" * 40, dict(files, extra=b"unknown"))
        self.cli(*args, "--publish", digest, fail=True)
        snapshot.return_value = ("a" * 40, files)
        self.live["work_part"] = False
        self.cli(*args, "--publish", digest, fail=True)
        self.live["work_part"] = True
        upload.assert_not_called()
        upload.return_value = f"https://github.com/{target}/commit/" + "f" * 40
        result = self.cli(*args, "--publish", digest)
        self.assertTrue(result["uploaded"])
        self.assertFalse(result["issue_submitted"])
        self.assertIn(upload.return_value, result["draft"]["body"])
        self.assertNotIn(str(self.home), str(result))
        upload.assert_called_once_with(files, target, preview["snapshot"]["digest"])
        browser.assert_not_called()

    def test_share_unknown_build(self):
        self.activate()
        self.cli("share", fail=True)

    def test_versions_and_profile(self):
        self.assertEqual(self.activate(), 1)
        self.assertEqual(self.cli("save", "--live")["version"], 1)
        self.assertEqual(self.activate("--guide"), 2)
        self.assertIn("nxak2_guide", self.cli("profile")["mcpServers"])
        self.assertEqual(self.cli("rollback")["active"], 1)
        servers = self.cli("profile")["mcpServers"]
        self.assertIn("nxak2_sketch", servers)
        self.assertNotIn("nxak2_guide", servers)
        self.cli("disable")
        self.cli("profile", fail=True)
        self.assertIsNone(self.cli("status")["active"])

    def test_failure_revokes(self):
        self.activate()
        self.cli("record", 1, "failure", "--reason", "license")
        self.cli("profile", fail=True)
        self.cli("enable", 1, fail=True)
        self.assertIsNone(self.cli("status")["active"])
        memory = self.cli("plan", "--live")["experience"][0]
        self.assertEqual(memory["next"], "check_nx_license")
        self.assertEqual(
            (memory["latest"], memory["successes"], memory["failures"]),
            ("failure", 1, 1),
        )

    def test_isolation(self):
        self.activate()
        self.cli("profile", root=self.other, fail=True)
        self.cli("enable", 1, role="direct", fail=True)
        self.assertEqual(self.cli("status", role="direct")["recent"], [])
        self.live["version_env"] = "2312"
        self.assertEqual(self.cli("plan", "--live")["experience"], [])
        self.cli("profile", fail=True)
        self.cli("enable", 1, fail=True)

    def test_binding_and_session(self):
        self.activate()
        self.activate("--guide")
        self.live["installation_id"] = adapt.identifier(self.other)
        self.cli("rollback", fail=True)
        self.assertEqual(self.cli("status")["active"], 2)
        self.query.side_effect = OSError
        self.cli("profile", fail=True)
        self.assertFalse(self.cli("plan", "--live")["candidate"])

    def test_hardlinked_db(self):
        self.activate()
        (self.home / "alias").hardlink_to(adapters.db_path(False))
        self.cli("status", fail=True)
