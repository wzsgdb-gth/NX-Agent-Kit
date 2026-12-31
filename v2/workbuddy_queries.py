"""Strict, read-only WorkBuddy geometry and expression queries for one live Journal."""
import json
import math

from pydantic import StrictFloat, StrictInt, StrictStr
from workbuddy_inspect import current_tag


DISTANCE = "nx_measure_distance"
SELECT = "nx_select_topology"
EXPRESSIONS = "nx_expressions"
NEEDS_BODY = frozenset((DISTANCE, SELECT))
NAMES = NEEDS_BODY | {EXPRESSIONS}


def number(value):
    return type(value) in (int, float) and -math.inf < value < math.inf


def validate_inputs(name, args):
    """Run before FastMCP can decode a string as a second JSON document."""
    if name not in NAMES:
        return
    if name in NEEDS_BODY:
        ref = args.get("body_id")
        if not isinstance(ref, str) or not ref:
            raise ValueError("use a current nx_list_bodies reference")
    if name == DISTANCE:
        indices = [args.get("edge_index_1", 0), args.get("edge_index_2", 0)]
        if (any(type(i) is not int or not 0 <= i < 80 for i in indices)
                or indices[0] == indices[1]):
            raise ValueError("choose two distinct nx_list_edges indices in 0..79")
    elif name == SELECT:
        if args.get("surface_kind") is not None or args.get("direction") is not None:
            raise ValueError("surface_kind and direction filters are unavailable in this Journal")
        kind = args.get("kind", "face")
        if kind not in ("edge", "face") or args.get("axis", "z") not in ("x", "y", "z"):
            raise ValueError("choose face or edge and axis x, y or z")
        position, tolerance, length = args.get("position"), args.get("tolerance", 0.001), args.get("length")
        if not number(tolerance) or not 0 <= tolerance <= 100000:
            raise ValueError("tolerance must be 0..100000 mm")
        if position is not None and (not number(position) or abs(position) > 100000):
            raise ValueError("position must be within +/-100000 mm")
        if length is not None and (kind != "edge" or not number(length) or not 0.01 <= length <= 100000):
            raise ValueError("length requires an edge and 0.01..100000 mm")
    else:
        if any(type(args.get(key, "")) is not str for key in ("action", "name", "value")):
            raise ValueError("expected string expression arguments")
        action = args.get("action", "list").lower()
        if action not in ("list", "eval") or args.get("value"):
            raise ValueError("read-only: use list or eval without a value")
        if (action == "eval") != bool(args.get("name")):
            raise ValueError("specify a name only for eval")


def query(app, **params):
    return app.live_read("query:" + json.dumps(params, allow_nan=False, separators=(",", ":")))


def expression_rows(app):
    rows = app.live_read("nx_expression_values").get("expressions")
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("invalid Journal expression list")
    result = []
    for row in rows:
        if (not isinstance(row, dict) or not isinstance(row.get("name"), str) or not row["name"]
                or not isinstance(row.get("formula"), str)
                or (row.get("unit") is not None and not isinstance(row["unit"], str))
                or "value" not in row or (row["value"] is not None and not number(row["value"]))):
            raise ValueError("invalid Journal expression")
        value = row["value"]
        result.append(dict(name=row["name"], value=None if value is None else str(value),
                           numeric_value=value, unit=row.get("unit"), formula=row["formula"]))
    return result


def register(app):
    @app.tool()
    def nx_measure_distance(
        body_id: StrictStr = "", edge_index_1: StrictInt = 0, edge_index_2: StrictInt = 0,
    ) -> dict[str, object]:
        """Minimum distance and closest points in mm. Use one listed solid and two different edge indices (0..79)."""
        validate_inputs(DISTANCE, locals())
        result = query(app, op="edges", a=current_tag(app, body_id),
                       indices=[edge_index_1, edge_index_2])
        distance = result.get("distance_mm")
        points = [result.get("point1_mm"), result.get("point2_mm")]
        if (not number(distance) or distance < 0
                or any(not isinstance(p, list) or len(p) != 3 or not all(map(number, p)) for p in points)):
            raise ValueError("invalid Journal distance")
        return dict(status="success", message=f"{distance} mm at {points[0]} and {points[1]}",
                    distance_mm=distance, point1_mm=points[0], point2_mm=points[1])

    @app.tool()
    def nx_select_topology(
        body_id: StrictStr, kind: StrictStr = "face", axis: StrictStr = "z",
        position: StrictFloat | None = None, tolerance: StrictFloat = 0.001,
        length: StrictFloat | None = None, surface_kind: StrictStr | None = None,
        direction: StrictStr | None = None,
    ) -> dict[str, object]:
        """Up to 80 bounding-box centre matches in mm. Edge length 0.01..100000 mm. No surface or direction filters."""
        validate_inputs(SELECT, locals())
        report = query(app, op="topology", id=current_tag(app, body_id), kind=kind,
                       axis=axis, position=position, tolerance=tolerance, length=length)
        rows = report.get("matches")
        if (not isinstance(rows, list) or len(rows) > 80 or type(report.get("partial")) is not bool):
            raise ValueError("invalid Journal selection")
        items = []
        for row in rows:
            center, size = row.get("position_mm"), row.get("length_mm")
            if (type(row.get("index")) is not int or row["index"] < 0 or not row.get("tag")
                    or not number(center) or (position is not None and abs(center-position) > tolerance)
                    or (kind == "edge" and (not number(size) or size < 0))
                    or (length is not None and abs(size-length) > tolerance)):
                raise ValueError("inconsistent Journal match")
            items.append(dict(row, length=size) if kind == "edge" else row)
        return dict(report, items=items, count=len(items), kind=kind, axis=axis,
                    position_semantics="bounding_box_center_not_surface_centroid",
                    units="part_units", part_units="mm")

    @app.tool()
    def nx_expressions(
        action: StrictStr = "list", name: StrictStr = "", value: StrictStr = "",
    ) -> dict[str, object]:
        """Read up to 100 visible NX expressions, or eval one exact name. Formula excerpts only. Writes rejected."""
        validate_inputs(EXPRESSIONS, locals())
        rows = expression_rows(app)
        if action.lower() == "list":
            return dict(expressions=rows, count=len(rows))
        matches = [row for row in rows if row["name"] == name]
        if len(matches) != 1 or matches[0]["numeric_value"] is None:
            raise ValueError("need one visible expression with an exact name and numeric NX value")
        return matches[0]
