"""Isolated fixed sheet loft and thicken through two reviewed V2 MCP requests."""
import argparse
import asyncio
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import verify_file_cycle as cycle
from verify_workbuddy import call, require
from verify_workbuddy_edit import LISTEN
from verify_workbuddy_shell import once


kind = "thicken"
pre_ops = ["loft"]
step_records = 2
dynamic = {"nx_loft", "nx_thicken", "nx_list_bodies", "nx_release"}


def configure(args, calls, extra):
    require(calls[1] == ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])),
            "unexpected original block")
    args.extend(["--live", "--inspect", "--edit"])
    calls[2:2] = [("nx_loft", {}), ("nx_thicken", {})]
    extra.update(dynamic | {"nx_status"})


def initial(tools):
    return sorted(set(tools) - dynamic)


async def stage_named(name, client, folder, proc):
    args = {
        "nx_loft": dict(profiles=[dict(r=10, center=[60, 0, z]) for z in (0, 20)], body="sheet"),
        "nx_thicken": dict(thickness=1),
    }[name]
    home = folder / ".nxak-v2"
    state = home / "live-default.json"
    async with asyncio.timeout(10):
        while not state.exists() or not state.stat().st_size:
            require(proc.poll() is None, "NX stopped before listener startup")
            await asyncio.sleep(0.02)
    require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
            "invalid private listener")
    async with asyncio.timeout(20):
        try:
            menu = await client.list_tools()
            require(not menu.nextCursor and dynamic <= {t.name for t in menu.tools},
                    "missing surface tools")
            status = await call(client, "nx_status")
            require(status["connected"] is True and status["work_part"] is True, "no test part")
            listing = await call(client, "nx_list_bodies")
            require(listing["status"] == "success" and listing["objects"], "missing fixture")
            reply = await client.call_tool(name, args)
            require(not reply.isError and reply.structuredContent["state"] == "pending_manual_review"
                    and reply.structuredContent["model_modified"] is False and state.exists()
                    and (home / "pending-task.json").is_file(), name + " not staged")
        finally:
            released = await call(client, "nx_release")
            require(released["release_requested"] is True and released["model_modified"] is False,
                    "listener release rejected")
        while state.exists():
            require(proc.poll() is None, "NX stopped before release")
            await asyncio.sleep(0.02)
        offline = await client.list_tools()
        require(not offline.nextCursor and not dynamic.intersection(t.name for t in offline.tools),
                "surface tools still available after release")
    return reply


MEASURE = r"""
    def measured():
        sole()
        rows = solid_ops.inspect(NXOpen, session, "nx_measure")["bodies"]
        block, tube = sorted(rows, key=lambda r: r["bounds_mm"][0])
        if (not math.isclose(block["volume_mm3"], 1200, abs_tol=0.001)
                or not math.isclose(block["area_mm2"], 800, abs_tol=0.001)
                or not all(abs(a-b) < 0.001 for a,b in zip(block["bounds_mm"], [0,0,0,20,12,5]))):
            raise RuntimeError("original block changed")
        # Sheet orientation can select either side of the radius-10 cylinder.
        volume, area = tube["volume_mm3"], tube["area_mm2"]
        matches = [k for k in (19, 21) if math.isclose(volume, 20*k*math.pi, rel_tol=0.0005)
                   and math.isclose(area, 42*k*math.pi, rel_tol=0.0005)]
        bounds = tube["bounds_mm"]
        # UF bounding boxes include padding on spline surfaces. Measure the actual rims.
        body, = [b for b in sole().Bodies if str(b.Tag) == tube["id"]]
        rims = sorted((e.GetVertices()[0].Z, e.GetLength() / (2*math.pi))
                      for e in body.GetEdges())
        expected = [(z, r) for z in (0, 20) for r in (10, 11)]
        if matches == [19]:
            expected = [(z, r) for z in (0, 20) for r in (9, 10)]
        rims.sort(key=lambda pair: (round(pair[0], 3), pair[1]))
        if (len(matches) != 1 or bounds[0] <= 20 or len(rims) != 4
                or abs(bounds[0]+bounds[3]-120) > 0.01 or abs(bounds[1]+bounds[4]) > 0.01
                or any(abs(z-h)>0.01 or abs(r-r0)>0.01 for (z,r),(h,r0) in zip(rims, expected))):
            raise RuntimeError("unexpected tube mass or location: %r" % tube)
        return dict(volume_mm3=volume, area_mm2=area, bounds_mm=bounds,
                    rims_z_r_mm=rims, inner_radius_mm=(matches[0]-1)//2, block_volume_mm3=block["volume_mm3"])

"""

INSERT = r"""
    profiles = [dict(x=60, y=0, z=z, r=10) for z in (0,20)]
    loft = dict(op="workshop", kind="loft", params=dict(profiles=profiles, body="sheet"), snapshot=None)

    def fixed_loft(candidate):
        return (candidate == loft and tasks.workspace() == workspace and len(list(sole().Bodies)) == 1
                and not workshop.sheets(sole()) and not (workspace.parent / "live-default.json").exists())

    run_staged(folder, 2, loft, fixed_loft, session)
    steps.append("loft")

    def thicken_job():
        data = workshop.sheet_data(sole())
        sheet, = data["sheets"]
        return dict(op="workshop", kind="thicken", snapshot=data["snapshot"],
                    params=dict(target=sheet["id"], thickness=1, reverse=False))

    thicken = thicken_job()

    def fixed_thicken(candidate):
        return (candidate == thicken == thicken_job() and tasks.workspace() == workspace
                and not (workspace.parent / "live-default.json").exists())

    run_staged(folder, 3, thicken, fixed_thicken, session)
    steps.append("thicken")
"""


def journal(template):
    listen = once(LISTEN, 'if expected.get("kind") == "hole":',
                  'if expected.get("kind") in ("loft", "thicken"):')
    listen = once(listen, 'index != 2', 'index != (2 if expected["kind"] == "loft" else 3)')
    ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
    text = once(template, ready, ready + listen)
    text = text[:text.index("    def measured():")] + MEASURE + text[text.index('    perform("new")'):]
    return once(text, "    initial = measured()", INSERT + "    initial = measured()")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    result = cycle.run(args.package, args.root, session=True, integrated=True, edit=sys.modules[__name__])
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 11, "missing receipt")
    require(result["before_save"]["inner_radius_mm"] == result["after_reopen"]["inner_radius_mm"],
            "thickening direction changed on reopen")
    print(json.dumps(result, sort_keys=True))
