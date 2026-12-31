"""Opt-in V1 names with explicit V2 selection and review requirements."""

from typing import Literal

from solid_ops import tag
from solid_tools import request
from task_journal import revolution, stage
from task_tools import XY
from workshop_tools import submit


def polygon(points):
    rows = [p.model_dump() for p in points]
    if rows and rows[0] == rows[-1]:
        rows.pop()
    if not 3 <= len(rows) <= 64:
        raise ValueError("expected 3..64 ordered XY vertices")
    return [[a, b] for a, b in zip(rows, rows[1:] + rows[:1], strict=True)]


def register(server, read):
    @server.tool()
    def nx_inspect() -> dict[str, object]:
        """Read work part counts without filenames."""
        return read("nx_part_info")

    @server.tool()
    def nx_edges(body: str, limit: int = 40) -> dict[str, object]:
        """Read indexed edges and snapshot of one body, limit 1..80."""
        if not 1 <= limit <= 80:
            raise ValueError("edge limit must be 1..80")
        data = read("nx_list_edges:" + tag(body))
        return {
            **data,
            "edges": data["edges"][:limit],
            "partial": data["partial"] or len(data["edges"]) > limit,
        }

    @server.tool()
    def nx_legacy_chamfer(
        body: str, edges: list[int], offset: float, snapshot: str
    ) -> dict[str, object]:
        """Stage symmetric chamfer using zero-based indices and snapshot from nx_edges."""
        return request(
            "chamfer", {"target": body, "indices": edges, "size": offset}, snapshot
        )

    @server.tool()
    def nx_fillet(
        body: str, edges: list[int], r: float, snapshot: str
    ) -> dict[str, object]:
        """Stage constant edge blend using nx_edges indices and snapshot."""
        return request("blend", {"target": body, "indices": edges, "size": r}, snapshot)

    @server.tool()
    def nx_legacy_hole(
        target: str, origin: XY, d: float, depth: float, snapshot: str
    ) -> dict[str, object]:
        """Stage one plain -Z cylindrical cut at XY from bounding box top. Flat plates only."""
        return request(
            "hole",
            {
                "target": target,
                "x": origin.x,
                "y": origin.y,
                "d": d,
                "depth": depth,
                "offset": 0,
            },
            snapshot,
        )

    @server.tool()
    def nx_legacy_shell(
        body: str, remove: int, thickness: float, snapshot: str
    ) -> dict[str, object]:
        """Stage inward shell. Supply one zero-based face index and nx_list_faces snapshot."""
        return submit(
            "shell", {"target": body, "index": remove, "thickness": thickness}, snapshot
        )

    @server.tool()
    def nx_mirror_body(
        body_tag: str,
        plane: Literal["XY", "YZ", "XZ"],
        snapshot: str,
        offset: float = 0,
    ) -> dict[str, object]:
        """Stage an independent mirror copy across a principal plane with offset in mm."""
        return request(
            "mirror", {"target": body_tag, "plane": plane, "shift": offset}, snapshot
        )

    @server.tool()
    def nx_pattern(
        target: str,
        count: int,
        axis: Literal["X", "Y", "Z"],
        step: float,
        snapshot: str,
        reverse: bool = False,
    ) -> dict[str, object]:
        """Stage separate linear copies only. Count includes source. Step in mm."""
        return request(
            "linear",
            {
                "target": target,
                "count": count,
                "axis": axis,
                "spacing": step,
                "reverse": reverse,
            },
            snapshot,
        )

    @server.tool()
    def nx_legacy_extrude(
        points: list[XY], distance: float, reverse: bool = False
    ) -> dict[str, object]:
        """Stage a separate solid from a simple XY polygon, along Z. Distance in mm."""
        return stage(
            {
                "op": "extrude",
                "lines": polygon(points),
                "circles": [],
                "distance": distance,
                "reverse": reverse,
                "offset": 0,
            }
        )

    @server.tool()
    def nx_legacy_revolve(
        points: list[XY],
        axis_point: XY,
        axis_dir: XY,
        angle: float = 360,
        reverse: bool = False,
    ) -> dict[str, object]:
        """Stage a convex XY polygon around an in-plane direction. Sweep in degrees."""
        job = {
            "op": "revolve",
            "lines": polygon(points),
            "circles": [],
            "axis_start": axis_point.model_dump(),
            "axis_end": {
                "x": axis_point.x + axis_dir.x,
                "y": axis_point.y + axis_dir.y,
            },
            "angle": angle,
            "reverse": reverse,
        }
        expected = revolution(job)[2]
        return {**stage(job), "expected_mm3": expected}
