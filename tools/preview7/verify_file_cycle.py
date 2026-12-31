"""07.39 developer-only, fixed synthetic file cycle in a new NX process.

No input parts, user-selected output paths or command payloads. With --session
an isolated release MCP child and a new NX instance exchange only synthetic
tickets and receipts in a temporary home. No foreground queue is touched.
"""
import argparse
import ast
import asyncio
import hashlib
import json
import math
from pathlib import Path
import re
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory


JOURNAL = r"""
import json
import math
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch

import NXOpen
import NXOpen.Features
import NXOpen.GeometricUtilities
import NXOpen.UF

folder = Path(__file__).resolve().parent
if os.environ.pop("NXAK_FILE_CYCLE", "") != "__RUN_ID__":
    raise RuntimeError("isolated file cycle only")
sys.path.insert(0, str(folder))
import engineering
import solid_ops
import task_journal as tasks
import workshop


def run_staged(folder, index, expected, fixed, session):
    import hashlib
    import re

    label = "__RUN_ID__-%d" % index
    directory = folder / ".nxak-v2"
    ticket = directory / (label + ".task")
    message = folder / (label + ".sent")
    if tasks.ticket() != directory / "pending-task.json" or directory.resolve() != directory:
        raise RuntimeError("unexpected task directory")
    (folder / (label + ".ready")).touch(exist_ok=False)
    deadline = time.monotonic() + 45
    while not message.exists():
        if time.monotonic() >= deadline or (folder / "stop").exists():
            raise RuntimeError("test client stopped")
        time.sleep(0.05)
    if (ticket.resolve() != ticket or ticket.is_symlink() or not ticket.is_file()
            or ticket.stat().st_nlink != 1 or ticket.stat().st_size > 32768):
        raise RuntimeError("unexpected synthetic ticket")
    raw = ticket.read_bytes()
    msg = json.loads(message.read_bytes())
    key = msg["id"]
    if (msg["label"] != label or not re.fullmatch("[0-9a-f]{32}", key)
            or hashlib.sha256(raw).hexdigest() != msg["sha256"]):
        raise RuntimeError("wrong synthetic task id or content")
    data = json.loads(raw)
    if not isinstance(data.get("created"), (float, int)):
        raise RuntimeError("missing creation timestamp")
    wanted = dict(id=key, job=expected, created=data["created"],
                  installation_id=engineering.installation_id())
    if expected["op"] in tasks.FILE_OPS:
        wanted.update(file_binding=tasks.file_binding(expected), track_file=True)
    if expected["op"] not in ("new", "open"):
        binding = tasks.file_binding(dict(op="save", path="cycle.prt"))
        wanted["bound_work"] = dict(name="cycle.prt", binding=binding, id=tasks.work_id(session))
    if (not wanted["installation_id"] or data != wanted
            or not 0 <= time.time() - data["created"] <= 90):
        raise RuntimeError("unexpected synthetic job at index %d" % index)
    receipt = directory / "receipts" / (key + ".json")
    if receipt.resolve() != receipt or receipt.exists() or tasks.receipt(key) != receipt:
        raise RuntimeError("unexpected receipt path")

    def review(candidate):
        return (tasks.ticket() == ticket and not ticket.exists()
                and tasks.receipt(key) == receipt
                and tasks.task_status(key)["state"] == "review_or_execution"
                and fixed(candidate))

    # Rename was done by the client, before the signal. This never opens a
    # conventional pending-task.json, even if an unrelated writer appears.
    with patch.object(tasks, "ticket", return_value=ticket):
        if tasks.run(NXOpen, session, review) is not True:
            raise RuntimeError("synthetic action rejected")
    if tasks.task_status(key)["state"] != "completed":
        raise RuntimeError("missing completed receipt")
    (folder / (label + ".done")).touch(exist_ok=False)


def cycle():
    session = NXOpen.Session.GetSession()
    parts = session.Parts
    workspace = folder / ".nxak-v2" / "test-parts"
    if tasks.workspace() != workspace or workspace.parent.exists():
        raise RuntimeError("expected an unused test workspace")
    workspace.parent.mkdir(mode=0o700)  # normally created by external stage()
    source = workspace / "cycle.prt"
    step = workspace / "cycle.step"
    steps = []

    def empty():
        if parts.Work is not None or parts.Display is not None or list(parts):
            raise RuntimeError("expected empty session")

    def sole():
        part = parts.Work
        if (part is None or parts.Display is None or parts.Display.Tag != part.Tag
                or [p.Tag for p in parts] != [part.Tag]
                or part.PartUnits != NXOpen.BasePart.Units.Millimeters
                or part.ComponentAssembly.RootComponent is not None
                or Path(part.FullPath) != source or source.resolve() != source):
            raise RuntimeError("wrong synthetic work part")
        return part

    def perform(action):
        if action in ("new", "open"):
            empty()
        else:
            sole()
        if action == "export_step":
            if workshop.step_path(step.name) != step or step.exists():
                raise RuntimeError("wrong STEP destination")
            state = solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"]
            job = dict(op="workshop", kind=action, params=dict(path=step.name), snapshot=state)
        else:
            if action not in ("new", "save", "open", "close", "save_close"):
                raise RuntimeError("unknown file operation")
            job = dict(op=action, path=source.name)
        data = dict(job=job, created=time.time(), installation_id=engineering.installation_id())
        if action != "export_step":
            data["file_binding"] = tasks.file_binding(job)
        expected = json.loads(json.dumps(job))

        def fixed(candidate):
            if action in ("new", "open"):
                empty()
            else:
                sole()
            return candidate == expected and tasks.workspace() == workspace

        if __FILE_SESSION__:
            run_staged(folder, len(steps), expected, fixed, session)
        elif tasks.execute(NXOpen, session, fixed, data) is not True:
            raise RuntimeError("file action failed")
        if action in ("close", "save_close"):
            empty()
        else:
            sole()
        steps.append(action)

    def measured():
        part = sole()
        if len(list(part.Bodies)) != 1:
            raise RuntimeError("expected one body")
        report = solid_ops.inspect(NXOpen, session, "nx_measure")["bodies"]
        if len(report) != 1:
            raise RuntimeError("expected one solid")
        row = report[0]
        bounds = [0, 0, 0, 20, 12, 5]
        volume = 1200 - 20 * math.pi if __SKETCH__ else 1200
        area = 800 + 12 * math.pi if __SKETCH__ else 800
        topology = (row["face_count"], row["edge_count"])
        allowed = [(7, 14)] if __SKETCH__ else [(6, 12)]
        if __SHAFT__:
            bounds = [0, -10, -10, 30, 10, 10]
            volume, area = 1720 * math.pi, 640 * math.pi
            allowed = [(5, 4), (5, 6)]
        if __TUBE__:
            bounds = [0, -6, -6, 20, 6, 6]
            volume, area = 540 * math.pi, 414 * math.pi
            allowed = [(4, 4), (4, 6)]
        if (topology not in allowed
                or not math.isclose(row["volume_mm3"], volume, abs_tol=0.001)
                or not math.isclose(row["area_mm2"], area, abs_tol=0.001)
                or len(row["bounds_mm"]) != 6
                or not all(math.isclose(a, b, abs_tol=0.001)
                           for a, b in zip(row["bounds_mm"], bounds))):
            raise RuntimeError("unexpected solid geometry")
        del row["id"]
        return row

    perform("new")
    if __SHAFT__:
        params = dict(origin=[0,0,0], dir=[1,0,0], segments=[dict(d=20,l=10),dict(d=12,l=20)])
        job = dict(op="production",kind="shaft",params=params)
        run_staged(folder, 1, job, lambda candidate: candidate == job and not list(sole().Bodies), session)
        steps.append("shaft")
    elif __TUBE__:
        points = [dict(x=x,y=y) for x,y in [(0,3), (20,3), (20,6), (0,6)]]
        job = dict(op="revolve", lines=[[p, points[(i+1)%4]] for i,p in enumerate(points)],
                   circles=[], angle=360, reverse=False, axis_start=dict(x=0,y=0), axis_end=dict(x=20,y=0))
        run_staged(folder, 1, job, lambda candidate: candidate == job and not list(sole().Bodies), session)
        steps.append("revolve")
    elif __SKETCH__:
        points = [dict(x=x, y=y) for x, y in [(0, 0), (20, 0), (20, 12), (0, 12)]]
        job = dict(op="extrude", lines=[[p, points[(i+1)%4]] for i,p in enumerate(points)],
                   circles=[[dict(x=10,y=6), 4]], distance=5, reverse=False, offset=0)
        run_staged(folder, 1, job, lambda candidate: candidate == job and not list(sole().Bodies), session)
        steps.append("extrude")
    elif __INTEGRATED__:
        job = dict(op="solid",kind="box",snapshot=None,params=dict(origin=[0,0,0],l=20,w=12,h=5))
        run_staged(folder, 1, job, lambda candidate: candidate == job and not list(sole().Bodies), session)
        steps.append("box")
    else:
        solid_ops.create(NXOpen, sole(), "box", dict(origin=[0, 0, 0], l=20, w=12, h=5))
    initial = measured()
    perform("save")
    saved = workshop._export_source(NXOpen, session, workspace)[2]
    perform("close")
    perform("open")
    reopened = measured()
    if workshop._export_source(NXOpen, session, workspace)[2] != saved:
        raise RuntimeError("saved part changed on reopen")
    perform("export_step")
    digest = workshop.step_digest(step)
    if workshop._export_source(NXOpen, session, workspace)[2] != saved:
        raise RuntimeError("saved part changed on export")
    perform("save_close")
    perform("open")
    measured()
    saved = workshop._export_source(NXOpen, session, workspace)[2]
    perform("close")
    return dict(operations=steps, before_save=initial, after_reopen=reopened,
                prt_sha256=saved[1], step_sha256=digest, empty_after_close=True)


with patch.object(Path, "home", return_value=folder):
    result = cycle()
with (folder / "checked.json").open("x", encoding="ascii") as stream:
    json.dump(result, stream, allow_nan=False)
"""


SESSION_CALLS = (
    ("nx_create_part", {"path": "cycle.prt"}),
    ("nx_save_part", {}),
    ("nx_close_part", {"save": False}),
    ("nx_open_part", {"path": "cycle.prt"}),
    ("nx_export_step", {"path": "cycle.step"}),
    ("nx_close_part", {}),
    ("nx_open_part", {"path": "cycle.prt"}),
    ("nx_close_part", {"save": False}),
)


async def make_draft(client, tube, constraints=False):
    async def call(name, **kw):
        reply = await client.call_tool(name, kw)
        if reply.isError or reply.structuredContent.get("model_modified") is not False:
            raise ValueError("draft failed " + name)
        return reply.structuredContent
    key = (await call("nx_create_sketch"))["sketch_id"]
    if tube:
        await call("nx_sketch_rectangle", sketch_id=key, corner1=dict(x=0,y=3), corner2=dict(x=20,y=6))
        await call("nx_finish_sketch", sketch_id=key)
        return dict(sketch_id=key, axis_start=dict(x=0,y=0), axis_end=dict(x=20,y=0))
    if constraints:
        points = [dict(x=x, y=y) for x, y in ((0, 0), (18, 1), (19, 10), (0, 10), (0, 0))]
        for start, end in zip(points, points[1:]):
            await call("nx_sketch_line", sketch_id=key, start=start, end=end)
        state = await call("nx_sketch_status", sketch=key)
        for index, kind in enumerate(("horizontal", "vertical", "horizontal", "vertical")):
            state = await call("nx_sketch_add_constraint", sketch=key, kind=kind,
                               ref1=state["line_tags"][index])
        if state["vertices"] != [dict(x=x, y=y) for x, y in ((0, 0), (18, 0), (18, 10), (0, 10))]:
            raise ValueError("draft alignment not applied")
        for index, kind, value in ((0, "horizontal", 20), (1, "vertical", 12)):
            state = await call("nx_sketch_add_dimension", sketch=key, kind=kind,
                               ref1=state["line_tags"][index], value=value)
        if state["vertices"][2] != dict(x=20, y=12):
            raise ValueError("draft dimensions not applied")
    else:
        points = [dict(x=x,y=y) for x,y in ((0,0), (20,0), (20,12), (0,12), (0,0))]
        for start, end in zip(points, points[1:]):
            await call("nx_sketch_line", sketch_id=key, start=start, end=end)
    await call("nx_sketch_circle", sketch_id=key, center=dict(x=10,y=6), diameter=4)
    await call("nx_finish_sketch", sketch_id=key)
    return dict(sketch_id=key, distance=5)


async def session_client(v2, root, folder, token, proc, sketch, tube, integrated, shaft, edit=None, constraints=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def wait(path):
        while not path.exists():
            if proc.poll() is not None and not path.exists():
                raise RuntimeError("runner stopped at " + path.suffix)
            await asyncio.sleep(0.05)

    home = folder / ".nxak-v2"
    pending = home / "pending-task.json"
    await wait(folder / (token + "-0.ready"))
    env = dict.fromkeys(("USERPROFILE", "HOME", "APPDATA", "LOCALAPPDATA", "TMP", "TEMP"),
                        str(folder))
    args = ["-I", "-B", str(v2 / "release_mcp.py"), "--root", str(root), "--file-session"]
    calls = list(SESSION_CALLS)
    extra = set()
    if sketch or tube:
        args = ["-I", "-B", str(v2 / "workbuddy_sketch.py"), "--root", str(root)]
        calls.insert(1, ("nx_revolve" if tube else "nx_extrude", {}))
        extra = {"nx_create_sketch", "nx_sketch_line", "nx_sketch_circle", "nx_finish_sketch"}
        if tube:
            extra = {"nx_create_sketch", "nx_sketch_rectangle", "nx_finish_sketch"}
    if integrated:
        args = ["-I", "-B", str(v2 / "workbuddy_runtime.py"), "--root", str(root), "--model"]
        if constraints:
            args.append("--constraints")
            extra.update({"nx_sketch_add_constraint", "nx_sketch_status", "nx_sketch_add_dimension"})
        extra.add("nx_task_status")
        if shaft:
            calls.insert(1, ("nx_shaft", {"segments":[{"d":20,"len":10},{"d":12,"len":20}]}))
        elif not (sketch or tube):
            calls.insert(1, ("nx_box", dict(l=20,w=12,h=5,center=True,origin=[10,6,2.5])))
    if edit:
        edit.configure(args, calls, extra)
    tools = sorted({name for name, _ in calls} | extra)
    for name in tools:
        args.extend(["--only", name])
    cfg = StdioServerParameters(command=sys.executable, args=args, env=env, cwd=folder)
    ids = set()
    async with stdio_client(cfg) as streams, ClientSession(*streams) as client:
        await client.initialize()
        if sorted(t.name for t in (await client.list_tools()).tools) != (edit.initial(tools) if edit else tools):
            raise RuntimeError("wrong file menu")
        for index, (name, arguments) in enumerate(calls):
            label = token + "-" + str(index)
            await wait(folder / (label + ".ready"))
            if (home.resolve() != home or not home.is_dir() or pending.is_symlink()
                    or pending.exists()):
                raise RuntimeError("not an empty private queue")
            if name in ("nx_extrude", "nx_revolve"):
                arguments = await make_draft(client, tube, constraints)
            if edit and hasattr(edit, "stage_named") and name in edit.dynamic:
                response = await edit.stage_named(name, client, folder, proc)
            elif edit and name == getattr(edit, "tool", "nx_hole"):
                response = await edit.stage(client, folder, proc)
            else:
                response = await client.call_tool(name, arguments)
            if response.isError:
                raise RuntimeError("MCP rejected %s: %s" % (name, str(response.content)[:320]))
            info = response.structuredContent
            predicted = 540*math.pi if tube else 1200 - 20*math.pi
            if name in ("nx_extrude", "nx_revolve") and not math.isclose(info["expected_mm3"], predicted):
                raise RuntimeError("incorrect sketch volume estimate")
            key = info["task_id"]
            if (info["state"] != "pending_manual_review" or info["model_modified"] is not False
                    or info["journal"] != "task_journal.py" or key in ids
                    or not re.fullmatch("[a-f0-9]{32}", key)):
                raise RuntimeError("unexpected MCP response")
            ids.add(key)
            if integrated:
                status = await client.call_tool("nx_task_status", {"task_id":key})
                if status.isError or status.structuredContent != dict(task_id=key, state="pending_manual_review"):
                    raise RuntimeError("pending receipt missing")
            if (pending.resolve() != pending or pending.is_symlink() or not pending.is_file()
                    or pending.stat().st_nlink != 1 or pending.stat().st_size > 32768):
                raise RuntimeError("unexpected queue entry")
            ticket = pending.rename(home / (label + ".task"))
            raw = ticket.read_bytes()
            if json.loads(raw)["id"] != key:
                raise RuntimeError("task id mismatch")
            msg = dict(id=key, label=label, sha256=hashlib.sha256(raw).hexdigest())
            note = folder / (label + ".tmp")
            with note.open("x", encoding="ascii") as stream:
                json.dump(msg, stream)
            note.rename(folder / (label + ".sent"))
            await wait(folder / (label + ".done"))
            receipt = home / "receipts" / (key + ".json")
            if (ticket.exists() or receipt.resolve() != receipt or not receipt.is_file()
                    or json.loads(receipt.read_bytes())["state"] != "completed"):
                raise RuntimeError("file task completion not verified")
            if integrated:
                status = await client.call_tool("nx_task_status", {"task_id":key})
                if status.isError or status.structuredContent != dict(task_id=key, state="completed"):
                    raise RuntimeError("final receipt missing")
    return len(ids)


def session_run(v2, root, folder, runner, journal, env, sketch, tube, integrated, shaft, edit=None, constraints=False):
    async def drive(proc):
        async with asyncio.timeout(180):
            return await session_client(v2, root, folder, env["NXAK_FILE_CYCLE"], proc, sketch, tube, integrated, shaft, edit, constraints)

    with (folder / "runner.log").open("x+b") as log:
        with subprocess.Popen(
            [str(runner), str(journal)], cwd=folder, env=env, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as proc:
            try:
                count = asyncio.run(drive(proc))
                if proc.wait(timeout=30) or not (folder / "checked.json").is_file():
                    raise RuntimeError("missing verified file cycle")
                return count
            except BaseException as exc:
                (folder / "stop").touch(exist_ok=True)
                try:
                    proc.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                log.seek(max(0, log.seek(0, 2) - 1400))
                raise RuntimeError(log.read()) from exc


def run(package, root, session=False, *, step_check=None, sketch=False, tube=False, integrated=False, shaft=False, edit=None, constraints=False):
    if constraints and not (session and integrated and sketch):
        raise ValueError("dimensions require integrated plate fixture")
    if edit and (not integrated or not session or tube or sketch or shaft):
        raise ValueError("only the private integrated box supports editing")
    if (integrated and not session) or (shaft and (not integrated or sketch or tube)):
        raise ValueError("integrated fixtures require one shape and --session")
    if (sketch or tube) and (not session or (sketch and tube)):
        raise ValueError("select a single sketch fixture and use --session")
    v2 = package.resolve(strict=True) / "v2"
    root = root.resolve(strict=True)
    sys.path.insert(0, str(v2))
    import solid_capture as capture
    import workshop

    files = capture.files
    runner, stamp = files._runner_stamp(root)
    with TemporaryDirectory(prefix="nxak-cycle-") as temp:
        folder = Path(temp).resolve()
        for name in ("task_journal.py", "workshop.py", "solid_ops.py", "engineering.py", "production.py"):
            capture._copy(v2 / name, folder / name)
        env = capture.nx_process.environment(root, folder)
        env["NXAK_FILE_CYCLE"] = secrets.token_hex(16)
        if edit:
            for name in ("nxak2_journal.py", "channel.py"):
                capture._copy(v2 / name, folder / name)
        template = edit.journal(JOURNAL) if edit else JOURNAL
        code = template.replace("__RUN_ID__", env["NXAK_FILE_CYCLE"])
        code = code.replace("__FILE_SESSION__", str(bool(session)))
        code = code.replace("__SKETCH__", str(bool(sketch)))
        code = code.replace("__TUBE__", str(bool(tube)))
        code = code.replace("__INTEGRATED__", str(bool(integrated)))
        code = code.replace("__SHAFT__", str(bool(shaft)))
        ast.parse(code, feature_version=(3, 7))
        journal = folder / "cycle.py"
        with journal.open("x", encoding="ascii") as stream:
            stream.write(code)
        if files._runner_stamp(root) != (runner, stamp):
            raise RuntimeError("runner changed")
        count = 0
        if session:
            count = session_run(v2, root, folder, runner, journal, env, sketch, tube, integrated, shaft, edit, constraints)
        else:
            proc = subprocess.run(
                [str(runner), str(journal)], cwd=folder, env=env,
                stdin=subprocess.DEVNULL, capture_output=True, timeout=180,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode or not (folder / "checked.json").is_file():
                raise RuntimeError((proc.stdout + proc.stderr)[-1400:])
        if files._runner_stamp(root) != (runner, stamp):
            raise RuntimeError("runner changed")
        result = json.loads((folder / "checked.json").read_bytes())
        parts = folder / ".nxak-v2" / "test-parts"
        source, step = parts / "cycle.prt", parts / "cycle.step"
        expected = ["new", "save", "close", "open", "export_step", "save_close", "open", "close"]
        if sketch or tube:
            expected.insert(1, "revolve" if tube else "extrude")
        elif integrated:
            expected.insert(1, "shaft" if shaft else "box")
        if edit and hasattr(edit, "replacement"):
            expected[1] = edit.replacement
        elif edit:
            index = getattr(edit, "operation_index", 2)
            expected[index:index] = [*getattr(edit, "pre_ops", ()), getattr(edit, "kind", "hole")]
        if (result["operations"] != expected
                or result["empty_after_close"] is not True
                or files._snapshot(source)[-1] != result["prt_sha256"]
                or workshop.step_digest(step) != result["step_sha256"]):
            raise RuntimeError("unexpected cycle or artifacts")
        solids = len(re.findall(rb"=\s*MANIFOLD_SOLID_BREP\s*[(]", step.read_bytes(), re.I))
        expected_solids = getattr(edit, "step_records", 1)
        if solids != expected_solids:
            raise RuntimeError("expected %d STEP solid records, got %d" % (expected_solids, solids))
        if step_check is not None:
            result["step_reopen"] = step_check(capture, v2, root, step, result["step_sha256"])
        return dict(result, prt_bytes=source.stat().st_size, step_bytes=step.stat().st_size,
                    step_solid_records=solids, foreground_tickets_used=0,
                    file_session=session, verified_session_receipts=count, mcp_status_pairs=count if integrated else 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--session", action="store_true")
    parser.add_argument("--sketch", action="store_true")
    parser.add_argument("--tube", action="store_true")
    parser.add_argument("--integrated", action="store_true")
    parser.add_argument("--shaft", action="store_true")
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
