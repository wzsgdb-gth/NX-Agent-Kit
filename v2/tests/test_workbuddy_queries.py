"""Exercise V1 inputs and fixed V2 read operations without connecting to NX."""
import json
import unittest
from unittest.mock import Mock

from serve import BoundMenu
import workbuddy_queries as queries


class WorkBuddyQueries(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = BoundMenu("query_test")
        self.app.references = {"body_current": "74"}
        self.app.live_read = Mock()
        queries.register(self.app)

    async def invoke(self, tool, **kwargs):
        queries.validate_inputs(tool, kwargs)
        _, result = await self.app.call_tool(tool, kwargs)
        return result

    def last_query(self):
        method, = self.app.live_read.call_args.args
        self.assertTrue(method.startswith("query:"))
        return json.loads(method[6:])

    async def test_menu(self):
        catalog = {tool.name: tool.inputSchema for tool in await self.app.list_tools()}
        self.assertEqual(set(catalog), queries.NAMES)
        self.assertEqual(queries.NEEDS_BODY, {"nx_select_topology", "nx_measure_distance"})
        self.assertEqual({k: f["default"] for k, f in catalog[queries.DISTANCE]["properties"].items()},
                         dict(body_id="", edge_index_1=0, edge_index_2=0))
        self.assertEqual(catalog[queries.SELECT]["required"], ["body_id"])
        self.assertEqual(catalog[queries.SELECT]["properties"]["tolerance"]["default"], 0.001)
        self.assertEqual(catalog[queries.EXPRESSIONS]["properties"]["action"]["default"], "list")

    async def test_distance_closest_points(self):
        self.app.live_read.return_value = dict(distance_mm=3, point1_mm=[1, 0, 0], point2_mm=[1, 0, 3])
        result = await self.invoke(queries.DISTANCE, body_id="body_current", edge_index_2=4)
        self.assertEqual(self.last_query(), dict(op="edges", a="74", indices=[0, 4]))
        self.assertEqual(result["distance_mm"], 3)
        self.assertIn("3 mm", result["message"])
        self.assertEqual(result["point2_mm"], [1, 0, 3])
        self.app.live_read.return_value["point1_mm"] = [0, 0, float("nan")]
        with self.assertRaisesRegex(Exception, "invalid Journal distance"):
            await self.invoke(queries.DISTANCE, body_id="body_current", edge_index_2=4)

    async def test_distance_requires_current_body_and_distinct_indices(self):
        for body in ("", "74", "body_expired"):
            with self.assertRaisesRegex(Exception, "current nx_list_bodies"):
                await self.invoke(queries.DISTANCE, body_id=body, edge_index_2=2)
        for index in ("1", 1.0, False, -1, 0, 80, None):
            with self.assertRaises(ValueError):
                await self.invoke(queries.DISTANCE, body_id="body_current", edge_index_2=index)
        self.app.live_read.assert_not_called()

    async def test_select_position_and_edge_length(self):
        row = dict(index=2, tag="45", position_mm=3, length_mm=None)
        self.app.live_read.return_value = dict(matches=[row], partial=False, snapshot="c"*64)
        result = await self.invoke(queries.SELECT, body_id="body_current", position=3)
        self.assertEqual(self.last_query(), dict(op="topology", id="74", axis="z",
                         kind="face", position=3, length=None, tolerance=0.001))
        self.assertEqual(result["items"], [row])
        self.assertEqual(result["count"], 1)
        self.assertEqual(result["position_semantics"], "bounding_box_center_not_surface_centroid")
        row["length_mm"] = 10.01
        self.app.live_read.return_value["partial"] = True
        result = await self.invoke(queries.SELECT, body_id="body_current", kind="edge",
                                   axis="x", length=10, tolerance=0.02)
        self.assertTrue(result["partial"])
        self.assertEqual(result["items"][0]["length"], 10.01)
        self.assertEqual(self.last_query()["axis"], "x")
        with self.assertRaisesRegex(Exception, "inconsistent Journal match"):
            await self.invoke(queries.SELECT, body_id="body_current", kind="edge", length=20)

    async def test_unsupported_filters_never_dropped(self):
        for fields in (dict(kind="body"), dict(axis="u"), dict(length=2),
                       dict(kind="edge", length=0), dict(position=True), dict(position="1"),
                       dict(position=float("inf")), dict(tolerance=-1), dict(tolerance=None),
                       dict(surface_kind="plane"), dict(direction="+y")):
            with self.assertRaises(ValueError):
                await self.invoke(queries.SELECT, body_id="body_current", **fields)
        with self.assertRaisesRegex(Exception, "current nx_list_bodies"):
            await self.invoke(queries.SELECT, body_id="74")
        self.app.live_read.assert_not_called()

    async def test_only_exact_visible_numeric_expression(self):
        self.app.live_read.return_value = dict(expressions=[
            dict(name="length", value=12.5, unit="mm", formula="2.5 * width"),
            dict(name="note", value=None, unit=None, formula="text"),
        ])
        listed = await self.invoke(queries.EXPRESSIONS)
        self.assertEqual(listed["count"], 2)
        self.assertIsNone(listed["expressions"][1]["value"])
        result = await self.invoke(queries.EXPRESSIONS, action="eval", name="length")
        self.assertEqual(result["value"], "12.5")
        self.assertEqual(result["numeric_value"], 12.5)
        self.assertEqual(result["unit"], "mm")
        for name in ("Length", "note", "length*2"):
            with self.assertRaisesRegex(Exception, "one visible expression"):
                await self.invoke(queries.EXPRESSIONS, action="eval", name=name)
        rows = self.app.live_read.return_value["expressions"]
        rows.append(rows[0])
        with self.assertRaisesRegex(Exception, "one visible expression"):
            await self.invoke(queries.EXPRESSIONS, action="eval", name="length")
        self.assertTrue(all(call.args == ("nx_expression_values",)
                            for call in self.app.live_read.call_args_list))

    async def test_no_expression_edits_or_implicit_eval(self):
        for args in (dict(action="edit", name="p", value="12"), dict(action="create"),
                     dict(action="list", name="p"), dict(action="eval"), dict(action=None),
                     dict(value="0"), dict(action="eval", name=1), dict(action="eval", name="p", value=0)):
            with self.assertRaises(ValueError):
                await self.invoke(queries.EXPRESSIONS, **args)
        self.app.live_read.assert_not_called()
