"""WorkBuddy V1 shape inputs for the V2 reviewed, metric file session.

V1 nx_vpulley includes a hub, bore, keyway and optional holes. The conceptual
V2 grooved blank cannot satisfy that contract, so it is not registered.
"""
import math
from typing import Any, Literal

from pydantic import StrictBool, StrictFloat

import serve
from solid_ops import vector

NAMES = frozenset(("nx_box", "nx_sphere", "nx_cylinder", "nx_cone", "nx_shaft", "nx_tube"))
Operation = Literal["create", "unite", "subtract", "intersect"]
Position = list[StrictFloat] | None


def _number(value):
    if type(value) not in (int, float) or not -100000 <= value <= 100000:
        raise ValueError("expected a finite JSON number within metric limits")


def _segments(rows):
    if type(rows) is not list or not 1 <= len(rows) <= 24:
        raise ValueError("expected 1..24 V1 shaft segments")
    mapped = []
    for row in rows:
        if type(row) is not dict or set(row) != {"d", "len"}:
            raise ValueError("each V1 segment requires exactly d and len in mm")
        _number(row["d"])
        _number(row["len"])
        mapped.append({"d": float(row["d"]), "l": float(row["len"])})
    return mapped


def validate_inputs(name, args):
    """Check raw JSON before FastMCP attempts to decode strings as numbers or lists."""
    if name not in NAMES:
        raise ValueError("unsupported shape")
    for key, value in args.items():
        if key == "operation":
            if value != "create":
                raise ValueError("only independent new solids are supported")
        elif key == "target":
            if value is not None:
                raise ValueError("no target allowed for a new solid")
        elif key == "center" and name == "nx_box":
            if type(value) is not bool:
                raise ValueError("expected a JSON boolean")
        elif key in ("origin", "axis_point", "center", "dir"):
            if value is not None:
                vector(value)
        elif key == "segments":
            _segments(value)
        else:
            _number(value)


def register(app, root, tracker):
    """Register only standalone primitives and supported revolved profiles."""
    primitive = serve.create("primitive", root, None)
    rotary = serve.create("rotary", root, None)

    def submit(name, operation, target, **params):
        if operation != "create" or target is not None:
            raise ValueError("only create without a target is supported")
        role = rotary if name in ("nx_shaft", "nx_tube") else primitive
        tool = role._tool_manager.get_tool(name)
        with tracker.selected():
            return tool.fn(**params)

    @app.tool()
    def nx_box(
        l: StrictFloat, w: StrictFloat, h: StrictFloat, origin: Position = None,
        center: StrictBool = False, operation: Operation = "create", target: str | None = None,
    ) -> dict[str, object]:
        """Stage an independent block in mm. Origin is the minimum corner or center when requested."""
        return submit("nx_box", operation, target, l=l, w=w, h=h, origin=origin, center=center)

    @app.tool()
    def nx_sphere(
        d: StrictFloat, center: Position = None, operation: Operation = "create",
        target: str | None = None,
    ) -> dict[str, object]:
        """Stage an independent sphere by diameter and center in mm. Default center is the origin."""
        return submit("nx_sphere", operation, target, d=d, center=center)

    @app.tool()
    def nx_cylinder(
        d: StrictFloat, h: StrictFloat, origin: Position = None, dir: Position = None,
        operation: Operation = "create", target: str | None = None,
    ) -> dict[str, object]:
        """Stage a cylinder by diameter, height and base center in mm. Default direction is +Z."""
        return submit("nx_cylinder", operation, target, d=d, h=h, origin=origin, dir=dir)

    @app.tool()
    def nx_cone(
        d1: StrictFloat, d2: StrictFloat, h: StrictFloat, origin: Position = None,
        dir: Position = None, operation: Operation = "create", target: str | None = None,
    ) -> dict[str, object]:
        """Stage a cone in mm with base diameter d1 > top diameter d2 >= 0. Default axis +Z."""
        return submit("nx_cone", operation, target, d1=d1, d2=d2, h=h, origin=origin, dir=dir)

    @app.tool()
    def nx_shaft(
        segments: list[dict[str, Any]], axis_point: Position = None,
        operation: Operation = "create", target: str | None = None,
    ) -> dict[str, object]:
        """Stage a shaft from x=0 along +X. Segments use d and len in mm. Axis must be the X axis."""
        # The legacy profile always starts at x=0. axis_point locates an
        # infinite line, whereas V2's origin also translates the entire profile.
        if axis_point is not None and vector(axis_point)[1:] != [0, 0]:
            raise ValueError("offset revolution axes are unsupported")
        return submit("nx_shaft", operation, target, segments=_segments(segments))

    @app.tool()
    def nx_tube(
        od: StrictFloat, id: StrictFloat, h: StrictFloat, origin: Position = None,
        dir: Position = None, operation: Operation = "create", target: str | None = None,
    ) -> dict[str, object]:
        """Stage a hollow cylinder in mm by outer and inner diameters. Unit direction, default +Z."""
        # V1 translates the through cutter by the raw direction vector.
        if dir is not None and not math.isclose(math.hypot(*vector(dir)), 1.0, rel_tol=1e-9):
            raise ValueError("tube requires a unit direction for a through bore")
        return submit("nx_tube", operation, target, od=od, id=id, h=h, origin=origin, dir=dir)
