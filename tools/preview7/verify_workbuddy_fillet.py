"""Verify a single V1 nx_fillet request in the fixed private R1 box cycle.

The client selects an opaque nx_edges tag by its physical endpoints. The
separate NX journal independently verifies the native zero-based edge index
and accepts only the corresponding synthetic blend, after listener release.
"""
import argparse
import asyncio
import json
from pathlib import Path
import sys


TOOL = "nx_fillet"
DYNAMIC = {TOOL, "nx_list_bodies", "nx_edges", "nx_release"}


async def stage(client, folder, proc, *, tool=TOOL):
    dynamic = (DYNAMIC - {TOOL}) | {tool}
    size = {"r": 1} if tool == TOOL else {"offset": 1}
    from core_migration import read_catalog
    from migration_schema import compare
    from verify_workbuddy import call, require
    from verify_workbuddy_finish import HERE

    home = folder / ".nxak-v2"
    state = home / "live-default.json"
    pending = home / "pending-task.json"
    async with asyncio.timeout(10):
        while not state.exists() or not state.stat().st_size:
            require(proc.poll() is None, "private listener stopped")
            await asyncio.sleep(0.02)
    require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
            "invalid private listener")
    async with asyncio.timeout(20):
        page = await client.list_tools()
        schemas = {t.name: t.inputSchema for t in page.tools}
        require(not page.nextCursor and dynamic <= schemas.keys(), "incomplete fillet menu")
        catalog, _ = read_catalog(HERE.parents[1] / "docs/tools.json")
        for name in ("nx_edges", tool):
            require(compare(catalog[name], schemas[name])["equal"], "input mismatch: " + name)
        status = await call(client, "nx_status")
        require(status["connected"] is True and status["work_part"] is True, "no test part")
        listing = await call(client, "nx_list_bodies")
        body, = listing["objects"]
        require(listing["status"] == "success" and body["kind"] == "body" and body["id"],
                "expected one synthetic box")

        async def select():
            edges = await call(client, "nx_edges", body=body["id"])
            rows = edges["edges"]
            require(edges["count"] == len(rows) == 12 and not edges["partial"]
                    and {r["index"] for r in rows} == set(range(12))
                    and len({r["tag"] for r in rows}) == 12,
                    "incomplete edge selection")
            edge, = [r for r in rows if sorted(r["vertices_mm"]) == [[0, 0, 5], [20, 0, 5]]]
            tag = edge["tag"]
            require(type(tag) is str and tag and not tag.isdigit()
                    and abs(edge["length"] - 20) < 0.001, "invalid edge reference")
            return tag

        stale, current = await select(), await select()
        require(stale != current, "edge references were not refreshed")
        denied = await client.call_tool(tool, dict(edges=[stale], **size))
        require(denied.isError and not pending.exists(), "stale edge staged a request")
        response = await client.call_tool(tool, dict(edges=[current], **size))
        require(not response.isError and response.structuredContent["state"] == "pending_manual_review"
                and response.structuredContent["model_modified"] is False
                and pending.is_file() and state.exists(), "fillet not staged")
        released = await call(client, "nx_release")
        require(released["release_requested"] is True and released["model_modified"] is False,
                "listener release rejected")
        while state.exists():
            require(proc.poll() is None, "NX stopped before listener release")
            await asyncio.sleep(0.02)
        offline = await client.list_tools()
        require(not offline.nextCursor and not dynamic.intersection(t.name for t in offline.tools),
                "fillet menu still live")
        return response


def run(package, root, *, chamfer=False):
    here = Path(__file__).resolve().parent
    if not (here / "verify_file_cycle.py").is_file():
        here = (package / "tools/preview7").resolve(strict=True)
    sys.path.insert(0, str(here))
    import verify_file_cycle as cycle
    from verify_workbuddy import require
    from verify_workbuddy_finish import Finish

    from functools import partial
    hooks = Finish("chamfer" if chamfer else "blend")
    hooks.tool = "nx_legacy_chamfer" if chamfer else TOOL
    hooks.dynamic = (DYNAMIC - {TOOL}) | {hooks.tool}
    hooks.stage = partial(stage, tool=hooks.tool)
    result = cycle.run(package, root, session=True, integrated=True, edit=hooks, step_check=hooks.readback)
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 10
            and result["step_solid_records"] == 1 and result["step_reopen"]["step_unchanged"],
            "missing task receipts or STEP verification")
    for row in (result["before_save"], result["after_reopen"], result["step_reopen"]["measurement"]):
        hooks.check(row)
    return dict(result, finish=hooks.tool, **({"offset_mm": 1} if chamfer else {"radius_mm": 1}), stale_edge_rejected=True,
                released_before_execution=True, foreground_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--chamfer", action="store_true")
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
