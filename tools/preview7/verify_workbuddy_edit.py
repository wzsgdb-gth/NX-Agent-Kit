"""Developer-only fixed WorkBuddy edit in the private file-cycle harness.

The only edit is a 4 mm diameter hole centered in the synthetic 20 x 12 x 5
plate. --blind cuts from z=0 to z=2 instead of through to z=5.
No input part, external channel, existing queue or foreground client.
The STEP copy is checked in a second, independent NX background process.
"""
import argparse
import asyncio
import json
from functools import partial
from types import SimpleNamespace
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify_file_cycle as cycle
import verify_step_roundtrip as step
from verify_workbuddy import call, require


# This is injected into run_staged, after .ready but before processing the
# fixed test message. The client cannot run this listener in other steps.
LISTEN = r"""
    if expected.get("kind") == "hole":
        import nxak2_journal
        state = directory / "live-default.json"
        if state.exists() or state.is_symlink() or index != 2:
            raise RuntimeError("unexpected private listener")
        original = nxak2_journal.inspect_session
        events = []

        def observed(current, method):
            if tasks.work_id(current) != tasks.work_id(session):
                raise RuntimeError("unexpected listener session")
            answer = original(current, method)
            if method == "nx_status":
                if [answer["work_pid"], answer["work_id"]] != tasks.work_id(session):
                    raise RuntimeError("listener identity differs from file receipt")
            events.append(method)
            return answer

        with patch.object(nxak2_journal, "inspect_session", observed):
            nxak2_journal.main()
        if (not events or events[-1] != "nx_release" or "nx_list_bodies" not in events
                or "nx_status" not in events or state.exists() or state.is_symlink()):
            raise RuntimeError("private listener not explicitly released")
"""

HOLE = r"""
    measured(False)
    solid = solid_ops.inspect(NXOpen, session, "nx_measure")
    body, = solid["bodies"]
    job = dict(op="solid", kind="hole", snapshot=solid["snapshot"],
               params=dict(target=body["id"], x=10, y=6, d=4, depth=__DEPTH__, offset=__OFFSET__))

    def fixed_hole(candidate):
        sole()
        return (candidate == job and tasks.workspace() == workspace
                and not (workspace.parent / "live-default.json").exists()
                and solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"] == job["snapshot"])

    run_staged(folder, 2, job, fixed_hole, session)
    steps.append("hole")
"""


def journal(template, *, blind=False):
    """Reuse file protections and plate measurements. Fail closed on layout drift."""
    ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
    start, stop = "    def measured():", '    perform("new")'
    initial = "    initial = measured()"
    for anchor in (ready, start, stop, initial):
        require(template.count(anchor) == 1, "file-cycle template changed")
    left, right = template.index(start), template.index(stop)
    measurements = template[left:right]
    require(measurements.count("__SKETCH__") == 3, "unexpected plate checks")
    measurements = measurements.replace(start, "    def measured(drilled=True):")
    measurements = measurements.replace("__SKETCH__", "drilled")
    if blind:
        # The inner floor replaces one removed disk. Only the cylindrical
        # wall adds area. There is one additional planar face and no exit.
        for original, replacement in (("1200 - 20 * math.pi", "1200 - 8 * math.pi"),
                                      ("800 + 12 * math.pi", "800 + 8 * math.pi"),
                                      ("[(7, 14)]", "[(8, 14)]")):
            require(measurements.count(original) == 1, "plate measurement drift")
            measurements = measurements.replace(original, replacement)
    hole = HOLE.replace("__DEPTH__", "2" if blind else "5")
    hole = hole.replace("__OFFSET__", "3" if blind else "0")
    result = template[:left] + measurements + template[right:]
    return result.replace(ready, ready + LISTEN).replace(initial, hole + initial)


DYNAMIC = {"nx_list_bodies", "nx_release", "nx_hole", "nx_list_edges",
           "nx_expressions", "nx_measure_distance", "nx_select_topology"}


def configure(args, calls, extra, *, tool="nx_hole"):
    require(calls[1] == ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])),
            "expected a centered box")
    args.extend(["--live", "--inspect", "--edit", "--queries"])
    calls.insert(2, (tool, {}))
    extra.update((DYNAMIC - {"nx_hole"}) | {tool, "nx_status"})


def initial(tools):
    return sorted(set(tools) - DYNAMIC - {"nx_legacy_hole"})


async def stage(client, folder, proc, *, blind=False, tool="nx_hole"):
    dynamic = (DYNAMIC - {"nx_hole"}) | {tool}
    from core_migration import read_catalog
    from migration_schema import compare

    home = folder / ".nxak-v2"
    state = home / "live-default.json"
    pending = home / "pending-task.json"
    async with asyncio.timeout(10):
        while not state.exists() or not state.stat().st_size:
            require(proc.poll() is None, "NX stopped before private listener startup")
            await asyncio.sleep(0.02)
    require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
            "invalid private listener")
    async with asyncio.timeout(20):
        menu = await client.list_tools()
        schemas = {tool.name: tool.inputSchema for tool in menu.tools}
        require(not menu.nextCursor and dynamic <= schemas.keys(), "missing live edit menu")
        catalog, _ = read_catalog(HERE.parents[1] / "docs/tools.json")
        require(compare(catalog[tool], schemas[tool])["equal"], "hole input mismatch")
        status = await call(client, "nx_status")
        require(status["connected"] is True and status["work_part"] is True, "no test part")
        listing = await call(client, "nx_list_bodies")
        body, = listing["objects"]
        require(listing["status"] == "success" and body["kind"] == "body" and body["id"],
                "expected one test body")
        key = body["id"]
        edges = await call(client, "nx_list_edges", body_id=key)
        selected = await call(client, "nx_select_topology", body_id=key, kind="edge",
                              length=20, axis="z", position=5)
        require(selected["count"] == 2 and not selected["partial"], "expected top long edges")
        i, j = [r["index"] for r in selected["items"]]
        require(edges["count"] == 12 and edges["snapshot"] == selected["snapshot"],
                "inconsistent topology snapshots")
        measured = await call(client, "nx_measure_distance", body_id=key,
                              edge_index_1=i, edge_index_2=j)
        require(abs(measured["distance_mm"] - 12) < 0.001, "unexpected edge separation")
        values = await call(client, "nx_expressions")
        numeric = [r for r in values["expressions"] if r["numeric_value"] is not None]
        require(numeric, "no numeric NX expressions")
        report = await call(client, "nx_expressions", action="eval", name=numeric[0]["name"])
        require(report == numeric[0], "inconsistent NX expression")
        (folder / "query-report.json").write_text(json.dumps(dict(
            distance_mm=measured["distance_mm"], top_edges=selected["count"],
            numeric_expressions=len(numeric), evaluated=True)))
        if tool == "nx_legacy_hole":
            args = dict(target=key, origin=[10, 6, 0], d=4, type="blind" if blind else "through")
            if blind:
                args["depth"] = 2
        else:
            args = dict(body_id=key, center=dict(x=10, y=6), diameter=4, depth=2 if blind else 5)
        response = await client.call_tool(tool, args)
        require(not response.isError and response.structuredContent["state"] == "pending_manual_review"
                and response.structuredContent["model_modified"] is False and pending.is_file()
                and state.exists(), "edit was not staged during live inspection")
        released = await call(client, "nx_release")
        require(released["release_requested"] is True and released["model_modified"] is False,
                "listener release rejected")
        while state.exists():
            require(proc.poll() is None, "NX stopped before release")
            await asyncio.sleep(0.02)
        offline = await client.list_tools()
        require(not offline.nextCursor and not dynamic.intersection(t.name for t in offline.tools),
                "edit still available after release")
    # The caller validates the pending receipt, renames and hashes the private
    # ticket, then signals the waiting Journal. No write can run before release.
    return response


def readback(capture, v2, root, source, digest, *, blind=False):
    report = step.readback(capture, v2, root, source, digest, reference=False, plate=True, blind=blind)
    report["before_cut"] = json.loads((source.parents[2] / "query-report.json").read_bytes())
    return report


def run(package, root, blind=False, legacy=False):
    tool = "nx_legacy_hole" if legacy else "nx_hole"
    hooks = SimpleNamespace(tool=tool, configure=partial(configure, tool=tool), initial=initial,
                            journal=partial(journal, blind=blind), stage=partial(stage, blind=blind, tool=tool))
    result = cycle.run(package, root, session=True, integrated=True, edit=hooks,
                       step_check=partial(readback, blind=blind))
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 10,
            "missing task receipts")
    if blind:
        result["verified_hole_task"] = dict(depth=2, offset=3)
    return dict(result, live_bound_hole=True, released_before_execution=True,
                foreground_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("package", "root"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--blind", action="store_true", help="check a 2 mm deep hole from the lower face")
    parser.add_argument("--legacy", action="store_true")
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
