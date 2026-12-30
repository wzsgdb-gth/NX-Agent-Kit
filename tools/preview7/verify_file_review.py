"""Developer check of external Python -> embedded NX ticket identity. Decline every ticket. Optional AP214 test only on the fixed synthetic fixture."""
import argparse
import asyncio
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory


JOURNAL = """
import json
from pathlib import Path
import sys
import NXOpen
import NXOpen.UF

folder = Path(__file__).resolve().parent
sys.path.insert(0, str(folder))
import workshop
import task_journal as tasks
import solid_journal
import measure_journal
import os

from unittest.mock import patch
patch.object(Path, "home", return_value=folder).start()
source = folder / ".nxak-v2" / "test-parts" / "input.prt"
if tasks.workspace() != source.parent:
    raise RuntimeError("unexpected workspace")
solid_journal._check_input(source, os.environ["NXAK_PRT_HASH"])
session = NXOpen.Session.GetSession()
policy = measure_journal.no_components_value(
    NXOpen.LoadOptions.LoadComponents, os.environ["NXAK_LOAD_ENUM"])
opened = solid_journal._open(session.Parts, source, policy, NXOpen.BasePart.Units.Millimeters)
if workshop._export_source(NXOpen, session, source.parent)[0] != opened.Tag:
    raise RuntimeError("invalid export input")
for item in (NXOpen.BasePart.CloseWholeTree.FalseValue, NXOpen.BasePart.CloseModified.UseResponses,
             NXOpen.BasePart.SaveComponents.FalseValue, NXOpen.BasePart.CloseAfterSave.FalseValue,
             NXOpen.StepCreator.ExportAsOption.Ap214, NXOpen.StepCreator.ExportFromOption.ExistingPart):
    if item is None:
        raise RuntimeError("missing API")
reviewed = []
def decline(job):
    reviewed.append(job["op"])
    return False

for task in json.loads((folder / "tasks.json").read_bytes()):
    before = task["file_binding"]
    now = tasks.file_binding(task["job"])
    if now != before:
        changed = [key for key in before if before[key] != now[key]]
        diff = [i for i, (a,b) in enumerate(zip(before["stamp"], now["stamp"])) if a != b]
        raise ValueError("binding fields changed %s, stamp indexes %s" % (changed, diff))
    with tasks.ticket().open("x", encoding="utf8") as stream:
        json.dump(task, stream)
    if tasks.run(NXOpen, session, decline) is not False:
        raise RuntimeError("expected cancellation")
    if tasks.task_status(task["id"])["state"] != "cancelled":
        raise RuntimeError("missing cancellation receipt")
if reviewed != ["save", "close"] or workshop.is_modified(NXOpen, opened) or session.Parts.Work.Tag != opened.Tag:
    raise RuntimeError("unexpected review")
result = {"reviewed": reviewed, "ticket_writes_approved": 0, "step_source": True, "unchanged": True}
if (folder / "test-step").is_file():
    out = workshop.step_path("fixture.step")
    if out.parent != source.parent or out.exists():
        raise RuntimeError("unexpected target")
    workshop.exchange(NXOpen, session, "export_step", {"path": out.name})
    result["step_digest"] = workshop.step_digest(out)
    result["step_bytes"] = out.stat().st_size
    import re
    solids = len(re.findall(rb"=\\s*MANIFOLD_SOLID_BREP\\s*[(]", out.read_bytes(), re.I))
    if solids != 2:
        raise RuntimeError("expected two STEP solid records, found %d" % solids)
    result["step_solid_records"] = solids
    if workshop.is_modified(NXOpen, opened):
        raise RuntimeError("source modified")
with (folder / "checked.json").open("x") as stream:
    json.dump(result, stream)
"""


async def release_records(v2, root, folder, source):
    from engineering import installation_id
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    args = ["-I", "-B", str(v2 / "release_mcp.py"), "--root", str(root),
            "--part", source.name, "--only", "nx_save_part", "--only", "nx_close_part"]
    env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP"), str(folder))
    params = StdioServerParameters(command=sys.executable, args=args, env=env, cwd=folder)
    records = []
    pending = source.parent.parent / "pending-task.json"
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()
        if not (await client.call_tool("nx_close_part", {})).isError or pending.exists():
            raise RuntimeError("default save-and-close must be refused")
        for operation, inputs in (("save", {}), ("close", {"save": False})):
            result = await client.call_tool("nx_" + operation + "_part", inputs)
            if result.isError or result.structuredContent["state"] != "pending_manual_review":
                raise RuntimeError("unexpected task state")
            data = json.loads(pending.rename(folder / (operation + ".json")).read_bytes())
            if (data["job"] != dict(op=operation, path=source.name)
                    or data["id"] != result.structuredContent["task_id"]
                    or data["installation_id"] != installation_id(root)):
                raise RuntimeError("wrong binding")
            records.append(data)
    return records


def run(package, root, part, test_step, release=False):
    v2 = package.resolve(strict=True) / "v2"
    sys.path.insert(0, str(v2))
    import solid_capture as capture
    import task_journal as tasks
    files = capture.files
    before = files._snapshot(part)
    runner, stamp = files._runner_stamp(root)
    with TemporaryDirectory(prefix="nxak-review-") as temp:
        folder = Path(temp).resolve()
        source = folder / ".nxak-v2" / "test-parts" / "input.prt"
        source.parent.mkdir(parents=True)
        if test_step:
            if before[-1] != "1536d2c28ea27e543b21e71ef4b564d1371032bffb80f3eee10b18c885286182":
                raise ValueError("expected the original two-cylinder test fixture")
            (folder / "test-step").touch(exist_ok=False)
        capture._copy(part, source)
        copy = files._snapshot(source)
        if copy[-1] != before[-1]:
            raise ValueError("wrong fixture")
        for script in (v2 / "solid_journal.py", v2 / "task_journal.py", v2 / "workshop.py", v2 / "engineering.py",
                       v2.parent / "tools/preview2/measure_journal.py"):
            capture._copy(script, folder / script.name)
        tasks.workspace = lambda: source.parent
        tasks.ticket = lambda: folder / "pending-task.json"
        if release:
            records = asyncio.run(release_records(v2, root, folder, source))
        else:
            records = []
            for operation in ("save", "close"):
                tasks.stage(dict(op=operation, path=source.name))
                record = tasks.ticket().rename(folder / (operation + ".json"))
                records.append(json.loads(record.read_bytes()))
        (folder / "tasks.json").write_text(json.dumps(records), encoding="ascii")
        journal = folder / "review.py"
        journal.write_text(JOURNAL, encoding="ascii")
        env = capture.nx_process.environment(root, folder)
        env.update(NXAK_LOAD_ENUM=files.load_enum(root), NXAK_PRT_HASH=before[-1])
        def verify():
            if (files._snapshot(part) != before or files._snapshot(source) != copy
                    or files._runner_stamp(root) != (runner, stamp)):
                raise ValueError("input changed")
        verify()
        subprocess.run([str(runner), str(journal)], cwd=folder, env=env, check=True,
                       stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                       timeout=120, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        verify()
        return dict(json.loads((folder / "checked.json").read_bytes()),
                    release_inputs=release, cancellation_receipts=len(records))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "root", "part"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--test-step", action="store_true")
    parser.add_argument("--release", action="store_true")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.package, args.root, args.part, args.test_step, args.release)))
    except subprocess.CalledProcessError as exc:
        print("NX runner returned", exc.returncode, file=sys.stderr)
        parser.exit(2, "NX review failed")
