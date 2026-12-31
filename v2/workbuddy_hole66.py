"""Legacy plate bores mapped to one reviewed V2 operation on a measured selection."""
from typing import Literal

from pydantic import StrictFloat, StrictStr

import solid_tools
from solid_ops import scalar, vector
import workshop_tools

NAMES = frozenset({"nx_legacy_hole"})
_FIELDS = set("d depth origin dir type cb_d cb_depth cs_d cs_angle through_length target".split())


def validate_inputs(name, args):
    if name not in NAMES or not set(args) <= _FIELDS:
        raise ValueError("unexpected hole operation or argument")
    ref = args.get("target")
    if type(ref) is not str or not ref.strip() or ref.strip().lower() in ("prev", "previous", "last"):
        raise ValueError("supply the current nx_list_bodies target explicitly")
    for field in ("d", "depth", "through_length", "cb_d", "cb_depth"):
        value = args.get(field)
        if field == "d" or value is not None:
            # V1 serializes diameters and cut lengths to six decimal places.
            if scalar(value, 0.01) != round(value, 6):
                raise ValueError("use at most six decimal places for hole dimensions")
    if args.get("origin") is not None:
        vector(args["origin"])
    if args.get("dir") is not None and vector(args["dir"]) not in ([0, 0, 1], [0, 0, -1]):
        raise ValueError("use a vertical unit direction")
    kind = args.get("type")
    # V1's countersink starts 0.5 mm outside the face, changing its actual
    # opening diameter. The native V2 angle alone cannot reproduce that cut.
    if kind not in (None, "blind", "through", "counterbore") or args.get("cs_d") is not None or (
            scalar(args.get("cs_angle", 90)) != 90):
        raise ValueError("legacy countersink geometry is unsupported")
    if kind == "counterbore":
        if (args.get("dir") != [0, 0, -1] or args.get("cb_d") is None
                or args["cb_d"] <= args["d"] or args.get("cb_depth") is None):
            raise ValueError("counterbores require -Z, cb_d > d and cb_depth")
    elif args.get("cb_d") is not None or args.get("cb_depth") is not None:
        raise ValueError("unexpected counterbore dimensions")
    if args.get("depth") is not None:
        if kind == "through" or args.get("through_length") is not None:
            raise ValueError("ambiguous hole depth")
    elif kind == "blind":
        raise ValueError("blind holes require depth")


def cut(args, bounds):
    validate_inputs("nx_legacy_hole", args)
    if not isinstance(bounds, (list, tuple)) or len(bounds) != 6:
        raise ValueError("missing body bounds")
    xmin, ymin, low, xmax, ymax, high = map(scalar, bounds)
    x, y, z = vector(args["origin"]) if args.get("origin") is not None else (0, 0, 0)
    upward = args.get("dir") is None or args["dir"][2] == 1
    radius = (args.get("cb_d") or args["d"]) / 2
    if (not low < high or z != (low if upward else high)
            or not xmin + radius < x < xmax - radius or not ymin + radius < y < ymax - radius):
        raise ValueError("use a hole fully inside the horizontal plate face at the measured Z limit")
    thickness = high - low
    depth = args.get("depth")
    if depth is None:
        if (args.get("through_length") or 500) < thickness:
            raise ValueError("through_length does not traverse this plate")
        depth = scalar(thickness, 0.01)
    elif depth >= thickness:
        raise ValueError("blind depth must be less than the plate thickness")
    if args.get("cb_depth") is not None and args["cb_depth"] >= depth:
        raise ValueError("counterbore must be shallower than the bore")
    # V1 backs the tool out by 0.5 mm. Only the portion inside the measured
    # plate intersects material. V2 always cuts downwards from high - offset.
    return dict(x=x, y=y, depth=depth, offset=thickness - depth if upward else 0.0)


def register(service, root, app):
    from workbuddy_runtime import resolve_selection

    @service.tool()
    def nx_legacy_hole(
        d: StrictFloat, depth: StrictFloat | None = None, origin: list[StrictFloat] | None = None,
        dir: list[StrictFloat] | None = None,
        type: Literal["through", "blind", "counterbore", "countersink"] | None = None,
        cb_d: StrictFloat | None = None, cb_depth: StrictFloat | None = None,
        cs_d: StrictFloat | None = None, cs_angle: StrictFloat = 90,
        through_length: StrictFloat | None = None, target: StrictStr | None = None,
    ) -> dict[str, object]:
        """Review a flat-plate bore in mm. Explicit target, +/-Z plain holes, -Z counterbores only."""
        args = dict(d=d, depth=depth, origin=origin, dir=dir, type=type, cb_d=cb_d, cb_depth=cb_depth,
                    cs_d=cs_d, cs_angle=cs_angle, through_length=through_length, target=target)
        validate_inputs("nx_legacy_hole", args)
        with resolve_selection(app, [target], write=True) as (tags, snapshot, bodies):
            tag = tags[0]
            params = cut(args, bodies[tag]["bounds_mm"])
            if type == "counterbore":
                params.update(target=tag, bore=d, outer=cb_d, recess=cb_depth)
                return workshop_tools.submit("counterbore", params, snapshot)
            params.update(target=tag, d=d)
            return solid_tools.request("hole", params, snapshot)
