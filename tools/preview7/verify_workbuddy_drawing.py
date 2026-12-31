"""Private NX batch fixture: A4 Top view, optional two-line note and PDF.

Use --kind sheet first. Verify native sheet and model-view binding again
after both PRT reopens. STEP readback checks the fixed 20 x 12 x 5 solid only.
"""
import argparse
import asyncio
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys


CASES = ("sheet", "refresh", "note", "pdf")
TOOLS = {"refresh": "nx_update_views", "sheet": "nx_create_drawing_sheet", "note": "nx_create_note", "pdf": "nx_export_pdf"}
PARAMS = {"refresh": {}, "note": {"text": "Hello|World"}, "pdf": {"path": "block.pdf"}}


PROBE = r"""
    def sheet_report(notes):
        part = sole()
        sheet, = list(part.DrawingSheets)
        spec = NXOpen.Drawings.DrawingSheet
        size = [sheet.Length, sheet.Height]
        scale = list(sheet.GetScale())
        if (sheet.Name != "MCP_SHEET_1" or sheet.Units != spec.Unit.Millimeters
                or sheet.ProjectionAngle != spec.ProjectionAngleType.FirstAngle
                or size != [297, 210] or scale != [1, 1]):
            raise RuntimeError("wrong A4 sheet settings")
        view, = list(sheet.GetDraftingViews())
        if view.IsOutOfDate or sheet.IsOutOfDate:
            raise RuntimeError("outdated sheet or view")
        ref = view.GetDrawingReferencePoint()
        if not (0 < ref.X < size[0] and 0 < ref.Y < size[1]):
            raise RuntimeError("view outside A4 sheet")
        # Reading a view through a new edit builder can mark the reopened PRT modified.
        # Verify the projection itself, including signed directions, scale and depth.
        uf = NXOpen.UF.UFSession.GetUFSession()
        view_scale = float(uf.Draw.AskViewScale(view.Tag)[1])
        if abs(view_scale - 1.0) > 1e-8 or not isinstance(view, NXOpen.Drawings.BaseView):
            raise RuntimeError("unexpected base view scale or type")
        for x,y,z in [(0,0,0), (20,0,0), (0,12,0), (10,6,0), (10,6,5)]:
            u,v = uf.View.MapModelToDrawing(view.Tag, [float(x), float(y), float(z)])
            if abs(u - (138.5+x)) > 0.001 or abs(v - (99+y)) > 0.001:
                raise RuntimeError("incorrect Top projection or sheet center: " + str([x,y,z,u,v]))
        if notes:
            native = [list(n.GetText()) for n in part.Notes]
            if native.count(["Hello", "World"]) != 1:
                raise RuntimeError("two-line note missing")
        return dict(name=str(sheet.Name), size_mm=size, scale=scale, projection="first",
                    model="Top", view_scale=view_scale, view_name=str(view.Name),
                    reference_xy_mm=[ref.X,ref.Y], current=True, note_verified=notes)
"""


ACTIONS = r"""
    if not session.IsBatch or list(sole().DrawingSheets):
        raise RuntimeError("expected a fresh undrafted batch part")
    original = solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"]
    pdf = workspace / "block.pdf"
    params = dict(name="MCP_SHEET_1", size="A4", projection="first", scale=1.0, model_view="Top")
    job = dict(op="workshop", kind="sheet", params=params, snapshot=None)

    def fixed_drawing(candidate):
        part = sole()
        if (candidate != job or tasks.workspace() != workspace
                or (workspace.parent / "live-default.json").exists()
                or solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"] != original):
            return False
        if job["kind"] == "sheet":
            return not list(part.DrawingSheets)
        current = part.DrawingSheets.CurrentDrawingSheet
        if job["kind"] == "refresh":
            return (current is not None and str(current.Tag) == job["params"]["sheet"]
                    and workshop.view_state(part)[2] == job["snapshot"])
        return (current is not None and current.Name == job["params"]["sheet"]
                and str(current.Tag) == job["params"]["sheet_id"] and not pdf.exists()
                and not pdf.is_symlink() and pdf.resolve() == pdf)

    run_staged(folder, 2, job, fixed_drawing, session)
    steps.append("sheet")
    sheet_report(False)
    if __REFRESH__:
        sid, views, snapshot = workshop.view_state(sole())
        job = dict(op="workshop", kind="refresh", params=dict(sheet=sid), snapshot=snapshot)
        run_staged(folder, 3, job, fixed_drawing, session)
        steps.append("refresh")
        sheet_report(False)
    if __NOTE__:
        sheet, = list(sole().DrawingSheets)
        shared = dict(sheet="MCP_SHEET_1", sheet_id=str(sheet.Tag))
        params = dict(shared, lines=["Hello", "World"], x=20.0, y=20.0)
        job = dict(op="production", kind="note", params=params)
        run_staged(folder, 4, job, fixed_drawing, session)
        steps.append("note")
        sheet_report(True)
    if __PDF__:
        job = dict(op="production", kind="pdf", params=dict(shared, filename="block.pdf"))
        run_staged(folder, 5, job, fixed_drawing, session)
        steps.append("pdf")
        if not pdf.is_file() or pdf.stat().st_nlink != 1 or pdf.resolve() != pdf:
            raise RuntimeError("missing synthetic PDF")
    if solid_ops.inspect(NXOpen, session, "nx_measure")["snapshot"] != original:
        raise RuntimeError("drawing changed the block")
"""


def once(text, anchor, replacement):
    if text.count(anchor) != 1:
        raise ValueError("unexpected private file-cycle template")
    return text.replace(anchor, replacement)


class Drawing:
    def __init__(self, kind, listener):
        self.kind = kind
        self.pre_ops = CASES[:CASES.index(kind)]
        self.operations = (*self.pre_ops, kind)
        self.listener = listener
        self.dynamic = set()
        if kind != "sheet":
            self.dynamic.update(("nx_list_bodies", "nx_list_drawing_sheets",
                                 "nx_list_drafting_views", "nx_release"))
            self.dynamic.update(TOOLS[k] for k in self.operations[1:])

    def configure(self, args, calls, extra):
        if calls[1] != ("nx_box", dict(l=20, w=12, h=5, center=True, origin=[10, 6, 2.5])):
            raise ValueError("expected fixed metric box")
        calls[2:2] = [(TOOLS[k], {}) for k in self.operations]
        if self.dynamic:
            args.extend(["--live", "--inspect"])
            extra.update(self.dynamic | {"nx_status"})

    def initial(self, tools):
        return sorted(set(tools) - self.dynamic)

    def journal(self, template):
        text = once(template, "import NXOpen.UF", "import NXOpen.UF\nimport NXOpen.Drawings\nimport NXOpen.Annotations")
        if self.dynamic:
            ready = '    (folder / (label + ".ready")).touch(exist_ok=False)'
            listen = once(self.listener, '== "hole"', 'in ("refresh", "note", "pdf")')
            listen = once(listen, "index != 2", 'index != {"refresh":3, "note":4, "pdf":5}[expected["kind"]]')
            text = once(text, ready, ready + listen)
        text = once(text, "    def measured():", PROBE + "\n    def measured():")
        text = once(text, '        del row["id"]', '        row["drawing"] = sheet_report(__NOTE__)\n        del row["id"]')
        text = once(text, "    initial = measured()", ACTIONS + "    initial = measured()")
        text = text.replace("__REFRESH__", str("refresh" in self.operations))
        return text.replace("__NOTE__", str("note" in self.operations)).replace("__PDF__", str(self.kind == "pdf"))

    async def stage_named(self, name, client, folder, proc):
        from verify_workbuddy import call, require
        state = folder / ".nxak-v2/live-default.json"
        async with asyncio.timeout(10):
            while not state.exists() or not state.stat().st_size:
                require(proc.poll() is None, "NX stopped before listener startup")
                await asyncio.sleep(0.02)
        require(state.resolve() == state and state.is_file() and state.stat().st_nlink == 1,
                "unexpected listener")
        async with asyncio.timeout(20):
            menu = await client.list_tools()
            require(not menu.nextCursor and self.dynamic <= {t.name for t in menu.tools},
                    "missing drawing tools")
            status = await call(client, "nx_status")
            require(status["connected"] is True and status["work_part"] is True, "no private work part")
            body, = (await call(client, "nx_list_bodies"))["objects"]
            sheet, = (await call(client, "nx_list_drawing_sheets"))["objects"]
            views = await call(client, "nx_list_drafting_views")
            require(sheet["name"] == "MCP_SHEET_1" and sheet["part_id"] == body["part_id"]
                    and views["sheet_id"] == sheet["id"] and not views["partial"]
                    and len(views["views"]) == 1, "incorrect active sheet")
            action, = [k for k in self.operations[1:] if TOOLS[k] == name]
            response = await client.call_tool(name, PARAMS[action])
            require(not response.isError and response.structuredContent["state"] == "pending_manual_review"
                    and response.structuredContent["model_modified"] is False and state.exists(),
                    "drawing task was not staged")
            released = await call(client, "nx_release")
            require(released["release_requested"] is True and released["model_modified"] is False,
                    "listener release rejected")
            while state.exists():
                require(proc.poll() is None, "runner stopped during release")
                await asyncio.sleep(0.02)
        return response


def pdf_report(path):
    if path.resolve() != path or path.stat().st_nlink != 1 or not 100 < path.stat().st_size < 16 * 1024**2:
        raise ValueError("unexpected PDF artifact")
    content = path.read_bytes()
    if not content.startswith(b"%PDF-") or not content.rstrip().endswith(b"%%EOF"):
        raise ValueError("invalid PDF envelope")
    report = dict(bytes=len(content), page_verified=False, rendering_verified=False)
    info = shutil.which("pdfinfo")
    if not info:
        return report
    result = subprocess.run([info, str(path)], capture_output=True, check=True, timeout=12)
    size = re.search(rb"(?m)^Page size:\s*([\d.]+) x ([\d.]+) pts", result.stdout)
    if (not size or not re.search(rb"(?m)^Pages:\s*1\s*$", result.stdout)
            or any(abs(a-b) > 2 for a,b in zip(sorted(float(v)*25.4/72 for v in size.groups()), [210,297]))):
        raise ValueError("expected one A4 page")
    report.update(page_verified=True)
    render = Path(info).with_name("pdftoppm" + Path(info).suffix)
    if render.is_file():
        proc = subprocess.run([str(render), "-singlefile", "-gray", "-r", "101.6", str(path)],
                              capture_output=True, timeout=12, check=True)
        header = re.match(rb"P5\s+(\d+)\s+(\d+)\s+255\s", proc.stdout)
        if not header:
            raise ValueError("expected PGM rendering")
        w, h = map(int, header.groups())
        pixels = proc.stdout[header.end():]
        if not (1178 <= w <= 1198 and 830 <= h <= 850 and len(pixels) == w*h):
            raise ValueError("wrong A4 landscape rendering")
        def ink(x1, y1, x2, y2):
            return sum(value < 180 for y in range(h-y2*4, h-y1*4)
                       for value in pixels[y*w+x1*4:y*w+x2*4])
        drawing, note = ink(110, 70, 190, 150), ink(5, 5, 90, 60)
        if drawing < 30 or note < 10:
            raise ValueError("empty drawing or note region in PDF")
        report.update(rendering_verified=True, drawing_pixels=drawing, note_pixels=note)
    return report


def run(package, root, kind):
    here = Path(__file__).resolve().parent
    if not (here / "verify_file_cycle.py").is_file():
        here = (package / "tools/preview7").resolve(strict=True)
    sys.path.insert(0, str(here))
    import verify_file_cycle as cycle
    import verify_step_roundtrip as step
    from verify_workbuddy_edit import LISTEN
    hooks = Drawing(kind, LISTEN)
    pdf = {}

    def readback(capture, v2, selected, source, digest):
        if kind == "pdf":
            pdf.update(pdf_report(source.with_name("block.pdf")))
        return step.readback(capture, v2, selected, source, digest, reference=False)

    report = cycle.run(package, root, session=True, integrated=True, edit=hooks, step_check=readback)
    if not (report["verified_session_receipts"] == report["mcp_status_pairs"] == 9 + len(hooks.operations)):
        raise RuntimeError("missing drawing receipts")
    return dict(report, kind=kind, pdf=pdf or None, step_geometry_only=True, foreground_verified=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--kind", choices=CASES, default="sheet")
    print(json.dumps(run(**vars(parser.parse_args())), allow_nan=False))
