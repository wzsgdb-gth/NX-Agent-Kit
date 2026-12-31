"""Legacy polygon inputs, staged through the existing reviewed metric file session."""
from typing import Any, Literal

from pydantic import StrictBool, StrictFloat, StrictStr

import task_journal as tasks

EXTRUDE = "nx_legacy_extrude"
REVOLVE = "nx_legacy_revolve"
NAMES = frozenset({EXTRUDE, REVOLVE})
Operation = Literal["create", "unite", "subtract", "intersect"]
Vector = list[StrictFloat] | None


def xy(value):
    if type(value) is not list or len(value) not in (2, 3):
        raise ValueError("expected [x,y] or [x,y,0]")
    if len(value) == 3 and tasks.number(value[2]) != 0:
        raise ValueError("only XY profiles at z=0 are supported")
    return dict(x=tasks.number(value[0]), y=tasks.number(value[1]))


def polygon(points):
    if type(points) is not list or not 3 <= len(points) <= 65:
        raise ValueError("expected 3..64 vertices plus optional closure")
    vertices = [xy(p) for p in points]
    if vertices[0] == vertices[-1]:
        vertices.pop()
    if not 3 <= len(vertices) <= 64:
        raise ValueError("expected 3..64 polygon edges")
    return [[a, b] for a, b in zip(vertices, vertices[1:] + vertices[:1])]


def recipe(name, args):
    if name not in NAMES or type(args) is not dict:
        raise ValueError("unknown profile request")
    fields = {"points", "operation", "target"}
    fields.update(("dir", "symmetric", "distance") if name == EXTRUDE else
                  ("axis_point", "axis_dir", "angle"))
    if set(args) - fields or args.get("operation", "create") != "create" or args.get("target") is not None:
        raise ValueError("only a new standalone body without target is supported")
    lines = polygon(args.get("points"))
    if name == EXTRUDE:
        direction = args.get("dir")
        if direction is None:
            direction = [0, 0, 1]
        if (type(direction) is not list or len(direction) != 3
                or [tasks.number(v) for v in direction] not in ([0, 0, 1], [0, 0, -1])
                or args.get("symmetric", False) is not False):
            raise ValueError("expected one-sided extrusion along +Z or -Z")
        job = dict(op="extrude", lines=lines, circles=[], distance=tasks.number(args.get("distance"), 0.01),
                   reverse=direction[2] < 0, offset=0)
    else:
        origin = args.get("axis_point")
        a = xy([0, 0] if origin is None else origin)
        delta = xy(args.get("axis_dir"))
        b = dict(x=a["x"] + delta["x"], y=a["y"] + delta["y"])
        job = dict(op="revolve", lines=lines, circles=[], axis_start=a, axis_end=b,
                   angle=tasks.number(args.get("angle", 360), 0.01), reverse=False)
    tasks.validate(job)
    return job


def validate_inputs(name, args):
    # Run on the raw arguments before FastMCP decodes JSON-looking strings.
    recipe(name, args)


def register(service, root, tracker):
    def submit(name, args):
        job = recipe(name, args)
        if name == EXTRUDE:
            volume = tasks.profile_area(*tasks.profile(job["lines"], [])) * job["distance"]
        else:
            volume = tasks.revolution(job)[2]
        with tracker.selected():
            if not service.expected or tasks.bound_installation.get() != service.expected or not tracker.work_id:
                raise ValueError("complete a new/open action for the selected installation first")
            return dict(tasks.stage(job), expected_mm3=volume)

    @service.tool()
    def nx_legacy_extrude(
        points: list[Any], distance: StrictFloat, dir: Vector = None, symmetric: StrictBool = False,
        operation: Operation = "create", target: StrictStr | None = None,
    ) -> dict[str, object]:
        """Stage one XY polygon on an empty metric test part for review.
        Supply 3..64 [x,y] or [x,y,0] points in mm. Auto-closes. Create only,
        no target, positive distance, dir [0,0,1] or [0,0,-1], symmetric=false."""
        return submit(EXTRUDE, dict(points=points, distance=distance, dir=dir,
                                   symmetric=symmetric, operation=operation, target=target))

    @service.tool()
    def nx_legacy_revolve(
        points: list[Any], axis_point: Vector = None, axis_dir: Vector = None,
        angle: StrictFloat = 360, operation: Operation = "create", target: StrictStr | None = None,
    ) -> dict[str, object]:
        """Stage a convex XY polygon on an empty metric test part for review.
        Create only, no target. Auto-close 3..64 [x,y] or [x,y,0] points.
        Specify axis_dir in XY, e.g. [1,0,0]. Default origin [0,0,0]. No axis crossing."""
        return submit(REVOLVE, dict(points=points, axis_point=axis_point, axis_dir=axis_dir,
                                   angle=angle, operation=operation, target=target))
