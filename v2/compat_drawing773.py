# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""V1 drafting input adapters. Only an exact projection may stage a V2 review ticket."""

import re
from typing import Literal

from pydantic import StrictFloat, StrictInt

import channel
import production
import task_journal
import workshop
import workshop_tools


TOOLS = (
    "nx_create_projected_view", "nx_create_dimension", "nx_create_diameter_dimension",
    "nx_create_radius_dimension", "nx_create_roughness", "nx_create_title_block",
    "nx_delete_annotation",
)


def _plan(role, tool, fields, missing, limitations, **details):
    """Report gaps explicitly. Never mark a suggested invocation as a completed operation."""
    return dict(state="needs_review", model_modified=False, execution_verified=False,
                submitted=False, target_role=role, target_tool=tool, candidate_fields=fields,
                required_context=missing, limitations=limitations, **details)


def _position(x, y):
    return dict(pos_x=workshop.number(x), pos_y=workshop.number(y))


def _label(value):
    if len(value) > 128 or not value.isprintable():
        raise ValueError("expected a single short label")
    return value


def _dimension(kind, view_id, body_id, pos_x, pos_y, dim_name, edges,
               measurement=None, upper=None, lower=None):
    fields = _position(pos_x, pos_y)
    missing = ["snapshot"]
    limits = []
    metadata = dict(requested_name=_label(dim_name), snapshot_source="nx_list_edges")
    if dim_name:
        limits.append("no_native_dimension_name")
    for key, value in (("view_id", view_id), ("body_id", body_id)):
        if value and re.fullmatch("[1-9][0-9]{0,19}", value):
            fields[key] = value
        else:
            missing.append(key)
            if value:
                metadata["legacy_" + key] = _label(value)
    if any(type(i) is not int or not 0 <= i < 80 for i in edges.values()):
        raise ValueError("expected an edge index in the V2 inspection range 0..79")
    if kind == "dimension":
        if edges["first_edge_index"] == edges["second_edge_index"]:
            missing.append("two_distinct_edges")
        else:
            fields.update(edges)
        if measurement == "parallel":
            limits.append("parallel_measurement_unsupported")
            metadata["requested_measurement"] = measurement
        else:
            fields["measurement"] = measurement
    else:
        fields.update(edges)
        missing.append("expected_mm")
        metadata["verify_as"] = kind.split("_")[0]
    if upper is not None:
        if workshop.number(lower) > workshop.number(upper):
            raise ValueError("inverted signed tolerance interval")
        metadata["requested_tolerance_mm"] = dict(lower=lower, upper=upper)
        limits.append("no_native_tolerance_write")
    return _plan("drafting", "nx_create_" + kind, fields, missing, limits, **metadata)


def _views(expected):
    if not expected or task_journal.bound_installation.get() != expected:
        return None
    try:
        path = channel.state_path("default")
        identity = channel.pin(path, expected)
        reply = channel.query(path, "nx_list_drafting_views", expected, pinned=identity)
        if "error" in reply:
            return None
        rows = reply["result"]
        if rows.get("partial") is not False or not isinstance(rows["views"], list):
            return None
        tags = [workshop.tag(row["id"]) for row in rows["views"]]
        if not tags or len(tags) > 50 or len(set(tags)) != len(tags):
            return None
        sheet = workshop.tag(rows["sheet_id"])
        if workshop.DIGEST.fullmatch(rows["snapshot"]):
            return sheet, tags, rows["snapshot"]
    except (ValueError, OSError, EOFError, KeyError, TypeError, AttributeError):
        return None


def register(server):
    @server.tool()
    def nx_create_projected_view(
        x: StrictFloat, y: StrictFloat, parent_view_id: str = "", name: str = ""
    ) -> dict[str, object]:
        """Stage only an unnamed projection for NX manual review, using a bound live view list.
        Empty parent selects the first view. No automatic execution or save."""
        workshop.number(x)
        workshop.number(y)
        fields = dict(x=x, y=y)
        missing = ["sheet_id", "snapshot"]
        limits = []
        if parent_view_id and re.fullmatch("[1-9][0-9]{0,19}", parent_view_id):
            fields["parent_view_id"] = parent_view_id
        else:
            missing.append("parent_view_id")
            if parent_view_id:
                limits.append("resolve_legacy_view_id")
        if name:
            limits.append("projection_naming_unsupported")
        draft = _plan("drafting", "nx_create_projected_view", fields, missing, limits,
                      requested_name=_label(name), requested_parent=_label(parent_view_id),
                      snapshot_source="nx_list_drafting_views")
        if limits:
            return draft
        current = _views(getattr(server, "expected", None))
        if current is None:
            return dict(draft, reason="need_complete_bound_view_list")
        sheet, tags, snapshot = current
        parent = parent_view_id or tags[0]
        if parent not in tags:
            return dict(draft, reason="parent_not_on_sheet")
        ticket = workshop_tools.submit("project", dict(sheet=sheet, view=parent, x=x, y=y), snapshot)
        return dict(ticket, sheet_id=sheet, parent_view_id=parent, execution_verified=False)

    @server.tool()
    def nx_create_dimension(
        view_id: str = "", body_id: str = "", first_edge_index: StrictInt = 0,
        second_edge_index: StrictInt = 0, pos_x: StrictFloat = 0.0, pos_y: StrictFloat = 0.0,
        measurement: Literal["horizontal", "vertical", "parallel"] = "horizontal",
        upper_tolerance: StrictFloat = 0.1, lower_tolerance: StrictFloat = -0.1,
        dim_name: str = "MCP_DIMENSION",
    ) -> dict[str, object]:
        """Plan a V2 linear dimension. No tolerance, name or dimension is written."""
        return _dimension("dimension", view_id, body_id, pos_x, pos_y, dim_name,
                          dict(first_edge_index=first_edge_index, second_edge_index=second_edge_index),
                          measurement, upper_tolerance, lower_tolerance)

    @server.tool()
    def nx_create_diameter_dimension(
        view_id: str = "", body_id: str = "", edge_index: StrictInt = 0,
        pos_x: StrictFloat = 0.0, pos_y: StrictFloat = 0.0, upper_tolerance: StrictFloat = 0.1,
        lower_tolerance: StrictFloat = -0.1, dim_name: str = "MCP_DIAMETER",
    ) -> dict[str, object]:
        """Plan a diameter label. Requires independent diameter and edge checks. No write."""
        return _dimension("diameter_dimension", view_id, body_id, pos_x, pos_y, dim_name,
                          dict(edge_index=edge_index), upper=upper_tolerance, lower=lower_tolerance)

    @server.tool()
    def nx_create_radius_dimension(
        view_id: str = "", body_id: str = "", edge_index: StrictInt = 0,
        pos_x: StrictFloat = 0.0, pos_y: StrictFloat = 0.0, dim_name: str = "MCP_RADIUS",
    ) -> dict[str, object]:
        """Plan a radius label. Requires independent radius and edge checks. No write."""
        return _dimension("radius_dimension", view_id, body_id, pos_x, pos_y, dim_name,
                          dict(edge_index=edge_index))

    @server.tool()
    def nx_create_roughness(
        pos_x: StrictFloat = 20.0, pos_y: StrictFloat = 20.0, value: str = "1.6"
    ) -> dict[str, object]:
        """Preview V2 plain Ra text only. Not a surface symbol. No write."""
        if not re.fullmatch(r"[0-9]{1,6}([.][0-9]{1,6})?", value):
            raise ValueError("expected a positive decimal Ra value")
        ra = production.positive(float(value))
        if float(f"{ra:g}") != ra:
            raise ValueError("V2 note would round the requested finish")
        return _plan("drawings", "nx_create_roughness", dict(_position(pos_x, pos_y), value=ra),
                     ["sheet_name"], ["text_only_not_surface_symbol"], preview=f"Ra {ra:g} um")

    @server.tool()
    def nx_create_title_block(
        pos_x: StrictFloat = 0.0, pos_y: StrictFloat = 0.0
    ) -> dict[str, object]:
        """Identify required title metadata. No automatic title, frame or sheet edits."""
        return _plan("drawings", "nx_create_title_block", _position(pos_x, pos_y),
                     ["sheet_name", "title", "drawing_number", "revision"],
                     ["text_only_not_native_title_block"])

    @server.tool()
    def nx_delete_annotation(annotation_id: str) -> dict[str, object]:
        """Review only. Never delete or convert an index to a live tag automatically."""
        if not annotation_id.strip():
            raise ValueError("empty annotation selector")
        _label(annotation_id)
        fields = {}
        missing = ["text", "snapshot"]
        limits = ["exact_single_line_note_only", "manual_target_confirmation_required"]
        if re.fullmatch("[1-9][0-9]{0,19}", annotation_id):
            fields["annotation_id"] = annotation_id
        else:
            missing.append("annotation_id")
            limits.append("selector_requires_explicit_resolution")
        return _plan("drawings", "nx_delete_annotation", fields, missing, limits,
                     requested_selector=annotation_id, snapshot_source="nx_list_annotations")
