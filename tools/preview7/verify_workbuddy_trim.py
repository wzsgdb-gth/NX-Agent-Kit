"""Two sequential reviewed tasks using isolated NX listeners, never a foreground part."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_file_cycle as cycle
from verify_workbuddy_edit import LISTEN
from verify_workbuddy import call, require
import verify_step_roundtrip as step

tool = "nx_trim"
kind = "trim"
pre_ops = ["datum"]
dynamic = {"nx_list_bodies", "nx_datum_plane", "nx_list_planes", "nx_trim", "nx_release"}

FIXTURE = """
    def fixed(candidate):
        sole()
        return (candidate == job and tasks.workspace() == workspace
                and not (workspace.parent / "live-default.json").exists())
    plane = dict(origin=[0,0,5],normal=[0,0,1])
    job = dict(op="engineering", kind="datum", params=plane, snapshot=None)
    run_staged(folder, 2, job, fixed, session)
    steps.append("datum")
    record, = engineering.read(NXOpen, session, "nx_list_planes")["planes"]
    if record["origin"] != plane["origin"] or record["normal"] != plane["normal"]:
        raise RuntimeError("incorrect datum plane")
    solid = solid_ops.inspect(NXOpen, session, "nx_measure")
    body, = solid["bodies"]
    if abs(body["volume_mm3"] - 2400) > 0.001:
        raise RuntimeError("unexpected stock")
    params = dict(target=body["id"], tool=record["tag"], keep="back", plane=plane)
    job = dict(op="engineering", kind="trim", params=params, snapshot=solid["snapshot"])
    run_staged(folder, 3, job, fixed, session)
    steps.append("trim")
"""


def journal(template):
    ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
    start = "    initial = measured()"
    box = "params=dict(origin=[0,0,0],l=20,w=12,h=5)"
    for key in (ready, start, box):
        require(template.count(key) == 1, "file-cycle template changed")
    listen = LISTEN.replace('== "hole"', 'in ("datum", "trim")').replace("index != 2", "index not in (2,3)")
    return (template.replace(ready, ready + listen)
            .replace(box, "params=dict(origin=[0,0,0],l=20,w=12,h=10)")
            .replace(start, FIXTURE + start))


def configure(args, calls, extra):
    args.extend(["--live", "--inspect", "--edit"])
    calls[1:2] = [("nx_box", dict(l=20,w=12,h=10)), ("nx_datum_plane", {}), (tool, {})]
    extra.update(dynamic)


def initial(tools):
    return sorted(set(tools) - dynamic)


async def stage_named(name, client, folder, proc):
    state = folder / ".nxak-v2/live-default.json"
    async with asyncio.timeout(30):
        while not state.exists() or not state.stat().st_size:
            require(proc.poll() is None, "listener stopped")
            await asyncio.sleep(0.02)
        require(dynamic <= {t.name for t in (await client.list_tools()).tools}, "incomplete menu")
        body, = (await call(client,"nx_list_bodies"))["objects"]
        if name == "nx_datum_plane":
            params = dict(origin=[0,0,5], normal=[0,0,1])
        else:
            async def get_plane():
                row, = (await call(client,"nx_list_planes"))["planes"]
                require(row["origin"] == [0,0,5] and row["normal"] == [0,0,1], "datum mismatch")
                return dict(body_tag=body["tag"], tool_tag=row["tag"], keep="back")
            stale, params = await get_plane(), await get_plane()
            require((await client.call_tool(name,stale)).isError, "stale datum accepted")
        result = await client.call_tool(name,params)
        await call(client,"nx_release")
        while state.exists():
            await asyncio.sleep(0.02)
        return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "root"):
        parser.add_argument("--" + key, required=True, type=Path)
    args = parser.parse_args()
    result = cycle.run(args.package, args.root, session=True, integrated=True, edit=sys.modules[__name__],
                       step_check=lambda *a: step.readback(*a, reference=False))
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 11, "receipt count")
    print(json.dumps(result, allow_nan=False))
