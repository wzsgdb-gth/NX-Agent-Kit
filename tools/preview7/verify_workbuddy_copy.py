"""Private NX + WorkBuddy check: one 10 x 12 x 5 box and one copy at X=12.

Use from tools/preview7 in a trusted developer checkout. No input part,
arbitrary job or existing queue. Read STEP in a second fresh NX process.
"""
import argparse
import asyncio
import json
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify_file_cycle as cycle
import verify_step_roundtrip as step
from verify_workbuddy import call, require
from verify_workbuddy_edit import LISTEN
from verify_workbuddy_finish import replace_once


tool = "nx_linear_pattern"
kind = "linear"
step_records = 2
dynamic = {tool, "nx_list_bodies", "nx_check_body", "nx_release"}


# Run in both private NX processes. A padded UF bounding box after STEP
# import must not change the measured offsets or gap between exact vertices.
MEASURE = r"""
def measure_blocks(part, copied=True, imported=False):
    uf = NXOpen.UF.UFSession.GetUFSession()
    bodies = list(part.Bodies)
    if len(bodies) != (2 if copied else 1) or any(not b.IsSolidBody for b in bodies):
        raise RuntimeError("unexpected solid count")
    rows = []
    for body in bodies:
        row = solid_ops.measure(uf, body)
        del row["id"]
        points = [(v.X, v.Y, v.Z) for e in body.GetEdges() for v in e.GetVertices()]
        if (len(points) != 24 or row["face_count"] != 6 or row["edge_count"] != 12
                or any(f.SolidFaceType != NXOpen.Face.FaceType.Planar for f in body.GetFaces())
                or not abs(row["volume_mm3"] - 600) < 0.001
                or not abs(row["area_mm2"] - 460) < 0.001):
            raise RuntimeError("unexpected block geometry")
        row["vertex_bounds_mm"] = [f(axis) for f in (min, max) for axis in zip(*points)]
        rows.append((row, points))
    rows.sort(key=lambda pair: pair[0]["vertex_bounds_mm"][0])
    for index, (row, points) in enumerate(rows):
        x = 12 * index
        expected = [x, 0, 0, x + 10, 12, 5]
        if (len(row["bounds_mm"]) != 6 or not all(abs(a-b) < (0.005 if imported else 0.001)
                for a,b in zip(row["bounds_mm"], expected))):
            raise RuntimeError("unexpected block bounds")
        for u in (x, x + 10):
            for v in (0, 12):
                for w in (0, 5):
                    corner = (u, v, w)
                    if sum(all(abs(a-b) < 0.001 for a,b in zip(p,corner)) for p in points) != 3:
                        raise RuntimeError("wrong corner or endpoint multiplicity")
    report = dict(bodies=[row for row, _ in rows], solid_count=len(rows))
    if copied:
        first, second = [row["vertex_bounds_mm"] for row, _ in rows]
        gap = second[0] - first[3]
        pitch = second[0] - first[0]
        if abs(gap - 2) >= 0.001 or abs(pitch - 12) >= 0.001:
            raise RuntimeError("incorrect linear copy spacing")
        report.update(gap_mm=gap, pitch_mm=pitch)
    return report
"""


COPY = r"""
    original = measure_blocks(sole(), copied=False)
    solid = solid_ops.inspect(NXOpen, session, "nx_measure")
    body, = solid["bodies"]
    job = dict(op="solid", kind="linear", snapshot=solid["snapshot"],
               params=dict(target=body["id"], axis="X", count=2, spacing=12, reverse=False))

    def fixed_copy(candidate):
        sole()
        return (candidate == job and tasks.workspace() == workspace
                and not (workspace.parent / "live-default.json").exists()
                and solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"] == job["snapshot"])

    run_staged(folder, 2, job, fixed_copy, session)
    steps.append("linear")
    after = solid_ops.inspect(NXOpen, session, "nx_measure")
    retained, = [r for r in after["bodies"] if r["id"] == body["id"]]
    if abs(retained["bounds_mm"][0]) >= 0.001:
        raise RuntimeError("original moved")
"""


def journal(template, *, mirror=False):
    ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
    listen = replace_once(LISTEN, '== "hole"', '== "linear"')
    text = replace_once(template, ready, ready + listen)
    text = replace_once(text, "def cycle():", MEASURE + "\ndef cycle():")
    start, stop = "    def measured():", '    perform("new")'
    require(text.count(start) == text.count(stop) == 1, "file geometry harness changed")
    text = text[:text.index(start)] + "    def measured():\n        return measure_blocks(sole())\n\n" + text[text.index(stop):]
    text = replace_once(text, "params=dict(origin=[0,0,0],l=20,w=12,h=5)",
                        "params=dict(origin=[0,0,0],l=10,w=12,h=5)")
    text = replace_once(text, "    initial = measured()", COPY + "    initial = measured()")
    if mirror:
        text = replace_once(text, '== "linear"', '== "mirror"')
        text = replace_once(text, 'kind="linear"', 'kind="mirror"')
        text = replace_once(text, 'axis="X", count=2, spacing=12, reverse=False', 'plane="YZ", shift=11')
        text = replace_once(text, 'steps.append("linear")', 'steps.append("mirror")')
    return replace_once(text, "return dict(operations=steps,", "return dict(original=original, operations=steps,")


def configure(args, calls, extra, *, tool=tool, dynamic=dynamic):
    require(calls[1] == ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])),
            "unexpected cycle fixture")
    args.extend(["--live", "--inspect", "--edit"])
    calls[1] = ("nx_box", dict(l=10, w=12, h=5, origin=[0, 0, 0]))
    calls.insert(2, (tool, {}))
    extra.update(dynamic | {"nx_status"})


def initial(tools, *, dynamic=dynamic):
    return sorted(set(tools) - dynamic)


async def stage(client, folder, proc, *, tool=tool, dynamic=dynamic):
    home = folder / ".nxak-v2"
    state = home / "live-default.json"
    async with asyncio.timeout(10):
        while not state.exists() or not state.stat().st_size:
            require(proc.poll() is None, "private listener stopped")
            await asyncio.sleep(0.02)
    require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
            "invalid private listener")
    async with asyncio.timeout(20):
        menu = await client.list_tools()
        require(not menu.nextCursor and dynamic <= {t.name for t in menu.tools}, "missing copy tools")
        status = await call(client, "nx_status")
        require(status["connected"] is True and status["work_part"] is True, "no test part")
        listing = await call(client, "nx_list_bodies")
        body, = listing["objects"]
        require(listing["status"] == "success" and body["kind"] == "body" and body["id"],
                "expected one test body")
        source = await call(client, "nx_check_body", body_id=body["id"])
        require(abs(source["volume_mm3"] - 600) < 0.001 and all(
            abs(a-b) < 0.001 for a,b in zip(source["bbox_mm"], [0, 0, 0, 10, 12, 5], strict=True)),
            "wrong source block")
        if tool == "nx_mirror_body":
            args = dict(body_tag=body["tag"], plane_origin=[11, 0, 0], plane_normal=[-1, 0, 0])
        else:
            plan = await call(client, "nx_pattern_plan", count=2, type="linear", step=[12, 0, 0],
                              shape=dict(kind="box", l=10, w=12, h=5))
            require(plan["state"] == "plan_only" and not plan["submitted"]
                    and plan["copy"]["tool"] == tool and plan["origins_mm"] == [[0,0,0],[12,0,0]]
                    and not (home / "pending-task.json").exists(), "invalid copy plan")
            args = dict(body_id=body["id"], **plan["copy"]["arguments"])
        response = await client.call_tool(tool, args)
        require(not response.isError and response.structuredContent["state"] == "pending_manual_review"
                and response.structuredContent["model_modified"] is False
                and (home / "pending-task.json").is_file() and state.exists(), "copy not staged")
        released = await call(client, "nx_release")
        require(released["release_requested"] is True and released["model_modified"] is False,
                "listener release rejected")
        while state.exists():
            require(proc.poll() is None, "NX stopped before release")
            await asyncio.sleep(0.02)
        offline = await client.list_tools()
        require(not offline.nextCursor and not dynamic.intersection(t.name for t in offline.tools),
                "copy menu still live")
    return response


def step_journal():
    text = replace_once(step.JOURNAL, "import NXOpen.UF", "import NXOpen.UF\n" + MEASURE)
    text = replace_once(text, "len(list(part.Bodies)) != 1", "len(list(part.Bodies)) != 2")
    start, stop = "    body = list(part.Bodies)[0]", "    result = dict(measurement=row,"
    require(text.count(start) == text.count(stop) == 1, "STEP geometry harness changed")
    text = text[:text.index(start)] + """
    if dest.exists():
        raise RuntimeError("unexpected save during import")
    row = measure_blocks(part, imported=True)
""" + text[text.index(stop):]
    return replace_once(text, "measurement=row, solid_count=1", "measurement=row, solid_count=2")


def check(row, tube=False, plate=False, *, blind=False):
    require(not (tube or plate or blind) and row["solid_count"] == len(row["bodies"]) == 2
            and abs(row["gap_mm"] - 2) < 0.001 and abs(row["pitch_mm"] - 12) < 0.001,
            "wrong linear pattern")
    for x, body in zip((0, 12), row["bodies"], strict=True):
        require(body["face_count"] == 6 and body["edge_count"] == 12
                and abs(body["volume_mm3"] - 600) < 0.001 and abs(body["area_mm2"] - 460) < 0.001
                and all(abs(a-b) < 0.001 for a,b in zip(
                    body["vertex_bounds_mm"], [x, 0, 0, x + 10, 12, 5], strict=True)),
                "wrong original or copy")


def readback(capture, v2, root, source, digest):
    with patch.object(step, "JOURNAL", step_journal()), patch.object(step, "check_geometry", check):
        return step.readback(capture, v2, root, source, digest, reference=False)


def run(package, root, mirror=False):
    from functools import partial
    from types import SimpleNamespace
    name = "nx_mirror_body" if mirror else tool
    menu = (dynamic - {tool}) | {name} if mirror else dynamic | {"nx_pattern_plan"}
    hooks = SimpleNamespace(tool=name, step_records=step_records, kind="mirror" if mirror else kind,
                            configure=partial(configure, tool=name, dynamic=menu),
                            initial=partial(initial, dynamic=menu),
                            journal=partial(journal, mirror=mirror),
                            stage=partial(stage, tool=name, dynamic=menu))
    result = cycle.run(package, root, session=True, integrated=True, edit=hooks,
                       step_check=readback)
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 10
            and result["step_solid_records"] == step_records, "missing receipts or STEP solids")
    check(result["before_save"])
    check(result["after_reopen"])
    return dict(result, live_bound_linear=not mirror, live_bound_mirror=mirror, released_before_execution=True,
                foreground_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--mirror", action="store_true")
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
