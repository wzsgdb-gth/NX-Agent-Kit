"""Transport adapters for the full edition. Never shipped in the standalone core."""
import asyncio
import json
import os
from pathlib import Path
import secrets
import sys
from typing import Literal

HERE = Path(__file__).resolve().parent


# Check FastMCP's named fields, including nullable objects emitted as anyOf.
def _accepts(field, kind):
    if not isinstance(field, dict):
        return False
    if "type" in field:
        return field["type"] == kind
    variants = field.get("anyOf")
    return isinstance(variants, list) and any(
        isinstance(option, dict) and option.get("type") == kind for option in variants
    )


def schema_error(role, tools):
    """Check the 0.7.76 inputs without submitting a job or reviewing a drawing."""
    if role == "background":
        required = {
            "nx_background_submit": dict(shape="string", params="object", engine="string",
                                         drawing_json="string", plan_digest="string", program_digest="string"),
        }
        if "nx_background_inspect" in tools:  # Limited runtimes expose only submit/status/result.
            required["nx_background_inspect"] = dict(drawing_json="string", plan_digest="string", survey="boolean")
    elif role == "adapt":
        required = {"dev_discover_nx": dict(shape="string")}
    elif role == "preflight773":
        required = {"nxak_check_model": dict(shape="string", params="object")}
    elif role == "guide":
        required = {
            "nxak_plan_program": dict(source="string"),
            "nxak_operation_info": dict(operation="string"),
            "nxak_check_surface": dict(params="object"),
            "nxak_journal_review": dict(language="string", source="string"),
        }
    elif role == "drawing":
        required = {
            "nxak_compound_review": dict(params="object", expected_pid="integer"),
            "nxak_compound_submit": dict(digest="string", task_id="string", pid="integer"),
            "nxak_compound_status": dict(task_id="string"),
            "nxak_drawing_prepare": dict(digest="string", expected_pid="integer"),
            "nxak_drawing_submit": dict(digest="string", task_id="string", pid="integer"),
            "nxak_drawing_review": dict(document_json="string", suggest_repair="boolean",
                                        batch_repair="boolean", outline_crops="object", image_base64="string"),
        }
    else:
        return None
    for name, fields in required.items():
        schema = tools.get(name)
        props = schema.get("properties") if isinstance(schema, dict) else None
        if not isinstance(props, dict) or not all(_accepts(props.get(k), kind) for k, kind in fields.items()):
            return name + "_schema_mismatch"
        if name == "nxak_compound_review":
            # Older callers send params alone. PID must remain optional, and only
            # an integer (or explicit null) may be advertised by this endpoint.
            pid = props["expected_pid"]
            variants = pid.get("anyOf", [pid])
            if (schema.get("required") != ["params"] or not isinstance(variants, list)
                    or not all(isinstance(v, dict) and v.get("type") in ("integer", "null")
                               for v in variants)):
                return name + "_schema_mismatch"
    return None


def require_stdio():
    import mcp.server.stdio


async def handshake(entry, role, MENUS):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    args = entry["args"]
    if (
        entry["command"] != sys.executable
        or args[:2] != [str(Path(__file__).resolve().with_name("serve.py")), role]
        or role not in MENUS
    ):
        raise ValueError("unexpected launch command")
    params = StdioServerParameters(command=sys.executable, args=args)
    with open(os.devnull, "w", encoding="utf8") as err:  # noqa: ASYNC230 - local null device
        async with (
            stdio_client(params, errlog=err) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            page = await client.list_tools()
            tools = page.tools
            names = {t.name for t in tools}
            if "--only" in args:
                wanted = [args[i + 1] for i, item in enumerate(args[:-1]) if item == "--only"]
                if page.nextCursor is not None or names != set(wanted) or len(wanted) != len(names):
                    raise ValueError("unexpected restricted menu")
            if not MENUS[role] <= names or len(names) != len(tools):
                raise ValueError("unexpected tool list")
            if role in ("background", "drawing"):
                error = schema_error(role, {tool.name: tool.inputSchema for tool in tools})
                if error:
                    raise ValueError(error)
            return len(names)


async def inspection_server(snapshot, declarations):
    from mcp import types
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    server = Server("nxak-saved-inspection")

    @server.list_tools()
    async def listing():
        return [types.Tool(name=name, description=desc, inputSchema=spec)
                for name, (desc, spec) in declarations().items()]

    @server.call_tool()
    async def call(name, arguments):
        data = snapshot.query(name, arguments)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(data, allow_nan=False))],
            structuredContent=data, _meta={"nxak/source": "saved_part", "nxak/sha256": snapshot.identity[-1]})

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


async def verify_menus(result, contract, migration_schema):
    """Check the generated selections on fresh stdio servers. Never call tools."""
    from datetime import timedelta
    from tempfile import TemporaryDirectory
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if not result["release"]["ready_for_review"] or result["no_native_match"]:
        return False
    verified = []
    for role, selection in result["roles"].items():
        if role == "api":  # This role needs an explicit installation. Never guess one.
            return False
        args = ["-I", "-B", str(HERE / "serve.py"), role, *selection["only_args"]]
        try:
            with TemporaryDirectory(prefix="nxak-menu-") as home:
                env = {k: home for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP")}
                params = StdioServerParameters(command=sys.executable, cwd=home, args=args, env=env)
                async with asyncio.timeout(35):
                    async with stdio_client(params) as streams:
                        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=20)) as client:
                            await client.initialize()
                            page = await client.list_tools()
                            if (page.nextCursor is not None or
                                    sorted(t.name for t in page.tools) != selection["selected"]):
                                return False
                            for tool in page.tools:
                                expected = contract["roles"][role][tool.name]
                                if not migration_schema.compare(expected, tool.inputSchema)["equal"]:
                                    return False
                            verified.extend(selection["selected"])
        except Exception:
            return False
    return sorted(verified) == sorted(result["native"]["tools"])


def p9_server(writer):
    from mcp.server.fastmcp import FastMCP
    app = FastMCP("nxak_p9_test_writer")

    @app.tool()
    def p9_status() -> dict[str, object]:
        """Check the selected session and get a fresh request_id and seq. Never retry an uncertain write."""
        return {**writer.status(), "request_id": secrets.token_hex(16)}

    @app.tool()
    def p9_submit(request_id: str, seq: int, steps: list[dict],
                  mode: Literal["preview", "keep", "undo"] = "preview") -> dict[str, object]:
        """Only in the approved new test part. 1..12 steps: {"shape":"box","l":40,"w":30,"h":20} or {"shape":"shaft"} or {"shape":"flange"}. Preview rolls back. Undo uses [] for last kept batch. Poll p9_receipt."""
        return writer.submit(request_id, seq, mode, steps)

    @app.tool()
    def p9_receipt(request_id: str) -> dict[str, object]:
        """Query by original ID, even after disconnect. Unconfirmed is not failure or permission to retry."""
        return writer.receipt(request_id)

    @app.tool()
    def p9_recover(seq: int) -> dict[str, object]:
        """Read the winning request by sequence in this profile. Check its ID. Never replay."""
        return writer.recover(seq)

    @app.tool()
    def p9_stop(request_id: str) -> dict[str, object]:
        """Request whole-plan rollback at the next checkpoint. Inspect the final receipt."""
        return writer.receipt(request_id, True)

    @app.tool()
    def p9_release() -> dict[str, object]:
        """Revoke this P9 session. Does not undo a completed batch."""
        return writer.release()

    return app
