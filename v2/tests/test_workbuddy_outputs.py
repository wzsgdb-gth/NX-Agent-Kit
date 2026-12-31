"""Validate projected reads against simulated Journal data, without NX or external processes."""
import json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from jsonschema import validate
from mcp.types import Tool

import nxak2_journal as journal
import workbuddy_outputs as out
import workbuddy_runtime as rt


class ReadEnvelopeTests(TestCase):
    def setUp(self):
        self.body = dict(id="body_A", part_id="97", name="", kind="body", tag=73)
        self.data = dict(status="success", objects=[self.body], message="original")

    def test_strict_projection_preserves_original_refs_and_message(self):
        result = out.map_result("nx_list_bodies", self.data)
        self.assertEqual(result, dict(status="success", message="original",
                         objects=[dict(id="body_A", part_id="97", name="", kind="body")]))
        self.assertEqual(self.data["objects"][0]["tag"], 73)

    def test_incomplete_or_pending_is_never_success(self):
        for changes in (dict(status="partial"), dict(partial=True), dict(count=2),
                        dict(error="error"), dict(isError=True), dict(message=None),
                        dict(state="pending_manual_review"), dict(status=None),
                        dict(objects=[self.body] * 2), dict(objects=[dict(self.body, id="")]),
                        dict(objects=[dict(self.body, kind="feature")]),
                        dict(objects=[self.body, dict(self.body, id="body_B", part_id="other")])):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                out.map_result("nx_list_bodies", self.data | changes)
        for field in self.body.keys() - {"tag"}:
            row = self.body.copy()
            del row[field]
            with self.assertRaises(ValueError):
                out.map_result("nx_list_bodies", dict(self.data, objects=[row]))
        for name in out.NAMES:
            with self.assertRaises(ValueError):
                out.map_result(name, dict(self.data, partial=True))

    def test_data_outside_supported_reads_is_untouched(self):
        for name in ("nx_export_pdf", "nx_create_note", "nx_status", "nx_check_body", "nx_feature_health"):
            raw = ([], {"state": "pending_manual_review"})
            self.assertIs(out.convert_call(name, raw), raw)
            tool = Tool(name=name, inputSchema={"type": "object"})
            self.assertIs(out.convert_tools([tool])[0], tool)
            with self.assertRaises(ValueError):
                out.map_result(name, self.data)

    def test_scope_and_real_results_are_not_dropped(self):
        rows = [dict(id="3", text="Line 1\nLine 2")]
        data = dict(status="success", partial=False, count=1, message="Note excerpts only.", notes=rows)
        converted = out.convert_call("nx_list_annotations", data)
        scope, encoded = converted["message"].split("\n")
        self.assertEqual(scope, data["message"])
        self.assertEqual(json.loads(encoded), {"notes": rows})
        with self.assertRaises(ValueError):
            out.map_result("nx_list_dimensions", data)


class NativeCallTests(IsolatedAsyncioTestCase):
    async def test_all_eight_fastmcp_results_and_declarations(self):
        part = NS(Tag=44, Bodies=[NS(Tag=70)], Sketches=[NS(Tag=40)],
                  DrawingSheets=[NS(Tag=81, Name="S")],
                  Features=[NS(Tag=20, Name="Pocket", FeatureType="POCKET")])
        session = NS(Parts=NS(Work=part))
        reads = {
            "nx_measure": dict(part_id="44", snapshot="c" * 64),
            "nx_list_drafting_views": dict(partial=False, views=[dict(id="54", name="Top")]),
            "nx_list_dimensions": dict(partial=False, dimensions=[dict(id="15", name="D", value=4.1)]),
            "nx_list_annotations": dict(partial=False, notes=[dict(id="36", text="Plain note")]),
        }

        def read(path, method, expected, *, pinned):
            if method in reads:
                return dict(result=reads[method])
            if method.startswith("query:"):
                return dict(result=dict(distance_mm=2.5, point1_mm=[0, 0, 0], point2_mm=[2.5, 0, 0]))
            return dict(result=journal.inspect_session(session, method))

        self.enterContext(patch.object(rt.channel, "pin", return_value="a" * 64))
        self.enterContext(patch.object(rt.channel, "query", side_effect=read))
        app = rt.create(Path(__file__).parent, live=True, inspect=True, queries=True)
        await app.list_tools()
        original = await app.call_tool("nx_list_bodies", {})
        ref = original[1]["objects"][0]["id"]
        tools = await app.list_tools()
        projected = {t.name: t for t in out.convert_tools(tools)}
        self.assertFalse(out.NAMES - projected.keys())
        for tool in tools:
            if tool.name in out.NAMES:
                self.assertIsNot(tool, projected[tool.name])
                self.assertEqual(tool.inputSchema, projected[tool.name].inputSchema)
        for name in sorted(out.NAMES):
            args = (dict(body_id=ref, edge_index_1=0, edge_index_2=1)
                    if name == "nx_measure_distance" else {})
            result = original if name == "nx_list_bodies" else await app.call_tool(name, args)
            content, data = out.convert_call(name, result)
            self.assertEqual(json.loads(content[0].text), data)
            validate(data, projected[name].outputSchema)
            if name in ("nx_list_bodies", "nx_list_features", "nx_list_sketches"):
                self.assertEqual(data["objects"][0]["id"], result[1]["objects"][0]["id"])
                self.assertEqual(set(data["objects"][0]), {"id", "part_id", "kind", "name"})
            elif name == "nx_measure_distance":
                self.assertEqual(data["message"], result[1]["message"])
            else:
                field = {"nx_list_drawing_sheets": "objects", "nx_list_drafting_views": "views",
                         "nx_list_dimensions": "dimensions", "nx_list_annotations": "notes"}[name]
                self.assertEqual(json.loads(data["message"].splitlines()[-1])[field], result[1][field])
        self.assertEqual(app.references[ref], "70")

    async def test_explicit_mode_filters_and_rejects_unsupported_queries(self):
        part = NS(Tag=44, Bodies=[NS(Tag=70)], Sketches=[], DrawingSheets=[],
                  Features=[NS(Tag=20, Name="Pocket", FeatureType="POCKET")])
        session = NS(Parts=NS(Work=part))

        def read(path, method, expected, *, pinned):
            if method == "nx_measure":
                return dict(result=dict(part_id="44", snapshot="c" * 64))
            return dict(result=journal.inspect_session(session, method))

        self.enterContext(patch.object(rt.channel, "pin", return_value="a" * 64))
        self.enterContext(patch.object(rt.channel, "query", side_effect=read))
        options = dict(live=True, inspect=True, queries=True)
        native = rt.create(Path(__file__).parent, **options)
        compat = rt.create(Path(__file__).parent, v1_results=True, **options)
        default_menu = {t.name: t for t in await native.list_tools()}
        menu = {t.name: t for t in await compat.list_tools()}
        hidden = {"nx_min_distance", "nx_interference"}
        self.assertEqual(default_menu.keys() - menu.keys(), hidden)
        self.assertEqual(menu.keys() - default_menu.keys(), set())
        _, tools = await compat.call_tool("nx_toolbox", {})
        self.assertEqual(set(tools["visible"]), menu.keys())
        for name in hidden:
            self.assertIn("--v1-results", tools["hidden"][name])
            with self.assertRaises(ValueError):
                await compat.call_tool(name, dict(tag1=1, tag2=2))
        for name, tool in menu.items():
            self.assertEqual(tool.inputSchema, default_menu[name].inputSchema)
            expected = out.schema(name) if name in out.NAMES else default_menu[name].outputSchema
            self.assertEqual(tool.outputSchema, expected)
        _, native_bodies = await native.call_tool("nx_list_bodies", {})
        self.assertIn("tag", native_bodies["objects"][0])
        for name in ("nx_list_features", "nx_list_bodies", "nx_list_sketches", "nx_list_drawing_sheets"):
            text, data = await compat.call_tool(name, {})
            self.assertEqual(json.loads(text[0].text), data)
            validate(data, menu[name].outputSchema)
        self.assertFalse(compat.numeric_refs)
        self.assertTrue(compat.references)
        part.Bodies = [NS(Tag=i) for i in range(1, 52)]
        _, truncated = await native.call_tool("nx_list_bodies", {})
        self.assertEqual(truncated["status"], "partial")
        with self.assertRaises(ValueError):
            await compat.call_tool("nx_list_bodies", {})
        self.assertFalse(compat.references)
        self.assertFalse(compat.selection)
