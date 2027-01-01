"""Local fixtures only. Do not spawn a client, the plugin or an NX process."""
from copy import deepcopy
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import workbuddy_full_plugin as plugin
import workbuddy_full_smoke as smoke


class LaunchContract(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.package = base / "用户安装 & V2"
        self.root = base / "NX 测试"
        (self.root / "NXBIN").mkdir(parents=True)
        (self.root / "NXBIN/ugraf.exe").touch()
        folder = self.package / "v2"
        folder.mkdir(parents=True)
        for name in ("workbuddy_api", "workbuddy_runtime", "workbuddy_queries", "workbuddy_edit", "serve"):
            (folder / (name + ".py")).touch()
        self.servers = json.loads(plugin.render(self.package, self.root)["mcp.json"])["mcpServers"]

    def test_full_profile(self):
        smoke.validate(self.servers, self.package, self.root)

    def test_missing_and_unrelated_servers_rejected(self):
        for key in self.servers:
            altered = deepcopy(self.servers)
            del altered[key]
            with self.assertRaises(ValueError):
                smoke.validate(altered, self.package, self.root)
        self.servers["other"] = {}
        with self.assertRaises(ValueError):
            smoke.validate(self.servers, self.package, self.root)

    def test_launch_drift_rejected_for_each_server(self):
        for key in self.servers:
            for field in ("cwd", "type", "command", "args", "env"):
                with self.subTest(server=key, field=field):
                    altered = deepcopy(self.servers)
                    target = altered[key]
                    if field == "args":
                        target[field][-1] += " --only other"
                    elif field == "env":
                        target[field]["NXAK_V2_ROOT"] = "wrong"
                    else:
                        target[field] = "wrong"
                    with self.assertRaises(ValueError):
                        smoke.validate(altered, self.package, self.root)


class MenuContract(unittest.IsolatedAsyncioTestCase):
    def test_background_schema(self):
        expected = smoke.background_menu()
        self.assertEqual(len(expected), 7)
        submit = expected["nx_background_submit"]["properties"]
        self.assertEqual(submit["shape"]["default"], "box")
        self.assertEqual(len(submit["shape"]["enum"]), 12)
        self.assertNotIn("script", submit)
        self.assertEqual(submit["engine"], dict(type="string", enum=["auto", "csharp", "python"], default="auto"))
        inspect = expected["nx_background_inspect"]
        self.assertEqual(inspect["required"], ["task_id"])
        props = inspect["properties"]
        self.assertEqual(props["survey"], dict(type="boolean", default=False))
        for name in ("drawing_json", "plan_digest"):
            self.assertEqual(props[name], dict(type="string", default=""))
        self.assertIn("expected_fingerprint", expected["nx_background_preview_chamfer"]["required"])

    async def test_background_only_lists(self):
        # Keep this test runnable in a dependency-free Python installation.
        from unittest.mock import patch
        session = SimpleNamespace(call_tool=AsyncMock())
        specs = smoke.background_menu()
        stub = SimpleNamespace(check_menu=AsyncMock(return_value=sorted(specs)), call=AsyncMock())
        with patch.dict(sys.modules, {"verify_workbuddy": stub}):
            count = await smoke.inspect_session(session, "background", Path.cwd(), Path.cwd(), specs)
        self.assertEqual(count, 7)
        session.call_tool.assert_not_awaited()
        stub.call.assert_not_awaited()
        stub.check_menu.assert_awaited_once_with(session, specs)

    async def test_guard_rejects_unexpected_success(self):
        with TemporaryDirectory() as tmp:
            client = SimpleNamespace(call_tool=AsyncMock(return_value=SimpleNamespace(isError=False)))
            with self.assertRaises(ValueError):
                await smoke.rehearsal.verify_offline_guards(client, Path(tmp))

    async def test_guard_rejects_staged_job(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / ".nxak-v2").mkdir()
            (folder / ".nxak-v2/pending-task.json").touch()
            client = SimpleNamespace(call_tool=AsyncMock(return_value=SimpleNamespace(isError=True)))
            with self.assertRaises(ValueError):
                await smoke.rehearsal.verify_offline_guards(client, folder)
            calls = {call.args[0] for call in client.call_tool.await_args_list}
            self.assertNotIn("nx_background_submit", calls)
            self.assertIn("nx_box", calls)


if __name__ == "__main__":
    unittest.main()
