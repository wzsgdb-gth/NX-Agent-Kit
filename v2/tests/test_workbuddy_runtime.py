"""No live listener, NX execution or Windows GUI interaction in this suite."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import workbuddy_runtime as rt


class WorkBuddyRuntime(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.root = self.home / "NX"
        self.root.mkdir()
        self.enterContext(patch.object(Path, "home", return_value=self.home))
        self.query = self.enterContext(patch.object(rt.serve, "query", side_effect=FileNotFoundError))
        self.pin = self.enterContext(patch.object(rt, "runner_pin", return_value="a" * 64))
        self.gui = self.enterContext(patch.object(rt, "gui_available", return_value=True))
        self.scan = self.enterContext(patch.object(rt.windows, "scan"))
        self.confirm = self.enterContext(patch.object(rt.windows, "confirm", return_value=False))

    async def call(self, app, name, **args):
        _, data = await app.call_tool(name, args)
        return data

    async def test_model_is_opt_in_and_restricted(self):
        with self.assertRaisesRegex(ValueError, "--live"):
            rt.create(self.root, inspect=True)
        app = rt.create(self.root, model=True, live=True, inspect=True)
        rt.serve.restrict(app, ["nx_box", "nx_toolbox", "nx_list_faces"])
        self.assertEqual({t.name for t in await app.list_tools()}, {"nx_box", "nx_toolbox"})
        with self.assertRaises(ValueError):
            await self.call(app, "nx_create_part", path="extra.prt")
        with self.assertRaises(Exception):
            await self.call(app, "nx_box", l=1, w=2, h=3)
        self.assertFalse((self.home / ".nxak-v2/pending-task.json").exists())

    async def test_file_aliases_require_exact_bound_work(self):
        import task_journal as tasks

        app = rt.create(self.root, model=True)
        self.assertNotIn("nx_save", rt.create(self.root).names)
        for args in (dict(filename="x"), dict(filename="x", overwrite="true"),
                     dict(filename="x", overwrite=1), dict(filename="../x.prt", overwrite=True)):
            with self.assertRaises(Exception):
                await self.call(app, "nx_save", **args)
        for label in ("", "../x", "NUL", "x.step", 9):
            with self.assertRaises(Exception):
                await self.call(app, "nx_new_part", label=label)
        self.assertFalse(tasks.ticket().exists())
        data = await self.call(app, "nx_new_part")
        job = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(job["job"], dict(op="new", path="nx_mcp_v2.prt"))
        self.assertTrue(job["track_file"])
        self.assertEqual(app.pending, data["task_id"])
        self.assertIsNone(app.tracker.part)
        with self.assertRaises(ValueError):
            await self.call(app, "nx_save", filename="nx_mcp_v2")

    async def test_file_alias_overwrite_is_explicit_and_bound(self):
        import task_journal as tasks

        app = rt.create(self.root, model=True)
        path = tasks.part_path("sample.prt")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test")
        app.tracker.part = path.name
        app.tracker.binding = tasks.file_binding(dict(op="save", path=path.name))
        app.tracker.work_id = [99, "7"]
        for name, args in (("nx_new_part", dict(label="another")),
                           ("nx_save", dict(filename="sample")),
                           ("nx_save", dict(filename="different", overwrite=True))):
            with self.assertRaises(Exception):
                await self.call(app, name, **args)
        self.assertFalse(tasks.ticket().exists())
        await self.call(app, "nx_save", filename="sample", overwrite=True)
        data = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(data["bound_work"]["id"], [99, "7"])
        self.assertEqual(data["file_binding"], app.tracker.binding)
        self.assertEqual(data["job"], dict(op="save", path=path.name))
        self.assertEqual(path.read_bytes(), b"test")

    async def test_bound_step_import_options(self):
        import task_journal as tasks
        from tests.test_workshop import STEP

        app = rt.create(self.root, model=True)
        tasks.workspace().mkdir(parents=True, exist_ok=True)
        (tasks.workspace() / "box.step").write_bytes(STEP)
        args = dict(path="box.step")
        with self.assertRaises(Exception):
            await self.call(app, "nx_import", **args)
        app.tracker.part = "new.prt"
        app.tracker.work_id = [17, "39"]
        app.tracker.binding = tasks.file_binding(dict(op="save", path="new.prt"))
        for change in (dict(path="../box.step"), dict(path="other.x_t"), dict(fit="false"),
                       dict(overwrite=1), dict(overwrite=True), dict(save_to="other.prt")):
            with self.assertRaises(Exception):
                await self.call(app, "nx_import", **dict(args, **change))
            self.assertFalse(tasks.ticket().exists())
        result = await self.call(app, "nx_import", **args, fit=False, save_to="new.prt")
        job = json.loads(tasks.ticket().read_bytes())
        self.assertTrue(job["track_file"])
        self.assertFalse(job["job"]["params"]["fit"])
        self.assertEqual(app.tracker.pending, (result["task_id"], "save", "new.prt"))
        self.assertEqual(job["bound_work"]["id"], [17, "39"])

    async def test_model_owner_and_receipts(self):
        import task_journal as tasks

        app = rt.create(self.root, model=True)
        first = object()
        context = SimpleNamespace(session=first)
        self.enterContext(patch.object(app, "get_context", return_value=context))
        result = await self.call(app, "nx_create_part", path="new.prt")
        key = result["task_id"]
        self.assertEqual(key, app.pending)
        info = await self.call(app, "nx_task_status", task_id=key)
        self.assertEqual(info["state"], "pending_manual_review")
        with self.assertRaises(ValueError):
            await self.call(app, "nx_task_status", task_id="b" * 32)
        context.session = object()
        with self.assertRaisesRegex(ValueError, "separate process"):
            await self.call(app, "nx_task_status", task_id=key)
        context.session = first
        tasks.ticket().unlink()
        with self.assertRaises(ValueError):
            await self.call(app, "nx_create_sketch")
        receipt = tasks.receipt(key)
        receipt.parent.mkdir(exist_ok=True)
        for state in ("review_or_execution", "rollback_uncertain", "failed"):
            receipt.write_text(json.dumps({"state": state}))
            with self.assertRaisesRegex(ValueError, "do not retry"):
                await self.call(app, "nx_create_part", path="other.prt")
            self.assertFalse(tasks.ticket().exists())
        receipt.write_text(json.dumps(dict(state="cancelled")))
        other = await self.call(app, "nx_create_part", path="other.prt")
        self.assertNotEqual(other["task_id"], key)

    async def test_model_preserves_sketch_and_shape_validation(self):
        app = rt.create(self.root, model=True)
        draft = await self.call(app, "nx_create_sketch")
        with self.assertRaisesRegex(ValueError, "XY object"):
            await self.call(app, "nx_sketch_line", sketch_id=draft["sketch_id"],
                            start='{"x":1,"y":2}', end={"x":2,"y":2})
        with self.assertRaisesRegex(ValueError, "boolean"):
            await self.call(app, "nx_box", l=1, w=1, h=1, center="true")
        with self.assertRaisesRegex(ValueError, "integer"):
            other = rt.create(self.root, live=True, inspect=True)
            other.binding = (other, "test", "55")
            await self.call(other, "nx_edges", limit="10")

    async def test_offline_stdio(self):
        config = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-B", rt.__file__, "--root", str(self.root)],
            env={"HOME": str(self.home), "USERPROFILE": str(self.home)},
            cwd=self.home,
        )
        async with stdio_client(config) as streams, ClientSession(*streams) as client:
            await client.initialize()
            base = {"nx_status", "nx_toolbox", "nx_background_status", "nx_background_result"}
            self.assertEqual({t.name for t in (await client.list_tools()).tools}, base)
            data = (await client.call_tool("nx_toolbox", {})).structuredContent
            self.assertEqual(data["visible"], sorted(base))
            self.assertEqual(set(data["hidden"]), rt.NAMES - base)
            self.assertEqual(data["state"], "offline")
            self.assertIsNone(data["work_part"])
            self.assertFalse((await client.call_tool("nx_status", {})).structuredContent["connected"])
            self.assertTrue((await client.call_tool(rt.SUBMIT, {})).isError)
            self.assertTrue((await client.call_tool(rt.CANCEL, {})).isError)

    async def test_discovery_and_listener(self):
        app = rt.create(self.root, background=True, gui=True)
        catalog = {t.name: t.inputSchema for t in await app.list_tools()}
        self.assertEqual(catalog.keys(), rt.NAMES)
        self.assertEqual(catalog[rt.CANCEL]["properties"], {})
        dims = catalog[rt.SUBMIT]["properties"]
        self.assertEqual({k: v["default"] for k, v in dims.items()},
                         dict(length=40, width=30, height=20))
        self.query.side_effect = None
        self.query.return_value = {"result": {"connected": True, "work_part": False}}
        self.assertTrue((await self.call(app, "nx_status"))["connected"])
        self.query.assert_called_once_with(rt.serve.state_path("default"), "nx_status",
                                           rt.serve.installation_id(self.root))
        self.query.return_value = {"result": {"work_part": True, "collections_present": {}}}
        report = await self.call(app, "nx_toolbox")
        self.assertEqual(report["visible"], sorted(rt.NAMES))
        self.assertIs(report["work_part"], True)
        self.assertFalse(report["execution_verified"])
        self.query.return_value = {"error": "unavailable"}
        self.assertEqual((await self.call(app, "nx_status"))["state"], "offline")
        self.pin.return_value = "b" * 64
        self.gui.return_value = False
        self.assertEqual(set((await self.call(app, "nx_toolbox"))["hidden"]),
                         {rt.OBSERVE, rt.CANCEL, rt.SUBMIT})
        with self.assertRaises(ValueError):
            await app.call_tool(rt.SUBMIT, {})

    async def test_no_new_powers_or_numeric_coercion(self):
        app = rt.create(self.root, background=True, gui=True)
        for name, args in ((rt.SUBMIT, {"params": {}}), (rt.SUBMIT, {"length": False}),
                           (rt.SUBMIT, {"height": "12"}), ("nx_background_inspect", {}),
                           (rt.CANCEL, {"dialog_token": "x"})):
            with self.assertRaises(ValueError):
                await app.call_tool(name, args)
        with self.assertRaisesRegex(Exception, "invalid block dimensions"):
            await app.call_tool(rt.SUBMIT, {"width": 10001})
        rt.serve.restrict(app, ["nx_toolbox", rt.CANCEL])
        self.assertEqual((await self.call(app, "nx_toolbox"))["visible"], ["nx_toolbox"])
        self.scan.assert_not_called()

    async def test_submit_and_receipt(self):
        fake = self.root / "NXBIN" / "run_journal.exe"
        fake.parent.mkdir()
        fake.write_bytes(b"not executable")
        app = rt.create(self.root, background=True)
        with (patch.object(rt.bg, "runner", return_value=fake),
              patch.object(rt.bg, "runner_binding", return_value="a" * 64),
              patch.object(rt.bg.sys, "platform", "win32"),
              patch.object(rt.bg.subprocess, "CREATE_NO_WINDOW", 0, create=True),
              patch.object(rt.bg.subprocess, "Popen") as spawn):
            submitted = await self.call(app, rt.SUBMIT)
            spawn.assert_called_once()
        key = submitted["task_id"]
        job = rt.bg.folder(key)
        self.assertEqual(submitted["status"], "queued")
        self.assertEqual(json.loads((job / "request.json").read_bytes()), dict(l=40, w=30, h=20))
        self.assertEqual((await self.call(app, "nx_background_status", task_id=key))["status"], "queued")
        result = await self.call(app, "nx_background_result", task_id=key)
        self.assertIsNone(result["result"])
        request = json.loads((job / "request.json").read_bytes())
        (job / "block.prt").write_bytes(b"sample")
        (job / "saved.json").write_text(json.dumps(dict(request=request)))
        rt.bg.write(job, "completed", shape="box", dimensions_mm=request,
                    artifact_sha256=rt.bg.artifact(job, "block.prt"))
        done = await self.call(app, "nx_background_result", task_id=key)
        self.assertEqual(done["result"]["artifact_integrity"], "matched")
        self.assertFalse(done["reopened_verified"])
        (job / "block.prt").write_bytes(b"changed")
        with self.assertRaisesRegex(Exception, "artifact changed"):
            await app.call_tool("nx_background_result", {"task_id": key})

    async def test_dialog_session_and_one_shot(self):
        app = rt.create(self.root, gui=True)
        ctx = SimpleNamespace(session=object())
        self.enterContext(patch.object(app, "get_context", return_value=ctx))
        candidate = (22, 8, 1234, 12, 11, 10)
        self.scan.return_value = ([(22, 8, 1234, True)], candidate)
        observed = await self.call(app, rt.OBSERVE)
        self.assertTrue(observed["cancel_ready"])
        self.assertNotIn("dialog_token", observed)
        ctx.session = object()
        with self.assertRaisesRegex(Exception, "same|this session"):
            await app.call_tool(rt.CANCEL, {})
        self.confirm.assert_not_called()
        await self.call(app, rt.OBSERVE)
        self.assertEqual((await self.call(app, rt.CANCEL))["state"], "declined")
        with self.assertRaisesRegex(Exception, "this session"):
            await app.call_tool(rt.CANCEL, {})
        self.confirm.assert_called_once()
        await self.call(app, rt.OBSERVE)
        self.scan.return_value = ([], None)
        with self.assertRaisesRegex(Exception, "dialog changed"):
            await app.call_tool(rt.CANCEL, {})
        self.confirm.assert_called_once()

    async def test_dialog_expiry_and_failed_observation(self):
        app = rt.create(self.root, gui=True)
        context = SimpleNamespace(session=object())
        self.enterContext(patch.object(app, "get_context", return_value=context))
        self.scan.return_value = ([(22, 8, 1234, True)], (22, 8, 1234, 12, 11, 10))
        clock = SimpleNamespace(monotonic=lambda: 10)
        with patch.object(rt.windows, "time", clock):
            await self.call(app, rt.OBSERVE)
            clock.monotonic = lambda: 41
            with self.assertRaisesRegex(Exception, "foreground"):
                await app.call_tool(rt.CANCEL, {})
        await self.call(app, rt.OBSERVE)
        self.scan.side_effect = RuntimeError("scan failed")
        with self.assertRaisesRegex(Exception, "scan failed"):
            await app.call_tool(rt.OBSERVE, {})
        with self.assertRaisesRegex(Exception, "this session"):
            await app.call_tool(rt.CANCEL, {})
        self.confirm.assert_not_called()


    def live_app(self, **opts):
        app = rt.create(self.root, live=True, **opts)
        self.context = SimpleNamespace(session=object())
        self.enterContext(patch.object(app, "get_context", return_value=self.context))
        self.endpoint = self.enterContext(patch.object(rt.channel, "pin", return_value="e" * 64))
        self.work = "43"
        self.methods = []

        def read(path, method, expected, *, pinned):
            self.assertEqual(path, rt.channel.state_path("default"))
            self.assertEqual(expected, app.expected)
            if pinned != self.endpoint.return_value:
                raise ValueError("listener changed")
            self.methods.append(method)
            if method == "nx_status":
                data = dict(connected=True, work_part=self.work is not None, work_id=self.work)
            elif method == "nx_toolbox":
                data = dict(work_part=self.work is not None, collections_present={rt.LIST: True})
            elif method == rt.LIST:
                row = dict(id="77", kind="body", name="block", part_id=self.work)
                data = dict(status="success", objects=[row], message="")
            elif method == "nx_measure":
                row = dict(id="77", volume_mm3=24, area_mm2=52, bounds_mm=[-1, 0, 1, 1, 3, 5],
                           edge_count=12, face_count=6)
                data = dict(part_id=self.work, bodies=[row], snapshot="a" * 64)
            elif method == rt.RELEASE:
                data = dict(release_requested=True, model_modified=False)
                self.endpoint.side_effect = FileNotFoundError
            else:
                self.fail(method)
            return dict(result=data)

        self.read = read
        self.transport = self.enterContext(patch.object(rt.channel, "query", side_effect=read))
        return app

    async def display_app(self, only=None):
        import task_journal as tasks

        app = self.live_app(inspect=True, edit=True, model=True)
        if only:
            rt.serve.restrict(app, only)
        app.tracker.part = "display.prt"
        app.tracker.binding = tasks.file_binding(dict(op="save", path="display.prt"))
        app.tracker.work_id = [77, "43"]
        self.pid, self.face, self.stamp = 77, "89", "c" * 64
        self.z = 2

        def current(path, method, expected, *, pinned):
            if method == "nx_list_features":
                obj = dict(id="132", kind="feature", name="Stock", feature_type="CYLINDER", part_id="43")
                return dict(result=dict(status="success", objects=[obj], message=""))
            if method == "nx_dimensions:132":
                return dict(result=dict(feature="132", values=dict(d=10.0,h=10.0),
                                        snapshot=self.stamp, body_id="77", expressions=dict(d="p3",h="p4")))
            if method == "nx_list_planes":
                plane = dict(tag="51", normal=[0,0,1], origin=[0,0,self.z])
                return dict(result=dict(planes=[plane], partial=False))
            if method == "nx_list_faces:77":
                row = dict(index=0, tag=self.face, type="Planar", color=42, edges=4)
                return dict(result=dict(body_id="77", snapshot="a"*64, partial=False, faces=[row]))
            if method == "nx_list_attributes":
                return dict(result=dict(snapshot=self.stamp, attributes=[], partial=False))
            data = self.read(path, method, expected, pinned=pinned)
            if method == "nx_status":
                data["result"]["work_pid"] = self.pid
            return data

        self.transport.side_effect = current
        await app.list_tools()
        return app

    async def test_parameter_menu_dependencies(self):
        for selection, visible in [
            (["nx_params", "nx_set_param"], set()),
            (["nx_list_features", "nx_set_param"], {"nx_list_features"}),
            (["nx_list_features", "nx_params"], {"nx_list_features", "nx_params"}),
        ]:
            app = await self.display_app(selection)
            self.assertEqual({t.name for t in await app.list_tools()}, visible)
        basic = self.live_app(inspect=True)
        self.assertFalse({"nx_params", "nx_set_param"} & {t.name for t in await basic.list_tools()})

    async def test_dimension_edits_use_fresh_feature_and_verified_work(self):
        import task_journal as tasks

        app = await self.display_app(["nx_list_features", "nx_params", "nx_set_param"])
        async def listing():
            row, = (await self.call(app, "nx_list_features"))["objects"]
            self.assertEqual(row["feature_type"], "CYLINDER")
            self.assertNotEqual(row["id"], "132")
            return row["id"]
        async def update(key):
            return await self.call(app, "nx_set_param", feature=key, values={"d":12})
        old = await listing()
        with self.assertRaises(Exception):
            await update(old)
        values = await self.call(app, "nx_params", feature=old)
        self.assertEqual(values["values"], {"d":10,"h":10})
        self.assertEqual(values["feature"], old)
        current = await listing()
        for bad in (old, "132", current):
            with self.assertRaises(Exception):
                await update(bad)
        await self.call(app, "nx_params", feature=current)
        self.stamp = "d"*64
        with self.assertRaises(Exception):
            await update(current)
        self.assertFalse(tasks.ticket().exists())
        await self.call(app, "nx_params", feature=current)
        self.pid = 88
        with self.assertRaisesRegex(Exception, "bound work part"):
            await update(current)
        self.pid = 77
        current = await listing()
        await self.call(app, "nx_params", feature=current)
        self.assertFalse(tasks.ticket().exists())
        await update(current)
        ticket = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(ticket["bound_work"]["id"], [77,"43"])
        self.assertEqual(ticket["job"], dict(op="workshop", kind="dimensions",
                         params=dict(target="132", values=dict(d=12)), snapshot="d"*64))
        self.assertFalse(app.feature_refs)
        self.assertFalse(app.dimension_state)

    async def test_trim_plane_selection_expires_and_revalidates(self):
        import task_journal as tasks

        app = await self.display_app()
        async def plane():
            return (await self.call(app, "nx_list_planes"))["planes"][0]["tag"]
        async def trim(key):
            return await self.call(app, "nx_trim", body_tag=body, tool_tag=key)
        with self.assertRaisesRegex(Exception, "list a solid"):
            await plane()
        body = (await self.call(app, rt.LIST))["objects"][0]["tag"]
        old, current = await plane(), await plane()
        self.assertTrue(2**51 <= current < 2**53)
        for bad in (51, old, body, str(current)):
            with self.assertRaises(Exception):
                await trim(bad)
        self.z = 3
        with self.assertRaisesRegex(Exception, "plane changed"):
            await trim(current)
        self.assertFalse(tasks.ticket().exists())
        await trim(await plane())
        p = json.loads(tasks.ticket().read_bytes())["job"]["params"]
        self.assertEqual(p["plane"], dict(origin=[0,0,3], normal=[0,0,1]))
        self.assertEqual((p["target"], p["tool"], p["keep"]), ("77","51","back"))
        self.assertFalse(app.plane_refs)

    async def test_direct_tools_require_dependencies_and_reject_last_body(self):
        import task_journal as tasks

        app = await self.display_app([rt.LIST, "nx_delete_body", "nx_move_face", "nx_trim",
                                      "nx_delete_face", "nx_datum_plane"])
        self.assertEqual({t.name for t in await app.list_tools()},
                         {rt.LIST, "nx_delete_body", "nx_datum_plane"})
        body = (await self.call(app, rt.LIST))["objects"][0]["tag"]
        with self.assertRaisesRegex(Exception, "last solid"):
            await self.call(app, "nx_delete_body", body_tags=[body])
        self.assertFalse(tasks.ticket().exists())
        await self.call(app, "nx_datum_plane")
        job = json.loads(tasks.ticket().read_bytes())["job"]
        self.assertEqual(job["params"], dict(origin=[0,0,0], normal=[0,0,1]))

    async def test_move_face_through_runtime(self):
        import task_journal as tasks

        app = await self.display_app()
        ref = (await self.call(app, rt.LIST))["objects"][0]["id"]
        key = (await self.call(app, "nx_list_faces", body_id=ref))["faces"][0]["tag"]
        await self.call(app, "nx_move_face", face_tags=[key], from_point=[0,0,0], to_point=[1,0,0])
        job = json.loads(tasks.ticket().read_bytes())["job"]
        self.assertEqual(job["kind"], "move")
        self.assertEqual(job["params"], dict(target="77", faces=["89"], start=[0,0,0], end=[1,0,0]))

    async def test_shell_rechecks_face_selection(self):
        import task_journal as tasks

        app = await self.display_app()
        async def submit(ref):
            return await self.call(app, "nx_shell", body_id=ref, remove_face_index=0, thickness=1)

        ref = (await self.call(app, rt.LIST))["objects"][0]["id"]
        with self.assertRaises(Exception):
            await submit(ref)
        await self.call(app, "nx_list_faces", body_id=ref)
        self.face = "90"
        with self.assertRaisesRegex(Exception, "faces changed"):
            await submit(ref)
        self.assertFalse(tasks.ticket().exists())
        ref = (await self.call(app, rt.LIST))["objects"][0]["id"]
        await self.call(app, "nx_list_faces", body_id=ref)
        result = await submit(ref)
        self.assertEqual(result["state"], "pending_manual_review")
        ticket = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(ticket["job"]["kind"], "shell")
        self.assertEqual(ticket["job"]["params"], dict(target="77", index=0, thickness=1))
        self.assertFalse(app.face_refs)

    async def test_face_colors_bind_latest_list(self):
        import task_journal as tasks

        app = await self.display_app()
        async def face():
            ref = (await self.call(app, rt.LIST))["objects"][0]["id"]
            return (await self.call(app, "nx_list_faces", body_id=ref))["faces"][0]["tag"]
        async def paint(key):
            return await self.call(app, "nx_set_face_color", color=55, face_tags=[key])
        stale, current = await face(), await face()
        self.assertTrue(2**32 < current < 2**53)
        for wrong in (stale, 89, str(current)):
            with self.assertRaises(Exception):
                await paint(wrong)
        self.face = "90"
        with self.assertRaisesRegex(Exception, "faces changed"):
            await paint(current)
        self.assertFalse(tasks.ticket().exists())
        await paint(await face())
        job = json.loads(tasks.ticket().read_bytes())["job"]
        self.assertEqual(job["params"], dict(target="77", faces=["90"], color=55))
        self.assertFalse(app.face_refs)

    async def test_view_does_not_require_body_list(self):
        import task_journal as tasks

        app = await self.display_app(["nx_view", "nx_set_face_color", "nx_set_attribute"])
        self.assertEqual({t.name for t in await app.list_tools()}, {"nx_view"})
        self.pid = 10
        with self.assertRaisesRegex(Exception, "bound work part"):
            await self.call(app, "nx_view")
        self.pid = 77
        await self.call(app, "nx_view", orient="top")
        job = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(job["job"]["params"], {"orient": "top"})
        self.assertEqual(job["bound_work"]["id"], [77,"43"])

    async def test_list_attributes_before_edit(self):
        import task_journal as tasks

        app = await self.display_app(["nx_set_attribute", "nx_list_attributes"])
        async def change():
            return await app.call_tool("nx_set_attribute", {"name": "Material", "value": "Steel 42"})
        with self.assertRaisesRegex(Exception, "list part attributes"):
            await change()
        await self.call(app, "nx_list_attributes")
        self.stamp = "d" * 64
        with self.assertRaisesRegex(Exception, "attributes changed"):
            await change()
        self.assertFalse(tasks.ticket().exists())
        await self.call(app, "nx_list_attributes")
        await change()
        job = json.loads(tasks.ticket().read_bytes())["job"]
        self.assertEqual(job["snapshot"], self.stamp)
        self.assertEqual(job["params"], {"name":"Material", "value":"Steel 42"})
        self.assertIsNone(app.attribute_snapshot)

    async def test_auto_color_requires_exactly_one_solid(self):
        import task_journal as tasks

        app = await self.display_app()
        await self.call(app, rt.LIST)
        app.references["another"] = "88"
        with self.assertRaisesRegex(Exception, "one explicit body"):
            await self.call(app, "nx_set_color", color=7)
        await self.call(app, rt.LIST)
        await self.call(app, "nx_set_color", color=7)
        job = json.loads(tasks.ticket().read_bytes())["job"]
        self.assertEqual(job["params"], {"color":7, "target":"77"})

    async def test_copy_through_bound_runtime(self):
        import task_journal as tasks

        app = self.live_app(inspect=True, model=True, edit=True)
        app.tracker.part = "copy.prt"
        app.tracker.binding = tasks.file_binding(dict(op="save", path="copy.prt"))
        app.tracker.work_id = [77, "43"]

        def current(path, method, expected, *, pinned):
            data = self.read(path, method, expected, pinned=pinned)
            if method == "nx_status":
                data["result"]["work_pid"] = 77
            return data

        self.transport.side_effect = current
        self.assertIn("nx_linear_pattern", {t.name for t in await app.list_tools()})
        ref = (await self.call(app, rt.LIST))["objects"][0]["id"]
        with self.assertRaises(ValueError):
            await self.call(app, "nx_linear_pattern", body_id=ref, count="3", direction="X", spacing=8)
        with self.assertRaises(Exception):
            await self.call(app, "nx_mirror", body_id="77", plane="XY")
        self.assertFalse(tasks.ticket().exists())
        ticket = await self.call(app, "nx_linear_pattern", body_id=ref, count=3, direction="X", spacing=8)
        self.assertEqual(ticket["task_id"], app.pending)
        job = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(job["job"]["kind"], "linear")
        self.assertEqual(job["job"]["snapshot"], "a" * 64)
        self.assertEqual(job["job"]["params"]["target"], "77")
        self.assertEqual(job["bound_work"]["id"], [77, "43"])
        self.assertFalse(app.references)

    async def test_multi_opt_in_and_stale_tags(self):
        self.assertFalse(self.live_app(inspect=True).multi)
        writes = self.live_app(inspect=True, model=True, edit=True)
        self.assertEqual(writes.multi, {"nx_boolean", "nx_unite"})
        app = self.live_app(inspect=True, queries=True)
        self.assertEqual(app.multi, {"nx_min_distance", "nx_interference"})
        await app.list_tools()
        old = (await self.call(app, rt.LIST))["objects"][0]["tag"]
        new = (await self.call(app, rt.LIST))["objects"][0]["tag"]
        self.assertTrue(2**32 < new < 2**53)
        self.assertNotIn(old, app.numeric_refs)
        with self.assertRaisesRegex(Exception, "temporary integer"):
            await self.call(app, "nx_min_distance", tag1=old, tag2=new)
        self.assertFalse(any(m.startswith("query:") for m in self.methods))

    async def test_fillet_requires_latest_visible_edge(self):
        await self._check_edge_finish(False)

    async def test_chamfer_without_fillet_requires_latest_visible_edge(self):
        await self._check_edge_finish(True)

    async def _check_edge_finish(self, chamfer):
        import task_journal as tasks

        with self.assertRaises(ValueError):
            rt.create(self.root, live=True, inspect=True, edit=True)
        app = self.live_app(inspect=True, model=True, edit=True)
        app.tracker.part = "fixture.prt"
        app.tracker.binding = tasks.file_binding(dict(op="save", path="fixture.prt"))
        app.tracker.work_id = [77, "43"]
        snapshot, pid, edge = "a" * 64, 77, "9"

        def current(path, method, expected, *, pinned):
            if method.startswith("query:"):
                match = dict(index=0, tag=edge, length_mm=5)
                return dict(result=dict(matches=[match], snapshot=snapshot, partial=False))
            if method == "nx_list_edges:77":
                return dict(result=dict(body_id="77", edges=[dict(index=0, tag=edge, vertices_mm=[])],
                                        snapshot=snapshot, partial=False))
            data = self.read(path, method, expected, pinned=pinned)
            if method == "nx_status":
                data["result"]["work_pid"] = pid
            elif method == "nx_measure":
                data["result"]["snapshot"] = snapshot
            return data
        self.transport.side_effect = current
        await app.list_tools()

        async def select():
            return (await self.call(app, rt.LIST))["objects"][0]["id"]

        async def choose(ref):
            return (await self.call(app, "nx_edges", body=ref))["edges"][0]["tag"]

        if chamfer:
            app.selected = app.names - {"nx_fillet"}

        async def fillet(key):
            if chamfer:
                return await self.call(app, "nx_legacy_chamfer", edges=[key], offset=1)
            return await self.call(app, "nx_fillet", edges=[key], r=1)

        ref = await select()
        old = await choose(ref)
        key = await choose(ref)
        self.assertNotEqual(old, key)
        self.assertNotEqual(key, edge)
        for stale in (old, edge):
            with self.assertRaises(Exception):
                await fillet(stale)
            self.assertFalse(tasks.ticket().exists())
        ref = await select()
        key = await choose(ref)
        edge = "10"
        with self.assertRaises(Exception):
            await fillet(key)
        self.assertFalse(tasks.ticket().exists())
        ref = await select()
        snapshot = "b" * 64
        with self.assertRaisesRegex(Exception, "geometry changed"):
            await choose(ref)
        result = await fillet(await choose(await select()))
        self.assertEqual(result["state"], "pending_manual_review")
        data = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(data["job"]["kind"], "chamfer" if chamfer else "blend")
        self.assertEqual(data["job"]["params"], dict(target="77", indices=[0], size=1))
        self.assertFalse(app.fillet_refs)

    async def test_edit_binding_and_invalidation(self):
        import task_journal as tasks

        with self.assertRaises(ValueError):
            rt.create(self.root, live=True, inspect=True, edit=True)
        app = self.live_app(inspect=True, model=True, edit=True)
        app.tracker.part = "fixture.prt"
        app.tracker.binding = tasks.file_binding(dict(op="save", path="fixture.prt"))
        app.tracker.work_id = [77, "43"]
        snapshot, pid, edge = "a" * 64, 77, "9"

        def current(path, method, expected, *, pinned):
            if method == "nx_list_edges:77":
                return dict(result=dict(body_id="77", edges=[dict(index=0, tag=edge, vertices_mm=[])],
                                        snapshot=snapshot, partial=False))
            data = self.read(path, method, expected, pinned=pinned)
            if method == "nx_status":
                data["result"]["work_pid"] = pid
            elif method == "nx_measure":
                data["result"]["snapshot"] = snapshot
            return data
        self.transport.side_effect = current
        await app.list_tools()

        async def select():
            return (await self.call(app, rt.LIST))["objects"][0]["id"]

        async def drill(ref):
            return await self.call(app, "nx_hole", body_id=ref, center=dict(x=0,y=1),
                                   diameter=0.5, depth=5)

        ref = await select()
        pid = 88
        with self.assertRaisesRegex(Exception, "bound work part"):
            await drill(ref)
        pid = 77
        ref = await select()
        snapshot = "b" * 64
        with self.assertRaisesRegex(Exception, "geometry changed"):
            await drill(ref)
        ref = await select()
        args = dict(body_id=ref, offset=0.1, edge_indices=[0])
        with self.assertRaisesRegex(Exception, "listed edges"):
            await self.call(app, "nx_chamfer", **args)
        await self.call(app, "nx_list_edges", body_id=ref)
        edge = "10"
        with self.assertRaisesRegex(Exception, "edges changed"):
            await self.call(app, "nx_chamfer", **args)
        self.assertFalse(tasks.ticket().exists())
        result = await drill(await select())
        self.assertFalse(app.references)
        self.assertEqual(result["state"], "pending_manual_review")
        data = json.loads(tasks.ticket().read_bytes())
        self.assertEqual(data["bound_work"]["id"], [77, "43"])
        self.assertEqual(data["job"]["snapshot"], snapshot)
        self.assertEqual(data["job"]["params"]["target"], "77")
        self.assertTrue((await self.call(app, rt.RELEASE))["release_requested"])

    async def test_live_menu_and_release(self):
        app = self.live_app()
        self.endpoint.side_effect = FileNotFoundError
        self.assertFalse({t.name for t in await app.list_tools()} & rt.LIVE)
        self.assertFalse((await self.call(app, "nx_status"))["connected"])
        self.endpoint.side_effect = None
        self.work = None
        self.assertEqual({t.name for t in await app.list_tools()} & rt.LIVE, {rt.RELEASE})
        with self.assertRaises(ValueError):
            await self.call(app, rt.LIST)
        self.work = "51"
        with self.assertRaisesRegex(Exception, "work part changed"):
            await self.call(app, rt.RELEASE)
        self.assertNotIn(rt.RELEASE, self.methods)
        menu = await self.call(app, "nx_toolbox")
        self.assertTrue(rt.LIVE.issubset(menu["visible"]))
        self.assertEqual(menu["api_checks"], {rt.LIST: True})
        result = await self.call(app, rt.RELEASE)
        self.assertTrue(result["release_requested"])
        self.assertFalse(result["model_modified"])
        with self.assertRaises(ValueError):
            await self.call(app, rt.RELEASE)
        self.assertFalse({t.name for t in await app.list_tools()} & rt.LIVE)
        self.assertEqual(self.methods.count(rt.RELEASE), 1)

    async def test_live_schema_and_measurement(self):
        app = self.live_app()
        tools = {t.name: t.inputSchema for t in await app.list_tools()}
        self.assertEqual(tools[rt.LIST]["properties"], {})
        self.assertEqual(tools[rt.RELEASE]["properties"], {})
        self.assertEqual(tools[rt.CHECK]["required"], ["body_id"])
        self.assertEqual(tools[rt.CHECK]["properties"]["tolerance"]["default"], 0.001)
        ref = (await self.call(app, rt.LIST))["objects"][0]["id"]
        self.assertNotEqual(ref, "77")
        for args in (dict(body_id="77"), dict(body_id=ref, tolerance=True),
                     dict(body_id=ref, expected_volume="24"), dict(body_id=ref, tolerance=-1),
                     dict(body_id=ref, expected_volume=float("nan")), dict(body_id=ref, tag="77")):
            with self.assertRaises(Exception):
                await self.call(app, rt.CHECK, **args)
        self.assertNotIn("nx_measure", self.methods)
        for volume, matches in ((None, None), (24, True), (0, False), (24.002, False)):
            report = await self.call(app, rt.CHECK, body_id=ref, expected_volume=volume)
            self.assertIs(report["volume_matches"], matches)
            self.assertEqual(report["volume_mm3"], 24)
            self.assertEqual(report["size_mm"], [2, 3, 4])
            self.assertEqual(report["bbox_mm"], [-1, 0, 1, 1, 3, 5])
        self.assertTrue((await self.call(app, rt.CHECK, body_id=ref,
                                         expected_volume=25, tolerance=1))["volume_matches"])

    async def test_no_body_reuse_after_switch_or_restart(self):
        app = self.live_app()
        await app.list_tools()
        ref = (await self.call(app, rt.LIST))["objects"][0]["id"]
        self.work = "44"
        with self.assertRaisesRegex(Exception, "work part changed"):
            await self.call(app, rt.CHECK, body_id=ref)
        await app.list_tools()
        new = (await self.call(app, rt.LIST))["objects"][0]["id"]
        with self.assertRaisesRegex(Exception, "reference"):
            await self.call(app, rt.CHECK, body_id=ref)
        self.endpoint.return_value = "b" * 64
        with self.assertRaisesRegex(Exception, "listener changed"):
            await self.call(app, rt.CHECK, body_id=new)
        await app.list_tools()
        with self.assertRaisesRegex(Exception, "reference"):
            await self.call(app, rt.CHECK, body_id=new)
        self.context.session = object()
        with self.assertRaisesRegex(Exception, "this session"):
            await self.call(app, rt.RELEASE)
        self.assertNotIn("nx_measure", self.methods)
        self.assertNotIn(rt.RELEASE, self.methods)

    async def test_work_part_change_during_measurement(self):
        app = self.live_app()
        await app.list_tools()
        ref = (await self.call(app, rt.LIST))["objects"][0]["id"]

        def switched(path, method, expected, *, pinned):
            reply = self.read(path, method, expected, pinned=pinned)
            if method == "nx_measure":
                self.work = "99"
            return reply

        self.transport.side_effect = switched
        with self.assertRaisesRegex(Exception, "work part changed"):
            await self.call(app, rt.CHECK, body_id=ref)
        self.assertFalse(app.references)

    async def test_live_restriction_and_inconsistent_status(self):
        app = self.live_app()
        self.work = ""
        self.assertFalse({t.name for t in await app.list_tools()} & rt.LIVE)
        self.work = "43"
        rt.serve.restrict(app, [rt.CHECK, "nx_toolbox"])
        self.assertEqual([t.name for t in await app.list_tools()], ["nx_toolbox"])
        self.assertEqual((await self.call(app, "nx_toolbox"))["visible"], ["nx_toolbox"])
        with self.assertRaises(ValueError):
            await self.call(app, rt.CHECK, body_id="77")
        self.assertNotIn("nx_measure", self.methods)
