"""MCP-side draft state. Only validated, fixed operations cross into NX."""

import secrets
from typing import Literal

from pydantic import BaseModel, ConfigDict

from task_journal import (
    arc_profile,
    number,
    part_path,
    point,
    profile,
    profile_area,
    revolution,
    segment,
    stage,
    task_status,
)


class XY(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)
    x: float
    y: float


def session_tools(server, expected=None):
    from channel import query, state_path
    from task_journal import receipt

    @server.tool()
    def nx_release() -> dict[str, object]:
        """End only the current read-only Journal listener. Leaves NX and files open."""
        reply = query(state_path("default"), "nx_release", expected)
        if "error" in reply:
            raise RuntimeError("listener cannot release")
        return reply["result"]

    @server.tool()
    def nx_undo(task_id: str) -> dict[str, object]:
        """Request rollback during preview_journal.py only. Check the receipt after NX approval."""
        receipt(task_id)
        reply = query(state_path("preview"), "undo:" + task_id, expected)
        if "error" in reply:
            raise ValueError("not the current preview task")
        return reply["result"]

    @server.tool()
    def nx_legacy_undo(task_id: str, count: Literal[1] = 1) -> dict[str, object]:
        """One active preview only. Never accesses older undo marks."""
        return nx_undo(task_id)


def files(server):
    @server.tool()
    def nx_close_part(path: str, save: Literal[False] = False) -> dict[str, object]:
        """Stage closing only an unmodified, saved standalone test part. No discard or save."""
        if not part_path(path).is_file():
            raise ValueError("missing test part")
        return stage({"op": "close", "path": path})

    @server.tool()
    def nx_task_status(task_id: str) -> dict[str, object]:
        """Read the local receipt for a files or sketch task. Never retry writes automatically."""
        return task_status(task_id)

    @server.tool()
    def nx_create_part(path: str, units: Literal["mm"] = "mm") -> dict[str, object]:
        """Request a new metric part. Simple .prt filename only, never overwrite."""
        if part_path(path).exists():
            raise FileExistsError("destination exists")
        return stage({"op": "new", "path": path})

    @server.tool()
    def nx_open_part(path: str) -> dict[str, object]:
        """Request opening a .prt filename in the isolated test directory."""
        if not part_path(path).is_file():
            raise FileNotFoundError("missing test part")
        return stage({"op": "open", "path": path})

    @server.tool()
    def nx_save_part(path: str) -> dict[str, object]:
        """Request saving only the work part matching this exact test filename."""
        return stage({"op": "save", "path": path})

    @server.tool()
    def nx_new_part(label: str) -> dict[str, object]:
        """Stage a new metric test part. Simple name with optional .prt suffix."""
        return nx_create_part(
            label if label.lower().endswith(".prt") else label + ".prt"
        )

    @server.tool()
    def nx_legacy_open_part(filename: str) -> dict[str, object]:
        """Stage opening a simple .prt filename in the test workspace."""
        return nx_open_part(filename)

    @server.tool()
    def nx_save(filename: str, overwrite: Literal[False] = False) -> dict[str, object]:
        """Stage in-place save of the matching work part only. No Save As."""
        return nx_save_part(filename)


def sketches(server):
    drafts = {}

    def draft(key, finished=False):
        if key not in drafts or drafts[key]["finished"] != finished:
            raise ValueError("missing draft or wrong stage")
        return drafts[key]

    def summary(key):
        item = drafts[key]
        return {
            "sketch_id": key,
            **(
                {"arc": item["arc"], "area_mm2": arc_profile(item["arc"])[-1]}
                if "arc" in item
                else {}
            ),
            "lines": len(item["lines"]),
            "circles": len(item["circles"]),
            "finished": item["finished"],
            "model_modified": False,
        }

    from draft_solver import attach

    attach(server, drafts, draft, summary)

    @server.tool()
    def nx_create_sketch(plane: Literal["XY"] = "XY") -> dict[str, object]:
        """Begin an in-memory XY draft, not yet an NX object. Units mm."""
        if len(drafts) >= 16:
            raise ValueError("discard unused drafts first")
        key = secrets.token_hex(12)
        drafts[key] = {"lines": [], "circles": [], "finished": False}
        return summary(key)

    @server.tool()
    def nx_sketch_arc(
        sketch_id: str,
        center: XY,
        radius: float,
        start_angle: float,
        end_angle: float,
        closure: Literal["chord", "sector"],
    ) -> dict[str, object]:
        """One closed XY profile in an empty draft. CCW degrees, 0 < end-start < 360. Extrusion only."""
        item = draft(sketch_id)
        if item["lines"] or item["circles"] or "arc" in item:
            raise ValueError("arc needs an empty draft")
        arc = {
            "center": center.model_dump(),
            "radius": radius,
            "start_deg": start_angle,
            "end_deg": end_angle,
            "closure": closure,
        }
        arc_profile(arc)
        item["arc"] = arc
        return summary(sketch_id)

    @server.tool()
    def nx_sketch_add_arc(
        cx: float,
        cy: float,
        radius: float,
        start_deg: float,
        end_deg: float,
        sketch: str,
        closure: Literal["chord", "sector"],
    ) -> dict[str, object]:
        """Single CCW arc closed by a chord or two radii. Degrees, mm, empty draft only."""
        return nx_sketch_arc(
            sketch, XY(x=cx, y=cy), radius, start_deg, end_deg, closure
        )

    @server.tool()
    def nx_sketch_line(sketch_id: str, start: XY, end: XY) -> dict[str, object]:
        """Append one ordered segment. Close a convex polygon before finishing."""
        lines = draft(sketch_id)["lines"]
        a, b = start.model_dump(), end.model_dump()
        if (
            "arc" in draft(sketch_id)
            or draft(sketch_id).get("rules")
            or draft(sketch_id)["circles"]
            or len(lines) >= 64
            or (lines and lines[-1][1] == lines[0][0])
            or (lines and lines[-1][1] != a)
        ):
            raise ValueError("disconnected, degenerate or too many lines")
        segment(a, b)
        if lines and b == lines[0][0]:
            profile(lines + [[a, b]], [])
        lines.append([a, b])
        return summary(sketch_id)

    @server.tool()
    def nx_sketch_rectangle(
        sketch_id: str, corner1: XY, corner2: XY
    ) -> dict[str, object]:
        """Define the outer rectangle from opposite corners in mm."""
        item = draft(sketch_id)
        if "arc" in item or item["lines"] or item["circles"]:
            raise ValueError("rectangle requires empty draft")
        x, y = point(corner1.model_dump())
        u, v = point(corner2.model_dump())
        pts = [{"x": a, "y": b} for a, b in ((x, y), (u, y), (u, v), (x, v))]
        lines = [[pts[i], pts[(i + 1) % 4]] for i in range(4)]
        profile(lines, [])
        item["lines"] = lines
        item["rules"] = {
            (i, "vertical_line" if i % 2 else "horizontal_line"): 0.0 for i in range(4)
        }
        return summary(sketch_id)

    @server.tool()
    def nx_sketch_circle(
        sketch_id: str, center: XY, diameter: float
    ) -> dict[str, object]:
        """Add a circle. The first contour is outer, later circles form through holes."""
        item = draft(sketch_id)
        if "arc" in item:
            raise ValueError("arc profile already closed")
        rings = item["circles"] + [[center.model_dump(), diameter]]
        profile(item["lines"], rings)
        item["circles"] = rings
        return summary(sketch_id)

    @server.tool()
    def nx_finish_sketch(sketch_id: str) -> dict[str, object]:
        """Validate and freeze a closed local draft. Next call nx_extrude or nx_revolve."""
        item = draft(sketch_id)
        if "arc" in item:
            arc_profile(item["arc"])
        else:
            profile(item["lines"], item["circles"])
        item["finished"] = True
        return summary(sketch_id)

    @server.tool()
    def nx_extrude(
        sketch_id: str,
        distance: float,
        reverse: bool = False,
        start_offset: float = 0.0,
        operation: Literal["create"] = "create",
        target_body_id: str | None = None,
    ) -> dict[str, object]:
        """Stage an XY solid for manual review. Distance is thickness in mm beyond start_offset along +Z (reverse for -Z)."""
        if target_body_id is not None:
            raise ValueError("only standalone solids are supported")
        item = draft(sketch_id, True)
        area = (
            arc_profile(item["arc"])[-1]
            if "arc" in item
            else profile_area(*profile(item["lines"], item["circles"]))
        )
        result = stage(
            {
                "op": "extrude",
                "distance": number(distance, 0.01),
                "reverse": reverse,
                "offset": number(start_offset, 0),
                **(
                    {"arc": item["arc"]}
                    if "arc" in item
                    else {"lines": item["lines"], "circles": item["circles"]}
                ),
            }
        )
        result["expected_mm3"] = area * distance
        del drafts[sketch_id]
        return result

    @server.tool()
    def nx_revolve(
        sketch_id: str,
        axis_start: XY,
        axis_end: XY,
        angle: float = 360.0,
        reverse: bool = False,
    ) -> dict[str, object]:
        """Stage a convex polygon revolved about an XY axis outside or on the boundary."""
        item = draft(sketch_id, True)
        if "arc" in item:
            raise ValueError("arc profile supports extrusion only")
        job = {
            "op": "revolve",
            "axis_start": axis_start.model_dump(),
            "axis_end": axis_end.model_dump(),
            "angle": angle,
            "reverse": reverse,
            "lines": item["lines"],
            "circles": item["circles"],
        }
        expected = revolution(job)[2]
        result = stage(job)
        del drafts[sketch_id]
        return {**result, "expected_mm3": expected}

    @server.tool()
    def discard_draft(sketch_id: str) -> dict[str, object]:
        """Discard an in-memory draft without touching pending tasks or NX."""
        if sketch_id not in drafts:
            raise ValueError("unknown draft")
        del drafts[sketch_id]
        return {"discarded": True}

    @server.tool()
    def nx_sketch_new() -> dict[str, object]:
        """Start a local XY draft. Supply returned sketch_id as sketch."""
        return nx_create_sketch()

    @server.tool()
    def nx_sketch_add_line(
        x1: float, y1: float, x2: float, y2: float, sketch: str
    ) -> dict[str, object]:
        """Append a connected XY line in mm to a local draft."""
        return nx_sketch_line(sketch, XY(x=x1, y=y1), XY(x=x2, y=y2))

    @server.tool()
    def nx_sketch_add_circle(
        cx: float, cy: float, radius: float, sketch: str
    ) -> dict[str, object]:
        """Append a circle by radius in mm. Inner circles become through holes."""
        return nx_sketch_circle(sketch, XY(x=cx, y=cy), 2 * radius)

    @server.tool()
    def nx_sketch_close(sketch: str) -> dict[str, object]:
        """Freeze the already closed local draft for nx_extrude or nx_revolve."""
        return nx_finish_sketch(sketch)
