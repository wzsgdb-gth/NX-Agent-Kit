"""Recovery checks with a temporary listener record and no NX process."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import task_journal
import workbuddy_runtime as rt


class JournalRecovery(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.enterContext(patch.object(Path, "home", return_value=home))
        root = home / "NX"
        root.mkdir()
        self.app = rt.create(root, live=True, model=True)
        self.context = SimpleNamespace(session=SimpleNamespace())
        self.enterContext(patch.object(self.app, "get_context", return_value=self.context))
        self.path = rt.channel.state_path("default")
        self.path.parent.mkdir(exist_ok=True)
        self.pid = 32
        self.work = "44"
        self.query = self.enterContext(patch.object(rt.channel, "query", side_effect=self.read))

    def publish(self, port=3456, installation=None):
        self.path.write_text(json.dumps(dict(installation_id=installation or self.app.expected,
                                             port=port, secret="a" * 64)))

    def read(self, path, name, expected, *, pinned):
        self.assertEqual(expected, self.app.expected)
        self.assertEqual(pinned, rt.channel.pin(path, expected))
        if name == "nx_status":
            return dict(result=dict(connected=True, work_pid=self.pid,
                                    work_part=self.work is not None, work_id=self.work))
        if name == rt.LIST:
            return dict(result=dict(status="success", objects=[
                dict(kind="body", id="12", part_id=self.work)]))
        self.fail("unexpected Journal call " + name)

    async def invoke(self, name, **args):
        return (await self.app.call_tool(name, args))[1]

    async def test_status_recovers_and_rejects_wrong_installation(self):
        self.assertFalse((await self.invoke("nx_status"))["connected"])
        self.publish(installation="other")
        self.assertFalse((await self.invoke("nx_status"))["connected"])
        self.query.assert_not_called()
        self.publish()
        self.assertTrue((await self.invoke("nx_status"))["connected"])
        await self.invoke(rt.LIST)
        self.query.side_effect = TimeoutError
        self.assertFalse((await self.invoke("nx_status"))["connected"])
        self.assertFalse(self.app.references)
        self.query.side_effect = self.read
        self.work = None
        self.assertFalse((await self.invoke("nx_status"))["work_part"])
        self.assertIn(rt.LIST, self.app.unavailable())
        self.assertNotIn(rt.RELEASE, self.app.unavailable())
        self.work = "55"
        await self.invoke("nx_status")
        await self.invoke(rt.LIST)

    async def test_identity_changes_discard_refs_even_with_same_tag(self):
        self.publish()
        await self.invoke("nx_status")
        for change in ("pid", "session", "listener", "part"):
            ref = (await self.invoke(rt.LIST))["objects"][0]["id"]
            await self.invoke("nx_status")
            self.assertIn(ref, self.app.references)
            if change == "pid":
                self.pid += 1
            elif change == "session":
                self.context.session = SimpleNamespace()
            elif change == "listener":
                self.publish(port=3457)
            else:
                self.work = "45"
            await self.invoke("nx_status")
            self.assertFalse(self.app.references)
            with self.assertRaisesRegex(Exception, "reference"):
                await self.invoke(rt.CHECK, body_id=ref)

    async def test_never_release_changed_process_or_retry(self):
        self.publish()
        await self.invoke("nx_status")
        await self.invoke(rt.LIST)
        self.pid += 1
        self.query.reset_mock()
        with self.assertRaisesRegex(Exception, "bound work part"):
            await self.invoke(rt.RELEASE)
        self.query.assert_called_once()
        self.assertIsNone(self.app.binding)
        self.assertFalse(self.app.references)

    async def test_pending_ticket_survives_reconnection_and_selection(self):
        rt.serve.restrict(self.app, ["nx_new_part", "nx_status"])
        job = await self.invoke("nx_new_part")
        original = task_journal.ticket().read_bytes()
        await self.invoke("nx_status")
        self.publish()
        await self.invoke("nx_status")
        self.assertIn(rt.LIST, self.app.unavailable())
        self.assertEqual(self.app.pending, job["task_id"])
        with self.assertRaisesRegex(ValueError, "do not retry"):
            await self.invoke("nx_new_part", label="another")
        self.assertEqual(task_journal.ticket().read_bytes(), original)

    async def test_bad_pid_fails_closed(self):
        self.publish()
        for self.pid in (True, -1, "42", 0, None):
            self.assertFalse((await self.invoke("nx_status"))["connected"])
            self.assertIsNone(self.app.binding)
