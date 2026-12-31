"""No NX. Exercise the existing write-bound resolver and manual-review ticket."""
from contextlib import contextmanager
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

import serve
import solid_ops
import task_journal as tasks
import workbuddy_copy
import workbuddy_mirror66 as adapter


class MirrorTagTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.server = serve.StrictMenu("mirror_tag_test")
        self.server.expected = serve.installation_id(self.home)
        self.tag = (1 << 48) + 3
        self.app = SimpleNamespace(root=self.home, expected=self.server.expected,
                                   numeric_refs={self.tag: "current"}, v1_results=False)
        self.work = dict(id=[123, "10"], name="fixture.prt", binding={"exists": False})
        self.snapshot = "c" * 64
        workbuddy_copy.register(self.server, self.home, self.resolve)
        adapter.register(self.server, self.home, self.app)

    @contextmanager
    def resolve(self, ref):
        if ref != "current":
            raise ValueError("stale body")
        token = tasks.bound_work.set(self.work)
        try:
            yield "71", self.snapshot, [0, 0, 0, 2, 2, 2]
        finally:
            tasks.bound_work.reset(token)

    async def test_defaults_and_axes(self):
        menu = {t.name: t.inputSchema for t in await self.server.list_tools()}
        spec = menu["nx_mirror_body"]
        self.assertEqual(spec["required"], ["body_tag"])
        self.assertEqual(set(spec["properties"]), adapter.FIELDS)
        self.assertEqual(adapter.principal_plane(None, None), ("XY", 0))
        for axis, plane in enumerate(("YZ", "XZ", "XY")):
            point = [-3, 4, 5]
            for sign in (-2, 1):
                normal = [0, 0, 0]
                normal[axis] = sign
                self.assertEqual(adapter.principal_plane(point, normal), (plane, point[axis]))

    async def test_stages_bound_ticket_only(self):
        _, reply = await self.server.call_tool("nx_mirror_body", dict(
            body_tag=self.tag, plane_origin=[7, -3, 10], plane_normal=[0, -2, 0]))
        data = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(reply["state"], "pending_manual_review")
        self.assertFalse(reply["model_modified"])
        self.assertEqual(data["bound_work"], self.work)
        self.assertEqual(data["installation_id"], self.server.expected)
        self.assertEqual(data["job"]["snapshot"], self.snapshot)
        self.assertEqual(data["job"]["kind"], "mirror")
        self.assertEqual(data["job"]["params"], dict(target="71", plane="XZ", shift=-3))
        solid_ops.validate(data["job"])
        with self.assertRaises(ToolError):
            await self.server.call_tool("nx_mirror_body", dict(body_tag=self.tag))
        self.assertEqual(json.loads(tasks.ticket().read_bytes()), data)

    async def test_reject_invalid_raw_values(self):
        for changes in (dict(body_tag=True), dict(body_tag=71), dict(body_tag=str(self.tag)),
                        dict(body_tag=1 << 49), dict(plane_tag=5), dict(plane_origin=[]),
                        dict(plane_origin=[0, 0, float("inf")]), dict(plane_normal=[0, 0, 0]),
                        dict(plane_normal=[0, 1, 1e-18]), dict(plane_normal=[False, 0, 1]),
                        dict(plane_origin="[1,2,3]"), dict(target="1")):
            with self.assertRaises(ValueError):
                adapter.validate_inputs("nx_mirror_body", {"body_tag": self.tag} | changes)
        self.assertFalse(tasks.ticket().exists())

    async def test_reject_foreign_stale_and_hidden_tags(self):
        for refs, legacy in (({}, False), ({self.tag: "stale"}, False), ({self.tag: "current"}, True)):
            self.app.numeric_refs = refs
            self.app.v1_results = legacy
            with self.assertRaises(ToolError):
                await self.server.call_tool("nx_mirror_body", dict(body_tag=self.tag))
        self.assertFalse(tasks.ticket().exists())
