"""Directional shell from a current body. Reuse the reviewed box-shell operation."""
from pydantic import StrictFloat, StrictStr

import task_journal as tasks
import workbuddy_queries
import workshop
import workshop_tools

NAME = "nx_legacy_shell"
NAMES = frozenset({NAME})
# Match [xmin, ymin, zmin, xmax, ymax, zmax]. Front/back conventions vary.
SIDES = {"top": 5, "bottom": 2, "left": 0, "right": 3}


def validate_inputs(name, args):
    if (name != NAME or type(args) is not dict
            or not {"body", "remove", "thickness"} <= args.keys()
            <= {"body", "remove", "thickness", "tolerance"}):
        raise ValueError("provide body, remove and thickness")
    if type(args["body"]) is not str or not args["body"].strip():
        raise ValueError("use the latest nx_list_bodies reference")
    sides = args["remove"]
    if type(sides) is not list or len(sides) != 1 or type(sides[0]) is not str or sides[0] not in SIDES:
        raise ValueError("remove exactly one of top, bottom, left or right")
    if args.get("tolerance", 0.01) != 0.01 or workshop.number(args["thickness"]) <= 0.01:
        raise ValueError("require tolerance 0.01 and inward wall > 0.01 mm")


def opening(app, row, side, wall, stamp):
    target = workshop.tag(row["id"])
    bounds = [workshop.number(n) for n in row["bounds_mm"]]
    index = SIDES[side]
    axis = index % 3
    if len(bounds) != 6 or row.get("face_count") != 6 or row.get("edge_count") != 12:
        raise ValueError("expected an axis-aligned box")
    if any(bounds[i+3] - bounds[i] - wall * (1 if i == axis else 2) <= 0.01 for i in range(3)):
        raise ValueError("remaining cavity must exceed 0.01 mm on each axis")
    position = bounds[index]
    report = workbuddy_queries.query(app, op="topology", id=target, kind="face",
                                     axis="xyz"[axis], position=position, tolerance=0.001, length=None)
    listing = app.live_read("nx_list_faces:" + target)
    if (listing.get("snapshot") != stamp or report.get("snapshot") != stamp
            or listing.get("body_id") != target):
        app.invalidate()
        raise ValueError("geometry changed; list bodies again")
    matches, faces = report.get("matches"), listing.get("faces")
    if (report.get("partial") is not False or listing.get("partial") is not False
            or type(matches) is not list or len(matches) != 1
            or type(faces) is not list or len(faces) != 6
            or any(type(f.get("index")) is not int or f["index"] != i
                   or f.get("edges") != 4 for i, f in enumerate(faces))
            or len({workshop.tag(f["tag"]) for f in faces}) != 6):
        raise ValueError("ambiguous box face")
    match, = matches
    face = match.get("index")
    if (type(face) is not int or not 0 <= face < 6 or match.get("tag") != faces[face]["tag"]
            or abs(workshop.number(match.get("position_mm")) - position) > 0.001):
        app.invalidate()
        raise ValueError("opening does not match the current face")
    return face


def register(service, root, app):
    from workbuddy_runtime import resolve_selection

    @service.tool()
    def nx_legacy_shell(
        thickness: StrictFloat, body: StrictStr | None = None,
        remove: list[StrictStr] | None = None, tolerance: StrictFloat = 0.01,
    ) -> dict[str, object]:
        """Review a single inward opening on an axis-aligned box in mm. Use a fresh
        nx_list_bodies body and remove=[top (+Z), bottom (-Z), left (-X) or right (+X)]
        with exactly one direction. No closed shells or automatic body selection."""
        validate_inputs(NAME, dict(thickness=thickness, body=body, remove=remove, tolerance=tolerance))
        with resolve_selection(app, [body], write=True) as (tags, stamp, bodies):
            target, = tags
            if not service.expected or tasks.bound_installation.get() != service.expected or not tasks.bound_work.get():
                raise ValueError("expected a confirmed work part for this installation")
            face = opening(app, bodies[target], remove[0], thickness, stamp)
            return workshop_tools.submit("shell", dict(target=target, index=face, thickness=thickness), stamp)
