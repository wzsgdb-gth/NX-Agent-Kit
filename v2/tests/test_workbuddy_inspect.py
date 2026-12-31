"""WorkBuddy inspection through a simulated Journal. No NX, sockets or GUI."""
import json
from pathlib import Path
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch

import nxak2_journal as journal
import workbuddy_inspect as detail
import workbuddy_runtime as rt


class WorkBuddyInspect(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.part = NS(Tag=44, Bodies=[NS(Tag=70)], Sketches=[NS(Tag=40)], DrawingSheets=[],
                       Features=[NS(Tag=20, Name="Pocket", Suppressed=False,
                                    GetFeatureErrorMessages=lambda: [],
                                    GetFeatureWarningMessages=lambda: ["one"])])
        self.session = NS(Parts=NS(Work=self.part))
        self.endpoint = self.enterContext(patch.object(rt.channel, "pin", return_value="a" * 64))
        self.enterContext(patch.object(rt.channel, "query", side_effect=self.query))
        self.app = rt.create(Path(__file__).parent, live=True, inspect=True)
        self.context = NS(session=object())
        self.enterContext(patch.object(self.app, "get_context", return_value=self.context))
        self.methods = []
        self.snapshot = "b" * 64
        self.spans = [1, 4]
        self.other = {}

    def query(self, path, method, expected, *, pinned):
        self.assertEqual(expected, self.app.expected)
        self.assertEqual(pinned, self.endpoint.return_value)
        self.methods.append(method)
        if method in self.other:
            result = self.other[method]
        elif method == "nx_list_faces:70":
            result = dict(body_id="70", partial=False, snapshot=self.snapshot,
                          faces=[dict(index=0, tag="1", type="Planar", color=6, edges=4)])
        elif method == "nx_list_edges:70":
            result = dict(body_id="70", partial=False, snapshot=self.snapshot,
                          edges=[dict(index=i, tag=str(i+1), vertices_mm=[[0, 0, 0], [1, 0, 0]])
                                 for i in range(2)])
        elif method.startswith("query:"):
            self.assertEqual(json.loads(method[6:]), dict(op="topology", id="70", axis="x",
                             kind="edge", tolerance=0.001, length=None, position=None))
            result = dict(snapshot="b" * 64, partial=False,
                          matches=[dict(index=i, tag=str(i+1), length_mm=length)
                                   for i, length in enumerate(self.spans)])
        elif method == "nx_measure":
            result = dict(part_id="44", bodies=[{"id": "70"}], snapshot=self.snapshot)
        else:
            result = journal.inspect_session(self.session, method)
        return dict(result=result)

    async def call(self, name, **kwargs):
        _, data = await self.app.call_tool(name, kwargs)
        return data

    async def body(self):
        return (await self.call(rt.LIST))["objects"][0]["id"]

    async def test_visibility_and_selection(self):
        self.endpoint.side_effect = FileNotFoundError
        self.assertFalse({t.name for t in await self.app.list_tools()} & detail.NAMES)
        self.endpoint.side_effect = None
        self.session.Parts.Work = None
        self.assertFalse({t.name for t in await self.app.list_tools()} & detail.NAMES)
        self.session.Parts.Work = self.part
        tools = {t.name: t.inputSchema for t in await self.app.list_tools()}
        self.assertTrue(detail.NAMES <= tools.keys())
        self.assertEqual(tools["nx_edges"]["properties"]["limit"]["default"], 60)
        self.assertEqual(tools["nx_tree"]["properties"]["max_depth"]["default"], 8)
        self.assertEqual(tools["nx_list_faces"]["required"], ["body_id"])
        rt.serve.restrict(self.app, sorted(detail.NAMES))
        self.assertEqual({t.name for t in await self.app.list_tools()}, detail.NAMES - detail.NEEDS_BODY)
        with self.assertRaises(ValueError):
            await self.call("nx_edges")

    async def test_object_lists_health_and_capabilities(self):
        await self.app.list_tools()
        data = await self.call("nx_capabilities")
        self.assertFalse(data["execution_verified"])
        self.assertTrue(data["collections_present"]["nx_feature_health"])
        self.assertEqual((await self.call("nx_list_features"))["objects"][0]["name"], "Pocket")
        self.assertEqual((await self.call("nx_list_drawing_sheets"))["objects"], [])
        self.assertEqual((await self.call("nx_list_sketches"))["count"], 1)
        result = await self.call("nx_feature_health")
        self.assertEqual((result["error_count"], result["warning_count"]), (0, 1))
        self.part.Features.append(NS(Tag=50))
        self.assertIsNone((await self.call("nx_feature_health"))["error_count"])
        self.part.Features = self.part.Features[:1] * 51
        partial = await self.call("nx_feature_health")
        self.assertTrue(partial["partial"])
        self.assertIsNone(partial["warning_count"])
        self.assertEqual(partial["count"], 50)

    async def test_faces_edges_and_measured_sort(self):
        await self.app.list_tools()
        ref = await self.body()
        data = await self.call("nx_list_faces", body_id=ref)
        self.assertEqual(data["body_id"], ref)
        self.assertEqual(data["faces"][0]["type_code"], "Planar")
        edges = (await self.call("nx_list_edges", body_id=ref))["edges"]
        self.assertEqual(edges[0]["vertices"][1], [1, 0, 0])
        ranked = await self.call("nx_edges", body=ref, limit=1)
        self.assertEqual(ranked["count"], 2)
        self.assertTrue(ranked["partial"])
        self.assertFalse(ranked["source_truncated"])
        self.assertEqual([r["length"] for r in ranked["edges"]], [4])
        whole = await self.call("nx_edges")
        self.assertEqual([r["tag"] for r in whole["edges"]], ["2", "1"])
        self.assertIn("nx_measure", self.methods)
        self.snapshot = "c" * 64
        with self.assertRaisesRegex(Exception, "geometry changed"):
            await self.call("nx_edges", body=ref)
        self.snapshot = "b" * 64
        self.spans = [-1, 4]
        with self.assertRaisesRegex(Exception, "inconsistent edge"):
            await self.call("nx_edges", body=ref)

    async def test_reject_stale_tags_and_sessions(self):
        await self.app.list_tools()
        old = await self.body()
        ref = await self.body()
        for wrong in (old, "70", "70:other"):
            with self.assertRaisesRegex(Exception, "current nx_list_bodies"):
                await self.call("nx_list_faces", body_id=wrong)
        self.context.session = object()
        with self.assertRaisesRegex(Exception, "this session"):
            await self.call("nx_list_faces", body_id=ref)
        await self.app.list_tools()
        self.assertFalse(self.app.references)
        ref = await self.body()
        self.part.Tag = 45
        with self.assertRaisesRegex(Exception, "work part changed"):
            await self.call("nx_list_faces", body_id=ref)
        self.assertFalse(self.app.references)
        self.assertNotIn("nx_list_faces:70", self.methods)

    async def test_refuse_invalid_inputs_and_partial_body_selection(self):
        await self.app.list_tools()
        for name, args in (("nx_tree", dict(max_depth=12)), ("nx_tree", dict(max_depth=False)),
                           ("nx_edges", dict(limit="60")), ("nx_edges", dict(limit=0)),
                           ("nx_edges", dict(body=70)), ("nx_edges", {}),
                           ("nx_list_faces", dict(body_id="70", extra=1))):
            with self.assertRaises(Exception):
                await self.call(name, **args)
        await self.body()
        self.other["nx_measure"] = dict(part_id="44", bodies=[{"id": "80"}], snapshot=self.snapshot)
        with self.assertRaisesRegex(Exception, "include all"):
            await self.call("nx_edges")
        self.assertNotIn("nx_list_edges:70", self.methods)

    async def test_drawing_scope_and_assembly_depth(self):
        await self.app.list_tools()
        self.other["nx_tree:1"] = dict(partial=True, components=[
            dict(name="Root", id="1", parent=None, level=0),
            dict(name="Child", id="2", parent="1", level=1)])
        tree = await self.call("nx_tree", max_depth=0)
        self.assertEqual(tree["tree"][0]["depth"], 0)
        self.assertEqual(tree["components"], 1)
        self.assertTrue(tree["partial"])
        for method, key in (("nx_list_attributes", "attributes"),
                            ("nx_list_drafting_views", "views"),
                            ("nx_list_dimensions", "dimensions"),
                            ("nx_list_annotations", "notes")):
            self.other[method] = {key: [], "partial": False}
            result = await self.call(method)
            self.assertEqual(result[key], [])
            self.assertTrue(result["scope"])
