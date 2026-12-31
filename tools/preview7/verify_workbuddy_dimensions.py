"""Private two-solid WorkBuddy cylinder parameter test with PRT and STEP readbacks.

Fixed geometry only. No input parts, existing queues, caller-supplied IDs or
arbitrary parameter values. Run from a trusted developer checkout.
"""
import argparse
import asyncio
import json
import math
from pathlib import Path
import sys
from unittest.mock import patch


CASES = {"diameter": {"d": 12}, "height": {"h": 15}, "both": {"d": 12, "h": 15}}


# Shared NX Python 3.7 checks. STEP may split the cylindrical wall, and
# imported UF bounding boxes may extend beyond the exact surface by 0.0025.
MEASURE = r"""
def measure_pair(part, diameter, height, imported=False):
    import math
    uf = NXOpen.UF.UFSession.GetUFSession()
    bodies = list(part.Bodies)
    if len(bodies) != 2 or any(not b.IsSolidBody for b in bodies):
        raise RuntimeError("expected two independent solids")
    rows = [(solid_ops.measure(uf, body), body) for body in bodies]
    rows.sort(key=lambda item: item[0]["bounds_mm"][0])
    (box, block), (cylinder, shaft) = rows
    def verify(row, bounds, volume, area):
        del row["id"]
        if (len(row["bounds_mm"]) != 6
                or not all(abs(a-b) < (0.005 if imported else 0.001)
                           for a, b in zip(row["bounds_mm"], bounds))
                or not abs(row["volume_mm3"] - volume) < 0.001
                or not abs(row["area_mm2"] - area) < 0.001):
            raise RuntimeError("incorrect dimensions or mass properties")
    verify(box, [0, 0, 0, 20, 12, 5], 1200, 800)
    if (box["face_count"] != 6 or box["edge_count"] != 12
            or any(f.SolidFaceType != NXOpen.Face.FaceType.Planar for f in block.GetFaces())):
        raise RuntimeError("box changed")
    points = [(v.X, v.Y, v.Z) for edge in block.GetEdges() for v in edge.GetVertices()]
    for x in (0, 20):
        for y in (0, 12):
            for z in (0, 5):
                if sum(all(abs(a-b) < 0.001 for a,b in zip(p,(x,y,z))) for p in points) != 3:
                    raise RuntimeError("box corner changed")
    r = diameter / 2.0
    verify(cylinder, [30-r,-r,0,30+r,r,height], math.pi*r*r*height, 2*math.pi*r*(r+height))
    planes, diameters = [], []
    for face in shaft.GetFaces():
        _, p, d, _, radius, _, sign = uf.Modeling.AskFaceData(face.Tag)
        if max(abs(d[0]), abs(d[1]), abs(abs(d[2])-1)) > 1e-8:
            raise RuntimeError("unexpected cylinder axis or cap direction")
        if face.SolidFaceType == NXOpen.Face.FaceType.Planar:
            planes.append(p[2])
        elif face.SolidFaceType == NXOpen.Face.FaceType.Cylindrical:
            if (sign != 1 or abs(p[0]-30) >= 0.001 or abs(p[1]) >= 0.001
                    or abs(2*radius-diameter) >= 0.001):
                raise RuntimeError("wrong external cylindrical surface")
            diameters.append(2*radius)
        else:
            raise RuntimeError("unexpected cylinder face")
    planes.sort()
    if (not diameters or len(planes) != 2 or abs(planes[0]) >= 0.001
            or abs(planes[1] - height) >= 0.001):
        raise RuntimeError("wrong cylinder end planes")
    cylinder.update(diameter_mm=diameters[0], height_mm=planes[1]-planes[0], end_planes_mm=planes)
    return dict(solid_count=2, box=box, cylinder=cylinder)
"""


CHANGE = r"""
    job = dict(op="solid", kind="cylinder", snapshot=None,
               params=dict(origin=[30,0,0], dir=[0,0,1], d=10, h=10))
    def fixed_cylinder(candidate):
        return (candidate == job and tasks.workspace() == workspace
                and len(list(sole().Bodies)) == 1)
    run_staged(folder, 2, job, fixed_cylinder, session)
    steps.append("cylinder")
    def baseline():
        pair = measure_pair(sole(), 10, 10)
        for body in ("box", "cylinder"):
            for field in ("area_mm2", "volume_mm3"):
                pair[body][field] = round(pair[body][field], 8)
        return pair
    original = baseline()
    key, = [str(f.Tag) for f in sole().Features if str(f.FeatureType).upper() == "CYLINDER"]

    def feature_snapshot():
        sole()
        return workshop.dimensions(solid_ops, NXOpen, session, key)["snapshot"]

    job = dict(op="workshop", kind="dimensions", params=dict(target=key, values=__VALUES__),
               snapshot=feature_snapshot())
    def fixed_change(candidate):
        return (candidate == job and tasks.workspace() == workspace
                and not (workspace.parent / "live-default.json").exists()
                and feature_snapshot() == job["snapshot"]
                and baseline() == original)
    run_staged(folder, 3, job, fixed_change, session)
    steps.append("dimensions")
"""


def once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError("unexpected verification template")
    return text.replace(anchor, replacement)


class Dimensions:
    kind = "dimensions"
    tool = "nx_set_param"
    pre_ops = ["cylinder"]
    step_records = 2
    dynamic = {tool, "nx_list_bodies", "nx_list_features", "nx_params", "nx_release"}

    def __init__(self, case, listener):
        self.values = CASES[case].copy()
        self.d = self.values.get("d", 10)
        self.h = self.values.get("h", 10)
        self.listener = listener

    def journal(self, template):
        ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
        listen = once(self.listener, '== "hole"', '== "dimensions"')
        listen = once(listen, "index != 2", "index != 3")
        text = once(template, ready, ready + listen)
        text = once(text, "def cycle():", MEASURE + "\ndef cycle():")
        start, stop = "    def measured():", '    perform("new")'
        if text.count(start) != 1 or text.count(stop) != 1:
            raise ValueError("file measurement harness changed")
        measure = f"    def measured():\n        return measure_pair(sole(), {self.d}, {self.h})\n\n"
        text = text[:text.index(start)] + measure + text[text.index(stop):]
        change = once(CHANGE, "__VALUES__", repr(self.values))
        text = once(text, "    initial = measured()", change + "    initial = measured()")
        return once(text, "return dict(operations=steps,", "return dict(original=original, operations=steps,")

    def configure(self, args, calls, extra):
        if calls[1] != ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])):
            raise ValueError("unexpected initial box")
        args.extend(["--live", "--inspect", "--edit", "--queries"])
        calls[2:2] = [("nx_cylinder", dict(origin=[30,0,0], dir=[0,0,1], d=10, h=10)),
                      (self.tool, {})]
        extra.update(self.dynamic | {"nx_status"})

    def initial(self, tools):
        return sorted(set(tools) - self.dynamic)

    async def stage(self, client, folder, proc):
        from verify_workbuddy import call, require

        state = folder / ".nxak-v2/live-default.json"
        async with asyncio.timeout(10):
            while not state.exists() or not state.stat().st_size:
                require(proc.poll() is None, "runner stopped before listener startup")
                await asyncio.sleep(0.02)
        require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
                "invalid listener path")
        async with asyncio.timeout(20):
            menu = await client.list_tools()
            require(not menu.nextCursor and self.dynamic <= {t.name for t in menu.tools},
                    "missing feature tools")
            status = await call(client, "nx_status")
            require(status["connected"] is True and status["work_part"] is True, "no test part")
            bodies = await call(client, "nx_list_bodies")
            require(bodies["status"] == "success" and len(bodies["objects"]) == 2,
                    "expected two test bodies")
            features = await call(client, "nx_list_features")
            require(features["status"] == "success", "incomplete feature list")
            item, = [r for r in features["objects"] if r.get("feature_type") == "CYLINDER"]
            key = item["id"]
            require(type(key) is str and key and not key.isdigit(), "expected temporary feature ID")
            before = await call(client, "nx_params", feature=key)
            require(before["values"]["d"] == 10 and before["values"]["h"] == 10,
                    "wrong original dimensions")
            reply = await client.call_tool(self.tool, dict(feature=key, values=self.values))
            require(not reply.isError and reply.structuredContent["state"] == "pending_manual_review"
                    and reply.structuredContent["model_modified"] is False and state.exists()
                    and (state.parent / "pending-task.json").is_file(), "change not staged")
            release = await call(client, "nx_release")
            require(release["release_requested"] is True and release["model_modified"] is False,
                    "listener release rejected")
            while state.exists():
                require(proc.poll() is None, "runner stopped before release")
                await asyncio.sleep(0.02)
            offline = await client.list_tools()
            require(not offline.nextCursor and not self.dynamic.intersection(t.name for t in offline.tools),
                    "feature menu still live")
        return reply

    def step_journal(self, copy):
        text = once(copy.step_journal(), copy.MEASURE, MEASURE)
        return once(text, "measure_blocks(part, imported=True)",
                    f"measure_pair(part, {self.d}, {self.h}, imported=True)")

    def check(self, report, tube=False, plate=False, *, blind=False):
        box, cylinder = report["box"], report["cylinder"]
        if (tube or plate or blind or report["solid_count"] != 2
                or abs(box["volume_mm3"] - 1200) >= 0.001
                or abs(cylinder["diameter_mm"] - self.d) >= 0.001
                or abs(cylinder["height_mm"] - self.h) >= 0.001
                or abs(cylinder["volume_mm3"] - math.pi * self.d**2 * self.h / 4) >= 0.001):
            raise RuntimeError("unexpected final fixture")


def run(package, root, kind):
    here = Path(__file__).resolve().parent
    if not (here / "verify_file_cycle.py").is_file():
        here = (package / "tools/preview7").resolve(strict=True)
    sys.path.insert(0, str(here))
    import verify_file_cycle as cycle
    import verify_step_roundtrip as step
    import verify_workbuddy_copy as copy
    from verify_workbuddy_edit import LISTEN

    hooks = Dimensions(kind, LISTEN)

    def readback(capture, v2, selected, source, digest):
        with patch.object(step, "JOURNAL", hooks.step_journal(copy)), patch.object(step, "check_geometry", hooks.check):
            return step.readback(capture, v2, selected, source, digest, reference=False)

    result = cycle.run(package, root, session=True, integrated=True, edit=hooks, step_check=readback)
    if (result["verified_session_receipts"] != 11 or result["mcp_status_pairs"] != 11
            or result["step_solid_records"] != 2):
        raise RuntimeError("missing task receipts or STEP solids")
    hooks.check(result["before_save"])
    hooks.check(result["after_reopen"])
    return dict(result, kind=kind, requested_values=hooks.values, released_before_execution=True,
                foreground_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--kind", choices=CASES, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
