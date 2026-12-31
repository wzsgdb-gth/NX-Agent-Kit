"""Exercise operator commands without any installed third party packages."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


CLI = Path(__file__).resolve().parents[1] / "plugins.py"
SAMPLES = CLI.parents[1] / "tools" / "hot-plugins"


class PluginCommands(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "插件 store"

    def cmd(self, *args, ok=True):
        child = subprocess.run([sys.executable, "-I", "-S", "-B", str(CLI),
                                "--root", str(self.root), *map(str, args)],
                               capture_output=True, timeout=25)
        self.assertEqual(child.returncode, 0 if ok else 2, child.stderr)
        if ok:
            return json.loads(child.stdout)

    def test_init_is_explicit_and_admin_is_bound(self):
        self.cmd("status", ok=False)
        self.assertFalse(self.root.exists())
        self.assertEqual(self.cmd("init")["skills"], [])
        self.cmd("skill", "list", "--store", self.root.parent, ok=False)
        self.cmd("skill", "stage", SAMPLES / "sample-volume", ok=False)
        self.cmd("serve", ok=False)  # no MCP SDK under -S
        self.assertEqual(self.cmd("status")["mcp"], [])

    def test_skill_upgrade_and_rollback(self):
        self.cmd("init")
        sample = SAMPLES / "sample-flange"
        first = self.cmd("skill", "stage", sample)
        self.assertFalse(first["approved_by_stage"])
        name = "flange-review"
        self.assertTrue(self.cmd("skill", "inspect", name, first["digest"])["untrusted"])
        self.cmd("skill", "enable", name, first["digest"])
        revised = self.root.parent / "revision"
        shutil.copytree(sample, revised)
        (revised / "SKILL.md").write_text("Revision two", encoding="utf8")
        second = self.cmd("skill", "stage", revised)["digest"]
        self.assertNotEqual(first["digest"], second)
        self.assertEqual(self.cmd("init")["skills"][0]["digest"], first["digest"])
        self.cmd("skill", "enable", name, second)
        self.assertEqual(self.cmd("status")["skills"][0]["digest"], second)
        self.cmd("skill", "rollback", name)
        self.assertEqual(self.cmd("status")["skills"][0]["digest"], first["digest"])
        self.cmd("skill", "remove", name, ok=False)
        self.cmd("skill", "disable", name)
        self.cmd("skill", "remove", name)
        self.assertEqual(self.cmd("skill", "history")["events"][0]["action"], "remove")

    def test_profile_requires_explicit_dependencies(self):
        self.cmd("init")
        path = self.root.parent / "SKILL.md"
        path.write_bytes(b"---\nname: review\ndescription: test\nnxak-requires: volume/cylinder_volume\n---\nReview")
        digest = self.cmd("skill", "stage", path)["digest"]
        self.cmd("skill", "enable", "review", digest)
        tool = self.cmd("mcp", "stage", SAMPLES / "sample-volume")["digest"]
        self.cmd("mcp", "enable", "volume", tool)
        self.cmd("profile", "--skill", "review", ok=False)
        self.cmd("pins", "--skill", "review", ok=False)
        args = ["profile", "--skill", "review", "--allow", "volume/cylinder_volume"]
        profile = self.cmd(*args)["mcpServers"]["nxak_plugins"]
        self.assertEqual(profile["args"][-2:], ["--skill=review@" + digest,
                                                 "--allow=volume/cylinder_volume@" + tool])
        args[2] += "@" + digest
        follow = self.cmd(*args, "--follow-updates")["mcpServers"]["nxak_plugins"]
        self.assertEqual(follow["args"][-2:], ["--skill=review@" + digest,
                                               "--allow=volume/cylinder_volume"])

    def test_pins_select_enabled_revisions(self):
        self.cmd("init")
        skill = self.cmd("skill", "stage", SAMPLES / "sample-flange")["digest"]
        tool = self.cmd("mcp", "stage", SAMPLES / "sample-volume")["digest"]
        both = ("pins", "--skill", "flange-review", "--allow", "volume/cylinder_volume")
        self.cmd("pins", ok=False)
        self.cmd(*both, ok=False)
        self.cmd("skill", "enable", "flange-review", skill)
        self.cmd(*both, ok=False)
        self.cmd("mcp", "enable", "volume", tool)
        expected = ["--skill=flange-review@" + skill, "--allow=volume/cylinder_volume@" + tool]
        self.assertEqual(self.cmd(*both)["args"], expected)
        self.assertEqual(self.cmd("pins", *expected)["args"], expected)
        self.assertEqual(self.cmd("pins", "--skill", "flange-review")["args"], expected[:1])
        self.cmd(*both, expected[0], ok=False)
        self.cmd("pins", "--sk", "flange-review", ok=False)
        self.cmd("mcp", "disable", "volume")
        self.cmd("pins", *expected, ok=False)

    def test_mcp_review_and_revoke(self):
        self.cmd("init")
        digest = self.cmd("mcp", "stage", SAMPLES / "sample-volume")["digest"]
        self.assertEqual(self.cmd("status")["mcp"], [])
        self.cmd("mcp", "enable", "volume", "0" * 64, ok=False)
        self.cmd("mcp", "enable", "volume", digest)
        self.assertEqual(self.cmd("status")["mcp"][0]["tool"], "cylinder_volume")
        self.cmd("mcp", "disable", "volume")
        self.assertEqual(self.cmd("status")["mcp"], [])

    def test_single_file_markdown(self):
        self.cmd("init")
        source = self.root.parent / "SKILL.md"
        source.write_bytes(("\ufeff---\r\nname: 'flange-review'\r\ndescription: >-\r\n  复核零件\r\n"
                            "  和装配\r\nlicense: MIT\r\nallowed-tools: shell\r\nmetadata:\r\n"
                            "  author: sample\r\n---\r\n# Review\n").encode())
        (source.parent / "script.py").write_text("raise AssertionError", encoding="utf8")
        result = self.cmd("skill", "stage", source)
        self.assertFalse(result["approved_by_stage"])
        digest = result["digest"]
        self.assertEqual(self.cmd("skill", "list")["items"], [])
        view = self.cmd("skill", "inspect", "flange-review", digest)
        self.assertTrue(view["untrusted"])
        self.assertEqual(view["meta"]["capabilities"], ["read_text"])
        self.assertEqual(view["meta"]["version"], "0.0.0")
        self.assertEqual(view["meta"]["license"], "MIT")
        self.assertEqual(view["text"], source.read_bytes().decode("utf-8-sig"))
        self.cmd("skill", "enable", "flange-review", digest)
        source.write_bytes(b"---\nname: unreviewed\n---\ninvalid")
        self.cmd("skill", "stage", source, ok=False)
        self.assertEqual(self.cmd("skill", "list")["items"][0]["digest"], digest)
