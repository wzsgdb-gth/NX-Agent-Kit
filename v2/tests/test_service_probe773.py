# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
import asyncio
import json
import sys
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import AsyncMock, patch

import service_probe773 as probe


def profile(*roles):
    servers = {}
    for role in roles:
        args = [str(probe.HERE / "serve.py"), role]
        if role in probe.ROOTED:
            args.extend(["--root", str(probe.HERE)])
        if role == "api":
            args.extend(["--db", str(probe.HERE / "index.sqlite")])
        if role == "drawing":
            args = ["-I", "-B", str(probe.HERE / "drawing_mcp771.py")]
        servers["nxak2_" + role] = {"command": sys.executable, "args": args}
    return {"mcpServers": servers}


def client(role, **reply):
    items = [Obj(name=name, inputSchema={}) for name in probe._expected(role)]
    return Obj(list_tools=AsyncMock(return_value=Obj(tools=items, nextCursor=None)),
               call_tool=AsyncMock(return_value=Obj(isError=False, structuredContent=reply)))


def modern_client(role):
    c = client(role)
    c.call_tool.return_value.content = [Obj(text="contract")]
    schemas = {
        "nx_background_submit": dict(shape="string", params="object", engine="string",
                                     drawing_json="string", plan_digest="string", program_digest="string"),
        "nxak_check_model": dict(shape="string", params="object"),
        "nxak_plan_program": dict(source="string"),
        "nxak_check_surface": dict(params="object"),
        "nxak_operation_info": dict(operation="string"),
        "nxak_journal_review": dict(language="string", source="string"),
        "nx_background_inspect": dict(drawing_json="string", plan_digest="string", survey="boolean"),
        "nxak_compound_review": dict(params="object", expected_pid="integer"),
        "nxak_compound_submit": dict(digest="string", task_id="string", pid="integer"),
        "nxak_compound_status": dict(task_id="string"),
        "nxak_drawing_prepare": dict(digest="string", expected_pid="integer"),
        "nxak_drawing_submit": dict(digest="string", task_id="string", pid="integer"),
        "nxak_drawing_review": dict(document_json="string", suggest_repair="boolean",
                                    batch_repair="boolean", outline_crops="object", image_base64="string"),
    }
    for tool in c.list_tools.return_value.tools:
        fields = schemas.get(tool.name, {})
        tool.inputSchema = {"type": "object", "properties": {
            key: {"anyOf": [{"type": kind}, {"type": "null"}]} if kind == "object" else {"type": kind}
            for key, kind in fields.items()
        }}
        if tool.name == "nxak_compound_review":
            tool.inputSchema["required"] = ["params"]
        if "shape" in fields:
            from typing import get_args
            import background
            tool.inputSchema["properties"]["shape"]["enum"] = list(get_args(background.Shape))
    return c


class Probe(unittest.IsolatedAsyncioTestCase):
    async def test_wrong_job_directory_is_not_executed(self):
        cfg = profile("background")
        cfg["mcpServers"]["nxak2_background"]["args"].extend(["--jobs-home", str(probe.HERE)])
        with patch.object(probe, "_session") as session, self.assertRaises(ValueError):
            await probe.probe(cfg)
        session.assert_not_called()

    async def test_optional_packs_only_list_never_execute(self):
        self.assertEqual(set(probe.PACK_MENUS), {r for rs in probe.PACKS.values() for r in rs})
        for role in probe.PACK_MENUS:
            c = client(role)
            result = await probe._check(c, role, [], False)
            self.assertEqual(result["check"], "menu_only")
            c.call_tool.assert_not_called()

    async def test_reject_entire_config_before_any_start(self):
        for change in (dict(command="other"), dict(args=["-c", "pass"]), dict(env={}),
                       dict(args=[str(probe.HERE / "serve.py"), "api"]),
                       dict(args=[str(probe.HERE / "serve.py"), "runtime", "--root",
                                  str(probe.HERE), "--jobs-home", str(probe.HERE)])):
            config = profile("guide", "runtime")
            config["mcpServers"]["nxak2_runtime"].update(change)
            with patch.object(probe, "_session") as session, self.assertRaises(ValueError):
                await probe.probe(config)
            session.assert_not_called()
        config = profile("drawing")
        config["mcpServers"]["nxak2_drawing"]["args"].extend(["--image", "secret"])
        with self.assertRaises(ValueError):
            await probe.probe(config)

    async def test_duplicate_and_timeout_redacted(self):
        async def run(role, args, live):
            if role == "drawing":
                raise asyncio.TimeoutError("secret")
            if role == "runtime":
                raise RuntimeError("private path")
            return dict(status="listed", names=["duplicate"], tools=1)
        with patch.object(probe, "_session", run):
            report = await probe.probe(profile("guide", "api", "runtime", "drawing"))
        self.assertFalse(report["ok"])
        self.assertEqual(report["duplicates"], {"duplicate": ["guide", "api"]})
        self.assertEqual(report["services"]["drawing"]["status"], "timeout")
        self.assertEqual(report["services"]["runtime"]["status"], "error")
        self.assertNotIn("secret", json.dumps(report))
        self.assertNotIn("private path", json.dumps(report))

    async def test_bridge_opt_in_only_and_offline_not_misclassified(self):
        c = client("runtime")
        c.call_tool.return_value = Obj(isError=True, content=[Obj(text="Live journal unavailable or rejected.")])
        self.assertEqual((await probe._check(c, "runtime", [], False))["check"], "bridge_not_checked")
        c.call_tool.assert_not_called()
        result = await probe._check(c, "runtime", [], True)
        self.assertEqual((result["status"], result["check"]), ("listed", "bridge_unavailable"))
        c.call_tool.assert_awaited_once_with("nx_status", {})
        c.call_tool.return_value = Obj(isError=True, content=[Obj(text="other error")])
        self.assertEqual((await probe._check(c, "runtime", [], True))["status"], "error")

    async def test_same_names_but_missing_or_wrong_inputs_block_before_calls(self):
        for role in ("background", "drawing"):
            c = modern_client(role)
            for tool in c.list_tools.return_value.tools:
                props = tool.inputSchema["properties"]
                for key in list(props):
                    with self.subTest(tool=tool.name, key=key):
                        original = props.pop(key)
                        for invalid in (None, {"type": "array"}, {"anyOf": None}):
                            if invalid is not None:
                                props[key] = invalid
                            result = await probe._check(c, role, [], False)
                            self.assertEqual((result["status"], result["check"]),
                                             ("error", tool.name + "_schema_mismatch"))
                        props[key] = original
            c.call_tool.assert_not_called()
            self.assertEqual((await probe._check(c, role, [], False))["status"], "listed")
            if role == "drawing":
                c.call_tool.assert_awaited_once_with("nxak_drawing_read", {})
            else:
                c.call_tool.assert_not_called()

    async def test_compound_review_pid_is_optional_and_integer_only(self):
        c = modern_client("drawing")
        schema = next(t.inputSchema for t in c.list_tools.return_value.tools
                      if t.name == "nxak_compound_review")
        pid = schema["properties"]["expected_pid"]
        for required in (["params", "expected_pid"], ["params", "other"], [], None):
            schema["required"] = required
            self.assertEqual((await probe._check(c, "drawing", [], False))["check"],
                             "nxak_compound_review_schema_mismatch")
        schema["required"] = ["params"]
        for kind in ("number", "boolean", "string", "object"):
            pid.clear()
            pid["anyOf"] = [{"type": "integer"}, {"type": kind}]
            self.assertEqual((await probe._check(c, "drawing", [], False))["check"],
                             "nxak_compound_review_schema_mismatch")
        c.call_tool.assert_not_called()
        pid["anyOf"] = [{"type": "integer"}, {"type": "null"}]
        self.assertEqual((await probe._check(c, "drawing", [], False))["status"], "listed")
        c.call_tool.assert_awaited_once_with("nxak_drawing_read", {})

    async def test_limited_menu_skips_only_absent_inspection(self):
        c = modern_client("background")
        page = c.list_tools.return_value
        selected = ("nx_background_submit", "nx_background_status", "nx_background_result")
        page.tools = [t for t in page.tools if t.name in selected]
        args = [x for tool in selected for x in ("--only", tool)]
        self.assertEqual((await probe._check(c, "background", [], False))["check"], "menu_mismatch")
        self.assertEqual((await probe._check(c, "background", args, False))["status"], "listed")
        submit = next(t for t in page.tools if t.name == "nx_background_submit")
        del submit.inputSchema["properties"]["plan_digest"]
        self.assertEqual((await probe._check(c, "background", args, False))["status"], "error")
        c.call_tool.assert_not_called()

    async def test_compact_doctor_handshake_checks_schema_without_calls(self):
        entry = profile("background")["mcpServers"]["nxak2_background"]
        c = modern_client("background")
        page = c.list_tools.return_value
        page.tools = [t for t in page.tools if t.name != "nx_background_preview_chamfer"]
        for tool in page.tools:
            entry["args"].extend(["--only", tool.name])
        c.initialize = AsyncMock()
        with patch("mcp.client.stdio.stdio_client") as transport, patch("mcp.ClientSession") as session:
            transport.return_value.__aenter__.return_value = (None, None)
            session.return_value.__aenter__.return_value = c
            self.assertEqual(await probe.doctor.handshake(entry, "background"), 6)
            for name, field in (("nx_background_inspect", "survey"), ("nx_background_submit", "drawing_json")):
                props = next(t for t in page.tools if t.name == name).inputSchema["properties"]
                original = props.pop(field)
                with self.assertRaisesRegex(ValueError, name + "_schema_mismatch"):
                    await probe.doctor.handshake(entry, "background")
                props[field] = original
            c.call_tool.assert_not_called()

    async def test_preflight_must_verify_volume_and_no_write(self):
        c = modern_client("preflight773")
        c.call_tool.return_value.structuredContent = dict(expected_mm3=1200, model_modified=False, submitted=False)
        self.assertEqual((await probe._check(c, "preflight773", [], False))["check"], "read_verified")
        c.call_tool.return_value.structuredContent["submitted"] = True
        self.assertEqual((await probe._check(c, "preflight773", [], False))["status"], "error")

    async def test_discovery_requires_shape_and_compound_menu(self):
        c = client("adapt")
        self.assertEqual((await probe._check(c, "adapt", [], False))["check"],
                         "dev_discover_nx_schema_mismatch")
        c.call_tool.assert_not_called()
        c = modern_client("drawing")
        page = c.list_tools.return_value
        page.tools = [t for t in page.tools if not t.name.startswith("nxak_compound_")]
        self.assertEqual((await probe._check(c, "drawing", [], False))["check"], "menu_mismatch")
        c.call_tool.assert_not_called()

    async def test_shape_binding_for_selected_runtime(self):
        c = modern_client("background")
        args = profile("background")["mcpServers"]["nxak2_background"]["args"]
        tool = next(t for t in c.list_tools.return_value.tools if t.name == "nx_background_submit")
        shape = tool.inputSchema["properties"]["shape"]
        with patch("runtime774.select", return_value=dict(supported_shapes=["box", "sphere"])):
            result = await probe._check(c, "background", args, False)
            self.assertEqual(result["check"], "nx_background_submit_shape_mismatch")
            shape["enum"] = ["sphere", "box"]
            result = await probe._check(c, "background", args, False)
            self.assertEqual(result["shapes"], ["box", "sphere"])
            self.assertEqual(result["status"], "listed")
        c.call_tool.assert_not_called()

    async def test_preflight_missing_new_shapes_and_malformed_enums(self):
        c = modern_client("preflight773")
        tool = next(t for t in c.list_tools.return_value.tools if t.name == "nxak_check_model")
        shape = tool.inputSchema["properties"]["shape"]
        for values in (None, ["box"], ["box", "box"], [{"bad": True}] * len(shape["enum"]),
                       [x for x in shape["enum"] if x != "surface_trim"]):
            shape["enum"] = values
            result = await probe._check(c, "preflight773", [], False)
            self.assertEqual(result["check"], "nxak_check_model_shape_mismatch")
        c.call_tool.assert_not_called()

    async def test_missing_guide_surface_or_planner_source(self):
        c = modern_client("guide")
        page = c.list_tools.return_value
        surface = next(t for t in page.tools if t.name == "nxak_check_surface")
        page.tools.remove(surface)
        self.assertEqual((await probe._check(c, "guide", [], False))["check"], "menu_mismatch")
        page.tools.append(surface)
        planner = next(t for t in page.tools if t.name == "nxak_plan_program")
        planner.inputSchema["properties"].pop("source")
        self.assertEqual((await probe._check(c, "guide", [], False))["check"], "nxak_plan_program_schema_mismatch")
        c.call_tool.assert_not_called()

    async def test_operation_info_probe(self):
        import operation_info776
        c = modern_client("guide")
        page = c.list_tools.return_value
        lookup = next(t for t in page.tools if t.name == "nxak_operation_info")
        page.tools.remove(lookup)
        self.assertEqual((await probe._check(c, "guide", [], False))["check"], "menu_mismatch")
        page.tools.append(lookup)
        field = lookup.inputSchema["properties"]["operation"]
        field["type"] = "object"
        self.assertEqual((await probe._check(c, "guide", [], False))["check"],
                         "nxak_operation_info_schema_mismatch")
        c.call_tool.assert_not_called()
        field["type"] = "string"
        answer = operation_info776.lookup("profile_hole")
        c.call_tool.return_value.structuredContent = answer
        self.assertEqual((await probe._check(c, "guide", [], False))["check"], "read_verified")
        c.call_tool.assert_awaited_once_with("nxak_operation_info", {"operation": "profile_hole"})
        for bad in (dict(required=["d"]), dict(submitted=True), dict(execution_verified=True),
                    dict(model_modified=True), dict(synthetic_example=False), dict(operation="hole")):
            c.call_tool.return_value.structuredContent = dict(answer, **bad)
            self.assertEqual((await probe._check(c, "guide", [], False))["check"], "unexpected_reply")

    async def test_discard_in_memory_draft(self):
        c = client("draft773")
        c.call_tool.side_effect = [
            Obj(isError=False, structuredContent=dict(sketch_id="draft", model_modified=False)),
            Obj(isError=False, structuredContent=dict(discarded=True)),
        ]
        result = await probe._check(c, "draft773", [], False)
        self.assertEqual(result["status"], "listed")
        c.call_tool.assert_awaited_with("nxak_draft_discard", {"sketch_id": "draft"})

    async def test_paginated_or_duplicated_lists_block_call(self):
        c = client("guide")
        page = c.list_tools.return_value
        page.nextCursor = "next"
        self.assertEqual((await probe._check(c, "guide", [], False))["status"], "error")
        page.nextCursor = None
        page.tools.append(page.tools[0])
        self.assertEqual((await probe._check(c, "guide", [], False))["status"], "error")
        c.call_tool.assert_not_called()
