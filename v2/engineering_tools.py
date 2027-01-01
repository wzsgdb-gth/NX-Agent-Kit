"""Optional tools for local installation and NX assembly/model workflows."""

from typing import Literal

from task_journal import stage


def submit(kind, params, snapshot=None):
    return stage(
        {"op": "engineering", "kind": kind, "params": params, "snapshot": snapshot}
    )


def register(server, role, read, root):
    if role == "adapt":
        from adapt import report

        @server.tool()
        def dev_discover_nx(shape: str = "box") -> dict[str, object]:
            """Check each installation and its background channel for a specific shape. Does not start NX."""
            from typing import get_args
            from background import Shape
            if shape not in get_args(Shape):
                raise ValueError("unknown background shape")
            return report(root, shape=shape)

        @server.tool()
        def nx_live_capabilities(
            diagnose_role: Literal["model", "sketch", "direct", "assembly"]
            | None = None,
        ) -> dict[str, object]:
            """Check live Python members. Optionally inspect one role’s local .NET XML hints. Neither proves execution."""
            return report(root, live=True, diagnose_role=diagnose_role)
    elif role == "assembly":

        @server.tool()
        def nx_tree(max_depth: int = 8) -> dict[str, object]:
            """Read up to 60 assembly components and parent tags. Names may be sensitive."""
            if not 0 <= max_depth <= 12:
                raise ValueError("depth must be 0..12")
            return read("nx_tree:" + str(max_depth))

        @server.tool()
        def nx_list_attributes() -> dict[str, object]:
            """List up to 30 non-array work-part string attributes."""
            return read("nx_list_attributes")

        @server.tool()
        def nx_set_attribute(name: str, value: str, snapshot: str) -> dict[str, object]:
            """Request a plain string attribute with a snapshot from nx_list_attributes."""
            return submit("attribute", {"name": name, "value": value}, snapshot)

        @server.tool()
        def nx_motion_status() -> dict[str, object]:
            """Count existing links, joints, drivers and solutions. Does not solve."""
            return read("nx_motion_status")

        @server.tool()
        def nx_motion_preflight() -> dict[str, object]:
            """Report empty motion collections only, without inferring solver readiness."""
            return read("nx_motion_preflight")
    elif role == "direct":

        @server.tool()
        def nx_datum_plane(
            origin: list[float], normal: list[float]
        ) -> dict[str, object]:
            """Stage a datum plane through a point with nonzero normal."""
            return submit("datum", {"origin": origin, "normal": normal})

        @server.tool()
        def nx_list_planes() -> dict[str, object]:
            """Read up to 32 datum plane tags, origins and normals."""
            return read("nx_list_planes")

        @server.tool()
        def nx_trim(
            body_tag: str,
            tool_tag: str,
            snapshot: str,
            keep: Literal["back", "front"] = "back",
        ) -> dict[str, object]:
            """Trim a solid by a listed datum plane. Verify side in a test part."""
            return submit(
                "trim", {"target": body_tag, "tool": tool_tag, "keep": keep}, snapshot
            )

        @server.tool()
        def nx_move_face(
            body_id: str,
            face_tags: list[str],
            from_point: list[float],
            to_point: list[float],
            snapshot: str,
        ) -> dict[str, object]:
            """Translate selected faces using nx_list_faces tags and snapshot."""
            return submit(
                "move",
                {
                    "target": body_id,
                    "faces": face_tags,
                    "start": from_point,
                    "end": to_point,
                },
                snapshot,
            )

        @server.tool()
        def nx_delete_body(body_tags: list[str], snapshot: str) -> dict[str, object]:
            """Stage deletion of ONE solid, leaving at least one. Use nx_measure. Manual NX confirmation required."""
            if len(body_tags) != 1:
                raise ValueError("select exactly one solid")
            return submit("delete_body", {"target": body_tags[0]}, snapshot)

        @server.tool()
        def nx_delete_face(
            body_id: str,
            face_tags: list[str],
            snapshot: str,
            heal: Literal[True] = True,
        ) -> dict[str, object]:
            """Stage removal with healing of 1..8 faces from one solid. Use nx_list_faces. Manual review."""
            return submit(
                "delete_face", {"target": body_id, "faces": face_tags}, snapshot
            )
