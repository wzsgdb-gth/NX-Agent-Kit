# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compare V1 contracts and test projection tickets against a simulated listener."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import compat_drawing773 as compat
import core_migration
import migration_schema
import serve


class DrawingCompatibility(IsolatedAsyncioTestCase):
    def setUp(self):
        self.server = serve.StrictMenu("legacy_drawing773")
        self.server.expected = "local-install"
        compat.register(self.server)
        self.ticket = Path(self.enterContext(TemporaryDirectory())) / "test.json"
        self.enterContext(patch.object(compat.task_journal, "ticket", return_value=self.ticket))
        self.pin = self.enterContext(patch.object(compat.channel, "pin", return_value="listener"))
        self.query = self.enterContext(patch.object(compat.channel, "query"))
        self.views = dict(sheet_id="5", views=[dict(id="6"), dict(id="7")],
                          partial=False, snapshot="a" * 64)
        self.query.return_value = {"result": self.views}

    async def call(self, tool, **args):
        _, result = await self.server.call_tool("nx_" + tool, args)
        self.assertFalse(result["model_modified"] or result["execution_verified"])
        return result

    async def test_v1_signatures_and_offline_defaults(self):
        tools = await self.server.list_tools()
        self.assertEqual({t.name for t in tools}, set(compat.TOOLS))
        self.assertEqual(len(tools), 7)
        path = Path(__file__).resolve().parents[2] / "docs/tools.json"
        if path.exists():  # The standalone source archive omits the V1 catalog.
            catalog = core_migration.read_catalog(path)[0]
            for item in tools:
                self.assertTrue(migration_schema.compare(
                    catalog[item.name], item.inputSchema)["equal"], item.name)
        self.server.expected = None
        for item in tools:
            params = {"nx_create_projected_view": dict(x=1, y=2),
                      "nx_delete_annotation": dict(annotation_id="note:0")}.get(item.name, {})
            result = await self.call(item.name[3:], **params)
            self.assertEqual(result["state"], "needs_review")
            self.assertFalse(result["submitted"])
        self.query.assert_not_called()
        self.pin.assert_not_called()
        self.assertFalse(self.ticket.exists())

    async def test_projection_stages_one_bound_ticket(self):
        result = await self.call("create_projected_view", x=1.5, y=5)
        self.assertEqual(result["state"], "pending_manual_review")
        request = json.loads(self.ticket.read_bytes())
        self.assertEqual(request["id"], result["task_id"])
        self.assertEqual(request["installation_id"], self.server.expected)
        self.assertEqual(request["job"], dict(
            op="workshop", kind="project", snapshot="a" * 64,
            params=dict(sheet="5", view="6", x=1.5, y=5)))
        self.query.assert_called_once_with(compat.channel.state_path("default"),
                                           "nx_list_drafting_views", self.server.expected,
                                           pinned="listener")
        with self.assertRaises(ToolError):
            await self.call("create_projected_view", x=0, y=5, parent_view_id="7")
        self.assertEqual(request, json.loads(self.ticket.read_bytes()))

    async def test_projection_rejects_unverified_views(self):
        await self.call("create_projected_view", x=0, y=1, name="CUSTOM")
        self.query.assert_not_called()
        for rows in (dict(partial=True), dict(views=[]), dict(views=[{"id": "7"}]),
                     dict(snapshot="invalid"), dict(sheet_id="bad")):
            self.query.return_value = {"result": dict(self.views, **rows)}
            result = await self.call("create_projected_view", x=0, y=1, parent_view_id="6")
            self.assertEqual(result["state"], "needs_review")
        self.query.side_effect = ValueError("changed listener")
        result = await self.call("create_projected_view", x=2, y=3)
        self.assertEqual(result["reason"], "need_complete_bound_view_list")
        self.assertFalse(self.ticket.exists())

    async def test_dimensions_preserve_intent_without_reinterpreting(self):
        row = await self.call("create_dimension", measurement="parallel",
                              first_edge_index=1, second_edge_index=4,
                              upper_tolerance=0.2, lower_tolerance=-0.4)
        self.assertIn("parallel_measurement_unsupported", row["limitations"])
        self.assertNotIn("measurement", row["candidate_fields"])
        self.assertEqual(row["requested_tolerance_mm"], {"lower": -0.4, "upper": 0.2})
        for mode in ("diameter", "radius"):
            row = await self.call("create_" + mode + "_dimension",
                                  body_id="2", view_id="4", edge_index=7)
            self.assertEqual(row["required_context"], ["snapshot", "expected_mm"])
            self.assertEqual(row["verify_as"], mode)
            self.assertEqual(row["candidate_fields"]["edge_index"], 7)
        with self.assertRaises(ToolError):
            await self.call("create_dimension", upper_tolerance=-1, lower_tolerance=1)
        with self.assertRaises(ToolError):
            await self.call("create_radius_dimension", edge_index=-1)
        self.assertFalse(self.ticket.exists())

    async def test_notes_are_never_deleted_or_converted_to_symbols(self):
        for selector in ("note:0", "dim:1", "gdt:0", "rough:0", "HANDLE R-5132", "123"):
            row = await self.call("delete_annotation", annotation_id=selector)
            self.assertEqual(row["requested_selector"], selector)
            self.assertIn("snapshot", row["required_context"])
            self.assertIn("text", row["required_context"])
            self.assertEqual(row["candidate_fields"].get("annotation_id"),
                             "123" if selector == "123" else None)
        self.assertEqual((await self.call("create_roughness"))["preview"], "Ra 1.6 um")
        for value in ("1.6 mm", "NaN", "0", "1234.5678"):
            with self.assertRaises(ToolError):
                await self.call("create_roughness", value=value)
        info = await self.call("create_title_block", pos_x=2, pos_y=3)
        self.assertIn("revision", info["required_context"])
        self.assertFalse(self.ticket.exists())
        self.query.assert_not_called()
