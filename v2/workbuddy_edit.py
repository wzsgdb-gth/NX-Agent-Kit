"""V1 hole and edge inputs, scoped to verified V2 selections and manual review."""
import math
from typing import Annotated

from pydantic import Field, StrictFloat, StrictInt

from release_mcp import Point2D
import serve
from solid_ops import scalar

NAMES = frozenset((
    "nx_hole", "nx_counterbore_hole", "nx_countersink_hole", "nx_edge_blend", "nx_chamfer",
))
Positive = Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False)]
Offset = Annotated[StrictFloat, Field(ge=0, allow_inf_nan=False)]
Angle = Annotated[StrictFloat, Field(gt=0, lt=180, allow_inf_nan=False)]


def _indices(values):
    if (type(values) is not list or not 1 <= len(values) <= 32
            or any(type(i) is not int or not 0 <= i < 80 for i in values)
            or len(set(values)) != len(values)):
        raise ValueError("provide 1..32 distinct zero-based indices from nx_list_edges")
    return values


def validate_inputs(name, args):
    """Reject implicit all-edge selection and coercion of strings before MCP dispatch."""
    if name not in NAMES or type(args.get("body_id")) is not str or not args["body_id"]:
        raise ValueError("supply a current body reference")
    if name in ("nx_edge_blend", "nx_chamfer"):
        _indices(args.get("edge_indices"))
    for key, value in args.items():
        if key == "center":
            if type(value) is not dict or set(value) != {"x", "y"}:
                raise ValueError("center must be an XY object")
            scalar(value["x"])
            scalar(value["y"])
        elif key not in ("body_id", "edge_indices"):
            scalar(value, 0 if key == "start_offset" else 0.01)


def _simple_cut(bounds, start, depth):
    # V1 sketches at z=0, then subtracts along +Z. The V2 cutter starts at
    # bounds[5] - offset and cuts down. Clip only overtravel above the body.
    if (not isinstance(bounds, (list, tuple)) or len(bounds) != 6
            or any(type(v) not in (int, float) or not math.isfinite(v) for v in bounds)
            or any(bounds[i] >= bounds[i + 3] for i in range(3))):
        raise ValueError("missing or invalid measured body bounds")
    # V1 serializes the two extrusion limits with :g. Avoid changing a cut
    # where rounding to six significant digits would move a limit.
    end = start + depth
    if any(abs(float(format(n, "g")) - n) > 1e-9 for n in (start, end)):
        raise ValueError("use extrusion limits representable with six significant digits")
    low, high = bounds[2], bounds[5]
    if start >= high or end <= low:
        raise ValueError("the requested XY extrusion misses this body's Z range")
    return max(0.0, high - end), min(depth, high - start)


def register(app, root, resolve):
    edit = serve.create("edit", root, None)
    machining = serve.create("machining", root, None)

    @app.tool()
    def nx_hole(
        body_id: str, center: Point2D, diameter: Positive, depth: Positive,
        start_offset: Offset = 0.0,
    ) -> dict[str, object]:
        """Review a cylindrical cut along +Z from absolute start_offset in mm on a flat plate."""
        with resolve(body_id) as (tag, snapshot, bounds):
            offset, distance = _simple_cut(bounds, start_offset, depth)
            return edit._tool_manager.get_tool("nx_hole").fn(
                tag, center, diameter, distance, snapshot=snapshot, start_offset=offset,
            )

    @app.tool()
    def nx_counterbore_hole(
        body_id: str, center: Point2D, hole_diameter: Positive, hole_depth: Positive,
        counterbore_diameter: Positive, counterbore_depth: Positive, start_offset: Offset = 0.0,
    ) -> dict[str, object]:
        """Review two coaxial cuts down from the same bounding-box top minus offset, in mm."""
        with resolve(body_id) as (tag, snapshot, _):
            return machining._tool_manager.get_tool("nx_counterbore_hole").fn(
                tag, center, hole_diameter, hole_depth, counterbore_diameter, counterbore_depth,
                snapshot=snapshot, start_offset=start_offset,
            )

    @app.tool()
    def nx_countersink_hole(
        body_id: str, center: Point2D, hole_diameter: Positive, hole_depth: Positive,
        countersink_diameter: Positive, countersink_angle: Angle = 90.0, start_offset: Offset = 0.0,
    ) -> dict[str, object]:
        """Review a conical recess, wide at the top, and a bore along -Z. Included angle in degrees."""
        with resolve(body_id) as (tag, snapshot, _):
            return machining._tool_manager.get_tool("nx_countersink_hole").fn(
                tag, center, hole_diameter, hole_depth, countersink_diameter, snapshot=snapshot,
                countersink_angle=countersink_angle, start_offset=start_offset,
            )

    def finish(name, body_id, size, indices):
        # Both versions enumerate body.GetEdges() without reordering. Require
        # the caller's explicit list, checked again against the current snapshot.
        edges = _indices(indices)
        with resolve(body_id, edges=edges) as (tag, snapshot, _):
            return edit._tool_manager.get_tool(name).fn(tag, size, edges, snapshot=snapshot)

    @app.tool()
    def nx_edge_blend(
        body_id: str, radius: Positive, edge_indices: list[StrictInt] | None = None,
    ) -> dict[str, object]:
        """Review a fillet in mm. Explicit current zero-based edge indices are required."""
        return finish("nx_edge_blend", body_id, radius, edge_indices)

    @app.tool()
    def nx_chamfer(
        body_id: str, offset: Positive, edge_indices: list[StrictInt] | None = None,
    ) -> dict[str, object]:
        """Review a symmetric chamfer in mm. Explicit current zero-based edge indices are required."""
        return finish("nx_chamfer", body_id, offset, edge_indices)
