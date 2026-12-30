"""Development-only MCP -> isolated NX solid test, fixed synthetic geometry."""
import argparse
import math
import asyncio
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

TOOLS = ("nx_create_sketch", "nx_sketch_rectangle", "nx_finish_sketch", "nx_extrude")
EMPTY = "bf4d840acf8872a625a08c53c92ec2ab8269ccaad05056b0e5091159b0090235"


async def exercise(v2, folder, root, release):
    args = ["-I", "-B"]
    if release:
        args.extend([str(v2 / "release_mcp.py"), "--root", str(root)])
    else:
        args.extend([str(v2 / "serve.py"), "sketch"])
    for name in TOOLS:
        args.extend(["--only", name])
    env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP"), str(folder))
    params = StdioServerParameters(command=sys.executable, args=args, env=env, cwd=folder)
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        if {t.name for t in (await client.list_tools()).tools} != set(TOOLS):
            raise ValueError("unexpected tool menu")

        async def call(name, **arguments):
            response = await client.call_tool(name, arguments)
            if response.isError or response.structuredContent["model_modified"] is not False:
                raise ValueError(name)
            return response.structuredContent

        draft = await call(TOOLS[0], plane="XY")
        key = draft["sketch_id"]
        a, b, c, d = [dict(x=x, y=y) for x, y in ((13,-4), (-7,-4), (-7,8), (13,8))]
        await call(TOOLS[1], sketch_id=key, corner1=a, corner2=c)
        await call(TOOLS[2], sketch_id=key)
        result = await call(TOOLS[3], sketch_id=key, distance=5, reverse=True, start_offset=3)
        pending = folder / ".nxak-v2" / "pending-task.json"
        data = json.loads(pending.read_bytes())
        if release:
            from engineering import installation_id
            if data.get("installation_id") != installation_id(root):
                raise ValueError("wrong target installation")
        expected = dict(op="extrude", lines=[[a,b],[b,c],[c,d],[d,a]], circles=[],
                        distance=5, reverse=True, offset=3)
        if (result["state"] != "pending_manual_review" or data["id"] != result["task_id"]
                or result["expected_mm3"] != 1200 or data["job"] != expected):
            raise ValueError("unexpected staged geometry")
        return expected


JOURNAL = """
import json
import os
from pathlib import Path
import sys
import NXOpen
import NXOpen.UF
import NXOpen.Features

folder = Path(__file__).resolve().parent
sys.path.insert(0, str(folder))
import solid_journal
import measure_journal
import task_journal
import solid_ops

source = folder / "input.prt"
solid_journal._check_input(source, os.environ["NXAK_PRT_HASH"])
session = NXOpen.Session.GetSession()
policy = measure_journal.no_components_value(
    NXOpen.LoadOptions.LoadComponents, os.environ["NXAK_LOAD_ENUM"])
part = solid_journal._open(session.Parts, source, policy, NXOpen.BasePart.Units.Millimeters)
if list(part.Bodies):
    raise ValueError("nonempty fixture")
job = json.loads((folder / "synthetic.json").read_bytes())
task_journal.validate(job)
mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Visible, "Synthetic extrusion")
task_journal.solid(NXOpen, part, job)
result = solid_ops.measure(NXOpen.UF.UFSession.GetUFSession(), list(part.Bodies)[0])
del result["id"]
session.UndoToMark(mark, None)
if list(part.Bodies):
    raise ValueError("undo failed")
result["undo_empty"] = True
# Second independent, synthetic through-hole case. No extra MCP tools enabled.
job["circles"] = [[{"x": 3, "y": 2}, 4]]
task_journal.validate(job)
mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Visible, "Synthetic through hole")
task_journal.solid(NXOpen, part, job)
hole = solid_ops.measure(NXOpen.UF.UFSession.GetUFSession(), list(part.Bodies)[0])
del hole["id"]
session.UndoToMark(mark, None)
if list(part.Bodies):
    raise ValueError("through hole undo failed")
result["through_hole"] = dict(hole, undo_empty=True)
job = json.loads((folder / "u.json").read_bytes())
task_journal.validate(job)
mark = session.SetUndoMark(NXOpen.Session.MarkVisibility.Visible, "U bracket")
task_journal.solid(NXOpen, part, job)
bracket = solid_ops.measure(NXOpen.UF.UFSession.GetUFSession(), list(part.Bodies)[0])
del bracket["id"]
session.UndoToMark(mark, None)
if list(part.Bodies):
    raise ValueError("U bracket undo failed")
result["u_bracket"] = dict(bracket, undo_empty=True)
with (folder / "checked.json").open("x") as stream:
    json.dump(result, stream, allow_nan=False)
"""


def run(package, root, part, release=False):
    v2 = package.resolve(strict=True) / "v2"
    sys.path.insert(0, str(v2))
    import solid_capture as capture
    files = capture.files
    before = files._snapshot(part)
    if before[-1] != EMPTY:
        raise ValueError("expected fixed empty fixture")
    runner, stamp = files._runner_stamp(root)
    with TemporaryDirectory(prefix="nxak-sketch-") as temp:
        folder = Path(temp).resolve()
        job = asyncio.run(exercise(v2, folder, root, release))
        (folder / "synthetic.json").write_text(json.dumps(job), encoding="ascii")
        import background_shapes
        vertices = [[0, 0], [20, 0], [20, 15], [14, 15], [14, 5], [6, 5], [6, 15], [0, 15]]
        params = dict(vertices=vertices, holes=[[3, 5, 2]], distance=5)
        bracket, cuts, expected = background_shapes.recipe(dict(shape="extrude", params=params))
        if cuts or abs(expected - (220 - math.pi) * 5) > 1e-6:
            raise ValueError("wrong U bracket recipe")
        (folder / "u.json").write_text(json.dumps(bracket), encoding="ascii")
        source = folder / "input.prt"
        capture._copy(part, source)
        copy = files._snapshot(source)
        if copy[-1] != EMPTY:
            raise ValueError("copy changed")
        for script in (v2 / "solid_journal.py", v2 / "task_journal.py", v2 / "solid_ops.py",
                       v2.parent / "tools/preview2/measure_journal.py"):
            capture._copy(script, folder / script.name)
        journal = folder / "check.py"
        journal.write_text(JOURNAL, encoding="ascii")
        env = capture.nx_process.environment(root, folder)
        env.update(NXAK_LOAD_ENUM=files.load_enum(root), NXAK_PRT_HASH=EMPTY)

        def verify():
            if (files._snapshot(part) != before or files._snapshot(source) != copy
                    or files._runner_stamp(root) != (runner, stamp)):
                raise ValueError("input changed")

        verify()
        run_nx = subprocess.run([str(runner), str(journal)], cwd=folder, env=env,
                                stdin=subprocess.DEVNULL, capture_output=True, timeout=120,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        verify()
        if run_nx.returncode:
            raise RuntimeError((run_nx.stdout + run_nx.stderr)[-1200:])
        report = json.loads((folder / "checked.json").read_bytes())
        bounds = [-7, -4, -8, 13, 8, -3]
        if (report["face_count"] != 6 or report["edge_count"] != 12
                or abs(report["volume_mm3"] - 1200) > 0.001
                or abs(report["area_mm2"] - 800) > 0.001
                or any(abs(a-b) > 0.001 for a,b in zip(report["bounds_mm"], bounds, strict=True))):
            raise ValueError(report)
        hole = report["through_hole"]
        if (hole["face_count"] != 7
                or abs(hole["volume_mm3"] - (1200 - 20 * math.pi)) > 0.001
                or abs(hole["area_mm2"] - (800 + 12 * math.pi)) > 0.001
                or any(abs(a-b) > 0.001 for a,b in zip(hole["bounds_mm"], bounds, strict=True))):
            raise ValueError(hole)
        bracket = report["u_bracket"]
        bounds = [0, 0, 0, 20, 15, 5]
        if (bracket["face_count"] != 11
                or abs(bracket["volume_mm3"] - (220 - math.pi) * 5) > 0.001
                or abs(bracket["area_mm2"] - (890 + 8 * math.pi)) > 0.001
                or any(abs(a-b) > 0.001 for a,b in zip(bracket["bounds_mm"], bounds, strict=True))):
            raise ValueError(bracket)
        return dict(report, tools=TOOLS, release_inputs=release, ticket_approved=False, source_unchanged=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "root", "part"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--release", action="store_true")
    print(json.dumps(run(**vars(parser.parse_args()))))
