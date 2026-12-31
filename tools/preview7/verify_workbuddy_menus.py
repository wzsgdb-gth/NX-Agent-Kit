"""Verify both integrated WorkBuddy stdio menus offline, without a client or NX.

Run with -I -B from the developer checkout. --package selects the unpacked
candidate, while expected schemas come from this checkout's developer tools.
Only dev_environment, nx_status and nx_toolbox are invoked.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
from tempfile import gettempdir


def check(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def menu(client, expected, compare):
    init = client.send("initialize", dict(protocolVersion="2025-06-18", capabilities={},
                                          clientInfo=dict(name="nxak-menus", version="1")))
    check("tools" in init["capabilities"], "server lacks tools capability")
    client.send("notifications/initialized", {}, notify=True)
    page = client.send("tools/list", {})
    actual = {item["name"]: item["inputSchema"] for item in page["tools"]}
    check(not page.get("nextCursor") and len(actual) == len(page["tools"]), "incomplete or duplicate tools")
    check(actual.keys() == expected.keys(), "unexpected menu: " + str(sorted(actual.keys() ^ expected.keys())))
    for name, schema in expected.items():
        check(compare(schema, actual[name])["equal"], "changed input schema: " + name)
    return sorted(actual)


def run(package, root, source=None):
    package, root = package.resolve(strict=True), root.resolve(strict=True)
    here = Path(__file__).resolve().parent
    if source is None:
        source = here.parents[1] if (here / "verify_workbuddy_stdio.py").is_file() else package
    source = source.resolve(strict=True)
    tools = source / "tools" / "preview7"
    sys.path[:0] = [str(tools), str(source / "v2")]
    from core_migration import read_catalog
    from migration_schema import compare
    from rehearse_workbuddy import launch_args, checked_launches
    from verify_workbuddy import API, RUNTIME, schema
    from verify_workbuddy_live import expected_names
    from verify_workbuddy_stdio import isolated

    catalog, digest = read_catalog(source / "docs" / "tools.json")
    extra = {"nx_task_status": schema(["task_id"]), "discard_draft": schema(["sketch_id"])}
    names = (expected_names(False, True) | RUNTIME.keys()) - extra.keys()
    check(len(names) == 38 and len(API) == 7, "expected 38 runtime and 7 API inputs")
    runtime = {name: catalog[name] for name in names}
    check(all(compare(runtime[k], v)["equal"] for k, v in RUNTIME.items()), "base catalog drift")
    expected = {"nx_api": API, "nx_runtime": {**runtime, **extra}}
    synthetic = {key: dict(command=sys.executable, env={},
                           args=launch_args(package, root, key, live=True, integrated=True))
                 for key in expected}
    launches = checked_launches({"mcpServers": synthetic}, package, root, live=True, integrated=True)
    check(set(launches["nx_runtime"][5:]) == {
        "--background", "--gui", "--live", "--inspect", "--model", "--edit", "--queries",
    }, "incomplete integrated launch")
    identity = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:16]
    base = Path(gettempdir()).resolve() / ("nxak-menus-" + secrets.token_hex(16))
    base.mkdir(mode=0o777 if os.name == "nt" else 0o700)
    counts = {}
    try:
        for key, args in launches.items():
            folder = base / key
            folder.mkdir()
            (folder / ".nxak-v2").mkdir()
            script = Path(args[2])
            check(args[:5] == ["-I", "-B", str(script), "--root", str(root)], "unexpected launch prefix")
            with isolated(script, folder, root, args[5:]) as client:
                visible = menu(client, expected[key], compare)
                counts[key] = len(visible)
                if key == "nx_api":
                    env = client.call("dev_environment")
                    build = env["build"]
                    selected = f"nx-{identity}-{build}" if build else identity
                    check(Path(env["root"]) == root and env["selected_id"] == selected
                          and env["index_exists"] is False, "wrong NX documentation environment")
                else:
                    status = client.call("nx_status")
                    toolbox = client.call("nx_toolbox")
                    for result in (status, toolbox):
                        check(result["connected"] is False and result["state"] == "offline"
                              and result["work_part"] is None, "expected isolated offline runtime")
                    check(toolbox["visible"] == visible and toolbox["installation_id"] == identity,
                          "wrong runtime environment")
            check(not any((folder / ".nxak-v2").iterdir()), "unexpected listener or task")
    finally:
        shutil.rmtree(base)
    check(counts == {"nx_api": 7, "nx_runtime": 40}, "wrong input counts")
    return dict(stdio_verified=True, schemas_matched=sum(counts.values()), menus=counts,
                v1_runtime_matched=len(names), extra_tools=sorted(extra), catalog_sha256=digest,
                build=build, selected_id_verified=True, listener="offline", gui_calls=0,
                nx_started=False, client_modified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--source", type=Path, help="trusted developer checkout for a standalone copy")
    print(json.dumps(run(**vars(parser.parse_args())), sort_keys=True))
