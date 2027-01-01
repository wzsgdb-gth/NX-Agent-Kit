"""Verify the full WorkBuddy plugin using the actual stdio commands, offline.

The client is a disposable MCP harness. This does not prove installation in
WorkBuddy, start NX, submit a background job, or use an existing bridge.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import rehearse_workbuddy as rehearsal
from workbuddy_project import executable, read, write, require


def validate(servers, package, root):
    """Do not execute a plugin command unless all three entries exactly match."""
    require(set(servers) == {"nxak2-api", "nxak2-runtime", "nxak2-background"})
    for role in ("api", "runtime", "background"):
        args = (["-I", "-B", str(package / "v2/serve.py"), "--root", str(root)] if role == "background"
                else rehearsal.launch_args(package, root, "nx_" + role, False, True))
        require(args[5:] == ([] if role != "runtime" else [
            "--background", "--gui", "--live", "--inspect", "--model", "--queries", "--edit"]))
        command = " ".join(["&", "$env:NXAK_V2_PYTHON", "-I", "-B", "$env:NXAK_V2_ENTRY",
                            *(["background"] if role == "background" else []),
                            "--root", "$env:NXAK_V2_ROOT", *args[5:]]) + "; exit $LASTEXITCODE"
        expected = dict(type="stdio", command="powershell.exe", cwd="${PLUGIN_ROOT}",
                        args=["-NoLogo", "-NoProfile", "-NonInteractive", "-Command", command],
                        env=dict(NXAK_PLUGIN_VERSION="0.7.62", NXAK_V2_ENTRY=args[2],
                                 NXAK_V2_PYTHON=str(executable(package)), NXAK_V2_ROOT=str(root)))
        require(servers["nxak2-" + role] == expected)


def background_menu():
    number = dict(type="number")
    integer = dict(type="integer")
    text = dict(type="string")
    obj = dict(type="object", additionalProperties=True)
    side = dict(type="string", enum=["top", "bottom"], default="top")
    shapes = "box sphere cylinder cone shaft tube vpulley flange plate extrude revolve arc_extrude"

    def optional(spec):
        return dict(anyOf=[spec, dict(type="null")], default=None)

    def tool(**fields):
        result = dict(type="object", properties=fields)
        required = [key for key, spec in fields.items() if "default" not in spec]
        if required:
            result["required"] = required
        return result

    return {
        "nx_background_submit": tool(length=optional(number), width=optional(number), height=optional(number),
                                     shape=dict(type="string", enum=shapes.split(), default="box"),
                                     params=optional(obj),
                                     engine=dict(type="string", enum=["auto", "csharp", "python"], default="auto"),
                                     drawing_json=dict(type="string", default=""),
                                     plan_digest=dict(type="string", default="")),
        "nx_background_status": tool(task_id=text),
        "nx_background_result": tool(task_id=text),
        "nx_background_inspect": tool(task_id=text, diameter_mm=optional(number),
                                      expected_count=optional(integer), side=side,
                                      drawing_json=dict(type="string", default=""),
                                      plan_digest=dict(type="string", default=""),
                                      survey=dict(type="boolean", default=False)),
        "nx_background_compare_holes": tool(before_id=text, after_id=text, diameter_mm=number,
                                            expected_count=integer, side=side),
        "nx_background_select": tool(task_id=text, expected_fingerprint=text, intent=obj),
        "nx_background_preview_chamfer": tool(task_id=text, expected_fingerprint=text, diameter_mm=number,
                                              expected_count=integer, setback_mm=number, side=side),
    }


def menus():
    from verify_workbuddy import API, RUNTIME, schema
    from verify_workbuddy_live import expected_names
    from core_migration import read_catalog
    import migration_schema

    catalog, digest = read_catalog(HERE.parents[1] / "docs/tools.json")
    additions = {"discard_draft": schema(["sketch_id"]), "nx_task_status": schema(["task_id"])}
    keys = (expected_names(False, True) | RUNTIME.keys()) - additions.keys()
    require(len(keys) == 38 and len(API) == 7)
    require(all(migration_schema.compare(catalog[name], spec)["equal"] for name, spec in RUNTIME.items()))
    runtime = {key: catalog[key] for key in keys}
    runtime.update(additions)
    return {"api": API, "runtime": runtime, "background": background_menu()}, digest


async def inspect_session(client, role, root, home, expected):
    from verify_workbuddy import check_menu, call

    names = await check_menu(client, expected)
    bound = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:16]
    if role == "api":
        env = await call(client, "dev_environment")
        require(Path(env["root"]) == root and env["build"] and env["index_exists"] is False)
        require(env["selected_id"] == f"nx-{bound}-{env['build']}")
    elif role == "runtime":
        status = await call(client, "nx_status")
        toolbox = await call(client, "nx_toolbox")
        for row in (status, toolbox):
            require(row["connected"] is False and row["state"] == "offline" and row["work_part"] is None)
        require(toolbox["visible"] == names and toolbox["installation_id"] == bound)
        await rehearsal.verify_offline_guards(client, home)
    return len(names)


async def probe(folder, config, role, root, expected):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    with TemporaryDirectory(prefix="nxak-762-") as tmp:
        home = Path(tmp).resolve()
        env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA",
                             "LOCALAPPDATA", "UGII_USER_PROFILE_DIR"), str(home))
        env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
        env.update(config["env"])
        command = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        require(command.is_file() and command.name == config["command"])
        params = StdioServerParameters(command=str(command), args=config["args"], env=env, cwd=folder)
        with open(os.devnull, "w") as silent:
            async with asyncio.timeout(60), stdio_client(params, errlog=silent) as pipes:
                async with ClientSession(*pipes) as client:
                    await client.initialize()
                    return await inspect_session(client, role, root, home, expected)


async def run(package, archive, root, folder):
    import workbuddy_full_plugin as plugin

    require(executable(package) == Path(sys.executable))
    plugin.checked_sources(package, archive)
    files = plugin.render(package, root, "0.7.62")
    cache = Path.home() / ".workbuddy/plugins/cache/workbuddy-plugins-local"
    installed = folder == cache / plugin.NAME / plugin.VERSION
    plugin.verify(folder, files, installed=installed)
    raw = read(folder / "mcp.json")
    servers = rehearsal.decode(raw)["mcpServers"]
    validate(servers, package, root)
    sys.path.insert(1, str(HERE.parents[1] / "v2"))
    expected, digest = menus()
    counts = {}
    for role in ("api", "runtime", "background"):
        counts[role] = await probe(folder, servers["nxak2-" + role], role, root, expected[role])
    require(counts == {"api": 7, "runtime": 40, "background": 7})
    plugin.verify(folder, files, installed=installed)
    return dict(plugin_version="0.7.62", counts=counts, schemas_matched=sum(counts.values()),
                unique_tool_names=len(set().union(*expected.values())),
                shared_names=sorted(expected["runtime"].keys() & expected["background"].keys()),
                catalog_sha256=digest, mcp_sha256=hashlib.sha256(raw).hexdigest(),
                stdio_verified=True, selected_id_verified=True, unbound_writes_rejected=True,
                offline_reads_rejected=True, nx_started=False, client_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "archive", "root", "folder", "report"):
        cli.add_argument("--" + key, type=Path, required=True)
    options = vars(cli.parse_args())
    report = options.pop("report")
    require(not os.path.lexists(report))
    result = asyncio.run(run(**options))
    output = json.dumps(result, sort_keys=True)
    write(report, (output + "\n").encode("ascii"))
    print(output)
