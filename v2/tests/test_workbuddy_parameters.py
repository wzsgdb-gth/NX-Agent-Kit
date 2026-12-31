"""Offline V1 cylinder requests against a fake live reader and captured submission."""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import serve
import task_journal as tasks
import workbuddy_parameters as adapter


READ, WRITE = adapter.READ, adapter.WRITE


class ParameterTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.root = Path.cwd()
        self.app = serve.StrictMenu("read_parameters")
        self.service = serve.StrictMenu("write_parameters")
        self.app.expected = self.service.expected = serve.installation_id(self.root)
        self.app.dimension_state = {}
        self.app.feature_refs = {"listed": "32"}
        self.data = dict(feature="32", body_id="19", snapshot="a" * 64, values=dict(d=10, h=20),
                         expressions=dict(d="p1", h="p2"))
        self.app.live_read = Mock(return_value=self.data)
        self.work = dict(name="fixture.prt", id=[42, "14"], binding=dict(exists=False))
        self.submit = self.enterContext(patch.object(adapter.workshop_tools, "submit",
                                                      side_effect=self.capture))
        adapter.register(self.app, self.service, self.root, self.bound)

    @contextmanager
    def bound(self):
        token = tasks.bound_work.set(self.work)
        try:
            yield
        finally:
            tasks.bound_work.reset(token)

    def capture(self, kind, payload, snapshot):
        self.assertEqual(tasks.bound_work.get(), self.work)
        self.assertEqual(tasks.bound_installation.get(), self.app.expected)
        return dict(state="pending_manual_review", model_modified=False, kind=kind)

    async def read(self):
        _, result = await self.app.call_tool(READ, dict(feature="listed"))
        return result

    async def reject(self, name, args, raw=False):
        if raw:
            with self.assertRaises(ValueError):
                adapter.validate_inputs(name, args)
        with self.assertRaises((ValueError, ToolError), msg=str(args)):
            await (self.app if name == READ else self.service).call_tool(name, args)
        self.submit.assert_not_called()

    async def test_inputs(self):
        self.assertEqual(adapter.NAMES, {WRITE})
        read, = await self.app.list_tools()
        write, = await self.service.list_tools()
        self.assertEqual((read.name, write.name), (READ, WRITE))
        self.assertEqual(set(read.inputSchema["properties"]), {"feature"})
        self.assertEqual(set(write.inputSchema["required"]), {"feature", "values"})
        self.assertEqual(set(write.inputSchema["properties"]), {"feature", "values", "origin", "dir"})

    async def test_read_is_private(self):
        info = await self.read()
        self.app.live_read.assert_called_once_with("nx_dimensions:32")
        self.assertEqual(info["feature"], "listed")
        self.assertEqual(info["type"], "CYLINDER")
        self.assertEqual(info["units"], "mm")
        self.assertEqual(info["values"], self.data["values"])
        self.assertNotIn("body_id", info)
        info["values"]["d"] = 50
        self.assertEqual(self.app.dimension_state["listed"]["values"]["d"], 10)
        self.submit.assert_not_called()

    async def test_stage_partial_and_full(self):
        for values in ({"d": 0.01}, {"h": 100000}, {"d": 9.123456, "h": 21}):
            await self.read()
            _, reply = await self.service.call_tool(WRITE, dict(feature="listed", values=values))
            self.submit.assert_called_once_with("dimensions", {"target": "32", "values": values}, "a" * 64)
            self.assertEqual(reply["state"], "pending_manual_review")
            self.assertFalse(reply["model_modified"])
            self.assertFalse(self.app.dimension_state)
            self.assertIsNone(tasks.bound_work.get())
            self.submit.reset_mock()
        self.assertEqual(self.app.live_read.call_count, 6)

    async def test_must_read_first_and_relist(self):
        await self.reject(READ, dict(feature="32"))
        await self.reject(WRITE, dict(feature="listed", values={"d": 15}))
        await self.read()
        self.app.feature_refs.clear()
        self.app.dimension_state.clear()
        await self.reject(WRITE, dict(feature="listed", values={"d": 15}))

    async def test_change_invalidates_prior_read(self):
        baseline = deepcopy(self.data)
        for change in (dict(snapshot="b" * 64), dict(body_id="20"), dict(feature="99"),
                       dict(values={"d": 10, "h": 23}), dict(expressions={"d": "p3", "h": "p2"})):
            await self.read()
            self.data.update(change)
            await self.reject(WRITE, dict(feature="listed", values={"d": 22}))
            self.assertFalse(self.app.dimension_state)
            self.data.update(deepcopy(baseline))

    async def test_invalid_read_revokes_cache(self):
        baseline = deepcopy(self.data)
        for change in (dict(snapshot="invalid"), dict(body_id="x"), dict(values={"d": 2}),
                       dict(values={"d": 10, "h": float("nan")}), dict(expressions={}),
                       dict(expressions={"d": "p2", "h": "p2"})):
            await self.read()
            self.data.update(change)
            await self.reject(READ, dict(feature="listed"))
            self.assertFalse(self.app.dimension_state)
            self.data.update(deepcopy(baseline))

    async def test_strict_values_and_options(self):
        for bad in (True, "5", 0, -1, 0.009, 100001, 1.1234567, float("nan"), float("inf")):
            await self.reject(WRITE, dict(feature="listed", values={"d": bad}), raw=True)
        for values in ({}, {"diameter": 1}, {"p1": 3}, {"d": 4, "x": 5}):
            await self.reject(WRITE, dict(feature="listed", values=values), raw=True)
        for options in (dict(dir=[]), dict(origin=[0, 0, 0]), dict(snapshot="f" * 64)):
            await self.reject(WRITE, dict(feature="listed", values={"h": 3}, **options), raw=True)
        await self.reject(READ, dict(feature="listed", extra=True), raw=True)
        self.app.live_read.assert_not_called()

    async def test_no_op_or_partial_no_op(self):
        for values in (dict(d=10), dict(h=20, d=5)):
            await self.read()
            await self.reject(WRITE, dict(feature="listed", values=values))

    async def test_missing_work_or_wrong_installation(self):
        await self.read()
        self.service.expected = "other"
        await self.reject(WRITE, dict(feature="listed", values={"d": 12}))
        self.service.expected = self.app.expected
        await self.read()
        self.work = None
        await self.reject(WRITE, dict(feature="listed", values={"h": 22}))
