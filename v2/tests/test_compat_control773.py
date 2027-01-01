# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""V1 controls with no real UG, ticket or user-profile access."""

import asyncio
import json
import math
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import channel
import compat_control773 as adapter
import migration_schema
import preview_journal
import serve
import task_journal

TASK = "a" * 32
CODE = "sphere(d=6,center=[0,0,0])"
BODY = {"op": "sphere", "params": {"center": [0, 0, 0], "d": 6}}


class ControlTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=temp))
        self.server = serve.StrictMenu("control")
        self.server.expected = "test-build"
        adapter.register(self.server)
        self.receipt = task_journal.receipt(TASK)
        self.receipt.parent.mkdir(parents=True)
        self.receipt.write_text('{"state":"review_or_execution"}', encoding="utf8")

    async def call(self, name, **args):
        _, data = await self.server.call_tool(name, args)
        return data

    async def bind(self):
        return await self.call("nxak_control_bind_preview", task_id=TASK)

    async def test_input_contracts(self):
        legacy = {"nx_batch", "nx_exec", "nx_gui_script", "nx_script_execute", "nx_undo", "nx_legacy_undo"}
        schemas = {tool.name: tool.inputSchema for tool in await self.server.list_tools()}
        self.assertEqual(set(schemas), legacy | {"nxak_control_bind_preview"})
        path = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if path.is_file():
            old = {r["name"]: r["inputSchema"] for r in json.loads(path.read_bytes())}
            for name in legacy:
                self.assertTrue(migration_schema.compare(old[name], schemas[name])["equal"], name)

    async def test_fixed_review_only(self):
        with patch.object(adapter.channel, "query") as query:
            for key, args in (
                ("nx_batch", {"ops": [BODY]}),
                ("nx_gui_script", {"code": CODE}),
                ("nx_exec", {"code": CODE, "timeout_seconds": 10}),
                ("nx_script_execute", {"code": CODE, "expected_work_part_tag": "42", "run_id": TASK}),
            ):
                data = await self.call(key, **args)
                self.assertFalse(data["submitted"] or data["executed"] or data["model_modified"])
                self.assertEqual(data["state"], "review_only")
                self.assertEqual(data["validated_job"]["params"]["ops"], [BODY])
                self.assertAlmostEqual(data["expected_volumes_mm3"][0], 36 * math.pi)
                task_journal.validate(data["validated_job"])
            self.assertEqual(data["validated_job"]["params"]["part"], "42")
            self.assertEqual(data["run_id"], TASK)
            self.assertFalse(data["persistent_report"])
            self.assertFalse(task_journal.ticket().exists())
            query.assert_not_called()

    async def test_reject_invalid_control_inputs(self):
        for name, args in (
            ("nx_gui_script", {"code": "import os"}),
            ("nx_exec", {"code": "sphere(d=2+4,center=[0,0,0])"}),
            ("nx_exec", {"code": CODE, "timeout_seconds": -1}),
            ("nx_script_execute", {"code": CODE, "expected_work_part_tag": "bad"}),
            ("nx_script_execute", {"code": CODE, "run_id": "not-a-run"}),
            ("nx_batch", {"ops": [BODY], "stop_on_error": False}),
            ("nx_batch", {"ops": [BODY, {"op": "delete", "params": {}}]}),
            ("nx_batch", {"ops": [BODY] * 13}),
            ("nx_batch", {"ops": [BODY], "stop_on_error": "false"}),
            ("nx_undo", {}),
            ("nx_legacy_undo", {"count": True}),
            ("nxak_control_bind_preview", {"task_id": "bad"}),
        ):
            with self.subTest(name=name, args=args), self.assertRaises(ToolError):
                await self.call(name, **args)
        with self.assertRaises(ValueError):
            await self.call("nx_undo", task_id=TASK)
        self.assertFalse(task_journal.ticket().exists())

    async def test_fail_closed_before_transport(self):
        with patch.object(channel, "pin", return_value="listener"), patch.object(channel, "query") as query:
            await self.bind()
            with self.assertRaises(ToolError):
                await self.call("nx_legacy_undo", count=2)
            with self.assertRaises(ToolError):
                await self.call("nx_undo")
            await self.bind()
            self.server.expected = "another-installation"
            with self.assertRaises(ToolError):
                await self.call("nx_undo")
            await self.bind()
            self.receipt.write_text('{"state":"completed"}', encoding="utf8")
            with self.assertRaises(ToolError):
                await self.call("nx_undo")
            with self.assertRaises(ToolError):
                await self.bind()
            query.assert_not_called()

    async def test_one_attempt_even_if_reply_lost(self):
        with patch.object(channel, "pin", return_value="listener"), \
                patch.object(channel, "query", side_effect=EOFError) as query:
            await self.bind()
            with self.assertRaises(ToolError):
                await self.call("nx_legacy_undo")
            with self.assertRaises(ToolError):
                await self.bind()
            with self.assertRaises(ToolError):
                await self.call("nx_undo")
            query.assert_called_once_with(channel.state_path("preview"), "undo:" + TASK,
                                          "test-build", pinned="listener")

    async def test_real_local_preview_requires_confirmation(self):
        confirm = Mock(return_value=False)
        with patch.object(preview_journal, "sibling") as module:
            module.return_value.installation_id.return_value = self.server.expected
            review = asyncio.create_task(asyncio.to_thread(preview_journal.review, channel, TASK, confirm, 4))
            for _ in range(150):
                await asyncio.sleep(.01)
                if channel.state_path("preview").exists():
                    try:
                        channel.pin(channel.state_path("preview"), self.server.expected)
                    except (OSError, ValueError):
                        continue
                    break
            selected = await self.bind()
            self.assertFalse(selected["preview_match_verified"])
            result = await self.call("nx_undo")
            self.assertEqual(result["state"], "requested")
            self.assertTrue(result["requires_nx_confirmation"])
            self.assertFalse(result["rollback_verified"])
            self.assertFalse(await review)
            confirm.assert_called_once_with(TASK)
            with self.assertRaises(ToolError):
                await self.call("nx_undo")
