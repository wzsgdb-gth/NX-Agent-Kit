"""Verify the two V1 nx_export formats with a fixed private metric box.

Only synthetic tickets issued by this stdio child are eligible for the
file-cycle Journal. No input part, foreground listener or external queue.
"""
import argparse
from collections import Counter
import hashlib
from itertools import product
import json
import math
from pathlib import Path
import struct
import sys


STEP = dict(filename="cycle.step")  # Exercise the default format.
STL = dict(filename="cycle.stl", format="stl")
LIMIT = 84 + 50 * 4096


GENERATE = r"""
    stl = workspace / "cycle.stl"
    def saved_state():
        sole()
        if workshop._export_source(NXOpen, session, workspace)[2] != saved:
            raise RuntimeError("export source changed or is unsaved")
        return solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"]

    state = saved_state()
    perform("export_step")
    digest = workshop.step_digest(step)
    if (stl.exists() or stl.is_symlink() or stl.resolve() != stl or saved_state() != state):
        raise RuntimeError("unexpected STL destination or STEP side effects")
    job = dict(op="production", kind="stl", params=dict(filename=stl.name, snapshot=state))

    def fixed_stl(candidate):
        return (candidate == job and tasks.workspace() == workspace
                and not stl.exists() and not stl.is_symlink()
                and saved_state() == state and workshop.step_digest(step) == digest)

    run_staged(folder, len(steps), job, fixed_stl, session)
    steps.append("stl")
    if (saved_state() != state or workshop.step_digest(step) != digest
            or not stl.is_file() or stl.resolve() != stl or stl.stat().st_nlink != 1
            or not 134 <= stl.stat().st_size <= __LIMIT__):
        raise RuntimeError("unexpected STL artifact or export side effects")
    stl_hash = workshop._read_file(stl)[1]
    measured()
"""


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def once(text, anchor, replacement):
    require(text.count(anchor) == 1, "unexpected file-cycle template")
    return text.replace(anchor, replacement)


def check_stl(raw):
    """Check the triangles independently of the NX exporter and its verifier.

    STL is unitless. The known mm fixture supplies the expected scale.
    Permit extra tessellation on planar faces, but no open or inverted facets.
    """
    require(84 <= len(raw) <= LIMIT, "invalid binary STL size")
    count, = struct.unpack_from("<I", raw, 80)
    require(count >= 12 and len(raw) == 84 + 50 * count, "invalid STL triangle count")
    sides = (20, 12, 5)
    corners = set(product(*[(0, size) for size in sides]))
    edges, areas, vertices = Counter(), Counter(), set()
    volume = 0.0
    for values in struct.iter_unpack("<12f2x", memoryview(raw)[84:]):
        require(all(map(math.isfinite, values)), "nonfinite STL data")
        normal, a, b, c = (values[i:i+3] for i in (0, 3, 6, 9))
        points = (a, b, c)
        require(all(-0.001 < p[i] < size + 0.001 for p in points
                    for i, size in enumerate(sides)), "STL vertex outside stock")
        planes = [(i, side) for i, size in enumerate(sides) for side in (0, size)
                  if all(abs(p[i] - side) < 0.001 for p in points)]
        require(len(planes) == 1, "facet not on a unique box plane")
        axis, side = planes[0]
        u, v = [b[i] - a[i] for i in range(3)], [c[i] - a[i] for i in range(3)]
        cross = [u[i-2] * v[i-1] - u[i-1] * v[i-2] for i in range(3)]
        size = math.hypot(*cross)
        require(size > 1e-10 and (1 if side else -1) * cross[axis] / size > 0.99999,
                "degenerate or inward STL triangle")
        require(all(abs(normal[i] - cross[i]/size) < 0.001 for i in range(3)),
                "STL normal does not match its winding")
        areas[axis, side] += size / 2
        volume += sum(a[i] * cross[i] for i in range(3)) / 6
        edges.update(((a, b), (b, c), (c, a)))
        vertices.update(points)
    require(all(n == 1 and edges[b, a] == 1 for (a, b), n in edges.items())
            and len(vertices) - len(edges)//2 + count == 2, "STL mesh is not a closed box")
    require(all(any(math.dist(p, corner) < 0.001 for p in vertices) for corner in corners),
            "missing stock corners")
    for i, size in enumerate(sides):
        for side in (0, size):
            require(abs(areas[i, side] - 1200/size) < 0.001, "wrong STL face area")
    require(abs(volume - 1200) < 0.001, "wrong STL volume")
    bounds = [fn(coords) for fn in (min, max) for coords in zip(*vertices)]
    return dict(triangles=count, vertices=len(vertices), closed=True, bounds_mm=bounds,
                volume_mm3=volume, area_mm2=sum(areas.values()), bytes=len(raw),
                sha256=hashlib.sha256(raw).hexdigest())


class Exports:
    kind = "stl"
    operation_index = 6
    tool = "nx_save_part"  # Before the first save, check both negative cases.

    def configure(self, args, calls, extra):
        require("--model" in args and calls[1] == (
            "nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])),
            "unexpected private model")
        require(calls[5] == ("nx_export_step", {"path": "cycle.step"}), "wrong export order")
        calls[5:6] = [("nx_export", STEP), ("nx_export", STL)]

    def initial(self, tools):
        return sorted(tools)

    def journal(self, template):
        text = once(template, '    perform("export_step")\n    digest = workshop.step_digest(step)',
                    GENERATE.replace("__LIMIT__", str(LIMIT)))
        return once(text, "return dict(operations=steps,",
                    "return dict(stl_sha256=stl_hash, operations=steps,")

    async def stage(self, client, folder, proc):
        home = folder / ".nxak-v2"
        parts = home / "test-parts"
        require(not (parts / "cycle.prt").exists(), "expected an unsaved new part")
        for args in (STEP, STL):
            rejected = await client.call_tool("nx_export", args)
            require(rejected.isError and not (home / "pending-task.json").exists()
                    and not (parts / args["filename"]).exists(), "unsaved export was accepted")
        return await client.call_tool("nx_save_part", {})


def run(package, root):
    here = Path(__file__).resolve().parent
    if not (here / "verify_file_cycle.py").is_file():
        here = (package / "tools/preview7").resolve(strict=True)
    sys.path.insert(0, str(here))
    import verify_file_cycle as cycle
    import verify_step_roundtrip as step

    def readback(capture, v2, selected, source, digest):
        stl = source.with_name(STL["filename"])
        before = capture.files._snapshot(stl)
        require(stl.resolve() == stl and stl.stat().st_nlink == 1 and stl.stat().st_size <= LIMIT,
                "unexpected binary STL path")
        mesh = check_stl(stl.read_bytes())
        require(mesh["sha256"] == before[-1], "STL changed during validation")
        report = step.readback(capture, v2, selected, source, digest, reference=False)
        require(capture.files._snapshot(stl) == before, "STL changed during STEP readback")
        return dict(report, verified_mesh=mesh)

    result = cycle.run(package, root, session=True, integrated=True, edit=Exports(), step_check=readback)
    report = result["step_reopen"]
    mesh = report.pop("verified_mesh")
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 10
            and result["operations"][5:7] == ["export_step", "stl"]
            and result["stl_sha256"] == mesh["sha256"] and report["step_unchanged"]
            and report["solid_count"] == result["step_solid_records"] == 1,
            "missing export evidence")
    return dict(result, stl=mesh, default_step=True, unsaved_exports_rejected=True,
                saved_source_unchanged=True, foreground_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
