"""Opt-in WorkBuddy sketch inputs. Local XY drafts, reviewed V2 file writes."""
import argparse
import math
from pathlib import Path
import sys
from typing import Annotated

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic import Field, StrictBool, StrictFloat

import release_mcp
import sketch_constraints66 as rules
from release_mcp import Point2D
from task_journal import arc_profile

Positive = Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False)]
Nonnegative = Annotated[StrictFloat, Field(ge=0, allow_inf_nan=False)]
Sweep = Annotated[StrictFloat, Field(gt=0, le=360, allow_inf_nan=False)]
Numeric = frozenset("x1 y1 x2 y2 cx cy diameter radius start_angle end_angle start_deg end_deg angle".split())
Points = frozenset("start end center corner1 corner2 axis_start axis_end".split())


class SketchMenu(release_mcp.ReleaseMenu):
    async def call_tool(self, name, arguments):
        if name in rules.NAMES:
            rules.validate_inputs(name, arguments)
        # FastMCP may decode JSON in strings before Pydantic sees the input.
        for key, value in (arguments or {}).items():
            if key in Numeric and (type(value) not in (float, int) or not math.isfinite(value)):
                raise ValueError("expected a finite JSON number")
            if key in Points and type(value) is not dict:
                raise ValueError("expected an XY object")
        return await super().call_tool(name, arguments)


def _same(a, b):
    return math.dist(a, b) <= 1e-8


def create(root, *, constraints=False):
    roles = {}
    base = release_mcp.create(root, file_session=True, sketch_roles=roles)
    app = SketchMenu("nxak_v2_workbuddy_sketch")
    app.expected = base.expected
    app.file_session = base.file_session
    sketch = roles["sketch"]
    pending = {}

    def native(name):
        return sketch._tool_manager.get_tool(name).fn

    for name in ("nx_create_part", "nx_open_part", "nx_save_part", "nx_close_part",
                 "nx_export_step", "nx_create_sketch", "nx_extrude"):
        tool = base._tool_manager.get_tool(name)
        app.add_tool(tool.fn, name=name, description=tool.description)
    app.add_tool(native("nx_sketch_new"))

    def explicit(key):
        if not key:
            raise ValueError("supply the returned draft ID explicitly")
        return key

    def ready(key):
        if explicit(key) in pending:
            raise ValueError("close the arc explicitly with a chord or two radii first")
        return key

    @app.tool()
    def discard_draft(sketch_id: str) -> dict[str, object]:
        """Discard a local draft, including any partial arc. No effect on pending NX tasks."""
        result = native("discard_draft")(sketch_id)
        pending.pop(sketch_id, None)
        return result

    @app.tool()
    def nx_sketch_status(sketch: str | None = None) -> dict[str, object]:
        """Read the local draft by explicit ID. When enabled, refresh temporary line_tags and circle_tags. No native tags or DOF."""
        result = native("nx_sketch_status")(explicit(sketch))
        if sketch in pending:
            arc, _, radius_added = pending[sketch]
            result.update(pending_arc=arc, radius_added=radius_added)
        return issue(result) if constraints else result

    if constraints:
        issue = rules.register(app, native, ready)

    def begin(key, center, radius, start, end):
        state = nx_sketch_status(ready(key))
        if state["finished"] or state["lines"] or state["circles"] or "arc" in state:
            raise ValueError("arc needs an empty editable draft")
        arc = dict(center=center.model_dump(), radius=radius, start_deg=start, end_deg=end)
        # Validate and calculate endpoints. Do not add any closure to the draft.
        edges = arc_profile(dict(arc, closure="sector"))[4]
        pending[key] = arc, edges, False
        return nx_sketch_status(key)

    @app.tool()
    def nx_sketch_arc(
        sketch_id: str, center: Point2D, radius: Positive,
        start_angle: Nonnegative = 0.0, end_angle: Nonnegative = 90.0,
    ) -> dict[str, object]:
        """Start one CCW arc. Add a line from end to start, or end to center then center to start."""
        return begin(sketch_id, center, radius, start_angle, end_angle)

    @app.tool()
    def nx_sketch_add_arc(
        cx: StrictFloat, cy: StrictFloat, radius: StrictFloat,
        start_deg: StrictFloat = 0.0, end_deg: StrictFloat = 180.0,
        sketch: str | None = None,
    ) -> dict[str, object]:
        """Start an open CCW arc by explicit draft ID. Add a chord or both radii before closing."""
        return begin(sketch, Point2D(x=cx, y=cy), radius, start_deg, end_deg)

    @app.tool()
    def nx_sketch_line(sketch_id: str, start: Point2D, end: Point2D) -> dict[str, object]:
        """Append a connected line in mm, or an explicit closure edge for the open arc."""
        if sketch_id not in pending:
            return native("nx_sketch_line")(sketch_id, start, end)
        arc, edges, radius_added = pending[sketch_id]
        a, b = (start.x, start.y), (end.x, end.y)
        expected, center = edges[0]
        if not _same(a, center if radius_added else expected):
            raise ValueError("line must continue from the current endpoint")
        if not radius_added and _same(b, center):
            pending[sketch_id] = arc, edges, True
            return nx_sketch_status(sketch_id)
        if not _same(b, edges[1][1]):
            raise ValueError("line must close the arc or reach its center")
        result = native("nx_sketch_arc")(
            sketch_id, Point2D(**arc["center"]), arc["radius"], arc["start_deg"],
            arc["end_deg"], "sector" if radius_added else "chord",
        )
        del pending[sketch_id]
        return result

    @app.tool()
    def nx_sketch_add_line(
        x1: StrictFloat, y1: StrictFloat, x2: StrictFloat, y2: StrictFloat,
        sketch: str | None = None,
    ) -> dict[str, object]:
        """Append a connected local line to an explicit draft. No native curve tags."""
        return nx_sketch_line(explicit(sketch), Point2D(x=x1, y=y1), Point2D(x=x2, y=y2))

    @app.tool()
    def nx_sketch_rectangle(
        sketch_id: str, corner1: Point2D, corner2: Point2D,
    ) -> dict[str, object]:
        """Add an outer rectangle to an empty XY draft."""
        return native("nx_sketch_rectangle")(ready(sketch_id), corner1, corner2)

    @app.tool()
    def nx_sketch_circle(sketch_id: str, center: Point2D, diameter: Positive) -> dict[str, object]:
        """Add a local circle by diameter. Interior circles are holes."""
        return native("nx_sketch_circle")(ready(sketch_id), center, diameter)

    @app.tool()
    def nx_sketch_add_circle(
        cx: StrictFloat, cy: StrictFloat, radius: StrictFloat, sketch: str | None = None,
    ) -> dict[str, object]:
        """Add a local circle by radius to an explicit draft. No native curve tags."""
        return native("nx_sketch_add_circle")(cx, cy, radius, ready(sketch))

    @app.tool()
    def nx_sketch_solve(sketch: str | None = None) -> dict[str, object]:
        """Recompute local closed draft geometry only. No native DOF calculation."""
        return native("nx_sketch_solve")(ready(sketch))

    @app.tool()
    def nx_finish_sketch(sketch_id: str) -> dict[str, object]:
        """Validate and freeze a closed local draft. No NX changes."""
        return native("nx_finish_sketch")(ready(sketch_id))

    @app.tool()
    def nx_sketch_close(sketch: str | None = None) -> dict[str, object]:
        """Freeze an explicitly selected, already closed draft."""
        return nx_finish_sketch(explicit(sketch))

    @app.tool()
    def nx_revolve(
        sketch_id: str, axis_start: Point2D, axis_end: Point2D,
        angle: Sweep = 360.0, reverse: StrictBool = False,
    ) -> dict[str, object]:
        """Stage a convex XY polygon revolution for NX review after a confirmed file action."""
        with base.file_session.selected():
            return native("nx_revolve")(ready(sketch_id), axis_start, axis_end, angle, reverse)

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--only", action="append")
    parser.add_argument("--constraints", action="store_true")
    args = parser.parse_args()
    app = create(args.root, constraints=args.constraints)
    release_mcp.serve.restrict(app, args.only)
    app.run(transport="stdio")
