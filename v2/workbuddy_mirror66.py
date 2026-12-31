"""Stage an axis-aligned mirror using a temporary V2 body tag and the reviewed copy path."""
from pydantic import StrictFloat, StrictInt

from solid_ops import vector


NAMES = frozenset({"nx_mirror_body"})
FIELDS = {"body_tag", "plane_tag", "plane_origin", "plane_normal"}


def principal_plane(origin, normal):
    point = vector([0, 0, 0] if origin is None else origin)
    direction = vector([0, 0, 1] if normal is None else normal)
    axes = [index for index, component in enumerate(direction) if component != 0]
    if len(axes) != 1:
        raise ValueError("expected a nonzero axis-aligned normal")
    axis = axes[0]
    # Reversing the normal changes neither the plane nor its coordinate.
    return ("YZ", "XZ", "XY")[axis], point[axis]


def validate_inputs(name, args):
    if name not in NAMES or type(args) is not dict or args.keys() - FIELDS:
        raise ValueError("unexpected mirror arguments")
    tag = args.get("body_tag")
    if type(tag) is not int or not (1 << 48) <= tag < (1 << 49):
        raise ValueError("use a temporary tag from the latest V2 nx_list_bodies")
    if args.get("plane_tag") is not None:
        raise ValueError("existing datum and sheet tags are unsupported; specify origin and normal")
    principal_plane(args.get("plane_origin"), args.get("plane_normal"))


def register(service, root, app):
    """Call after workbuddy_copy.register on the same review service."""
    mirror = service._tool_manager.get_tool("nx_mirror")
    if mirror is None or service.expected != app.expected or root != app.root:
        raise ValueError("register the matching reviewed V2 copy service first")

    @service.tool()
    def nx_mirror_body(
        body_tag: StrictInt,
        plane_tag: StrictInt | None = None,
        plane_origin: list[StrictFloat] | None = None,
        plane_normal: list[StrictFloat] | None = None,
    ) -> dict[str, object]:
        """Stage an independent reflected solid for manual review. Use the latest V2
        nx_list_bodies temporary integer tag. Only axis-aligned normals and mm origins
        are supported (default XY at z=0). No raw NX tags or existing planes.
        Returns a pending task, not a new body tag.
        """
        validate_inputs("nx_mirror_body", dict(body_tag=body_tag, plane_tag=plane_tag,
                                               plane_origin=plane_origin, plane_normal=plane_normal))
        ref = app.numeric_refs.get(body_tag)
        if not ref or app.v1_results:
            raise ValueError("refresh nx_list_bodies with V2 numeric tags enabled")
        plane, offset = principal_plane(plane_origin, plane_normal)
        return mirror.fn(body_id=ref, plane=plane, offset=offset)
