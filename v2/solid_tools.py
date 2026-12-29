"""Small separate MCP menus for generating solids, measuring and editing."""

import math
from typing import Literal

from solid_ops import tag, volume
from task_journal import stage
from task_tools import XY


def request(kind, params, snapshot=None):
    response = stage(
        {"op": "solid", "kind": kind, "params": params, "snapshot": snapshot}
    )
    response["kind"] = kind
    if snapshot is None:
        response["expected_mm3"] = volume(kind, params)
    return response


def primitives(server):
    @server.tool()
    def nx_box(
        l: float,
        w: float,
        h: float,
        origin: list[float] | None = None,
        center: bool = False,
        operation: Literal["create"] = "create",
        target: None = None,
    ) -> dict[str, object]:
        """Stage a separate metric block. origin is the minimum corner unless center=true."""
        pos = origin if origin is not None else [0.0, 0.0, 0.0]
        if center:
            pos = [a - b / 2 for a, b in zip(pos, (l, w, h), strict=True)]
        return request("box", {"l": l, "w": w, "h": h, "origin": pos})

    @server.tool()
    def nx_sphere(
        d: float,
        center: list[float] | None = None,
        operation: Literal["create"] = "create",
        target: None = None,
    ) -> dict[str, object]:
        """Stage a separate sphere in mm. d is the diameter."""
        return request(
            "sphere",
            {"d": d, "center": center if center is not None else [0.0, 0.0, 0.0]},
        )

    @server.tool()
    def nx_cylinder(
        d: float,
        h: float,
        origin: list[float] | None = None,
        dir: list[float] | None = None,
        operation: Literal["create"] = "create",
        target: None = None,
    ) -> dict[str, object]:
        """Stage a separate cylinder in mm. Default base centre (0,0,0) and +Z."""
        return request(
            "cylinder",
            {
                "d": d,
                "h": h,
                "origin": origin if origin is not None else [0.0, 0.0, 0.0],
                "dir": dir if dir is not None else [0.0, 0.0, 1.0],
            },
        )

    @server.tool()
    def nx_cone(
        d1: float,
        d2: float,
        h: float,
        origin: list[float] | None = None,
        dir: list[float] | None = None,
        operation: Literal["create"] = "create",
        target: None = None,
    ) -> dict[str, object]:
        """Stage a separate cone or frustum. Base diameter d1 > d2 >= 0. Units mm."""
        return request(
            "cone",
            {
                "d1": d1,
                "d2": d2,
                "h": h,
                "origin": origin if origin is not None else [0.0, 0.0, 0.0],
                "dir": dir if dir is not None else [0.0, 0.0, 1.0],
            },
        )


def geometry(server, read):
    @server.tool()
    def nx_measure(tags: list[str] | None = None) -> dict[str, object]:
        """Read up to 32 solid bodies, volume and area in metric units; return selection snapshot."""
        report = read("nx_measure")
        if tags is not None:
            wanted = {tag(t) for t in tags}
            rows = [r for r in report["bodies"] if r["id"] in wanted]
            if not rows or len(rows) != len(tags):
                raise ValueError("unknown or repeated tag")
            report["bodies"] = rows
        report["total_volume_mm3"] = math.fsum(
            r["volume_mm3"] for r in report["bodies"]
        )
        return report

    @server.tool()
    def nx_check_body(
        body_id: str, expected_volume: float | None = None, tolerance: float = 0.001
    ) -> dict[str, object]:
        """Check one measured volume with absolute mm³ tolerance. Not a topology test."""
        if not 0 <= tolerance < math.inf or (
            expected_volume is not None and not 0 < expected_volume < math.inf
        ):
            raise ValueError("invalid volume or tolerance")
        report = nx_measure([body_id])
        diff = (
            None
            if expected_volume is None
            else report["total_volume_mm3"] - expected_volume
        )
        return {
            **report,
            "difference_mm3": diff,
            "within_tolerance": None if diff is None else abs(diff) <= tolerance,
        }

    @server.tool()
    def nx_list_edges(body_id: str) -> dict[str, object]:
        """Read the first 80 edges with zero-based indices, session tags, vertices and snapshot."""
        return read("nx_list_edges:" + tag(body_id))


def edits(server):
    @server.tool()
    def nx_boolean(
        target: str,
        tool: str,
        operation: Literal["unite", "subtract", "intersect"],
        snapshot: str,
    ) -> dict[str, object]:
        """Stage one boolean consuming the tool. Supply the current nx_measure snapshot."""
        return request(
            "boolean",
            {"target": target, "tool": tool, "operation": operation},
            snapshot,
        )

    @server.tool()
    def nx_unite(
        target_body_id: str, tool_body_ids: list[str], snapshot: str
    ) -> dict[str, object]:
        """Stage union with exactly one other solid from nx_measure."""
        if len(tool_body_ids) != 1:
            raise ValueError("one tool per operation")
        return nx_boolean(target_body_id, tool_body_ids[0], "unite", snapshot)

    @server.tool()
    def nx_hole(
        body_id: str,
        center: XY,
        diameter: float,
        depth: float,
        snapshot: str,
        start_offset: float = 0.0,
    ) -> dict[str, object]:
        """Stage a cylindrical cut along -Z from bounding-box top minus offset. Use flat plates."""
        return request(
            "hole",
            {
                "target": body_id,
                "x": center.x,
                "y": center.y,
                "d": diameter,
                "depth": depth,
                "offset": start_offset,
            },
            snapshot,
        )

    @server.tool()
    def nx_chamfer(
        body_id: str, offset: float, edge_indices: list[int], snapshot: str
    ) -> dict[str, object]:
        """Stage symmetric chamfer on explicit indices from nx_list_edges and its snapshot."""
        return request(
            "chamfer",
            {"target": body_id, "size": offset, "indices": edge_indices},
            snapshot,
        )

    @server.tool()
    def nx_edge_blend(
        body_id: str, radius: float, edge_indices: list[int], snapshot: str
    ) -> dict[str, object]:
        """Stage constant-radius fillets on explicit indices from nx_list_edges and its snapshot."""
        return request(
            "blend",
            {"target": body_id, "size": radius, "indices": edge_indices},
            snapshot,
        )


def copies(server):
    @server.tool()
    def nx_mirror(
        body_id: str,
        plane: Literal["XY", "XZ", "YZ"],
        snapshot: str,
        offset: float = 0.0,
    ) -> dict[str, object]:
        """Stage a copy reflected across a principal plane shifted along the positive normal."""
        return request(
            "mirror", {"target": body_id, "plane": plane, "shift": offset}, snapshot
        )

    @server.tool()
    def nx_linear_pattern(
        body_id: str,
        direction: Literal["X", "Y", "Z"],
        count: int,
        spacing: float,
        snapshot: str,
        reverse: bool = False,
    ) -> dict[str, object]:
        """Stage separate translated copies. Count includes original. No associative pattern."""
        return request(
            "linear",
            {
                "target": body_id,
                "axis": direction,
                "count": count,
                "spacing": spacing,
                "reverse": reverse,
            },
            snapshot,
        )

    @server.tool()
    def nx_circular_pattern(
        body_id: str,
        axis: Literal["X", "Y", "Z"],
        center: dict[str, float],
        count: int,
        angle: float,
        snapshot: str,
        reverse: bool = False,
    ) -> dict[str, object]:
        """Copy a solid around x,y,z centre. Sweep in degrees, count includes original."""
        if set(center) != {"x", "y", "z"}:
            raise ValueError("expected x,y,z")
        return request(
            "circular",
            {
                "target": body_id,
                "axis": axis,
                "count": count,
                "center": [center[c] for c in "xyz"],
                "angle": angle,
                "reverse": reverse,
            },
            snapshot,
        )
