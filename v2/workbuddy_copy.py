"""WorkBuddy V1 copy inputs, bound to a measured V2 solid and manual review."""
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StrictBool, StrictFloat, StrictInt, StrictStr, model_validator

import serve
from solid_ops import scalar
import task_journal as tasks


FIELDS = {
    "nx_mirror": ({"body_id", "plane"}, {"offset"}),
    "nx_linear_pattern": ({"body_id", "direction", "count", "spacing"}, {"reverse"}),
    "nx_circular_pattern": ({"body_id", "axis", "center", "count", "angle"}, {"reverse"}),
}
NAMES = frozenset(FIELDS)
Axis = Literal["X", "Y", "Z"]
Plane = Literal["XY", "XZ", "YZ"]
# Match the V1 declaration. The bounded V2 Journal only accepts 2..32.
Count = Annotated[StrictInt, Field(ge=2, le=1000)]
Spacing = Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False)]
Sweep = Annotated[StrictFloat, Field(gt=0, le=360, allow_inf_nan=False)]


class Point3D(BaseModel):
    """A 3D point in model space (mm)."""
    x: StrictFloat
    y: StrictFloat
    z: StrictFloat

    @model_validator(mode="before")
    @classmethod
    def coordinates(cls, value):
        if type(value) is not dict or set(value) != {"x", "y", "z"}:
            raise ValueError("expected only x, y and z for the center")
        for coordinate in value.values():
            scalar(coordinate)
        return value


def validate_inputs(name, args):
    """Validate original JSON before resolving a reference or creating a ticket."""
    if name not in NAMES or type(args) is not dict:
        raise ValueError("unknown copy request")
    required, optional = FIELDS[name]
    if not required <= args.keys() <= required | optional:
        raise ValueError("missing or unexpected copy parameters")
    if type(args["body_id"]) is not str or not args["body_id"].strip():
        raise ValueError("use the latest nx_list_bodies reference")
    if name == "nx_mirror":
        if args["plane"] not in ("XY", "XZ", "YZ"):
            raise ValueError("expected XY, XZ or YZ")
        scalar(args.get("offset", 0))
        return
    if type(args["count"]) is not int or not 2 <= args["count"] <= 32:
        raise ValueError("V2 supports count 2..32 including the source; at most 32 resulting solids")
    if type(args.get("reverse", False)) is not bool:
        raise ValueError("reverse must be a boolean")
    if args.get("direction", args.get("axis")) not in ("X", "Y", "Z"):
        raise ValueError("expected X, Y or Z")
    if name == "nx_linear_pattern":
        scalar(args["spacing"], 0.01)
    else:
        Point3D.model_validate(args["center"])
        if scalar(args["angle"], 0.01) > 360:
            raise ValueError("expected an angle of 0.01..360 degrees")


def register(app, root, resolve):
    """Use the same write-bound resolver as workbuddy_edit.register."""
    native = serve.create("copy", root, None)

    def submit(name, body_id, **params):
        validate_inputs(name, dict(body_id=body_id, **params))
        with resolve(body_id) as (tag, snapshot, _):
            if (not native.expected or tasks.bound_installation.get() != native.expected
                    or not tasks.bound_work.get()):
                raise ValueError("expected the confirmed work part and installation")
            tool = native._tool_manager.get_tool(name)
            return tool.fn(body_id=tag, snapshot=snapshot, **params)

    @app.tool()
    def nx_mirror(body_id: StrictStr, plane: Plane, offset: StrictFloat = 0.0) -> dict[str, object]:
        """Stage one independent reflected copy for review. Offset is signed mm along the positive normal."""
        return submit("nx_mirror", body_id, plane=plane, offset=offset)

    @app.tool()
    def nx_linear_pattern(
        body_id: StrictStr, direction: Axis, count: Count, spacing: Spacing,
        reverse: StrictBool = False,
    ) -> dict[str, object]:
        """Stage independent copies for review. Count includes original (2..32), spacing >= 0.01 mm."""
        return submit("nx_linear_pattern", body_id, direction=direction, count=count,
                      spacing=spacing, reverse=reverse)

    @app.tool()
    def nx_circular_pattern(
        body_id: StrictStr, axis: Axis, center: Point3D, count: Count, angle: Sweep,
        reverse: StrictBool = False,
    ) -> dict[str, object]:
        """Stage independent copies for review. Sweep 0.01..360 degrees, count includes original (2..32)."""
        return submit("nx_circular_pattern", body_id, axis=axis, center=center.model_dump(),
                      count=count, angle=angle, reverse=reverse)
