"""Exercise reviewed attributes without a live listener, files, or NX."""
from contextlib import contextmanager
import os
from pathlib import Path
import time
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

from mcp.server.fastmcp.exceptions import ToolError

import engineering as eng
import engineering_tools
import serve
import task_journal as tasks
import workbuddy_attribute as adapter


class AttributeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        root = Path(__file__).resolve().parent
        self.enterContext(patch.object(Path, "home", return_value=root / "fixture-home"))
        self.enterContext(patch.dict(os.environ, UGII_BASE_DIR=str(root)))
        self.service = serve.StrictMenu("test_attribute")
        self.service.expected = serve.installation_id(root)
        self.nx = Mock()
        self.part = Mock(Tag=17, PartUnits=self.nx.BasePart.Units.Millimeters, Bodies=[])
        self.part.FullPath = str(tasks.part_path("empty.prt"))
        self.session = Mock(Parts=NS(Work=self.part, Display=self.part))
        self.part.GetUserAttributes.return_value = []
        self.work = dict(id=tasks.work_id(self.session), name="empty.prt",
                         binding=tasks.file_binding(dict(op="save", path="empty.prt")))
        self.snapshot = eng.attributes(self.nx, self.part)["snapshot"]
        self.resolve_count = 0
        self.stage = self.enterContext(patch.object(engineering_tools, "stage", side_effect=self.review))
        adapter.register(self.service, root, self.resolve)

    @contextmanager
    def resolve(self):
        self.resolve_count += 1
        token = tasks.bound_work.set(self.work)
        try:
            yield self.snapshot
        finally:
            tasks.bound_work.reset(token)

    def review(self, job):
        # Intercept only ticket storage. Use the real task validator and review execution.
        tasks.validate(job)
        self.ticket = dict(job=job, created=time.time(), installation_id=tasks.bound_installation.get(),
                           bound_work=tasks.bound_work.get())
        return dict(state="pending_manual_review", model_modified=False)

    async def submit(self, title, value):
        args = dict(name=title, value=value)
        adapter.validate_inputs(adapter.SET, args)
        _, reply = await self.service.call_tool(adapter.SET, args)
        self.assertEqual(reply["state"], "pending_manual_review")
        self.assertFalse(reply["model_modified"])
        self.assertEqual(self.ticket["installation_id"], self.service.expected)
        self.assertEqual(self.ticket["bound_work"], self.work)
        self.assertEqual(self.ticket["job"], dict(op="engineering", kind="attribute",
                                                 params=args, snapshot=self.snapshot))
        self.assertIsNone(tasks.bound_work.get())
        self.assertIsNone(tasks.bound_installation.get())
        self.part.SetUserAttribute.assert_not_called()

    async def test_schema_and_v1_strings(self):
        menu = await self.service.list_tools()
        self.assertEqual({t.name for t in menu}, adapter.NAMES)
        schema = menu[0].inputSchema
        self.assertEqual(schema["required"], ["name", "value"])
        self.assertEqual({key: entry["type"] for key, entry in schema["properties"].items()},
                         {"name": "string", "value": "string"})
        self.assertIn("nx_list_attributes", menu[0].description)
        for text in ('{"x":1}', "null", "001", "  A  B  ", "零件" * 40):
            await self.submit("图号_A-12", text)
        await self.submit("名" * 40, "01")

    async def test_empty_part_and_nx1872_sentinel(self):
        for empty in (None, (None,), ()):
            self.part.GetUserAttributes.return_value = empty
            report = eng.read(self.nx, self.session, "nx_list_attributes")
            self.assertEqual(report["attributes"], [])
            self.assertEqual(report["snapshot"], self.snapshot)
        self.part.GetUserAttributes.return_value = (None,)
        value = "  45  钢  "
        await self.submit("材料", value)
        self.part.GetStringUserAttribute.return_value = value
        self.assertTrue(tasks.execute(self.nx, self.session, lambda _: True, self.ticket))
        self.part.SetUserAttribute.assert_called_once_with("材料", -1, value, self.nx.Update.Option.Now)
        self.part.GetStringUserAttribute.assert_called_once_with("材料", -1)
        self.part.Save.assert_not_called()

    async def test_reject_unsupported_inputs_before_resolution(self):
        for args in (dict(name="", value="A"), dict(name="a b", value="c"),
                     dict(name="a"*41, value="b"), dict(name="a", value=""),
                     dict(name="a", value="b"*81), dict(name="a", value="\x00"),
                     dict(name="a", value="text\n"), dict(name=1, value="A"),
                     dict(name="a", value=True), dict(name="a", value=None),
                     dict(name="a", value="b", snapshot="a"*64), dict(name="a")):
            with self.assertRaises(ValueError):
                adapter.validate_inputs(adapter.SET, args)
            with self.assertRaises((ToolError, ValueError)):
                await self.service.call_tool(adapter.SET, args)
        self.assertEqual(self.resolve_count, 0)
        self.stage.assert_not_called()

    async def test_missing_snapshot_binding_or_wrong_installation(self):
        args = dict(name="材料", value="钢")
        for field, bad in (("snapshot", None), ("snapshot", "invalid"), ("work", None)):
            with patch.object(self, field, bad), self.assertRaises(ToolError):
                await self.service.call_tool(adapter.SET, args)
        self.service.expected = "different"
        with self.assertRaises(ToolError):
            await self.service.call_tool(adapter.SET, args)
        self.stage.assert_not_called()

    async def test_denial_and_concurrent_change(self):
        await self.submit("材料", "钢")
        self.assertFalse(tasks.execute(self.nx, self.session, lambda _: False, self.ticket))

        def changed(_):
            self.part.GetUserAttributes.return_value = [
                NS(Type=self.nx.NXObject.AttributeType.String, Title="材料", StringValue="铜", Array=False)]
            return True

        with self.assertRaisesRegex(ValueError, "selection changed"):
            tasks.execute(self.nx, self.session, changed, self.ticket)
        self.part.SetUserAttribute.assert_not_called()
        self.session.SetUndoMark.assert_not_called()

    async def test_wrong_readback_rolls_back(self):
        await self.submit("材料", "钢")
        self.part.GetStringUserAttribute.return_value = "unexpected"
        with self.assertRaisesRegex(RuntimeError, "attribute readback failed"):
            tasks.execute(self.nx, self.session, lambda _: True, self.ticket)
        self.session.UndoToMark.assert_called_once_with(self.session.SetUndoMark.return_value, None)
