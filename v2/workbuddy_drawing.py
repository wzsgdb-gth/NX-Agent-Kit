"""WorkBuddy drawing requests for a reviewed file session."""
from contextlib import contextmanager
from typing import Literal

from pydantic import StrictFloat, StrictStr

import production
import production_tools
import serve
import task_journal as tasks
import workshop
import workshop_tools


LIVE = frozenset({"nx_create_note", "nx_export_pdf", "nx_update_views"})
NAMES = LIVE | {"nx_create_drawing_sheet"}
_FIELDS = {
    "nx_create_drawing_sheet": {"name", "size", "projection", "scale", "model_view"},
    "nx_update_views": set(),
    "nx_create_note": {"text", "pos_x", "pos_y"},
    "nx_export_pdf": {"path", "sheet_name"},
}


def _pdf_name(path):
    name = path if "." in path else path + ".pdf"
    production.export_path(name, "pdf")
    return name


def validate_inputs(name, args):
    if name not in NAMES or type(args) is not dict or args.keys() - _FIELDS[name]:
        raise ValueError("unknown drawing argument")
    for key, value in args.items():
        if key in ("scale", "pos_x", "pos_y"):
            workshop.number(value)
        elif type(value) is not str:
            raise ValueError("expected a string")
    if name == "nx_create_drawing_sheet":
        values = dict(name="MCP_SHEET_1", size="A4", projection="first", scale=1.0, model_view="Top")
        values.update(args)
        workshop.validate(dict(op="workshop", kind="sheet", params=values, snapshot=None))
    elif name == "nx_export_pdf":
        _pdf_name(args.get("path", ""))
    elif name == "nx_create_note" and not args.get("text"):
        raise ValueError("provide note text")


@contextmanager
def _selected(app, expected):
    tracker = app.tracker
    if tracker.installation != expected or tasks.bound_installation.get() != expected:
        raise ValueError("different installation from the file session")
    with tracker.selected():
        identity = tracker.work_id
        if (not isinstance(identity, list) or len(identity) != 2
                or type(identity[0]) is not int or identity[0] <= 0
                or tasks.bound_work.get() != dict(name=tracker.part, binding=tracker.binding, id=identity)):
            raise ValueError("complete a new/open task for this file session first")
        workshop.tag(identity[1])
        yield identity


def _sheet(app, identity):
    status = app.live_read("nx_status")
    if (status.get("connected") is not True or status.get("work_part") is not True
            or type(status.get("work_pid")) is not int
            or [status["work_pid"], status.get("work_id")] != identity):
        raise ValueError("listener is not the bound work part")
    current = app.live_read("nx_list_drafting_views")
    tag = workshop.tag(current.get("sheet_id"))
    report = app.live_read("nx_list_drawing_sheets")
    rows = report.get("objects")
    if report.get("status") != "success" or not isinstance(rows, list):
        raise ValueError("complete sheet list required")
    matches = [r for r in rows if isinstance(r, dict) and r.get("id") == tag]
    if (len(matches) != 1 or matches[0].get("part_id") != identity[1]
            or matches[0].get("kind") != "sheet"):
        raise ValueError("current sheet not uniquely identified in the bound part")
    name = matches[0].get("name")
    if not isinstance(name, str) or not name.strip() or not name.isprintable():
        raise ValueError("missing current drawing name")
    if app.live_read("nx_list_drafting_views").get("sheet_id") != tag:
        raise ValueError("current sheet changed")
    return dict(sheet=name, sheet_id=tag)


def register_sheet(app, service, root):
    expected = serve.installation_id(root)

    @service.tool()
    def nx_create_drawing_sheet(
        name: StrictStr = "MCP_SHEET_1",
        size: Literal["A0", "A1", "A2", "A3", "A4"] = "A4",
        projection: Literal["first", "third"] = "first",
        scale: StrictFloat = 1.0,
        model_view: StrictStr = "Top",
    ) -> dict[str, object]:
        """Queue a landscape metric sheet and centred base view in the bound work part."""
        with _selected(app, expected):
            return workshop_tools.submit("sheet", dict(name=name, size=size, projection=projection,
                                                       scale=scale, model_view=model_view))


def register_live(app, service, root):
    expected = serve.installation_id(root)

    @service.tool()
    def nx_update_views() -> dict[str, object]:
        """Queue a refresh of outdated views on the current bound sheet."""
        with _selected(app, expected) as identity:
            sheet = _sheet(app, identity)
            state = app.live_read("nx_list_drafting_views")
            views = state.get("views")
            if (state.get("sheet_id") != sheet["sheet_id"] or state.get("partial") is not False
                    or not isinstance(views, list) or not 1 <= len(views) <= 50):
                raise ValueError("select the same sheet with 1..50 views")
            return workshop_tools.submit("refresh", {"sheet": sheet["sheet_id"]}, state["snapshot"])

    @service.tool()
    def nx_create_note(text: StrictStr, pos_x: StrictFloat = 20.0, pos_y: StrictFloat = 20.0) -> dict[str, object]:
        """Queue 1..6 plain lines separated by | at current sheet coordinates in mm."""
        with _selected(app, expected) as identity:
            sheet = _sheet(app, identity)
            return production_tools.submit("note", dict(lines=text.split("|"), x=pos_x, y=pos_y, **sheet))

    @service.tool()
    def nx_export_pdf(path: StrictStr, sheet_name: StrictStr = "") -> dict[str, object]:
        """Queue the current sheet as an unused PDF filename in test-parts. No sheet switching."""
        with _selected(app, expected) as identity:
            filename = _pdf_name(path)
            sheet = _sheet(app, identity)
            if sheet_name and sheet_name != sheet["sheet"]:
                raise ValueError("only the current drawing sheet can be exported")
            return production_tools.submit("pdf", dict(filename=filename, **sheet))
