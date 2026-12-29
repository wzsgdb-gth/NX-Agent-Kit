import asyncio
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import authorized_journal as authorized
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
            "session_pid": 1234,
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

    def test_process_changed(self):
        key = self.grant()
        for pid in [False, None, 0, 1235]:
            with patch.dict(self.caps, session_pid=pid), self.assertRaises(ToolError):
                self.call(modes.create(self.root, "batch", key))
        self.assertFalse(task_journal.ticket().exists())

    def test_revoke_before_submit(self):
        key = self.grant()
        for _ in range(2):
            self.assertTrue(modes.revoke(key)["revocation_requested"])
        with self.assertRaises(ToolError):
            self.call(modes.create(self.root, "batch", key))
        self.assertFalse(task_journal.ticket().exists())

    def test_claimed_batch_cannot_use_standard_journal(self):
        key = self.grant()
        response = self.call(modes.create(self.root, "batch", key))
        self.assertEqual(response["journal"], "authorized_journal.py")
        with self.assertRaisesRegex(ValueError, "authorized_journal"):
            task_journal.run(None, None, None)
        self.assertTrue(task_journal.ticket().exists())
        self.assertEqual(authorized.binding(response["task_id"])[1], key)
        modes.revoke(key)
        self.assertEqual(authorized.run(None, None, None)["reason"], "revoked")
        self.assertFalse(task_journal.ticket().exists())

    def test_busy_ticket_no_orphan_stamp(self):
        task_journal.ticket().parent.mkdir(exist_ok=True)
        task_journal.ticket().write_bytes(b"existing")
        key = self.grant()
        with self.assertRaises(ToolError):
            self.call(modes.create(self.root, "batch", key))
        self.assertFalse(list(modes.grant_path(key).parent.glob("*.staged")))
        self.assertEqual(task_journal.ticket().read_bytes(), b"existing")

    def test_resident_through_journal(self):
        selected = "res" + "a" * 24
        caps = dict(self.caps, connected=True, session_pid=os.getpid())
        with patch.object(modes.resident_client, "ask", return_value={"result": caps}):
            plan = modes.inspect_plan(self.root, self.source, selected)
            modes.generate(
                self.root, "batch", self.out, self.source, plan["digest"], selected
            )
            args = json.loads(self.out.read_bytes())["mcpServers"]["nxak2_batch"][
                "args"
            ]
            key = args[-1]
            self.assertIn(selected, args)
            with self.assertRaises(ToolError):
                self.call(modes.create(self.root, "batch", key, "res" + "b" * 24))
            result = self.call(modes.create(self.root, "batch", key, selected))
        self.query.assert_not_called()
        part = NS(Tag=42, PartUnits="mm")
        fake = NS(Parts=NS(Work=part, Display=part), SetUndoMark=lambda *_: 1)
        nx = NS(
            BasePart=NS(Units=NS(Millimeters="mm")),
            Session=NS(MarkVisibility=NS(Visible=True)),
        )
        with (
            patch.dict(os.environ, UGII_BASE_DIR=str(self.root)),
            patch.object(authorized.production, "check", return_value=(42, "state")),
            patch.object(authorized.production, "apply") as apply,
        ):
            receipt = authorized.run(nx, fake, lambda *_: True)
        self.assertEqual(receipt["state"], "completed")
        apply.assert_called_once()
        self.assertEqual(
            task_journal.task_status(result["task_id"])["verified_steps"], 1
        )
