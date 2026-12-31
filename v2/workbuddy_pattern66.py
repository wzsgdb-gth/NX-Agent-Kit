"""Read-only V1 shape array planner. Neither stage tickets nor reuse body references."""
import math
from typing import Any, Literal

from pydantic import StrictFloat, StrictInt

import production
import solid_ops as solids
import workbuddy_copy as copies

NAMES = frozenset({"nx_pattern_plan"})
FIELDS = set("count shape type operation target center axis angle start_angle step".split())
Vec = list[StrictFloat] | None


def _principal(v):
    values = solids.vector(v)
    active = [i for i, value in enumerate(values) if value]
    if len(active) != 1 or abs(values[active[0]]) < 1e-9:
        raise ValueError("expected one nonzero principal axis")
    return active[0], values[active[0]]


def _rotate(point, center, index, degrees):
    # Right-handed rotation about a positive global axis.
    i, j = (index + 1) % 3, (index + 2) % 3
    x, y = point[i] - center[i], point[j] - center[j]
    c, s = math.cos(math.radians(degrees)), math.sin(math.radians(degrees))
    result = list(point)
    result[i] = center[i] + x * c - y * s
    result[j] = center[j] + x * s + y * c
    return solids.vector(result)


def plan(args):
    if (type(args) is not dict or not {"count", "shape"} <= args.keys() <= FIELDS
            or type(args["count"]) is not int or not 2 <= args["count"] <= 32
            or type(args["shape"]) is not dict):
        raise ValueError("expected shape and integer count 2..32 including seed")
    if args.get("operation", "create") != "create" or args.get("target") is not None:
        raise ValueError("only independent new solids are supported")
    shape = args["shape"].copy()
    kind = shape.pop("kind", "cyl")
    if kind not in ("cyl", "cone", "tube", "box"):
        raise ValueError("expected cyl, cone, tube or linear box")
    kind = "cylinder" if kind == "cyl" else kind
    origin = solids.vector(shape.get("origin", [0, 0, 0]))
    shape["origin"] = origin
    if kind != "box":
        direction = solids.vector(shape.get("dir", [0, 0, 1]))
        if kind == "tube" and not math.isclose(math.hypot(*direction), 1, rel_tol=1e-9):
            raise ValueError("tube requires a unit direction")
        shape["dir"] = direction
    mode = args.get("type", "circular")
    sweep = solids.scalar(args.get("angle", 360))
    count = args["count"]
    if mode == "linear":
        if sweep != 360 or any(args.get(k) is not None for k in ("center", "axis", "start_angle")):
            raise ValueError("linear plans require step only")
        idx, distance = _principal(args.get("step"))
        params = dict(direction="XYZ"[idx], count=count, spacing=abs(distance), reverse=distance < 0)
        origins = []
        for delta in [0] + solids.offsets(params):
            p = origin.copy()
            p[idx] += delta
            origins.append(solids.vector(p))
    elif mode == "circular":
        if kind == "box" or args.get("step") is not None:
            raise ValueError("rotating copies would change V1 box orientation; no linear step")
        idx, sign = _principal([0, 0, 1] if args.get("axis") is None else args["axis"])
        center = solids.vector([0, 0, 0] if args.get("center") is None else args["center"])
        start = 0 if args.get("start_angle") is None else solids.scalar(args["start_angle"])
        if abs(sweep) != 360 and abs(abs(sweep) - 360) < 1e-6:
            raise ValueError("use exactly 360 for a full sweep")
        start *= -1 if sign < 0 else 1
        params = dict(axis="XYZ"[idx], center=dict(zip("xyz", center)), count=count,
                      angle=abs(sweep), reverse=(sign < 0) != (sweep < 0))
        origins = [_rotate(origin, center, idx, start + delta)
                   for delta in [0] + solids.offsets(params)]
        shape["origin"] = origins[0]
        shape["dir"] = _rotate(direction, [0, 0, 0], idx, start)
    else:
        raise ValueError("expected circular or linear")
    copy = "nx_" + mode + "_pattern"
    copies.validate_inputs(copy, dict(body_id="unbound", **params))
    if any(math.dist(a, b) < 0.01 for i, a in enumerate(origins) for b in origins[:i]):
        raise ValueError("pattern centers must be separated by at least 0.01 mm")
    if kind == "tube":
        production.validate(solids, dict(op="production", kind=kind, params=shape))
    else:
        solids.validate(dict(op="solid", kind=kind, params=shape, snapshot=None))
    return dict(state="plan_only", submitted=False, count=count, origins_mm=origins,
                seed=dict(tool="nx_" + kind, arguments=shape),
                copy=dict(tool=copy, arguments=params, requires="body_id"),
                review=["Use a bound metric test part, at most 32 resulting solids.",
                        "Review the seed in NX and wait for its completed receipt.",
                        "Refresh nx_list_bodies and verify the unique new seed in the same part.",
                        "Add that fresh body_id to the copy arguments. Review the copy separately.",
                        "Stop on ambiguity or unknown status. Never repeat a submission."])


def validate_inputs(name, args):
    if name not in NAMES:
        raise ValueError("unknown pattern tool")
    plan(args)


def register(service, root, app):
    @service.tool()
    def nx_pattern_plan(
        count: StrictInt, shape: dict[str, Any], type: Literal["circular", "linear"] = "circular",
        operation: Literal["create"] = "create", target: None = None, center: Vec = None,
        axis: Vec = None, angle: StrictFloat = 360, start_angle: StrictFloat | None = None,
        step: Vec = None,
    ) -> dict[str, object]:
        """Plan only, no writes. 2..32 independent cyl/cone/tube or linear box instances.
        Principal XYZ axis or step, mm and degrees. Review seed and copies separately."""
        return plan(locals())
