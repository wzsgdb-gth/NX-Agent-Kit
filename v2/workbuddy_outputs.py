"""Opt-in V1 read envelopes. Convert only completed, untruncated V2 reads."""
import json
from typing import Literal

from mcp.types import TextContent
from pydantic import BaseModel, ConfigDict


class ObjectRef(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    id: str
    kind: Literal["part", "sketch", "curve", "feature", "body"]
    name: str
    part_id: str


class ObjectListResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["success"] = "success"
    objects: list[ObjectRef]
    message: str = ""


class OperationResult(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    status: Literal["success"] = "success"
    message: str


_OBJECTS = {"nx_list_features": "feature", "nx_list_sketches": "sketch", "nx_list_bodies": "body"}
_COLLECTIONS = {
    "nx_list_drawing_sheets": "objects",
    "nx_list_drafting_views": "views",
    "nx_list_dimensions": "dimensions",
    "nx_list_annotations": "notes",
}
NAMES = frozenset(_OBJECTS) | frozenset(_COLLECTIONS) | {"nx_measure_distance"}


def schema(name):
    if name not in NAMES:
        raise ValueError("not a supported V1 read")
    return (ObjectListResult if name in _OBJECTS else OperationResult).model_json_schema()


def convert_tools(tools):
    """Keep native declarations unchanged for all other tools."""
    return [tool.model_copy(update={"outputSchema": schema(tool.name)})
            if tool.name in NAMES else tool for tool in tools]


def _json(data):
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def _rows(data, field):
    rows = data.get(field)
    if (not isinstance(rows, list) or len(rows) > (30 if field == "notes" else 50)
            or ("count" in data and (type(data["count"]) is not int or data["count"] != len(rows)))
            or any(not isinstance(row, dict) or not isinstance(row.get("id"), str)
                   or not row["id"] for row in rows)):
        raise ValueError("invalid or incomplete V2 list")
    if len({row["id"] for row in rows}) != len(rows):
        raise ValueError("ambiguous V2 list")
    return rows


def map_result(name, data):
    """Project validated read data only. Do not manufacture operation success."""
    if name not in NAMES:
        raise ValueError("not a supported V1 read")
    if (not isinstance(data, dict) or data.get("status") != "success"
            or data.get("partial", False) is not False or "state" in data
            or "error" in data or data.get("isError", False) is not False
            or not isinstance(data.get("message"), str)):
        raise ValueError("V1 requires a complete successful read; use native results for partial data")
    status, message = data["status"], data["message"]
    if name in _OBJECTS:
        rows = _rows(data, "objects")
        refs = []
        for row in rows:
            if (row.get("kind") != _OBJECTS[name] or not isinstance(row.get("name"), str)
                    or not isinstance(row.get("part_id"), str) or not row["part_id"]
                    or row["part_id"] != rows[0]["part_id"]):
                raise ValueError("missing or inconsistent V2 object reference")
            refs.append(ObjectRef(id=row["id"], kind=row["kind"], name=row["name"], part_id=row["part_id"]))
        return ObjectListResult(status=status, objects=refs, message=message).model_dump()
    if name in _COLLECTIONS:
        field = _COLLECTIONS[name]
        rows = _rows(data, field)
        message = (message + "\n" if message else "") + _json({field: rows})
    elif not message:
        raise ValueError("missing V2 measurement message")
    return OperationResult(status=status, message=message).model_dump()


def convert_call(name, result):
    """Use the same projection for MCP text and structuredContent."""
    if name not in NAMES:
        return result
    if isinstance(result, tuple) and len(result) == 2:
        data = map_result(name, result[1])
        return [TextContent(type="text", text=_json(data))], data
    return map_result(name, result)
