# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Read-only MCP checks for newly generated 07.73 profiles, never imported client entries."""
import asyncio
import os
from pathlib import Path
import sys

import adapt
import doctor
from optional_mcp import schema_error

from nx_profile_candidate import PACKS, local_jobs, _prepare_jobs

HERE = Path(__file__).resolve().parent

PACK_MENUS = {
    "legacy_drawing773": {"nx_create_projected_view", "nx_create_dimension", "nx_create_diameter_dimension",
                          "nx_create_radius_dimension", "nx_create_roughness", "nx_create_title_block",
                          "nx_delete_annotation"},
    "legacy_motion773": {"nx_motion_setup", "nx_motion_link", "nx_motion_joint",
                         "nx_motion_driver", "nx_motion_solve"},
    "legacy_control773": {"nx_exec", "nx_gui_script", "nx_batch", "nx_script_execute",
                          "nx_undo", "nx_legacy_undo", "nxak_control_bind_preview"},
    "primitive": {"nx_box", "nx_sphere", "nx_cylinder", "nx_cone"},
    "edit": {"nx_boolean", "nx_unite", "nx_hole", "nx_chamfer", "nx_edge_blend"},
    "copy": {"nx_mirror", "nx_linear_pattern", "nx_circular_pattern"},
    "rotary": {"nx_shaft", "nx_tube", "nx_vpulley"},
    "surface": {"nx_list_faces", "nx_sheet_bodies", "nx_shell", "nx_loft", "nx_thicken"},
    "parameters": {"nx_params", "nx_expressions", "nx_set_param"},
    "geometry": {"nx_measure", "nx_check_body", "nx_list_edges"},
    "inspect": {"nx_toolbox", "nx_list_bodies", "nx_list_features", "nx_list_sketches",
                "nx_list_drawing_sheets", "nx_feature_health", "nx_capabilities"},
    "sketch": {"nx_create_sketch", "nx_extrude", "nx_revolve", "nx_sketch_solve", "nx_finish_sketch"},
}
ROOTED = {"adapt", "runtime", "api", "background"} | {r for roles in PACKS.values() for r in roles}
EXTENSIONS = {"guide", "draft773", "preflight773"}


def _commands(config):
    """Accept only the exact local interpreter/scripts and generated argument grammar."""
    if not isinstance(config, dict) or set(config) != {"mcpServers"}:
        raise ValueError("expected generated profile")
    servers = config["mcpServers"]
    if not isinstance(servers, dict) or not servers:
        raise ValueError("empty profile")
    result = {}
    roots = set()
    for name, entry in servers.items():
        if (not isinstance(name, str) or not name.startswith("nxak2_")
                or not isinstance(entry, dict) or set(entry) != {"command", "args"}
                or entry["command"] != sys.executable or not isinstance(entry["args"], list)
                or not all(isinstance(x, str) for x in entry["args"])):
            raise ValueError("invalid generated service")
        role = name.removeprefix("nxak2_")
        args = entry["args"].copy()
        if role == "drawing":
            if args != ["-I", "-B", str(HERE / "drawing_mcp771.py")]:
                raise ValueError("unexpected drawing service")
        else:
            if role not in ROOTED | EXTENSIONS or args[:2] != [str(HERE / "serve.py"), role]:
                raise ValueError("unexpected service")
            rest = args[2:]
            if role in ROOTED or (role == "guide" and rest[:1] == ["--root"]):
                if len(rest) < 2 or rest[0] != "--root" or not adapt._local_path(rest[1]):
                    raise ValueError("missing local installation")
                roots.add(rest[1])
                rest = rest[2:]
            if role == "background" and rest[:1] == ["--jobs-home"]:
                home = local_jobs()
                if home is None or rest[:2] != ["--jobs-home", str(home)]:
                    raise ValueError("unexpected job directory")
                _prepare_jobs(home, create=False)
                rest = rest[2:]
            if role == "api":
                if len(rest) < 2 or rest[0] != "--db" or not adapt._local_path(rest[1]):
                    raise ValueError("missing local index")
                rest = rest[2:]
            if len(rest) % 2 or any(flag != "--only" for flag in rest[::2]):
                raise ValueError("unexpected options")
            if any(not tool.isidentifier() for tool in rest[1::2]):
                raise ValueError("invalid tool selection")
        result[role] = args
    if len(roots) > 1:
        raise ValueError("mixed installations")
    return result


def _expected(role):
    if role in PACK_MENUS:
        return PACK_MENUS[role]
    if role in ("draft773", "preflight773"):
        from model_extensions773 import MENUS
        return set(MENUS[role])
    if role == "drawing":
        return set(doctor.MENUS[role]) | {"nxak_drawing_prepare", "nxak_compound_review", "nxak_compound_submit", "nxak_compound_status"}
    if role == "guide":
        return set(doctor.MENUS[role]) | {"nxak_check_surface"}
    if role == "api":
        return {"dev_environment", "dev_api_search", "dev_api_index", "dev_api_detail", "dev_api_related"}
    if role == "background":
        return {"nx_background_" + item for item in (
            "submit", "status", "result", "inspect", "compare_holes", "select", "preview_chamfer")}
    return set(doctor.MENUS[role])


async def _check(client, role, args, live):
    page = await client.list_tools()
    tools = {tool.name: tool.inputSchema for tool in page.tools}
    names = sorted(tools)
    result = dict(status="listed", tools=len(names), names=names, check="menu_only")
    wanted = [args[i + 1] for i, arg in enumerate(args) if arg == "--only"]
    if (page.nextCursor is not None or not names or len(names) != len(page.tools)
            or not set(doctor.MENUS.get(role, PACK_MENUS.get(role, ()))) <= tools.keys()
            or (wanted and sorted(wanted) != names) or (not wanted and not _expected(role) <= tools.keys())):
        return dict(result, status="error", check="menu_mismatch")
    error = schema_error(role, tools)
    if error:
        return dict(result, status="error", check=error)
    if role in ("background", "preflight773"):
        # Offline preflight knows every recipe, while submit can advertise
        # a narrower set for the selected installation. Neither is NX proof.
        from typing import get_args
        import background
        import runtime774
        expected = set(get_args(background.Shape))
        if role == "background" and "--root" in args:
            supported = runtime774.select(Path(args[args.index("--root") + 1]))["supported_shapes"]
            if "*" not in supported:
                if not set(supported) <= expected:
                    return dict(result, status="error", check="unsupported_runtime_shape")
                expected = set(supported)
        tool = "nx_background_submit" if role == "background" else "nxak_check_model"
        shape = tools[tool]["properties"]["shape"]
        values = shape.get("enum", [shape.get("const")])
        if (not expected or not isinstance(values, list) or len(values) != len(expected)
                or not all(type(value) is str for value in values) or set(values) != expected):
            return dict(result, status="error", check=tool + "_shape_mismatch")
        result["shapes"] = sorted(values)
    if role == "background":
        return dict(result, check="background_schema_verified")
    if role == "runtime" and not live:
        return dict(result, check="bridge_not_checked")
    calls = {
        "adapt": ("dev_discover_nx", {}),
        "draft773": ("nxak_draft_create", {}),
        "api": ("dev_environment", {}),
        "runtime": ("nx_status", {}),
        "drawing": ("nxak_drawing_read", {}),
        "guide": ("nxak_operation_info", {"operation": "profile_hole"}),
        "preflight773": ("nxak_check_model", {"shape": "box", "params": {"length": 20, "width": 12, "height": 5}}),
    }
    if role in PACK_MENUS:
        return result  # Never call a foreground tool during setup.
    tool, params = calls[role]
    result["called"] = tool
    reply = await client.call_tool(tool, params)
    if reply.isError:
        if role == "runtime" and any("Live journal unavailable or rejected" in getattr(c, "text", "")
                                     for c in reply.content):
            return dict(result, check="bridge_unavailable")
        return dict(result, status="error", check="read_failed")
    data = reply.structuredContent or {}
    if role == "adapt":
        valid = data.get("selection") == "unique"
    elif role == "api":
        valid = Path(data.get("installation", "")) == Path(args[3])
        result["index_exists"] = data.get("index_exists") is True
    elif role == "guide":
        valid = (isinstance(data, dict) and data.get("scope") == "compound_fields"
                 and data.get("operation") == "profile_hole"
                 and data.get("required") == ["origin", "axis", "diameter", "depth", "through"]
                 and data.get("synthetic_example") is True and data.get("execution_verified") is False
                 and data.get("submitted") is False and data.get("model_modified") is False)
    elif role == "runtime":
        valid = data.get("connected") is True
    elif role == "drawing":
        valid = bool(reply.content)
    elif role == "draft773":
        key = data.get("sketch_id")
        valid = isinstance(key, str) and bool(key) and data.get("model_modified") is False
        if valid:
            discarded = await client.call_tool("nxak_draft_discard", {"sketch_id": key})
            valid = not discarded.isError and (discarded.structuredContent or {}).get("discarded") is True
            result["cleanup"] = "nxak_draft_discard"
    else:
        valid = (data.get("expected_mm3") == 1200 and data.get("model_modified") is False
                 and data.get("submitted") is False)
    if not valid:
        return dict(result, status="error", check="unexpected_reply")
    return dict(result, check="bridge_connected" if role == "runtime" else "read_verified")


async def _session(role, args, live):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(command=sys.executable, args=args)
    with open(os.devnull, "w", encoding="utf8") as err:
        async with stdio_client(params, errlog=err) as streams, ClientSession(*streams) as client:
            await client.initialize()
            return await _check(client, role, args, live)


async def probe(config, *, live=False):
    """List every pack. No NX calls by default. Only explicit live=True permits nx_status."""
    commands = _commands(config)
    if type(live) is not bool:
        raise ValueError("expected boolean live flag")
    limit = asyncio.Semaphore(3)

    async def inspect(role, args):
        async with limit:
            try:
                return await asyncio.wait_for(_session(role, args, live), timeout=30)
            except TimeoutError:
                return dict(status="timeout", tools=0, names=[], check="timeout")
            except Exception as exc:  # Never include local paths or subprocess logs in reports.
                return dict(status="error", tools=0, names=[], check="transport", type=type(exc).__name__)

    rows = await asyncio.gather(*(inspect(k, v) for k, v in commands.items()))
    services = dict(zip(commands, rows))
    owners = {}
    for role, row in services.items():
        for name in row["names"]:
            owners.setdefault(name, []).append(role)
    duplicates = {k: roles for k, roles in owners.items() if len(roles) > 1}
    bridge = "not_checked"
    if live and "runtime" in services:
        bridge = {"bridge_connected": "connected", "bridge_unavailable": "unavailable"}.get(
            services["runtime"]["check"], "unknown")
    return dict(ok=not duplicates and all(row["status"] == "listed" for row in rows),
                services=services, duplicates=duplicates, bridge=bridge,
                nx_actions_executed=bridge == "connected", modeling_verified=False)
