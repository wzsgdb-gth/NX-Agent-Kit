"""Offline WorkBuddy multi-body selection and manual-review dispatch."""
from contextlib import contextmanager
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import serve
import workbuddy_multi as multi


ONE = 2**48 + 13
TWO = 2**48 + 84
STAMP = "b" * 64


class Multi(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.app = serve.StrictMenu("test_multi")
        self.app.live_read = Mock()
        self.stage = self.enterContext(patch.object(multi.solid_tools, "stage", side_effect=self.record))
        self.calls = []
        self.refs = {"primary": "13", "secondary": "84", "third": "5", ONE: "13", TWO: "84"}
        self.changed = False
        multi.register(self.app, Path(__file__).parent, self.resolve)

    def record(self, job):
        return dict(state="pending_manual_review", model_modified=False, job=job)

    @contextmanager
    def resolve(self, refs, *, write):
        self.calls.append((refs, write))
        if any(ref not in self.refs for ref in refs):
            raise ValueError("stale selection")
        yield [self.refs[ref] for ref in refs], STAMP
        if not write and self.changed:
            raise ValueError("geometry changed")

    async def invoke(self, name, **args):
        multi.validate_inputs(name, args)
        _, result = await self.app.call_tool(name, args)
        return result

    async def ticket(self, name, **args):
        result = await self.invoke(name, **args)
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        job = result["job"]
        self.stage.assert_called_once_with(job)
        self.stage.reset_mock()
        self.assertEqual(job["snapshot"], STAMP)
        self.assertEqual(job["op"], "solid")
        self.app.live_read.assert_not_called()
        return job

    async def test_schema_and_boolean_order(self):
        schemas = {t.name: t.inputSchema for t in await self.app.list_tools()}
        self.assertEqual(schemas.keys(), multi.NAMES)
        self.assertEqual(schemas[multi.BOOLEAN]["properties"]["operation"]["enum"],
                         ["unite", "subtract", "intersect"])
        self.assertEqual(schemas[multi.DISTANCE]["properties"]["tag1"]["type"], "integer")
        for mode in ("unite", "subtract", "intersect"):
            job = await self.ticket(multi.BOOLEAN, target="secondary", tool="primary", operation=mode)
            self.assertEqual(self.calls[-1], (["secondary", "primary"], True))
            self.assertEqual(job["kind"], "boolean")
            self.assertEqual(job["params"], dict(target="84", tool="13", operation=mode))

    async def test_union_one_review_per_request(self):
        job = await self.ticket(multi.UNITE, target_body_id="primary", tool_body_ids=["secondary"])
        self.assertEqual(job["kind"], "boolean")
        self.assertEqual(job["params"], dict(target="13", tool="84", operation="unite"))
        job = await self.ticket(multi.UNITE, target_body_id="primary", tool_body_ids=["secondary", "third"])
        self.assertEqual(self.calls[-1], (["primary", "secondary", "third"], True))
        self.assertEqual(job["kind"], "unite_many")
        self.assertEqual(job["params"], dict(target="13", tools=["84", "5"]))

    async def test_duplicate_or_unverified_selection(self):
        for tools in ([], ["primary"], ["secondary", "secondary"], ["secondary", 5],
                      None, '["secondary"]', [str(i) for i in range(16)]):
            with self.assertRaises(ValueError):
                await self.invoke(multi.UNITE, target_body_id="primary", tool_body_ids=tools)
        for args in (dict(target="primary", tool="secondary"), dict(target="a", tool="b", operation="add"),
                     dict(target="a", tool="a", operation="unite"),
                     dict(target=13, tool="a", operation="subtract")):
            with self.assertRaises(ValueError):
                await self.invoke(multi.BOOLEAN, **args)
        self.assertEqual(self.calls, [])
        self.refs["alias"] = "13"
        for other in ("alias", "expired", "84"):
            with self.assertRaises(ToolError):
                await self.invoke(multi.UNITE, target_body_id="primary", tool_body_ids=[other])
        self.stage.assert_not_called()

    async def test_distances_and_invalidation(self):
        self.app.live_read.return_value = dict(distance_mm=1.12345678, point1_mm=[1.4567, 0, 0],
                                               point2_mm=[2.58015678, 0, 0])
        data = await self.invoke(multi.DISTANCE, tag1=TWO, tag2=ONE)
        self.assertEqual(self.calls, [([TWO, ONE], False)])
        method, = self.app.live_read.call_args.args
        self.assertTrue(method.startswith("query:"))
        self.assertEqual(json.loads(method[6:]), dict(op="distance", a="84", b="13"))
        self.assertEqual(data["distance"], 1.123457)
        self.assertEqual(data["point1"], [1.457, 0, 0])
        self.assertEqual(data["distance_mm"], 1.12345678)
        self.changed = True
        with self.assertRaisesRegex(ToolError, "geometry changed"):
            await self.invoke(multi.DISTANCE, tag1=TWO, tag2=ONE)
        self.stage.assert_not_called()

    async def test_analysis_scope_and_unknown_results(self):
        for classification, state in (("NoInterference", "separated"),
                                      ("OnlyEdgesOrFacesInterfere", "touching"),
                                      ("InterferenceExists", "overlapping")):
            self.app.live_read.return_value = dict(classification=classification,
                                                   interferes=state == "overlapping",
                                                   contact_only=state == "touching")
            data = await self.invoke(multi.INTERFERENCE, tag1=ONE, tag2=TWO)
            self.assertEqual(data["contact_state"], state)
            self.assertEqual(data["bodies"], [ONE, TWO])
            self.assertEqual(data["scope"], "surface_analysis")
            self.assertFalse(data["solid_overlap_verified"])
            self.assertIsNone(data["overlap_volume_mm3"])
        for bad in (dict(classification="unknown"),
                    dict(classification="NoInterference", interferes=True, contact_only=False)):
            self.app.live_read.return_value = bad
            with self.assertRaisesRegex(ToolError, "inconclusive"):
                await self.invoke(multi.INTERFERENCE, tag1=ONE, tag2=TWO)
        self.stage.assert_not_called()

    async def test_reject_raw_tags_coercion_and_bad_measurement(self):
        for key in (False, 0, -1, 2**53, float(ONE), str(ONE), None, TWO):
            with self.assertRaises(ValueError):
                await self.invoke(multi.DISTANCE, tag1=key, tag2=TWO)
        self.assertEqual(self.calls, [])
        with self.assertRaisesRegex(ToolError, "stale selection"):
            await self.invoke(multi.INTERFERENCE, tag1=13, tag2=84)
        self.app.live_read.assert_not_called()
        self.app.live_read.return_value = dict(distance_mm=float("nan"),
                                               point1_mm=[0, 0, 0], point2_mm=[0, 0, 0])
        with self.assertRaisesRegex(ToolError, "invalid Journal"):
            await self.invoke(multi.DISTANCE, tag1=ONE, tag2=TWO)
