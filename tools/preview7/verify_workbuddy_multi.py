"""Private three-body fixture for the integrated 07.44 runtime. No foreground tickets."""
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

tool = "nx_unite"
kind = "unite_many"
pre_ops = ["box", "box"]
dynamic = {"nx_list_bodies", "nx_check_body", "nx_min_distance", "nx_interference",
           "nx_unite", "nx_release"}

UNION = """
    for x in (0, 14):
        params = dict(origin=[x,0,0],l=6,w=12,h=5)
        job = dict(op="solid",kind="box",snapshot=None,params=params)
        run_staged(folder, len(steps), job,
                   lambda candidate: candidate == job and len(list(sole().Bodies)) == len(steps)-1,
                   session)
        steps.append("box")
    solids = solid_ops.inspect(NXOpen, session, "nx_measure")
    by_x = {round(r["bounds_mm"][0]):r["id"] for r in solids["bodies"]}
    if set(by_x) != {0,5,14} or len(solids["bodies"]) != 3:
        raise RuntimeError("invalid operands")
    job = dict(op="solid", kind="unite_many", snapshot=solids["snapshot"],
               params=dict(target=by_x[5], tools=[by_x[0],by_x[14]]))
    def fixed_union(candidate):
        sole()
        return (candidate == job and not (workspace.parent / "live-default.json").exists()
                and solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"] == job["snapshot"])
    run_staged(folder, 4, job, fixed_union, session)
    steps.append("unite_many")
"""


def journal(template):
    ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
    initial = '    initial = measured()'
    first = 'params=dict(origin=[0,0,0],l=20,w=12,h=5)'
    for key in (ready, initial, first):
        require(template.count(key) == 1, "file-cycle template changed")
    listen = LISTEN.replace('== "hole"', '== "unite_many"').replace("index != 2", "index != 4")
    return (template.replace(ready,ready+listen)
            .replace(first,'params=dict(origin=[5,0,0],l=10,w=12,h=5)')
            .replace(initial, UNION+initial))


def configure(args, calls, extra):
    args.extend(["--live", "--inspect", "--edit", "--queries"])
    calls[1:2] = [("nx_box",dict(l=length,w=12,h=5,origin=[x,0,0]))
                  for x,length in ((5,10), (0,6), (14,6))]
    calls.insert(4, (tool, {}))
    extra.update(dynamic)


def initial(tools):
    return sorted(set(tools)-dynamic)


async def stage(client, folder, proc):
    state = folder / ".nxak-v2/live-default.json"
    async with asyncio.timeout(10):
        while not state.exists() or not state.stat().st_size:
            require(proc.poll() is None, "listener stopped")
            await asyncio.sleep(0.02)
    async with asyncio.timeout(22):
        require(dynamic <= {t.name for t in (await client.list_tools()).tools}, "incomplete menu")
        async def bodies():
            result = await call(client,"nx_list_bodies")
            rows = {}
            for item in result["objects"]:
                data = await call(client,"nx_check_body",body_id=item["id"])
                rows[round(data["bbox_mm"][0])] = item
            require(set(rows) == {0,5,14}, "unexpected operands")
            return rows
        stale = await bodies()
        current = await bodies()
        def pair(rows, left, right):
            return dict(tag1=rows[left]["tag"], tag2=rows[right]["tag"])
        require((await client.call_tool("nx_min_distance",pair(stale,0,14))).isError,
                "stale pair accepted")
        gap = await call(client,"nx_min_distance",**pair(current,0,14))
        require(abs(gap["distance_mm"] - 8) < 0.001, "wrong gap")
        checks = []
        for right, expected in ((14,"separated"),(5,"overlapping")):
            result = await call(client,"nx_interference",**pair(current,0,right))
            require(result["contact_state"] == expected and result["solid_overlap_verified"] is False,
                    "wrong face analysis")
            checks.append(expected)
        req = dict(target_body_id=current[5]["id"], tool_body_ids=[current[x]["id"] for x in (0,14)])
        response = await client.call_tool(tool,req)
        require(not response.isError and response.structuredContent["state"] == "pending_manual_review",
                "union not staged")
        await call(client,"nx_release")
        while state.exists():
            await asyncio.sleep(0.02)
        (folder/"measurements.json").write_text(json.dumps(dict(gap_mm=gap["distance_mm"],
            face_analysis=checks, stale_pair_rejected=True)))
        return response


def readback(capture,v2,root,source,digest):
    report = step.readback(capture,v2,root,source,digest,reference=False)
    report["selection"] = json.loads((source.parents[2]/"measurements.json").read_bytes())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("root","package"):
        parser.add_argument("--"+name, type=Path, required=True)
    args = parser.parse_args()
    result = cycle.run(args.package,args.root,session=True,integrated=True,edit=sys.modules[__name__],
                       step_check=readback)
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 12,
            "missing receipts")
    print(json.dumps(result,allow_nan=False))
