"""Small optional MCP groups for the production Journal."""

import json
import math
from typing import Literal

import production
import solid_ops
from task_journal import stage, task_status, ticket


def submit(kind, params):
    job = {"op": "production", "kind": kind, "params": params}
    values = production.validate(solid_ops, job)
    ticket = stage(job)
    return {**ticket, "kind": kind, "expected_volumes_mm3": values}


def rotary(server):
    @server.tool()
    def nx_shaft(
        segments: list[dict[str, float]],
        axis_point: list[float] | None = None,
        operation: Literal["create"] = "create",
    ) -> dict[str, object]:
        """Stage a standalone +X shaft. Each segment has diameter d and length l in mm."""
        return submit(
            "shaft",
            {
                "origin": [0, 0, 0] if axis_point is None else axis_point,
                "dir": [1, 0, 0],
                "segments": segments,
            },
        )

    @server.tool()
    def nx_tube(
        od: float,
        id: float,
        h: float,
        origin: list[float] | None = None,
        dir: list[float] | None = None,
        operation: Literal["create"] = "create",
    ) -> dict[str, object]:
        """Stage a separate hollow cylinder. Defaults to +Z and the origin."""
        return submit(
            "tube",
            {
                "origin": [0, 0, 0] if origin is None else origin,
                "dir": [0, 0, 1] if dir is None else dir,
                "od": od,
                "id": id,
                "h": h,
            },
        )

    @server.tool()
    def nx_vpulley(
        outer_d: float,
        bore: float,
        grooves: int,
        angle: float = 34.0,
        depth: float = 8.0,
        pitch: float = 19.0,
        margin: float = 5.0,
    ) -> dict[str, object]:
        """Stage a conceptual grooved blank along +X, not a standard pulley. Outer diameter, no hub or keyway."""
        return submit(
            "vpulley",
            {
                "origin": [0, 0, 0],
                "dir": [1, 0, 0],
                "outer_d": outer_d,
                "bore": bore,
                "grooves": grooves,
                "angle": angle,
                "depth": depth,
                "pitch": pitch,
                "margin": margin,
            },
        )


def batch(server):
    @server.tool()
    def nx_task_history(limit: int = 10) -> dict[str, object]:
        """Show last local receipts and pending ID without paths or model data."""
        if not 1 <= limit <= 30:
            raise ValueError("limit must be 1..30")
        path = ticket()
        receipts = path.parent / "receipts"
        rows = []
        pending = None
        if (
            path.exists()
            and path.is_file()
            and not path.is_symlink()
            and path.stat().st_size <= 32768
        ):
            pending = task_status(json.loads(path.read_text(encoding="utf8"))["id"])
        for f in sorted(
            receipts.glob("*.json"),
            key=lambda item: item.stat().st_mtime_ns,
            reverse=True,
        ):
            if (
                not f.is_symlink()
                and f.is_file()
                and len(f.stem) == 32
                and f.stat().st_size <= 1024
            ):
                rows.append(task_status(f.stem))
                if len(rows) == limit:
                    break
        return {"pending": pending, "receipts": rows}

    @server.tool()
    def nx_batch(
        ops: list[dict], stop_on_error: Literal[True] = True
    ) -> dict[str, object]:
        """Stage 1..12 fixed op/params jobs as one undo group. Only box, cylinder, cone, sphere, shaft, tube, vpulley."""
        return submit("batch", {"ops": ops})


def drawings(server, read):
    def note(kind, lines, x, y, sheet):
        return {
            **submit(kind, {"lines": lines, "x": x, "y": y, "sheet": sheet}),
            "representation": "plain_text",
        }

    @server.tool()
    def nx_list_annotations() -> dict[str, object]:
        """Read text notes only. Up to 30 notes, 140 characters each."""
        return read("nx_list_annotations")

    @server.tool()
    def nx_delete_annotation(
        annotation_id: str, text: str, snapshot: str
    ) -> dict[str, object]:
        """Stage deletion of one exact short plain note from a complete nx_list_annotations result. No dimensions or symbols."""
        return submit(
            "delete_note", {"id": annotation_id, "text": text, "snapshot": snapshot}
        )

    @server.tool()
    def nx_create_note(
        text: str, sheet_name: str, pos_x: float = 20.0, pos_y: float = 20.0
    ) -> dict[str, object]:
        """Stage a plain note on the named active drawing sheet."""
        return note("note", text.splitlines(), pos_x, pos_y, sheet_name)

    @server.tool()
    def nx_create_roughness(
        sheet_name: str, value: float = 1.6, pos_x: float = 20.0, pos_y: float = 20.0
    ) -> dict[str, object]:
        """Stage a plain Ra text note only. No native surface finish symbol."""
        return note(
            "roughness",
            [f"Ra {production.positive(value):g} um"],
            pos_x,
            pos_y,
            sheet_name,
        )

    @server.tool()
    def nx_create_title_block(
        sheet_name: str,
        title: str,
        drawing_number: str,
        revision: str,
        pos_x: float,
        pos_y: float,
    ) -> dict[str, object]:
        """Stage three lines of title metadata as text only, without a frame or template."""
        return note(
            "title",
            [title, "No. " + drawing_number, "Rev. " + revision],
            pos_x,
            pos_y,
            sheet_name,
        )

    @server.tool()
    def check_dimension_tolerance(
        dimension_id: str, nominal: float, lower: float, upper: float
    ) -> dict[str, object]:
        """Compare a read-back dimension with signed deviations in its own units. No write."""
        if not all(math.isfinite(x) for x in (nominal, lower, upper)) or lower > upper:
            raise ValueError("invalid tolerance")
        row = next(
            (
                d
                for d in read("nx_list_dimensions")["dimensions"]
                if d["id"] == dimension_id
            ),
            None,
        )
        if row is None:
            raise ValueError("dimension not returned")
        low, high = nominal + lower, nominal + upper
        if not all(math.isfinite(x) for x in (low, high, row["value"])):
            raise ValueError("invalid limits")
        return {
            "value": row["value"],
            "minimum": low,
            "maximum": high,
            "within_tolerance": low <= row["value"] <= high,
        }


def reports(server):
    @server.tool()
    def nx_export_pdf(path: str, sheet_name: str) -> dict[str, object]:
        """Stage export of the named active sheet to a new test-directory PDF."""
        return submit("pdf", {"filename": path, "sheet": sheet_name})

    @server.tool()
    def nx_export(
        filename: str, format: Literal["stl", "step"], snapshot: str | None = None
    ) -> dict[str, object]:
        """Stage binary STL for all displayed work-part solids or STEP with nx_measure snapshot."""
        if format == "step":
            from workshop_tools import submit as workshop_submit

            return workshop_submit("export_step", {"path": filename}, snapshot)
        params = {"filename": filename}
        if snapshot is not None:
            params["snapshot"] = snapshot
        return submit("stl", params)


def analysis(server, read):
    def query(**params):
        return read(
            "query:" + json.dumps(params, allow_nan=False, separators=(",", ":"))
        )

    @server.tool()
    def nx_min_distance(tag1: int, tag2: int) -> dict[str, object]:
        """Measure closest points and minimum separation between two work-part solids."""
        return query(op="distance", a=str(tag1), b=str(tag2))

    @server.tool()
    def nx_interference(tag1: int, tag2: int) -> dict[str, object]:
        """Classify interference using NX face analysis. Does not create overlap solids."""
        return query(op="interference", a=str(tag1), b=str(tag2))

    @server.tool()
    def nx_measure_distance(
        body_id: str, edge_index_1: int, edge_index_2: int
    ) -> dict[str, object]:
        """Measure minimum distance between two current edges. Zero-based indices."""
        return query(op="edges", a=body_id, indices=[edge_index_1, edge_index_2])

    @server.tool()
    def nx_select_topology(
        body_id: str,
        kind: Literal["edge", "face"] = "face",
        axis: Literal["x", "y", "z"] = "z",
        position: float | None = None,
        tolerance: float = 0.001,
        length: float | None = None,
    ) -> dict[str, object]:
        """Filter by bounding box centre and optional edge length. At most 80 matches."""
        return query(
            op="topology",
            id=body_id,
            kind=kind,
            axis=axis,
            position=position,
            tolerance=tolerance,
            length=length,
        )
