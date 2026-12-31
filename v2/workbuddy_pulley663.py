"""Explicit, reviewed keyed pulley. Keep the independent background blank unchanged."""
from pydantic import StrictFloat, StrictInt, StrictStr
import production_tools
import task_journal as tasks

NAMES = frozenset({"nx_vpulley"})
FIELDS = frozenset("pitch_d bore grooves angle hub_d hub_w key_w key_h light_holes light_d light_r".split())


def validate_inputs(name, args):
    if name not in NAMES or type(args) is not dict or set(args) - FIELDS - {"filename"}:
        raise ValueError("unexpected pulley input")
    if args.get("filename") is not None:
        raise ValueError("save separately after review")
    for key in FIELDS.intersection(args):
        value = args[key]
        if (type(value) not in (float, int) or not 0 <= value <= 100000
                or (key in ("grooves", "light_holes") and type(value) is not int)):
            raise ValueError("use numeric metric inputs")
    if args.get("light_holes", 0):
        if not 2 <= args["light_holes"] <= 32 or not args.get("light_r") or not args.get("light_d", 60):
            raise ValueError("use 2..32 holes, positive radius and diameter")
    elif args.get("light_r", 0) or args.get("light_d", 60) != 60:
        raise ValueError("specify a hole count before radius or diameter")


def register(service, root, tracker):
    @service.tool()
    def nx_vpulley(
        pitch_d: StrictFloat = 140, bore: StrictFloat = 42, grooves: StrictInt = 7,
        angle: StrictFloat = 34, hub_d: StrictFloat = 90, hub_w: StrictFloat = 0,
        key_w: StrictFloat = 12, key_h: StrictFloat = 4.3, light_holes: StrictInt = 0,
        light_d: StrictFloat = 60, light_r: StrictFloat = 0, filename: StrictStr | None = None,
    ) -> dict[str, object]:
        """Stage an X-axis pulley centered at zero. Key tool starts 1 mm inside bore.
        Hub width zero means flush. No automatic save. Optional 2..32 lightening holes
        run along X (legacy V1 used Z), equally spaced at radius light_r from +Y
        toward +Z. Leave >0.1 mm to hub, groove roots and adjacent holes."""
        params = {k: v for k, v in locals().items() if k in FIELDS or k == "filename"}
        validate_inputs("nx_vpulley", params)
        del params["filename"]
        if not light_holes:
            for key in ("light_holes", "light_d", "light_r"):
                del params[key]
        params["hub_w"] = hub_w or 25 + (grooves-1)*19
        with tracker.selected():
            if not service.expected or tasks.bound_installation.get() != service.expected or not tracker.work_id:
                raise ValueError("bind an explicit metric test part first")
            return production_tools.submit("keyed_pulley", params)
