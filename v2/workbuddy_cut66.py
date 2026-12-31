"""Reviewed V1 subtract-pattern subset. One metric target, one atomic through cut."""
import math
from typing import Any, Literal

from pydantic import StrictFloat, StrictInt, StrictStr

import solid_ops as solids
import solid_tools

NAMES = frozenset({"nx_pattern"})
FIELDS = set("count shape type operation target center axis angle start_angle step".split())
Vec = list[StrictFloat] | None


def recipe(args, bounds=None, *, tag=None):
    if type(args) is not dict or set(args) - FIELDS or args.get("operation") != "subtract":
        raise ValueError("use subtract for through cuts; nx_pattern_plan for independent copies")
    target = args.get("target")
    if type(target) is not str or not target.strip():
        raise ValueError("select the current target from nx_list_bodies")
    shape = args.get("shape")
    if (type(shape) is not dict or not {"origin", "d", "h"} <= shape.keys()
            or set(shape) - {"kind", "origin", "dir", "d", "h"} or shape.get("kind", "cyl") != "cyl"):
        raise ValueError("supply one cylinder with origin, diameter and height")
    x, y, z = solids.vector(shape["origin"])
    direction = solids.vector(shape.get("dir", [0, 0, 1]))
    if direction not in ([0, 0, 1], [0, 0, -1]):
        raise ValueError("expected vertical cylinder")
    end = z + direction[2] * solids.scalar(shape["h"], 0.01)
    if bounds is not None and not (min(z, end) <= bounds[2] < bounds[5] <= max(z, end)):
        raise ValueError("cutter must span the complete measured thickness")
    d = solids.scalar(shape["d"], 0.01)
    count = args.get("count")
    if type(count) is not int or not 2 <= count <= 32:
        raise ValueError("expected 2..32 cuts")
    mode = args.get("type", "circular")
    angle = solids.scalar(args.get("angle", 360))
    start = args.get("start_angle")
    if mode == "linear":
        if angle != 360 or any(args.get(k) is not None for k in ("center", "axis", "start_angle")):
            raise ValueError("linear cuts accept step only")
        dx, dy, dz = solids.vector(args.get("step"))
        if dz != 0:
            raise ValueError("expected XY step")
        params = dict(x=x, y=y, d=d, dx=dx, dy=dy, count=count)
        if tag is not None:
            solids.linear_points(dict(params, target=tag), bounds)
    elif mode == "circular":
        normal = solids.vector([0, 0, 1] if args.get("axis") is None else args["axis"])
        if (args.get("step") is not None or abs(angle) != 360
                or normal not in ([0, 0, 1], [0, 0, -1])):
            raise ValueError("only full circles around +/-Z are supported")
        cx, cy, _ = solids.vector([0, 0, 0] if args.get("center") is None else args["center"])
        start = 0 if start is None else solids.scalar(start)
        if abs(start) > 360:
            raise ValueError("start angle outside one turn")
        degrees = math.degrees(math.atan2(y - cy, x - cx)) + normal[2] * start
        params = dict(x=cx, y=cy, d=d, pcd=2 * math.hypot(x-cx, y-cy),
                      count=count, start_angle=degrees % 360)
        if tag is not None:
            solids.circular_points(dict(params, target=tag), bounds)
    else:
        raise ValueError("unknown pattern type")
    return mode + "_through", params


def validate_inputs(name, args):
    if name not in NAMES:
        raise ValueError("unexpected pattern request")
    recipe(args)


def register(service, root, app):
    from workbuddy_runtime import resolve_selection

    @service.tool()
    def nx_pattern(
        count: StrictInt, shape: dict[str, Any], type: Literal["circular", "linear"] = "circular",
        operation: Literal["create", "unite", "subtract", "intersect"] = "create",
        target: StrictStr | None = None, center: Vec = None, axis: Vec = None,
        angle: StrictFloat = 360, start_angle: StrictFloat | None = None, step: Vec = None,
    ) -> dict[str, object]:
        """Only operation=subtract. Stage 2..32 vertical cylindrical through holes in one
        reviewed plate. Use a fresh body target, full circle around Z or linear XY step.
        Specify shape={kind:cyl, origin:[x,y,z], d:diameter, h:height} in mm.
        No auto-selection, partial arcs, blind cuts or automatic retries."""
        args = locals().copy()
        args = {k: args[k] for k in FIELDS}
        recipe(args)
        with resolve_selection(app, [target], write=True) as (tags, stamp, bodies):
            tag, = tags
            kind, params = recipe(args, bodies[tag]["bounds_mm"], tag=tag)
            return solid_tools.request(kind, dict(params, target=tag), stamp)
