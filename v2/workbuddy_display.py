"""WorkBuddy display inputs. Stage one bound V2 review ticket, never apply it."""
from typing import Literal, get_args

from pydantic import StrictBool, StrictFloat, StrictInt, StrictStr

import serve
import task_journal as tasks

Orientation = Literal["iso", "front", "top", "bottom", "left", "right", "back"]
Action = Literal["orient", "fit", "zoom"]
FIELDS = {
    "nx_set_color": ({"color"}, {"body_id", "all_bodies", "all_faces"}),
    "nx_set_face_color": ({"color", "face_tags"}, set()),
    "nx_view": (set(), {"action", "orient", "fit", "fraction", "scale"}),
}
NAMES = frozenset(FIELDS)


def validate_inputs(name, args):
    """Reject incompatible options and raw coercions before resolving references."""
    if name not in NAMES or type(args) is not dict:
        raise ValueError("unknown display request")
    required, optional = FIELDS[name]
    if not required <= args.keys() <= required | optional:
        raise ValueError("missing or unexpected display argument")
    if name == "nx_view":
        action, orient = args.get("action", "orient"), args.get("orient")
        if action not in ("orient", "fit"):
            raise ValueError("only orient and fit are available")
        if orient is not None and (action != "orient" or orient not in get_args(Orientation)):
            raise ValueError("supply a standard orientation only for action=orient")
        if args.get("fit") is not None and args["fit"] is not True:
            raise ValueError("V2 always fits the work view")
        if args.get("fraction") is not None or args.get("scale") is not None:
            raise ValueError("custom fit fractions and zoom scales are unsupported")
        return
    if type(args["color"]) is not int or not 1 <= args["color"] <= 216:
        raise ValueError("expected an integer palette index 1..216")
    if name == "nx_set_face_color":
        tags = args["face_tags"]
        if (type(tags) is not list or not 1 <= len(tags) <= 32
                or any(type(tag) is not int or tag <= 0 for tag in tags)
                or len(set(tags)) != len(tags)):
            raise ValueError("select 1..32 distinct face references from one listed body")
        return
    if args.get("all_faces", True) is not True:
        raise ValueError("body coloring requires all_faces=true")
    ref = args.get("body_id", "")
    if type(ref) is not str or (ref and not ref.strip()):
        raise ValueError("expected a body reference or the empty string")
    # V1 uses all_bodies only as the fallback when no body was specified.
    all_bodies = args.get("all_bodies", True)
    if type(all_bodies) is not bool or (not ref and not all_bodies):
        raise ValueError("supply body_id or use all_bodies=true for a single-solid part")


def register(service, root, resolve, resolve_faces, resolve_view):
    """Resolvers must check the current selection and enter the same file binding."""
    native = serve.create("display", root, None)

    def submit(name, **kwargs):
        if (not native.expected or tasks.bound_installation.get() != native.expected
                or not tasks.bound_work.get()):
            raise ValueError("expected a confirmed work part for this installation")
        return native._tool_manager.get_tool(name).fn(**kwargs)

    @service.tool()
    def nx_set_color(
        color: StrictInt, body_id: StrictStr = "", all_bodies: StrictBool = True,
        all_faces: StrictBool = True,
    ) -> dict[str, object]:
        """Stage palette 1..216 on a body and all its faces. Omit the body only for a single solid."""
        validate_inputs("nx_set_color", dict(color=color, body_id=body_id,
                                             all_bodies=all_bodies, all_faces=all_faces))
        with resolve(body_id) as (tag, snapshot, _):
            return submit("nx_set_color", color=color, body_id=tag, snapshot=snapshot)

    @service.tool()
    def nx_set_face_color(color: StrictInt, face_tags: list[StrictInt]) -> dict[str, object]:
        """Stage palette 1..216 on 1..32 listed faces of one body, keeping its body color."""
        validate_inputs("nx_set_face_color", dict(color=color, face_tags=face_tags))
        count = len(face_tags)
        with resolve_faces(face_tags) as (tag, snapshot, resolved):
            if (type(resolved) is not list or len(resolved) != count
                    or any(type(item) is not str for item in resolved)
                    or len(set(resolved)) != count):
                raise ValueError("expected one distinct resolved tag per requested face")
            return submit("nx_set_face_color", color=color, body_id=tag,
                          face_tags=resolved, snapshot=snapshot)

    @service.tool()
    def nx_view(
        action: Action = "orient", orient: Orientation | None = None, fit: StrictBool | None = None,
        fraction: StrictFloat | None = None, scale: StrictFloat | None = None,
    ) -> dict[str, object]:
        """Stage NX native fit or standard orientation with fit (default iso). No zoom or custom framing."""
        validate_inputs("nx_view", dict(action=action, orient=orient, fit=fit,
                                        fraction=fraction, scale=scale))
        with resolve_view():
            if action == "fit":
                return submit("nx_view", action="fit")
            return submit("nx_view", action="orient", orient=orient or "iso")
