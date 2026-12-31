"""Isolated WorkBuddy shell check. One reviewed inward 1 mm top or bottom opening.

Start from the file-cycle box (20 x 12 x 5 mm). The client filters the chosen face
by position. NX independently resolves its face index. Verify the original
solid, both PRT reopens and a separate STEP import in a fresh NX process.
"""
import argparse
import asyncio
import json
from pathlib import Path
import sys
from unittest.mock import patch


# Shared by the private modeling and STEP journals. A true top opening has
# two perimeter loops on z=5, and the inner bottom lies on z=1.
PROBE = r"""
# Reflect only the validation coordinates for a bottom opening.
def depth_coordinate(z):
    return 5 - z if __BOTTOM__ else z


def plane(face):
    uf = NXOpen.UF.UFSession.GetUFSession()
    kind, p, direction, _, _, _, _ = uf.Modeling.AskFaceData(face.Tag)
    axes = [i for i in range(3) if abs(abs(direction[i])-1) < 1e-8]
    if kind != 22 or len(axes) != 1:
        raise RuntimeError("expected axis-aligned planar faces")
    axis, = axes
    return axis, depth_coordinate(p[axis]) if axis == 2 else p[axis]


def check_points(edges, expected, multiplicity):
    points = [(v.X, v.Y, depth_coordinate(v.Z)) for edge in edges for v in edge.GetVertices()]
    if len(points) != len(expected)*multiplicity:
        raise RuntimeError("wrong vertex count")
    for corner in expected:
        if sum(all(abs(a-b) < 0.001 for a,b in zip(p,corner)) for p in points) != multiplicity:
            raise RuntimeError("unexpected inner or outer vertex")


def probe_shell(body, row):
    if not body.IsSolidBody:
        raise RuntimeError("expected a solid shell")
    positions = [[], [], []]
    top = []
    for face in body.GetFaces():
        axis, value = plane(face)
        positions[axis].append(value)
        if axis == 2 and abs(value-5) < 0.001:
            top.append(face)
    x, y, z = [sorted(coords) for coords in positions]
    for actual, expected in ((x,[0,1,19,20]), (y,[0,1,11,12]), (z,[0,1,5])):
        if len(actual) != len(expected) or not all(abs(a-b) < 0.001 for a,b in zip(actual,expected)):
            raise RuntimeError("wrong inner or outer planes")
    rim, = top
    corners = [(a,b,c) for a in (0,20) for b in (0,12) for c in (0,5)]
    corners += [(a,b,c) for a in (1,19) for b in (1,11) for c in (1,5)]
    check_points(body.GetEdges(), corners, 3)
    check_points(rim.GetEdges(), [p for p in corners if p[2] == 5], 2)
    row.update(bottom_mm=z[1]-z[0], cavity_depth_mm=z[2]-z[1],
               opening_mm=[x[2]-x[1], y[2]-y[1]], opening_z_mm=depth_coordinate(z[2]),
               walls_mm=[x[1]-x[0], x[3]-x[2], y[1]-y[0], y[3]-y[2]])
"""


SHELL = r"""
    stock = measured(False)
    def shell_job():
        body, = list(sole().Bodies)
        index, = [i for i, face in enumerate(body.GetFaces())
                  if plane(face)[0] == 2 and abs(plane(face)[1]-5) < 0.001]
        state = solid_ops.inspect(NXOpen, session, "nx_measure")
        return dict(op="workshop", kind="shell", snapshot=state["snapshot"],
                    params=dict(target=str(body.Tag), index=index, thickness=1))
    job = shell_job()

    def fixed_shell(candidate):
        return (tasks.workspace() == workspace and candidate == job == shell_job()
                and not (workspace.parent / "live-default.json").exists())

    run_staged(folder, 2, job, fixed_shell, session)
    steps.append("shell")
    removed_index = job["params"]["index"]
"""


def once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError("unexpected private journal layout")
    return text.replace(anchor, replacement)


class Shell:
    tool = "nx_shell"
    kind = "shell"
    dynamic = {tool, "nx_release", "nx_list_bodies", "nx_list_faces", "nx_select_topology"}

    def __init__(self, listener, bottom):
        self.bottom = bottom
        self.listener = listener

    def configure(self, args, calls, extra):
        if calls[1] != ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])):
            raise ValueError("unexpected starting block")
        args.extend(["--live", "--inspect", "--edit", "--queries"])
        calls.insert(2, (self.tool, {}))
        extra.update(self.dynamic | {"nx_status"})

    def initial(self, tools):
        return sorted(set(tools) - self.dynamic)

    def journal(self, template):
        ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
        listen = once(self.listener, '== "hole"', '== "shell"')
        text = once(template, ready, ready + listen)
        text = once(text, "def cycle():", PROBE.replace("__BOTTOM__", str(self.bottom)) + "\ndef cycle():")
        text = once(text, "    def measured():", "    def measured(hollow=True):")
        start, end = "        volume = 1200 - 20 * math.pi", "        if (topology not in allowed"
        if text.count(start) != 1 or text.count(end) != 1:
            raise ValueError("unexpected geometry template")
        text = text[:text.index(start)] + """
        topology = (row["face_count"], row["edge_count"])
        volume = 1200 - 18*10*4 if hollow else 1200
        area = 800 + 2*(18+10)*4 if hollow else 800
        allowed = [(11,24)] if hollow else [(6,12)]
        if hollow:
            probe_shell(list(part.Bodies)[0], row)
""" + text[text.index(end):]
        text = once(text, "    initial = measured()", SHELL + "    initial = measured()")
        return once(text, "return dict(operations=steps,",
                    "return dict(original=stock, removed_index=removed_index, operations=steps,")

    async def stage(self, client, folder, proc):
        from verify_workbuddy import call, require

        home = folder / ".nxak-v2"
        state = home / "live-default.json"
        async with asyncio.timeout(10):
            while not state.exists() or not state.stat().st_size:
                require(proc.poll() is None, "NX stopped before private listener startup")
                await asyncio.sleep(0.02)
        require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
                "invalid private listener")
        async with asyncio.timeout(20):
            menu = await client.list_tools()
            require(not menu.nextCursor and self.dynamic <= {t.name for t in menu.tools},
                    "missing shell selection tools")
            status = await call(client, "nx_status")
            require(status["connected"] is True and status["work_part"] is True, "no test part")
            listing = await call(client, "nx_list_bodies")
            body, = listing["objects"]
            require(listing["status"] == "success" and body["kind"] == "body" and body["id"],
                    "expected a single test body")
            key = body["id"]
            faces = await call(client, "nx_list_faces", body_id=key)
            position = 0 if self.bottom else 5
            selected = await call(client, "nx_select_topology", body_id=key, kind="face",
                                  axis="z", position=position)
            require(not faces["partial"] and faces["count"] == 6 and not selected["partial"]
                    and selected["count"] == 1 and faces["snapshot"] == selected["snapshot"],
                    "ambiguous or stale top face")
            top, = selected["items"]
            face, = [f for f in faces["faces"] if f["index"] == top["index"]]
            require(abs(top["position_mm"] - position) < 0.001 and face["edges"] == 4,
                    "unexpected top face")
            args = dict(body_id=key, thickness=1, remove_face_index=face["index"], inward=True)
            reply = await client.call_tool(self.tool, args)
            require(not reply.isError and reply.structuredContent["state"] == "pending_manual_review"
                    and reply.structuredContent["model_modified"] is False and state.exists()
                    and (home / "pending-task.json").is_file(), "shell not staged")
            released = await call(client, "nx_release")
            require(released["release_requested"] is True and released["model_modified"] is False,
                    "listener release rejected")
            while state.exists():
                require(proc.poll() is None, "NX stopped before release")
                await asyncio.sleep(0.02)
            offline = await client.list_tools()
            require(not offline.nextCursor and not self.dynamic.intersection(t.name for t in offline.tools),
                    "shell still available after release")
        return reply


def check(row, tube=False, plate=False, *, blind=False, bottom=False):
    if tube or plate or blind or row["face_count"] != 11 or row["edge_count"] != 24:
        raise RuntimeError("wrong hollow box topology")
    expected = [480, 1024, 1, 4, 0 if bottom else 5, 18, 10, 1, 1, 1, 1]
    observed = [row["volume_mm3"], row["area_mm2"], row["bottom_mm"], row["cavity_depth_mm"],
                row["opening_z_mm"], *row["opening_mm"], *row["walls_mm"]]
    if (not all(abs(a-b) < 0.001 for a,b in zip(observed, expected, strict=True))
            or not all(abs(a-b) < 0.005 for a,b in zip(row["bounds_mm"], [0,0,0,20,12,5], strict=True))):
        raise RuntimeError("wrong hollow box dimensions or mass properties")


def step_journal(template, bottom):
    text = once(template, "import NXOpen.UF", "import NXOpen.UF\n" + PROBE.replace("__BOTTOM__", str(bottom)))
    start, end = "    vertices = sorted(", "    result = dict(measurement=row,"
    if text.count(start) != 1 or text.count(end) != 1:
        raise ValueError("unexpected STEP template")
    return text[:text.index(start)] + "    probe_shell(body, row)\n" + text[text.index(end):]


def run(package, root, bottom=False):
    from functools import partial
    here = Path(__file__).resolve().parent
    if not (here / "verify_file_cycle.py").is_file():
        here = (package / "tools/preview7").resolve(strict=True)
    sys.path.insert(0, str(here))
    import verify_file_cycle as cycle
    import verify_step_roundtrip as step
    from verify_workbuddy_edit import LISTEN

    def readback(capture, v2, selected, source, digest):
        with patch.object(step, "JOURNAL", step_journal(step.JOURNAL, bottom)), patch.object(step, "check_geometry", partial(check, bottom=bottom)):
            return step.readback(capture, v2, selected, source, digest, reference=False)

    result = cycle.run(package, root, session=True, integrated=True, edit=Shell(LISTEN, bottom), step_check=readback)
    if (result["verified_session_receipts"] != 10 or result["mcp_status_pairs"] != 10
            or result["step_solid_records"] != 1 or not result["step_reopen"]["step_unchanged"]):
        raise RuntimeError("missing shell receipts or STEP check")
    for row in (result["before_save"], result["after_reopen"], result["step_reopen"]["measurement"]):
        check(row, bottom=bottom)
    return dict(result, opening="bottom" if bottom else "top", live_bound_shell=True, released_before_execution=True,
                foreground_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--bottom", action="store_true")
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
