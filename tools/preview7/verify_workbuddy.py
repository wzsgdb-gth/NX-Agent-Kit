"""Verify WorkBuddy's two local menus with fresh stdio clients.

Use --run-block only for a licensed, trusted NX installation. This launches a
single new background block job plus an independent reopen, never a GUI action.
Keep the workspace for diagnosis; never resubmit a job with uncertain status.
"""

import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
import hashlib
import json
import math
from pathlib import Path
import re
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def schema(required=(), **optional):
    fields = {key: {"type": "string"} for key in required}
    for key, value in optional.items():
        kind = "integer" if key == "limit" else "string" if key == "query" else "number"
        fields[key] = {"type": kind, "default": value}
    spec = {"type": "object", "properties": fields}
    if required:
        spec["required"] = list(required)
    return spec


# Offline WorkBuddy inputs, independent of the code under test.
API = {
    "dev_environment": schema(),
    "dev_api_index": schema(["installation_id"]),
    "dev_api_search": schema(["installation_id", "query"], limit=12),
    "dev_api_detail": schema(["installation_id", "qualified_name"]),
    "dev_api_related": schema(["installation_id", "qualified_name"]),
    "dev_api_examples": schema(query=""),
    "dev_api_errors": schema(query=""),
}
RUNTIME = {
    "nx_status": schema(),
    "nx_toolbox": schema(),
    "nx_background_submit": schema(length=40, width=30, height=20),
    "nx_background_status": schema(["task_id"]),
    "nx_background_result": schema(["task_id"]),
    "nx_gui_observe": schema(),
    "nx_gui_cancel_open_dialog": schema(),
}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def write(path, data):
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, allow_nan=False, indent=2, sort_keys=True)


@asynccontextmanager
async def session(script, workspace, env, root, *options):
    args = ["-I", "-B", str(script), *options, "--root", str(root)]
    params = StdioServerParameters(command=sys.executable, args=args, cwd=workspace, env=env)
    async with stdio_client(params) as pipes:
        async with ClientSession(*pipes, read_timeout_seconds=timedelta(seconds=240)) as client:
            await client.initialize()
            yield client


async def check_menu(client, expected):
    from migration_schema import compare

    page = await client.list_tools()
    rows = {tool.name: tool.inputSchema for tool in page.tools}
    require(page.nextCursor is None and len(rows) == len(page.tools), "incomplete tools/list")
    require(rows.keys() == expected.keys(), "menu difference: " + str(sorted(rows.keys() ^ expected.keys())))
    for name, old in expected.items():
        require(compare(old, rows[name])["equal"], "input schema changed: " + name)
    return sorted(rows)


async def call(client, name, /, **kwargs):
    require(not name.startswith("nx_gui_"), "GUI operations are outside this check")
    response = await client.call_tool(name, kwargs)
    require(not response.isError and isinstance(response.structuredContent, dict), "call failed: " + name)
    return response.structuredContent


async def check_api(client, root, workspace):
    tools = await check_menu(client, API)
    env = await call(client, "dev_environment")
    require(Path(env["root"]) == root and not env["index_exists"], "unexpected documentation scope")
    wrong = await client.call_tool("dev_api_index", {"installation_id": "wrong-installation"})
    require(wrong.isError and not (await call(client, "dev_environment"))["index_exists"],
            "mismatched installation was not rejected before indexing")
    args = dict(installation_id=env["selected_id"])
    index = await call(client, "dev_api_index", **args)
    require(index["symbols"] > 0 and Path(index["database"]).resolve().is_relative_to(workspace),
            "invalid or non-isolated documentation index")
    member = "NXOpen.Features.FeatureCollection.CreateExtrudeBuilder"
    search = await call(client, "dev_api_search", **args, query="CreateExtrudeBuilder")
    detail = await call(client, "dev_api_detail", **args, qualified_name=member)
    related = await call(client, "dev_api_related", **args, qualified_name=member)
    for result in (search, detail, related):
        require(result["matches"] and result["python_verified"] is False, "missing documentation results")
    for result in (search, detail):
        require(any(row["name"].split("(")[0] == "M:" + member for row in result["matches"]),
                "expected .NET member not found")
    require(any(row["name"].startswith("M:NXOpen.Features.FeatureCollection.")
                for row in related["matches"]), "wrong related scope")
    examples = await call(client, "dev_api_examples", query="CreateExtrudeBuilder")
    errors = await call(client, "dev_api_errors", query="timeout")
    require(examples["examples"] and examples["execution_verified"] is False, "missing example")
    require(errors["category"] == "uncertain" and errors["automatic_retry"] is False, "wrong error hint")
    return dict(tools=tools, build=env["build"], symbols=index["symbols"], mismatched_id_rejected=True,
                search=len(search["matches"]), detail=len(detail["matches"]), related=len(related["matches"]),
                examples=len(examples["examples"]), error_category=errors["category"])


async def submit(client, workspace):
    queued = await call(client, "nx_background_submit")
    key = queued["task_id"]
    require(re.fullmatch("[a-f0-9]{32}", key) and queued["status"] == "queued", "invalid job receipt")
    write(workspace / "submitted.json", {"task_id": key})
    print("Submitted", key, file=sys.stderr, flush=True)
    async with asyncio.timeout(650):
        while True:
            row = await call(client, "nx_background_status", task_id=key)
            require(row["task_id"] == key and row["state"] == row["status"], "wrong status receipt")
            if row["state"] not in ("queued", "running"):
                break
            await asyncio.sleep(1)
    require(row["state"] == "completed", "job not completed: " + row["state"] + " " + row.get("stage", ""))
    receipt = await call(client, "nx_background_result", task_id=key)
    result = receipt["result"]
    require(receipt["reopened_verified"] is False and result["task_id"] == key
            and result["state"] == "completed" and result["artifact_integrity"] == "matched"
            and result["relative_path"] == f"jobs/{key}/block.prt" and result["shape"] == "box"
            and result["dimensions_mm"] == {"l": 40, "w": 30, "h": 20}, "unexpected saved block")
    return result


def verify_file(workspace, result):
    part = workspace / ".nxak-v2" / result["relative_path"]
    require(part.resolve(strict=True) == part and part.stat().st_nlink == 1, "redirected output")
    with part.open("rb") as stream:
        require(hashlib.file_digest(stream, "sha256").hexdigest() == result["artifact_sha256"], "PRT changed")


async def inspect(client, result):
    key = result["task_id"]
    data = await call(client, "nx_background_inspect", task_id=key)
    require(data["task_id"] == key and data["scope"] == "reopened_copy" and data["units"] == "mm"
            and data["faces"] == 6 and data["edges"] == 12 and data["cylinders"] == 0
            and math.isclose(data["volume_mm3"], 24000, abs_tol=0.001, rel_tol=0)
            and all(math.isclose(v, ref, abs_tol=0.001, rel_tol=0) for v, ref in
                    zip(data["bounds_mm"], [0, 0, 0, 40, 30, 20], strict=True)), "reopened geometry mismatch")
    return data


async def run(package, root, workspace, run_block):
    code = (package / "v2").resolve(strict=True)
    root = root.resolve(strict=True)
    workspace = workspace.absolute()
    require(workspace.resolve() == workspace and not workspace.is_relative_to(root)
            and not workspace.is_relative_to(code), "use a fresh local test directory")
    workspace.mkdir(mode=0o700)
    profile = workspace / "NXProfile"
    profile.mkdir(mode=0o700)
    sys.path.insert(0, str(code))
    import nx_process

    env = nx_process.environment(root, workspace)
    env.update(HOME=str(workspace), USERPROFILE=str(workspace), HOMEDRIVE=workspace.drive,
               HOMEPATH=str(workspace)[len(workspace.drive):], UGII_USER_PROFILE_DIR=str(profile))
    async with session(code / "workbuddy_api.py", workspace, env, root) as client:
        api = await check_api(client, root, workspace)
    # --gui only exposes the two input declarations. No window access or tool calls.
    async with session(code / "workbuddy_runtime.py", workspace, env, root, "--background", "--gui") as client:
        names = await check_menu(client, RUNTIME)
        status = await call(client, "nx_status")
        toolbox = await call(client, "nx_toolbox")
        require(status["connected"] is False and toolbox["state"] == "offline"
                and toolbox["visible"] == names, "unexpected listener or runtime state")
        report = dict(api=api, runtime_tools=names, schemas_matched=len(names) + len(api["tools"]),
                      gui_calls=0, listener="offline", cutover_allowed=False, block_requested=run_block)
        write(workspace / "menus.json", report)
        if run_block:
            result = await submit(client, workspace)
    if run_block:
        verify_file(workspace, result)
        async with session(code / "serve.py", workspace, env, root,
                           "background", "--only", "nx_background_inspect") as client:
            report["inspection"] = await inspect(client, result)
        verify_file(workspace, result)
        report["saved"] = result
    write(workspace / "verified.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for opt in ("package", "root", "workspace"):
        parser.add_argument("--" + opt, type=Path, required=True)
    parser.add_argument("--run-block", action="store_true", help="authorize one test block and reopen on NX")
    print(json.dumps(asyncio.run(run(**vars(parser.parse_args())))))
