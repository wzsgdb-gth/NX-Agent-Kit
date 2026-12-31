"""Isolated NX verification of one explicit 1 mm chamfer or R1 fillet.

Only a new 20 x 12 x 5 metric box, top edge between (0,0,5) and (20,0,5).
The MCP client and NX independently resolve the edge from the endpoints.
Reuse the private file-cycle checks, then import a STEP copy in fresh NX.
"""
import argparse
import asyncio
import json
import math
from pathlib import Path
import sys
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify_file_cycle as cycle
import verify_step_roundtrip as step
from verify_workbuddy import call, require
from verify_workbuddy_edit import LISTEN


FINISH = r"""
    uncut = measured(False)
    solid = solid_ops.inspect(NXOpen, session, "nx_measure")
    body, = solid["bodies"]
    edge_list = solid_ops.inspect(NXOpen, session, "nx_list_edges:" + body["id"])
    if edge_list["snapshot"] != solid["snapshot"] or len(edge_list["edges"]) != 12:
        raise RuntimeError("incorrect test box topology")
    index, = [e["index"] for e in edge_list["edges"]
              if sorted(e["vertices_mm"]) == [[0, 0, 5], [20, 0, 5]]]
    job = dict(op="solid", kind="__KIND__", snapshot=solid["snapshot"],
               params=dict(target=body["id"], size=1, indices=[index]))

    def fixed_edge(candidate):
        sole()
        return (candidate == job and tasks.workspace() == workspace
                and not (workspace.parent / "live-default.json").exists()
                and solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"] == job["snapshot"])

    run_staged(folder, 2, job, fixed_edge, session)
    steps.append("__KIND__")
"""


# Insert the same endpoint checks in the two NX journals. Chamfer and fillet
# both have ten corners. The curved patch vs bevel and area distinguish them.
VERIFY = r"""
def verify_finish(body, row):
    section = [(0,0), (12,0), (12,5), (1,5), (0,4)]
    points = [(v.X, v.Y, v.Z) for e in body.GetEdges() for v in e.GetVertices()]
    if len(points) != 30:
        raise RuntimeError("wrong number of edge endpoints")
    for x in (0, 20):
        for y, z in section:
            corner = (x, y, z)
            if sum(all(abs(a-b) < 0.001 for a,b in zip(p, corner)) for p in points) != 3:
                raise RuntimeError("unexpected finished edge location")
    curved = [f for f in body.GetFaces() if f.SolidFaceType != NXOpen.Face.FaceType.Planar]
    if len(curved) != int(__BLEND__):
        raise RuntimeError("unexpected curved face count")
    if curved:
        uf = NXOpen.UF.UFSession.GetUFSession()
        _, p, d, _, r, _, _ = uf.Modeling.AskFaceData(curved[0].Tag)
        if max(abs(p[1]-1), abs(p[2]-4), abs(r-1), abs(abs(d[0])-1)) > 0.001:
            raise RuntimeError("expected R1 cylinder parallel to X at y=1, z=4")
        row["radius_mm"] = r
    row["section_yz_mm"] = section
"""


def replace_once(template, anchor, text):
    require(template.count(anchor) == 1, "unexpected NX harness layout")
    return template.replace(anchor, text)


class Finish:
    def __init__(self, kind):
        require(kind in ("blend", "chamfer"), "unsupported finish")
        self.kind = kind
        self.blend = kind == "blend"
        self.tool = "nx_edge_blend" if self.blend else "nx_chamfer"
        self.dynamic = {self.tool, "nx_list_bodies", "nx_release", "nx_list_edges"}
        # Remove one unit square less a quarter-circle, or a right triangle,
        # from each end. Replace two 1 mm strips along the 20 mm long edge.
        removed = 1 - math.pi / 4 if self.blend else 0.5
        length = math.pi / 2 if self.blend else math.sqrt(2)
        self.volume = 1200 - 20 * removed
        self.area = 800 - 2 * removed - 20 * (2 - length)

    def configure(self, args, calls, extra):
        require(calls[1] == ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])),
                "wrong box fixture")
        args.extend(["--live", "--inspect", "--edit"])
        calls.insert(2, (self.tool, {}))
        extra.update(self.dynamic | {"nx_status"})

    def initial(self, tools):
        return sorted(set(tools) - self.dynamic)

    def journal(self, template):
        ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
        listen = replace_once(LISTEN, '"hole"', repr(self.kind))
        text = replace_once(template, ready, ready + listen)
        text = replace_once(text, "def cycle():", VERIFY + "\ndef cycle():")
        text = replace_once(text, "    def measured():", "    def measured(finished=True):")
        start, stop = '        volume = 1200 - 20 * math.pi', '        if (topology not in allowed'
        require(text.count(start) == text.count(stop) == 1, "measurement template drift")
        text = text[:text.index(start)] + f"""
        topology = (row["face_count"], row["edge_count"])
        volume = {self.volume!r} if finished else 1200
        area = {self.area!r} if finished else 800
        allowed = [(7, 15)] if finished else [(6, 12)]
        if finished:
            verify_finish(list(part.Bodies)[0], row)
""" + text[text.index(stop):]
        initial = "    initial = measured()"
        text = replace_once(text, initial, FINISH + initial)
        text = replace_once(text, "return dict(operations=steps,", "return dict(uncut=uncut, edge_index=index, operations=steps,")
        return text.replace("__KIND__", self.kind).replace("__BLEND__", str(self.blend))

    async def stage(self, client, folder, proc):
        from core_migration import read_catalog
        from migration_schema import compare

        home = folder / ".nxak-v2"
        state = home / "live-default.json"
        pending = home / "pending-task.json"
        async with asyncio.timeout(10):
            while not state.exists() or not state.stat().st_size:
                require(proc.poll() is None, "private listener stopped")
                await asyncio.sleep(0.02)
        require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
                "invalid listener state")
        async with asyncio.timeout(20):
            menu = await client.list_tools()
            schemas = {t.name: t.inputSchema for t in menu.tools}
            require(not menu.nextCursor and self.dynamic <= schemas.keys(), "missing finish menu")
            catalog, _ = read_catalog(HERE.parents[1] / "docs/tools.json")
            require(compare(catalog[self.tool], schemas[self.tool])["equal"], "input mismatch")
            status = await call(client, "nx_status")
            require(status["connected"] is True and status["work_part"] is True, "no test part")
            listing = await call(client, "nx_list_bodies")
            body, = listing["objects"]
            require(listing["status"] == "success" and body["kind"] == "body" and body["id"],
                    "expected one test body")
            edges = await call(client, "nx_list_edges", body_id=body["id"])
            require(edges["count"] == 12 and not edges["partial"], "wrong edge list")
            edge, = [e for e in edges["edges"]
                     if sorted(e["vertices_mm"]) == [[0, 0, 5], [20, 0, 5]]]
            params = dict(body_id=body["id"], edge_indices=[edge["index"]])
            params["radius" if self.blend else "offset"] = 1
            response = await client.call_tool(self.tool, params)
            require(not response.isError and response.structuredContent["state"] == "pending_manual_review"
                    and response.structuredContent["model_modified"] is False and pending.is_file()
                    and state.exists(), "finish not staged")
            released = await call(client, "nx_release")
            require(released["release_requested"] is True and released["model_modified"] is False,
                    "listener release rejected")
            while state.exists():
                require(proc.poll() is None, "NX stopped before release")
                await asyncio.sleep(0.02)
            offline = await client.list_tools()
            require(not offline.nextCursor and not self.dynamic.intersection(t.name for t in offline.tools),
                    "finish menu still live")
        return response

    def step_journal(self):
        text = replace_once(step.JOURNAL, "import NXOpen.UF", "import NXOpen.UF\n" + VERIFY)
        start, stop = "    vertices = sorted(", "    result = dict(measurement=row,"
        require(text.count(start) == text.count(stop) == 1, "STEP template drift")
        text = text[:text.index(start)] + "    verify_finish(body, row)\n" + text[text.index(stop):]
        return text.replace("__BLEND__", str(self.blend))

    def check(self, row, tube=False, plate=False, *, blind=False):
        require(not tube and not plate and not blind, "wrong STEP geometry check")
        require(row["face_count"] == 7 and row["edge_count"] == 15
                and row["section_yz_mm"] == [[0, 0], [12, 0], [12, 5], [1, 5], [0, 4]]
                and abs(row.get("radius_mm", 0) - int(self.blend)) < 0.001
                and abs(row["volume_mm3"] - self.volume) < 0.001
                and abs(row["area_mm2"] - self.area) < 0.001
                and all(abs(a-b) < 0.005 for a, b in zip(
                    row["bounds_mm"], [0, 0, 0, 20, 12, 5], strict=True)),
                "unexpected finished geometry")

    def readback(self, capture, v2, root, source, digest):
        # Keep the same fresh-process runner, pinned input and cleanup rules.
        with patch.object(step, "JOURNAL", self.step_journal()), patch.object(step, "check_geometry", self.check):
            return step.readback(capture, v2, root, source, digest, reference=False)


def run(package, root, kind):
    hooks = Finish(kind)
    result = cycle.run(package, root, session=True, integrated=True, edit=hooks,
                       step_check=hooks.readback)
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 10,
            "missing task receipts")
    hooks.check(result["before_save"])
    hooks.check(result["after_reopen"])
    return dict(result, finish=hooks.tool, size_mm=1, released_before_execution=True,
                foreground_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--kind", choices=("chamfer", "blend"), required=True)
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
