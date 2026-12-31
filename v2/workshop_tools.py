"""Opt-in MCP menus. Requests create local tickets, never live writes."""

from typing import Literal

import workshop as w
from task_journal import stage
from task_tools import XY


def submit(kind, params, snapshot=None):
    result = stage(
        {"op": "workshop", "kind": kind, "params": params, "snapshot": snapshot}
    )
    return {**result, "kind": kind}


def machining(server):
    @server.tool()
    def nx_counterbore_hole(
        body_id: str,
        center: XY,
        hole_diameter: float,
        hole_depth: float,
        counterbore_diameter: float,
        counterbore_depth: float,
        snapshot: str,
        start_offset: float = 0.0,
    ) -> dict[str, object]:
        """Stage a flat-bottom recess and bore on a horizontal plate. Depths from the same top."""
        return submit(
            "counterbore",
            {
                "target": body_id,
                "x": center.x,
                "y": center.y,
                "bore": hole_diameter,
                "depth": hole_depth,
                "outer": counterbore_diameter,
                "recess": counterbore_depth,
                "offset": start_offset,
            },
            snapshot,
        )

    @server.tool()
    def nx_countersink_hole(
        body_id: str,
        center: XY,
        hole_diameter: float,
        hole_depth: float,
        countersink_diameter: float,
        snapshot: str,
        countersink_angle: float = 90.0,
        start_offset: float = 0.0,
    ) -> dict[str, object]:
        """Stage countersunk hole along -Z. Angle is included angle in degrees."""
        p = {
            "target": body_id,
            "x": center.x,
            "y": center.y,
            "bore": hole_diameter,
            "depth": hole_depth,
            "outer": countersink_diameter,
            "angle": countersink_angle,
            "offset": start_offset,
        }
        return {**submit("countersink", p, snapshot), "recess_mm": w.recess(p)}

    @server.tool()
    def nx_helix(
        pitch: float = 5.0, diameter: float = 10.0, turns: float = 4.0
    ) -> dict[str, object]:
        """Stage a helix curve at NX default placement. This does not cut threads."""
        return submit("helix", {"pitch": pitch, "diameter": diameter, "turns": turns})


def surfaces(server, read):
    @server.tool()
    def nx_list_faces(body_id: str) -> dict[str, object]:
        """Read up to 80 face tags, zero-based indices, types and colours."""
        return read("nx_list_faces:" + w.tag(body_id))

    @server.tool()
    def nx_sheet_bodies() -> dict[str, object]:
        """List geometric sheet bodies and snapshot for thickening."""
        return read("nx_sheet_bodies")

    @server.tool()
    def nx_shell(
        body_id: str,
        thickness: float,
        remove_face_index: int,
        snapshot: str,
        inward: Literal[True] = True,
    ) -> dict[str, object]:
        """Stage inward shell with one face removed. Use nx_list_faces snapshot."""
        return submit(
            "shell",
            {"target": body_id, "thickness": thickness, "index": remove_face_index},
            snapshot,
        )

    @server.tool()
    def nx_loft(
        profiles: list[dict[str, float]],
        body: Literal["solid", "sheet"] = "solid",
        operation: Literal["create"] = "create",
    ) -> dict[str, object]:
        """Stage a loft through 2 to 12 circles {x,y,z,r} with ascending Z."""
        return submit("loft", {"profiles": profiles, "body": body})

    @server.tool()
    def nx_thicken(
        thickness: float, body: str, snapshot: str, reverse: bool = False
    ) -> dict[str, object]:
        """Stage thickening all faces of one sheet listed by nx_sheet_bodies."""
        return submit(
            "thicken",
            {"target": body, "thickness": thickness, "reverse": reverse},
            snapshot,
        )


def parameters(server, read):
    @server.tool()
    def nx_params(feature: str) -> dict[str, object]:
        """Read expressions of a feature tag from nx_list_features."""
        return read("nx_params:" + w.tag(feature))

    @server.tool()
    def nx_expressions(action: Literal["list"] = "list") -> dict[str, object]:
        """List at most 100 visible expressions. No expression evaluation."""
        return read("nx_expressions")

    @server.tool()
    def nx_set_param(
        feature: str, values: dict[str, float], snapshot: str
    ) -> dict[str, object]:
        """Stage literal numeric replacements by expression name from nx_params."""
        return submit("param", {"target": feature, "values": values}, snapshot)


def display(server):
    @server.tool()
    def nx_set_color(color: int, body_id: str, snapshot: str) -> dict[str, object]:
        """Stage a palette colour 1..216 on one body and all its faces."""
        return submit("color", {"target": body_id, "color": color}, snapshot)

    @server.tool()
    def nx_set_face_color(
        color: int, body_id: str, face_tags: list[str], snapshot: str
    ) -> dict[str, object]:
        """Stage a colour for selected faces on one body using nx_list_faces."""
        return submit(
            "face_color",
            {"target": body_id, "faces": face_tags, "color": color},
            snapshot,
        )

    @server.tool()
    def nx_fit_view() -> dict[str, object]:
        """Stage fitting the modeling work view."""
        return submit("view", {"orient": "fit"})

    @server.tool()
    def nx_view(
        action: Literal["fit", "orient"] = "orient",
        orient: Literal[
            "iso", "front", "back", "left", "right", "top", "bottom"
        ] = "iso",
    ) -> dict[str, object]:
        """Stage a standard orientation and fit, or fit alone."""
        return submit("view", {"orient": "fit" if action == "fit" else orient})


def exchange(server):
    @server.tool()
    def nx_export_step(path: str, snapshot: str) -> dict[str, object]:
        """Export the saved test work part to a new local .step or .stp file after confirmation."""
        if w.step_path(path).exists():
            raise FileExistsError("choose a new STEP name")
        return submit("export_step", {"path": path}, snapshot)

    @server.tool()
    def nx_import(path: str) -> dict[str, object]:
        """Stage a trusted test STEP into a blank metric work part. No automatic save."""
        return submit(
            "import_step", {"path": path, "digest": w.step_digest(w.step_path(path))}
        )


def drafting(server, read):
    @server.tool()
    def nx_create_drawing_sheet(
        name: str = "MCP_SHEET_1",
        size: Literal["A0", "A1", "A2", "A3", "A4"] = "A4",
        projection: Literal["first", "third"] = "first",
        scale: float = 1.0,
        model_view: str = "Top",
    ) -> dict[str, object]:
        """Stage a metric landscape sheet and centred base view in drafting."""
        return submit(
            "sheet",
            {
                "name": name,
                "size": size,
                "projection": projection,
                "scale": scale,
                "model_view": model_view,
            },
        )

    @server.tool()
    def nx_list_drafting_views() -> dict[str, object]:
        """List the current sheet's views and their tags."""
        return read("nx_list_drafting_views")

    @server.tool()
    def nx_update_views(sheet_id: str, snapshot: str) -> dict[str, object]:
        """Stage refresh of out-of-date views on the current sheet from nx_list_drafting_views."""
        return submit("refresh", {"sheet": sheet_id}, snapshot)

    @server.tool()
    def nx_list_dimensions() -> dict[str, object]:
        """Read up to 50 dimension tags and computed values, without tolerance metadata."""
        return read("nx_list_dimensions")

    @server.tool()
    def nx_create_dimension(
        view_id: str,
        body_id: str,
        first_edge_index: int,
        second_edge_index: int,
        pos_x: float,
        pos_y: float,
        snapshot: str,
        measurement: Literal["horizontal", "vertical"] = "horizontal",
    ) -> dict[str, object]:
        """Experimental horizontal/vertical dimension between straight-edge midpoints. No tolerances."""
        return submit(
            "dimension",
            {
                "target": body_id,
                "view": view_id,
                "first": first_edge_index,
                "second": second_edge_index,
                "x": pos_x,
                "y": pos_y,
                "measurement": measurement,
            },
            snapshot,
        )

    @server.tool()
    def nx_create_radius_dimension(
        view_id: str,
        body_id: str,
        edge_index: int,
        pos_x: float,
        pos_y: float,
        snapshot: str,
        expected_mm: float,
    ) -> dict[str, object]:
        """Experimental radius on a circular edge. Requires nx_list_edges snapshot and expected radius in mm. No tolerances."""
        return submit(
            "radial",
            {
                "view": view_id,
                "target": body_id,
                "index": edge_index,
                "x": pos_x,
                "y": pos_y,
                "measurement": "radius",
                "expected": expected_mm,
            },
            snapshot,
        )

    @server.tool()
    def nx_create_diameter_dimension(
        view_id: str,
        body_id: str,
        edge_index: int,
        pos_x: float,
        pos_y: float,
        snapshot: str,
        expected_mm: float,
    ) -> dict[str, object]:
        """Experimental diameter on a circular edge. Requires nx_list_edges snapshot and expected diameter in mm. No tolerances."""
        return submit(
            "radial",
            {
                "view": view_id,
                "target": body_id,
                "index": edge_index,
                "x": pos_x,
                "y": pos_y,
                "measurement": "diameter",
                "expected": expected_mm,
            },
            snapshot,
        )

    @server.tool()
    def nx_create_projected_view(
        sheet_id: str, parent_view_id: str, x: float, y: float, snapshot: str
    ) -> dict[str, object]:
        """Stage a projected view on the current metric sheet. Supply nx_list_drafting_views snapshot and placement in mm."""
        return submit(
            "project",
            {"sheet": sheet_id, "view": parent_view_id, "x": x, "y": y},
            snapshot,
        )
