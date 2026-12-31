"""Fixed NX1872 private stock. No user parts, listener or unverified task may be selected."""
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

FIXTURE = """
    action = "__ACTION__"
    part = sole()
    body, = list(part.Bodies)
    if action == "delete_body":
        solid_ops.create(NXOpen, part, "box", dict(origin=[30,0,0],l=3,w=4,h=5))
        target, = [b for b in part.Bodies if b.Tag != body.Tag]
        params = dict(target=str(target.Tag))
    else:
        if action == "delete_face":
            solid_ops.create(NXOpen, part, "cylinder", dict(origin=[10,6,6],dir=[0,0,-1],d=4,h=7))
            cutter, = [b for b in part.Bodies if b.Tag != body.Tag]
            solid_ops.combine(NXOpen,part,body,cutter,"subtract")
        uf = NXOpen.UF.UFSession.GetUFSession()
        def matches(face):
            kind, point, direction, _, _, _, _ = uf.Modeling.AskFaceData(face.Tag)
            if action == "delete_face":
                return kind == 16
            return kind == 22 and abs(direction[2]) > 0.9999 and abs(point[2]-4) < 0.001
        index, = [i for i,f in enumerate(body.GetFaces()) if matches(f)]
        params = dict(target=str(body.Tag), faces=[str(body.GetFaces()[index].Tag)])
        (folder / "fixture-index").write_text(str(index))
        if action == "move":
            params.update(start=[0,0,0], end=[0,0,1])
    measured_stock = solid_ops.inspect(NXOpen,session,"nx_measure")
    job = dict(op="engineering",kind=action,params=params,snapshot=measured_stock["snapshot"])
    def fixed(candidate):
        sole()
        return (candidate == job and tasks.workspace() == workspace
                and not (workspace.parent / "live-default.json").exists()
                and solid_ops.inspect(NXOpen,session,"nx_measure")["snapshot"] == job["snapshot"])
    run_staged(folder, 2, job, fixed, session)
    steps.append(action)
"""


class Fixture:
    def __init__(self, kind):
        self.kind = kind
        self.tool = "nx_move_face" if kind == "move" else "nx_" + kind
        self.dynamic = {self.tool, "nx_list_bodies", "nx_check_body", "nx_list_faces", "nx_release"}

    def journal(self, template):
        ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
        start = '    initial = measured()'
        box = 'params=dict(origin=[0,0,0],l=20,w=12,h=5)'
        for key in (ready, start, box):
            require(template.count(key) == 1, "unexpected journal")
        if self.kind == "move":
            template = template.replace(box, box.replace("h=5", "h=4"))
        listen = LISTEN.replace('== "hole"', '== "' + self.kind + '"')
        return template.replace(ready,ready+listen).replace(start,FIXTURE.replace("__ACTION__",self.kind)+start)

    def configure(self, args, calls, extra):
        args.extend(["--live","--inspect","--edit"])
        if self.kind == "move":
            calls[1] = ("nx_box",dict(l=20,w=12,h=4))
        calls.insert(2,(self.tool,{}))
        extra.update(self.dynamic)

    def initial(self, tools):
        return sorted(set(tools)-self.dynamic)

    async def stage(self, client, folder, proc):
        state = folder / ".nxak-v2/live-default.json"
        async with asyncio.timeout(30):
            while not state.exists() or not state.stat().st_size:
                require(proc.poll() is None,"private listener stopped")
                await asyncio.sleep(0.02)
            require(self.dynamic <= {t.name for t in (await client.list_tools()).tools},"missing tools")
            rows = (await call(client,"nx_list_bodies"))["objects"]
            if self.kind == "delete_body":
                require(len(rows)==2,"expected two solids")
                picks = []
                for body in rows:
                    info = await call(client,"nx_check_body",body_id=body["id"])
                    if abs(info["bbox_mm"][0]-30)<0.001:
                        picks.append(body["tag"])
                require(len(picks)==1,"ambiguous test body")
                params = dict(body_tags=picks)
            else:
                body, = rows
                faces = (await call(client,"nx_list_faces",body_id=body["id"]))["faces"]
                index = int((folder/"fixture-index").read_text())
                params = dict(face_tags=[faces[index]["tag"]])
                if self.kind == "move":
                    params.update(from_point=[0,0,0],to_point=[0,0,1])
            reply = await client.call_tool(self.tool,params)
            await call(client,"nx_release")
            while state.exists():
                await asyncio.sleep(0.02)
            return reply


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("root","package"):
        parser.add_argument("--"+name, type=Path, required=True)
    parser.add_argument("--kind", choices=["move","delete_body","delete_face"], required=True)
    args = parser.parse_args()
    result = cycle.run(args.package,args.root,session=True,integrated=True,edit=Fixture(args.kind),
                       step_check=lambda *a: step.readback(*a,reference=False))
    require(result["verified_session_receipts"] == result["mcp_status_pairs"] == 10,"receipt count")
    print(json.dumps(result,allow_nan=False))
