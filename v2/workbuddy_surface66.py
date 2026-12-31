"""Circular sections and unambiguous whole-sheet thickening on a bound test part."""
from typing import Any, Literal

from pydantic import StrictBool, StrictFloat, StrictInt, StrictStr

import task_journal as tasks
import workshop
import workshop_tools


NAMES = frozenset(("nx_loft", "nx_thicken"))


def circles(args):
    allowed = {"profiles", "body", "arc_segments", "ellipse_segments", "operation", "target"}
    if (not args.keys() <= allowed or args.get("operation", "create") != "create"
            or args.get("target") is not None):
        raise ValueError("only create without a target is supported")
    for key, default in (("arc_segments", 4), ("ellipse_segments", 8)):
        if type(args.get(key, default)) is not int or args.get(key, default) != default:
            raise ValueError("only default segmentation options are accepted")
    rows = args.get("profiles")
    if type(rows) is not list or not 2 <= len(rows) <= 12:
        raise ValueError("provide 2..12 circular profiles")
    converted = []
    for row in rows:
        if (type(row) is not dict or not {"r"} <= row.keys() <= {"type", "r", "center"}
                or row.get("type", "circle") != "circle"):
            raise ValueError("expected a circle with r and optional center [x,y,z]")
        center = row.get("center", [0, 0, 0])
        if type(center) is not list or len(center) != 3:
            raise ValueError("center must have three coordinates")
        converted.append(dict(x=center[0], y=center[1], z=center[2], r=row["r"]))
    params = dict(profiles=converted, body=args.get("body", "solid"))
    workshop.validate(dict(op="workshop", kind="loft", params=params, snapshot=None))
    return params


def validate_inputs(name, args):
    if name not in NAMES or type(args) is not dict:
        raise ValueError("unknown surface request")
    if name == "nx_loft":
        circles(args)
        return
    if (not args.keys() <= {"thickness", "body", "faces", "reverse", "tolerance"}
            or args.get("body") is not None or args.get("faces") is not None
            or type(args.get("reverse", False)) is not bool or args.get("tolerance", 0.01) != 0.01):
        raise ValueError("use one whole sheet, no explicit tags, and tolerance 0.01 mm")
    workshop.number(args.get("thickness"), 0.01)


def current(app, expected):
    status = app.live_read("nx_status")
    pid, part = status.get("work_pid"), status.get("work_id")
    work = [pid, part]
    bound = tasks.bound_work.get()
    if (type(pid) is not int or pid <= 0 or type(part) is not str or not part
            or not expected or tasks.bound_installation.get() != expected
            or work != app.tracker.work_id or not bound or bound.get("id") != work):
        app.invalidate()
        raise ValueError("listener is not the bound test part")
    return work


def register(service, root, app):
    @service.tool()
    def nx_loft(
        profiles: list[dict[str, Any]], body: Literal["solid", "sheet"] = "solid",
        arc_segments: StrictInt = 4, ellipse_segments: StrictInt = 8,
        operation: Literal["create", "unite", "subtract", "intersect"] = "create",
        target: StrictStr | None = None,
    ) -> dict[str, object]:
        """Review 2..12 circular profiles {r,center:[x,y,z]} in ascending Z (mm).
        Creates one solid or sheet with full circles, no segment seam guarantees or booleans."""
        params = circles(dict(profiles=profiles, body=body, arc_segments=arc_segments,
                              ellipse_segments=ellipse_segments, operation=operation, target=target))
        with app.tracker.selected():
            current(app, service.expected)
            return workshop_tools.submit("loft", params)

    @service.tool()
    def nx_thicken(
        thickness: StrictFloat, body: StrictStr | None = None,
        faces: list[StrictStr] | None = None, reverse: StrictBool = False,
        tolerance: StrictFloat = 0.01,
    ) -> dict[str, object]:
        """Review the only geometric sheet in the bound part, all faces, tolerance 0.01 mm.
        Omit body and faces. Direction follows the sheet normal unless reversed."""
        validate_inputs("nx_thicken", dict(thickness=thickness, body=body, faces=faces,
                                           reverse=reverse, tolerance=tolerance))
        with app.tracker.selected():
            work = current(app, service.expected)
            data = app.live_read("nx_sheet_bodies")
            rows = data.get("sheets")
            if type(rows) is not list or len(rows) != 1 or type(rows[0]) is not dict:
                raise ValueError("expected exactly one sheet")
            target = workshop.tag(rows[0].get("id"))
            faces_now = rows[0].get("faces")
            if (type(faces_now) is not list or not 1 <= len(faces_now) <= 500
                    or len(set(map(workshop.tag, faces_now))) != len(faces_now)):
                raise ValueError("missing or invalid sheet faces")
            snapshot = workshop.stamp(work + [rows])
            if snapshot != data.get("snapshot") or current(app, service.expected) != work:
                raise ValueError("stale sheet snapshot")
            return workshop_tools.submit("thicken", dict(target=target, thickness=thickness,
                                                         reverse=reverse), snapshot)
