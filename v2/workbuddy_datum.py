"""Bound WorkBuddy datum creation and plane-only trim, staged for manual review."""
from pydantic import StrictFloat, StrictInt, StrictStr

import engineering_tools
import serve
from solid_ops import axis, tag, vector
import task_journal as tasks


DATUM = "nx_datum_plane"
TRIM = "nx_trim"
NAMES = frozenset((DATUM, TRIM))


def validate_inputs(name, args):
    """Check actual JSON before FastMCP can reinterpret strings as lists."""
    if type(args) is not dict:
        raise ValueError("expected an argument object")
    if name == DATUM:
        if args.keys() - {"origin", "normal"}:
            raise ValueError("unexpected datum arguments")
        if args.get("origin") is not None:
            vector(args["origin"])
        if args.get("normal") is not None:
            axis(args["normal"])
    elif name == TRIM:
        if not {"body_tag", "tool_tag"} <= args.keys() <= {"body_tag", "tool_tag", "keep"}:
            raise ValueError("choose a listed solid and a listed datum plane")
        refs = (args["body_tag"], args["tool_tag"])
        if any(type(ref) is not int or not 0 < ref < 2**53 for ref in refs) or refs[0] == refs[1]:
            raise ValueError("provide distinct temporary integer tags from the latest lists")
        if args.get("keep", "back") not in ("back", "front"):
            raise ValueError("keep must be back or front")
    else:
        raise ValueError("unknown datum operation")


def register(service, root, resolve_work, resolve):
    native = serve.create("direct", root, None)
    datum = native._tool_manager.get_tool(DATUM).fn

    def require_binding():
        if (not native.expected or tasks.bound_installation.get() != native.expected
                or not tasks.bound_work.get()):
            raise ValueError("expected the confirmed work part and installation")

    @service.tool()
    def nx_datum_plane(
        origin: list[StrictFloat] | None = None, normal: list[StrictFloat] | None = None,
    ) -> dict[str, object]:
        """Review a plane through origin (default 0,0,0 mm) with a nonzero normal (default +Z).
        After execution, refresh nx_list_bodies then nx_list_planes for current trim references.
        """
        validate_inputs(DATUM, dict(origin=origin, normal=normal))
        point = [0.0, 0.0, 0.0] if origin is None else vector(origin)
        direction = [0.0, 0.0, 1.0] if normal is None else vector(normal)
        with resolve_work():
            require_binding()
            return datum(origin=point, normal=direction)

    @service.tool()
    def nx_trim(body_tag: StrictInt, tool_tag: StrictInt, keep: StrictStr = "back") -> dict[str, object]:
        """Review a solid trimmed by a datum plane only. Use nx_list_bodies then nx_list_planes.
        With normal +Z, back keeps the lower side and front the upper. Sheet tools are unsupported.
        """
        validate_inputs(TRIM, dict(body_tag=body_tag, tool_tag=tool_tag, keep=keep))
        with resolve(body_tag, plane=tool_tag) as (target, snapshot, row):
            require_binding()
            if not isinstance(row, dict) or not {"tag", "origin", "normal"} <= row.keys():
                raise ValueError("refresh nx_list_planes for the selected work part")
            tool = tag(row["tag"])
            if tag(target) == tool:
                raise ValueError("the trim tool must be a datum plane")
            # Preserve the exact listed normal, including its sign. A normalized
            # copy would no longer match the Journal's original plane record.
            plane = dict(origin=vector(row["origin"]), normal=vector(row["normal"]))
            axis(plane["normal"])
            return engineering_tools.submit(
                "trim", dict(target=target, tool=tool, keep=keep, plane=plane), snapshot)
