"""Additional WorkBuddy reads bound to the active Runtime and its latest body list."""
import json
import math
import secrets

from pydantic import StrictInt, StrictStr
from solid_ops import tag


NEEDS_BODY = frozenset(("nx_list_faces", "nx_list_edges", "nx_edges"))
NAMES = NEEDS_BODY | frozenset((
    "nx_list_features", "nx_list_sketches", "nx_list_drawing_sheets",
    "nx_feature_health", "nx_capabilities", "nx_tree", "nx_list_attributes",
    "nx_list_drafting_views", "nx_list_dimensions", "nx_list_annotations",
))


def objects(app, method, kind):
    data = app.live_read(method)
    rows = data.get("objects")
    if (data.get("status") not in ("success", "partial")
            or not isinstance(rows, list) or len(rows) > 50
            or any(r.get("kind") != kind or r.get("part_id") != app.binding[2] for r in rows)):
        raise ValueError("invalid or stale Journal objects")
    return dict(data, count=len(rows), partial=data["status"] == "partial")


def collection(app, method, field, limit, scope):
    data = app.live_read(method)
    rows = data.get(field)
    if (type(data.get("partial")) is not bool or not isinstance(rows, list)
            or len(rows) > limit):
        raise ValueError("invalid Journal collection")
    return dict(data, count=len(rows), scope=scope,
                status="partial" if data["partial"] else "success",
                message=f"{len(rows)} returned. {scope}")


def current_tag(app, body_id):
    if body_id not in app.references:
        raise ValueError("use a current nx_list_bodies reference")
    return tag(app.references[body_id])


def topology(app, body_id, field):
    key = current_tag(app, body_id)
    result = app.live_read("nx_list_" + field + ":" + key)
    rows = result.get(field)
    if (result.get("body_id") != key or not isinstance(rows, list) or len(rows) > 80
            or type(result.get("partial")) is not bool
            or any(row["index"] != i for i, row in enumerate(rows))):
        raise ValueError("invalid or stale topology")
    if field == "edges":
        rows = [dict(row, vertices=row["vertices_mm"]) for row in rows]
    else:
        rows = [dict(row, type_code=row["type"]) for row in rows]
    return dict(result, body_id=body_id, count=len(rows), **{field: rows})


def measured_edges(app, body_id, snapshot):
    key = current_tag(app, body_id)
    result = topology(app, body_id, "edges")
    query = dict(op="topology", kind="edge", axis="x", id=key, length=None,
                 position=None, tolerance=0.001)
    lengths = app.live_read("query:" + json.dumps(query, separators=(",", ":")))
    stamp = result.get("snapshot")
    if (not stamp or stamp != lengths.get("snapshot") or (snapshot is not None and stamp != snapshot)
            or lengths.get("partial") is not result["partial"]):
        raise ValueError("geometry changed; refresh nx_list_bodies")
    for row, found in zip(result["edges"], lengths["matches"], strict=True):
        length = found["length_mm"]
        if (row["index"] != found["index"] or row["tag"] != found["tag"]
                or type(length) not in (int, float) or not 0 <= length < math.inf):
            raise ValueError("inconsistent edge measurement")
        row.update(body_id=body_id, length=length)
    return result


def register(app):
    @app.tool()
    def nx_list_features() -> dict[str, object]:
        """List up to 50 features. In edit mode, pass the latest cylinder id to nx_params."""
        if "nx_set_param" not in getattr(app, "edit_names", ()):
            return objects(app, "nx_list_features", "feature")
        app.feature_refs.clear()
        app.dimension_state.clear()
        result = objects(app, "nx_list_features", "feature")
        refs, rows = {}, []
        for item in result["objects"]:
            key = tag(item["id"])
            ref = "feature_" + secrets.token_hex(16)
            if ref in refs or key in refs.values():
                raise ValueError("ambiguous feature listing")
            refs[ref] = key
            rows.append(dict(item, id=ref))
        app.feature_refs = refs
        return dict(result, objects=rows)

    @app.tool()
    def nx_list_sketches() -> dict[str, object]:
        """Read up to 50 sketches. Tags cannot be used as local sketch drafts."""
        return objects(app, "nx_list_sketches", "sketch")

    @app.tool()
    def nx_list_drawing_sheets() -> dict[str, object]:
        """Read up to 50 sheet names and tags from the current part."""
        return objects(app, "nx_list_drawing_sheets", "sheet")

    @app.tool()
    def nx_feature_health() -> dict[str, object]:
        """NX message counts and suppression for up to 50 features. Unknown totals are null."""
        result = objects(app, "nx_feature_health", "feature")
        rows = result["objects"]

        def total(field):
            values = [row.get(field) for row in rows]
            if result["partial"] or any(type(v) is not int or v < 0 for v in values):
                return None
            return sum(values)

        return dict(result, features=rows, error_count=total("errors"),
                    warning_count=total("warnings"), scope="NX_message_counts_only")

    @app.tool()
    def nx_capabilities() -> dict[str, object]:
        """Inspect V2 collection presence only. Does not verify execution or licensing."""
        data = app.live_read("nx_capabilities")
        if data.get("work_part") is not True or not isinstance(data.get("collections_present"), dict):
            raise ValueError("missing work part collections")
        return dict(data, execution_verified=False)

    @app.tool()
    def nx_list_faces(body_id: StrictStr) -> dict[str, object]:
        """Read up to 80 faces of a listed metric solid. Type, color and edge count only."""
        if {"nx_shell", "nx_set_face_color", "nx_delete_face", "nx_move_face"}.intersection(
                getattr(app, "edit_names", ())):
            from workbuddy_selection import remember_faces
            app.face_refs.clear()
            return remember_faces(app, body_id, topology(app, body_id, "faces"))
        return topology(app, body_id, "faces")

    @app.tool()
    def nx_list_edges(body_id: StrictStr) -> dict[str, object]:
        """Read up to 80 edge tags, indices and vertices in mm. Use nx_edges for lengths."""
        return topology(app, body_id, "edges")

    @app.tool()
    def nx_edges(body: StrictStr | None = None, limit: StrictInt = 60) -> dict[str, object]:
        """Rank measured edges by length in mm. Latest listed solids only, 80 per body, limit 1..80."""
        consumers = {"nx_fillet", "nx_legacy_chamfer"}.intersection(getattr(app, "edit_names", ()))
        issue_refs = bool(consumers and (app.selected is None or consumers.intersection(app.selected)))
        if issue_refs:
            app.fillet_refs.clear()
            if not app.selection:
                raise ValueError("refresh nx_list_bodies before selecting edges")
        if not 1 <= limit <= 80:
            raise ValueError("limit must be 1..80")
        snapshot = None
        if body is None:
            if not app.references:
                raise ValueError("list bodies first")
            report = app.live_read("nx_measure")
            tags = [row["id"] for row in report["bodies"]]
            snapshot = report.get("snapshot")
            if (not snapshot or report.get("part_id") != app.binding[2] or len(tags) > 32
                    or len(tags) != len(set(tags)) or not set(tags) <= set(app.references.values())):
                raise ValueError("refresh nx_list_bodies to include all measured solids")
            refs = [ref for ref, key in app.references.items() if key in tags]
        else:
            refs = [body]
        if issue_refs:
            if body is None and snapshot != app.selection[1]:
                app.invalidate()
                raise ValueError("geometry changed; refresh nx_list_bodies")
            snapshot = app.selection[1]
        rows, truncated = [], False
        for ref in refs:
            result = measured_edges(app, ref, snapshot)
            rows.extend(result["edges"])
            truncated |= result["partial"]
        rows.sort(key=lambda row: row["length"], reverse=True)
        visible = rows[:limit]
        if issue_refs:
            import workbuddy_fillet
            visible = workbuddy_fillet.remember_edges(app, visible)
        return dict(count=len(rows), edges=visible, partial=truncated or len(rows) > limit,
                    source_truncated=truncated, scope="ranked_among_returned_solid_edges")

    @app.tool()
    def nx_tree(max_depth: StrictInt = 8) -> dict[str, object]:
        """Read up to 59 child components. Depth 0..11 starts at root children. No paths."""
        if not 0 <= max_depth <= 11:
            raise ValueError("max_depth must be 0..11")
        data = collection(app, "nx_tree:" + str(max_depth + 1), "components", 60,
                          "Component display names only.")
        tree = [dict(display_name=row["name"], depth=row["level"] - 1, id=row["id"],
                     parent=row["parent"]) for row in data["components"] if row["level"] > 0]
        return dict(components=len(tree), tree=tree, partial=data["partial"])

    @app.tool()
    def nx_list_attributes() -> dict[str, object]:
        """Read up to 30 scalar string attributes, title/value capped at 40/80 characters."""
        app.attribute_snapshot = None
        result = collection(app, "nx_list_attributes", "attributes", 30, "Scalar strings only.")
        app.attribute_snapshot = result.get("snapshot")
        return result

    @app.tool()
    def nx_list_drafting_views() -> dict[str, object]:
        """Read up to 50 current sheet view tags and names in the displayed metric part."""
        return collection(app, "nx_list_drafting_views", "views", 50, "Current sheet views.")

    @app.tool()
    def nx_list_dimensions() -> dict[str, object]:
        """Read up to 50 computed dimension values. Does not report tolerances."""
        return collection(app, "nx_list_dimensions", "dimensions", 50, "Tolerances omitted.")

    @app.tool()
    def nx_list_annotations() -> dict[str, object]:
        """Read up to 30 note excerpts (140 characters). No GD&T or roughness data."""
        return collection(app, "nx_list_annotations", "notes", 30, "Note excerpts only.")
