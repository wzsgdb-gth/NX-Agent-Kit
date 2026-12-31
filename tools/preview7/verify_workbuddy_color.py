"""Private 20 x 12 x 5 box with one reviewed color or string-attribute change.

Use a trusted developer checkout/package. Never supply a part, external ticket,
live endpoint or client profile. STEP readback checks only the solid geometry.
"""
import argparse
import asyncio
import json
from pathlib import Path
import sys


CASES = {
    "body": ("color", "nx_set_color"),
    "face": ("face_color", "nx_set_face_color"),
    "attribute": ("attribute", "nx_set_attribute"),
}
COLOR = 183
TITLE = "NXAK_PRIVATE_MARK"
VALUE = "reviewed-0747"


# Track planes by physical location, not face order or a persistent NX tag.
PROBE = r"""
    def plane_key(face):
        uf = NXOpen.UF.UFSession.GetUFSession()
        kind, p, direction, _, _, _, _ = uf.Modeling.AskFaceData(face.Tag)
        axes = [i for i in range(3) if abs(abs(direction[i])-1) < 1e-8]
        if kind != 22 or len(axes) != 1:
            raise RuntimeError("expected an axis-aligned planar face")
        axis = axes[0]
        for index, value in enumerate((0, (20, 12, 5)[axis])):
            if abs(p[axis] - value) < 0.001:
                return "XYZ"[axis] + ("max" if index else "min")
        raise RuntimeError("unexpected plane position")

    def appearance():
        part = sole()
        body, = list(part.Bodies)
        faces = list(body.GetFaces())
        colors = {plane_key(f): int(f.Color) for f in faces}
        if len(faces) != 6 or len(colors) != 6:
            raise RuntimeError("expected six distinct box faces")
        attributes = engineering.attributes(NXOpen, part)
        if attributes["partial"]:
            raise RuntimeError("incomplete synthetic attributes")
        values = {r["name"]: r["value"] for r in attributes["attributes"]}
        return dict(body=int(body.Color), faces=colors, attribute=values.get(title))

    def change_job():
        part = sole()
        if operation == "attribute":
            stamp = engineering.attributes(NXOpen, part)["snapshot"]
            return dict(op="engineering", kind=operation, params=dict(name=title, value=value),
                        snapshot=stamp)
        solid = solid_ops.inspect(NXOpen, session, "nx_measure")
        row, = solid["bodies"]
        params = dict(target=row["id"], color=color)
        if operation == "face_color":
            params["faces"] = [selected_tag]
        return dict(op="workshop", kind=operation, params=params, snapshot=solid["snapshot"])
"""

CHANGE = r"""
    before = appearance()
    if before["attribute"] is not None:
        raise RuntimeError("unexpected existing private attribute")
    expected_appearance = dict(before, faces=dict(before["faces"]))
    if operation == "attribute":
        expected_appearance["attribute"] = value
    elif operation == "face_color":
        original, = list(sole().Bodies)
        selected = list(original.GetFaces())[0]
        selected_tag = str(selected.Tag)
        selected_key = plane_key(selected)
        expected_appearance["faces"][selected_key] = color
    else:
        expected_appearance.update(body=color, faces=dict.fromkeys(before["faces"], color))
    if before == expected_appearance:
        raise RuntimeError("test color already present")
    geometry = solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"]
    job = change_job()

    def fixed_change(candidate):
        return (tasks.workspace() == workspace and candidate == job == change_job()
                and not (workspace.parent / "live-default.json").exists()
                and appearance() == before
                and solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"] == geometry)

    run_staged(folder, 2, job, fixed_change, session)
    steps.append(operation)
"""


def replace_once(text, marker, replacement):
    if text.count(marker) != 1:
        raise ValueError("unexpected developer template")
    return text.replace(marker, replacement)


class Change:
    def __init__(self, case, listener):
        self.kind, self.tool = CASES[case]
        self.listener = listener
        self.dynamic = {self.tool, "nx_list_bodies", "nx_release"}
        if case == "face":
            self.dynamic.add("nx_list_faces")
        if case == "attribute":
            self.dynamic.add("nx_list_attributes")

    def journal(self, text):
        ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
        listener = replace_once(self.listener, 'expected.get("kind") == "hole"',
                                'expected.get("kind") == "%s"' % self.kind)
        text = replace_once(text, ready, ready + listener)
        constants = "    operation, color, title, value = %r\n" % ((self.kind, COLOR, TITLE, VALUE),)
        measured = "    def measured():"
        text = replace_once(text, measured, constants + PROBE + "\n" + measured)
        check = '''        row["appearance"] = appearance()
        if row["appearance"] != expected_appearance:
            raise RuntimeError("color or attribute changed: %r, expected %r" %
                               (row["appearance"], expected_appearance))
'''
        text = replace_once(text, '        del row["id"]', check + '        del row["id"]')
        text = replace_once(text, "    initial = measured()", CHANGE + "    initial = measured()")
        return replace_once(text, "return dict(operations=steps,", "return dict(original=before, operations=steps,")

    def configure(self, args, calls, extra):
        if calls[1] != ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])):
            raise ValueError("expected fixed synthetic box")
        args.extend(["--live", "--inspect", "--edit"])
        calls.insert(2, (self.tool, {}))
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
            page = await client.list_tools()
            require(not page.nextCursor and self.dynamic <= {item.name for item in page.tools},
                    "missing live tools")
            status = await call(client, "nx_status")
            require(status["connected"] is True and status["work_part"] is True, "missing work part")
            listing = await call(client, "nx_list_bodies")
            body, = listing["objects"]
            require(listing["status"] == "success" and body["kind"] == "body", "expected one body")
            if self.kind == "color":
                args = dict(color=COLOR, body_id=body["id"], all_bodies=False, all_faces=True)
            elif self.kind == "face_color":
                data = await call(client, "nx_list_faces", body_id=body["id"])
                require(not data["partial"] and len(data["faces"]) == 6, "wrong face list")
                selected = data["faces"][0]
                require(selected["index"] == 0 and type(selected["tag"]) is int
                        and selected["color"] != COLOR, "unexpected face selection")
                args = dict(color=COLOR, face_tags=[selected["tag"]])
            else:
                data = await call(client, "nx_list_attributes")
                require(not data["partial"] and all(item["name"] != TITLE for item in data["attributes"]),
                        "unexpected attribute list")
                args = dict(name=TITLE, value=VALUE)
            reply = await client.call_tool(self.tool, args)
            require(not reply.isError and reply.structuredContent["state"] == "pending_manual_review"
                    and reply.structuredContent["model_modified"] is False and state.exists(),
                    "change was not staged for review")
            release = await call(client, "nx_release")
            require(release["release_requested"] is True and release["model_modified"] is False,
                    "private listener not released")
            while state.exists():
                require(proc.poll() is None, "runner stopped before release")
                await asyncio.sleep(0.02)
            offline = await client.list_tools()
            require(not offline.nextCursor and not self.dynamic.intersection(t.name for t in offline.tools),
                    "live tools visible after release")
        return reply


def run(package, root, kind):
    here = Path(__file__).resolve().parent
    if not (here / "verify_file_cycle.py").is_file():
        here = (package / "tools/preview7").resolve(strict=True)
    sys.path.insert(0, str(here))
    import verify_file_cycle as cycle
    import verify_step_roundtrip as step
    import verify_workbuddy_edit as edit

    def readback(capture, v2, selected, source, digest):
        return step.readback(capture, v2, selected, source, digest, reference=False)

    result = cycle.run(package, root, session=True, integrated=True, edit=Change(kind, edit.LISTEN),
                       step_check=readback)
    if (result["verified_session_receipts"] != 10 or result["mcp_status_pairs"] != 10
            or result["original"] == result["before_save"]["appearance"]
            or result["before_save"]["appearance"] != result["after_reopen"]["appearance"]):
        raise RuntimeError("missing receipts or change not preserved")
    return dict(result, kind=kind, step_geometry_only=True, foreground_verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for key in ("package", "root"):
        parser.add_argument("--" + key, type=Path, required=True)
    parser.add_argument("--kind", choices=CASES, required=True)
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
