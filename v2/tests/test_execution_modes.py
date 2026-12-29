import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import execution_modes as modes
import task_journal


class Modes(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.root = self.home / "NX1872"
        exe = self.root / "NXBIN/ugraf.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        self.caps = {
            "work_part": True,
            "work_part_tag": "42",
            "installation_id": modes.installation_id(self.root),
        }
        self.query = self.enterContext(
            patch.object(modes.channel, "query", return_value={"result": self.caps})
        )
        self.source = self.home / "ops.json"
        self.steps = [{"op": "sphere", "params": {"d": 20, "center": [0, 0, 0]}}]
        self.source.write_text(json.dumps({"ops": self.steps}))
        self.out = self.home / "config.json"

    def grant(self):
        preview = modes.inspect_plan(self.root, self.source)
        modes.generate(self.root, "batch", self.out, self.source, preview["digest"])
        config = json.loads(self.out.read_bytes())
        return config["mcpServers"]["nxak2_batch"]["args"][-1]

    def call(self, server, name="stage_reviewed_batch", **kwargs):
        return asyncio.run(server.call_tool(name, kwargs))[1]

    def test_exact_menus(self):
        for mode, extra in [
            ("read", set()),
            ("confirm", {"nx_box", "nx_sphere", "nx_cylinder", "nx_cone"}),
            ("batch", {"stage_reviewed_batch"}),
        ]:
            server = modes.create(
                self.root, mode, self.grant() if mode == "batch" else None
            )
            tools = asyncio.run(server.list_tools())
            self.assertEqual(
                {t.name for t in tools}, extra | {"nx_status", "nx_part_info"}
            )
            with self.assertRaises(ToolError):
                self.call(server, "nx_close_part", path="job.prt")
            self.assertFalse(task_journal.ticket().exists())

    def test_confirmation(self):
        server = modes.create(self.root, "confirm")
        response = self.call(server, "nx_box", l=3, w=4, h=5)
        self.assertEqual(response["state"], "pending_manual_review")
        self.assertFalse(response["model_modified"])
        self.assertEqual(
            json.loads(task_journal.ticket().read_bytes())["installation_id"],
            modes.installation_id(self.root),
        )

    def test_once(self):
        key = self.grant()
        server = modes.create(self.root, "batch", key)
        with self.assertRaises(ValueError):
            self.call(server, ops=[])
        path = modes.grant_path(key)
        copy = path.read_bytes()
        self.source.write_text("invalid")
        response = self.call(server)
        self.assertEqual(response["state"], "pending_manual_review")
        self.assertFalse(response["model_modified"])
        staged = json.loads(task_journal.ticket().read_bytes())
        self.assertEqual(staged["job"]["params"], {"ops": self.steps, "part": "42"})
        self.assertEqual(staged["installation_id"], modes.installation_id(self.root))
        self.assertFalse(path.exists())
        task_journal.ticket().unlink()
        path.write_bytes(copy)
        with self.assertRaises(ToolError):
            self.call(modes.create(self.root, "batch", key))
        self.assertFalse(task_journal.ticket().exists())

    def test_part_and_expiration(self):
        key = self.grant()
        server = modes.create(self.root, "batch", key)
        for field in ("installation_id", "work_part_tag"):
            with patch.dict(self.caps, {field: "43"}), self.assertRaises(ToolError):
                self.call(server)
        with (
            patch.object(modes.time, "time", return_value=10**12),
            self.assertRaises(ToolError),
        ):
            self.call(server)
        self.assertFalse(task_journal.ticket().exists())

    def test_tamper(self):
        key = self.grant()
        path = modes.grant_path(key)
        path.write_bytes(path.read_bytes() + b" ")
        with self.assertRaises(ToolError):
            self.call(modes.create(self.root, "batch", key))
        self.assertFalse(task_journal.ticket().exists())

    def test_cannot_inject(self):
        preview = modes.inspect_plan(self.root, self.source)
        self.caps["work_part_tag"] = "100"
        with self.assertRaises(ValueError):
            modes.generate(self.root, "batch", self.out, self.source, preview["digest"])
        for steps in [[], self.steps * 13, [{"op": "delete_body", "params": {}}]]:
            self.source.write_text(json.dumps({"ops": steps}))
            with self.assertRaises(ValueError):
                modes.inspect_plan(self.root, self.source)
        self.assertFalse(self.out.exists())

    def test_wrong_mode(self):
        for name in ("read", "confirm", "invalid"):
            with self.assertRaises(ValueError):
                modes.generate(self.root, name, self.out, self.source, "a" * 64)
        modes.generate(self.root, "read", self.out)
        before = self.out.read_bytes()
        with self.assertRaises(FileExistsError):
            modes.generate(self.root, "confirm", self.out)
        self.assertEqual(before, self.out.read_bytes())
        self.query.assert_not_called()
