"""Bound datum/trim requests and simulated NX review. No NX or ticket files."""
from contextlib import contextmanager
import os
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import engineering
import engineering_tools
import serve
import solid_ops
import task_journal as tasks
import workbuddy_datum as adapter


BODY = 2**48 + 14
PLANE = 2**51 + 51


class Plane:
    def __init__(self):
        self.Tag = 51
        self.Origin = NS(X=0, Y=0, Z=5)
        self.Normal = NS(X=0, Y=0, Z=1)


class DatumTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(__file__).resolve().parent
        self.enterContext(patch.object(Path, "home", return_value=root / "fixture-home"))
        self.enterContext(patch.dict(os.environ, UGII_BASE_DIR=str(root)))
        self.app = serve.StrictMenu("datum_test")
        self.app.expected = serve.installation_id(root)
        self.nx = Mock(DatumPlane=Plane)
        self.plane = Plane()
        self.body = NS(Tag=14, IsSolidBody=True, GetEdges=list, GetFaces=list)
        self.part = Mock(Tag=19, PartUnits=self.nx.BasePart.Units.Millimeters,
                         Bodies=[self.body], Datums=[self.plane])
        self.part.FullPath = str(tasks.part_path("example.prt"))
        self.session = Mock(Parts=NS(Work=self.part, Display=self.part))
        self.work = dict(id=tasks.work_id(self.session), name="example.prt",
                         binding=tasks.file_binding(dict(op="save", path="example.prt")))
        self.uf = self.nx.UF.UFSession.GetUFSession.return_value
        self.uf.ModlGeneral.AskBoundingBox.return_value = [0, 0, 0, 10, 10, 10]
        self.mass = self.uf.Modeling.AskMassProps3d
        self.mass.return_value = ([6, 1], [])
        self.snapshot = solid_ops.inspect(self.nx, self.session, "nx_measure")["snapshot"]
        self.row = engineering.read(self.nx, self.session, "nx_list_planes")["planes"][0]
        self.stage = self.enterContext(patch.object(engineering_tools, "stage", side_effect=self.capture))
        adapter.register(self.app, root, self.resolve_work, self.resolve)

    @contextmanager
    def resolve_work(self):
        token = tasks.bound_work.set(self.work)
        try:
            yield
        finally:
            tasks.bound_work.reset(token)

    @contextmanager
    def resolve(self, ref, *, plane):
        if (ref, plane) != (BODY, PLANE):
            raise ValueError("stale reference")
        with self.resolve_work():
            yield "14", self.snapshot, self.row

    def capture(self, job):
        tasks.validate(job)
        self.ticket = dict(job=job, created=time.time(), installation_id=tasks.bound_installation.get(),
                           bound_work=tasks.bound_work.get())
        return dict(state="pending_manual_review", model_modified=False)

    async def stage_job(self, name, **args):
        adapter.validate_inputs(name, args)
        _, result = await self.app.call_tool(name, args)
        self.assertEqual(result["state"], "pending_manual_review")
        self.assertFalse(result["model_modified"])
        self.assertEqual(self.ticket["bound_work"], self.work)
        self.assertEqual(self.ticket["installation_id"], self.app.expected)
        self.assertIsNone(tasks.bound_work.get())
        self.assertEqual(self.ticket["job"]["op"], "engineering")
        return self.ticket["job"]

    async def test_schema_defaults_and_empty_work_part(self):
        schemas = {tool.name: tool.inputSchema for tool in await self.app.list_tools()}
        self.assertEqual(schemas.keys(), adapter.NAMES)
        self.assertEqual(schemas[adapter.TRIM]["required"], ["body_tag", "tool_tag"])
        self.assertEqual(schemas[adapter.TRIM]["properties"]["keep"]["default"], "back")
        self.part.Bodies = []
        builder = self.part.Features.CreateDatumPlaneBuilder.return_value
        builder.Commit.return_value.GetEntities.return_value = [self.plane]
        for args in ({}, dict(origin=None, normal=None)):
            job = await self.stage_job(adapter.DATUM, **args)
            self.assertEqual(job["params"], dict(origin=[0, 0, 0], normal=[0, 0, 1]))
            self.assertIsNone(job["snapshot"])
        self.part.Features.CreateDatumPlaneBuilder.assert_not_called()
        self.assertTrue(tasks.execute(self.nx, self.session, lambda _: True, self.ticket))
        self.nx.Vector3d.assert_called_with(0, 0, 1)
        builder.Destroy.assert_called_once()

    async def test_preserve_signed_direction(self):
        job = await self.stage_job(adapter.DATUM, origin=[1, 2, 3], normal=[0, 0, -4])
        self.assertEqual(job["kind"], "datum")
        self.assertEqual(job["params"], dict(origin=[1, 2, 3], normal=[0, 0, -4]))
        self.assertFalse(tasks.execute(self.nx, self.session, lambda _: False, self.ticket))
        self.session.SetUndoMark.assert_not_called()

    async def test_trim_side_and_snapshot(self):
        for args, sign in (({}, 0), ({"keep": "front"}, 1)):
            self.mass.return_value = ([6, 1], [])
            job = await self.stage_job(adapter.TRIM, body_tag=BODY, tool_tag=PLANE, **args)
            self.assertEqual(job["kind"], "trim")
            self.assertEqual(job["snapshot"], self.snapshot)
            self.assertEqual(job["params"], dict(target="14", tool="51", keep=args.get("keep", "back"),
                                                 plane=dict(origin=[0, 0, 5], normal=[0, 0, 1])))
            trim = self.uf.Modeling.TrimBody
            trim.side_effect = lambda *_: setattr(self.mass, "return_value", ([4, 0.5], []))
            self.assertTrue(tasks.execute(self.nx, self.session, lambda _: True, self.ticket))
            trim.assert_called_with(14, 51, sign)

    async def test_changed_plane_before_and_during_review(self):
        await self.stage_job(adapter.TRIM, body_tag=BODY, tool_tag=PLANE)
        self.plane.Origin.Z = 6
        approve = Mock(return_value=True)
        with self.assertRaisesRegex(ValueError, "datum plane changed"):
            tasks.execute(self.nx, self.session, approve, self.ticket)
        approve.assert_not_called()
        self.plane.Origin.Z = 5

        def flip(_):
            self.plane.Normal.Z = -1
            return True

        with self.assertRaisesRegex(ValueError, "datum plane changed"):
            tasks.execute(self.nx, self.session, flip, self.ticket)
        self.uf.Modeling.TrimBody.assert_not_called()
        self.session.SetUndoMark.assert_not_called()

    async def test_invalid_inputs_do_not_stage(self):
        for args in (dict(origin=[]), dict(normal=[0, 0, 0]), dict(origin=[True, 0, 0]),
                     dict(normal=[0, 0, "1"]), dict(origin=[1e6, 0, 0]), dict(origin="[0,0,0]"),
                     dict(normal=[float("inf"), 0, 0]), dict(normal=[1, 2]), dict(extra=1)):
            with self.assertRaises(ValueError):
                await self.stage_job(adapter.DATUM, **args)
        for invalid in (dict(body_tag=True), dict(tool_tag=str(PLANE)), dict(body_tag=PLANE),
                        dict(tool_tag=2**53), dict(keep="upper"), dict(snapshot=self.snapshot)):
            args = dict(body_tag=BODY, tool_tag=PLANE)
            args.update(invalid)
            with self.assertRaises(ValueError):
                await self.stage_job(adapter.TRIM, **args)
        for body, plane in ((14, PLANE), (BODY, 51), (BODY, BODY+1)):
            with self.assertRaisesRegex(ToolError, "stale reference"):
                await self.stage_job(adapter.TRIM, body_tag=body, tool_tag=plane)
        self.stage.assert_not_called()

    async def test_missing_selection_or_binding(self):
        self.row = {"tag": "51"}
        with self.assertRaisesRegex(ToolError, "nx_list_planes"):
            await self.stage_job(adapter.TRIM, body_tag=BODY, tool_tag=PLANE)
        self.work = None
        with self.assertRaisesRegex(ToolError, "confirmed work part"):
            await self.stage_job(adapter.DATUM)
        self.stage.assert_not_called()

    async def test_native_trim_compatibility_and_malformed_plane(self):
        job = await self.stage_job(adapter.TRIM, body_tag=BODY, tool_tag=PLANE)
        del job["params"]["plane"]
        tasks.validate(job)
        for invalid in (None, {"normal": [0, 0, 1]}, {"normal": [0, 0, 0], "origin": [0, 0, 0]}):
            job["params"]["plane"] = invalid
            with self.assertRaises(ValueError):
                tasks.validate(job)
