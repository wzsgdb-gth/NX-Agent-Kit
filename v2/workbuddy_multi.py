"""WorkBuddy multi-solid inputs. Only the runtime's current selection may resolve IDs."""
import json
import math
from typing import Literal

from pydantic import StrictInt, StrictStr
import serve
from solid_ops import MODES, tag
import solid_tools


BOOLEAN = "nx_boolean"
UNITE = "nx_unite"
DISTANCE = "nx_min_distance"
INTERFERENCE = "nx_interference"
WRITES = frozenset((BOOLEAN, UNITE))
NAMES = WRITES | {DISTANCE, INTERFERENCE}


def validate_inputs(name, args):
    """Reject implicit selections and FastMCP coercions before tool dispatch."""
    if name == BOOLEAN:
        if set(args) != {"target", "tool", "operation"} or args["operation"] not in MODES:
            raise ValueError("provide target, tool and unite, subtract or intersect")
        refs = [args["target"], args["tool"]]
    elif name == UNITE:
        if set(args) != {"target_body_id", "tool_body_ids"}:
            raise ValueError("provide target_body_id and tool_body_ids")
        tools = args["tool_body_ids"]
        if type(tools) is not list or not 1 <= len(tools) <= 15:
            raise ValueError("supply 1..15 explicit tool body references")
        refs = [args["target_body_id"], *tools]
    elif name in (DISTANCE, INTERFERENCE):
        if (set(args) != {"tag1", "tag2"}
                or any(type(value) is not int or not 0 < value < 2**53 for value in args.values())
                or args["tag1"] == args["tag2"]):
            raise ValueError("use two distinct integer tags from the current nx_list_bodies")
        return
    else:
        raise ValueError("unknown multi-body operation")
    if (any(type(ref) is not str or not ref.strip() for ref in refs)
            or len(set(refs)) != len(refs)):
        raise ValueError("use distinct body references from the current nx_list_bodies")


def checked(tags, count):
    if len(tags) != count or len({tag(key) for key in tags}) != count:
        raise ValueError("selection must resolve to distinct solids")


def distance_report(result):
    distance = result.get("distance_mm")
    points = [result.get("point1_mm"), result.get("point2_mm")]
    if (any(not isinstance(p, list) or len(p) != 3 for p in points)
            or any(type(v) not in (int, float) or not -math.inf < v < math.inf
                   for v in (distance, *points[0], *points[1])) or distance < 0):
        raise ValueError("invalid Journal distance")
    p1, p2 = ([round(v, 3) for v in p] for p in points)
    return dict(result, distance=round(distance, 6), point1=p1, point2=p2,
                scope="work_part_solids_only")


def interference_report(result, refs):
    states = {"NoInterference": "separated", "OnlyEdgesOrFacesInterfere": "touching",
              "InterferenceExists": "overlapping"}
    state = states.get(result.get("classification"))
    if (state is None or result.get("interferes") is not (state == "overlapping")
            or result.get("contact_only") is not (state == "touching")):
        raise ValueError("inconclusive Journal interference analysis")
    # The V2 Journal uses NX InterferenceFaces. Do not represent this as a
    # solid analysis, especially for nested solids with no face crossings.
    return dict(result, contact_state=state, bodies=refs, scope="surface_analysis",
                solid_overlap_verified=False, overlap_volume_mm3=None,
                message="NX face analysis only. Solid containment and overlap volume are unverified.")


def register(app, root, resolve):
    edit = serve.create("edit", root, None)
    boolean = edit._tool_manager.get_tool(BOOLEAN).fn
    unite = edit._tool_manager.get_tool(UNITE).fn

    @app.tool()
    def nx_boolean(
        target: StrictStr, tool: StrictStr, operation: Literal["unite", "subtract", "intersect"],
    ) -> dict[str, object]:
        """Stage one reviewed boolean. Supply current body IDs in target, tool order."""
        validate_inputs(BOOLEAN, dict(target=target, tool=tool, operation=operation))
        with resolve([target, tool], write=True) as (tags, snapshot):
            checked(tags, 2)
            return boolean(tags[0], tags[1], operation, snapshot=snapshot)

    @app.tool()
    def nx_unite(target_body_id: StrictStr, tool_body_ids: list[StrictStr]) -> dict[str, object]:
        """Stage one reviewed union with 1..15 explicit tools. Relist solids after execution."""
        validate_inputs(UNITE, dict(target_body_id=target_body_id, tool_body_ids=tool_body_ids))
        refs = [target_body_id, *tool_body_ids]
        with resolve(refs, write=True) as (tags, snapshot):
            checked(tags, len(refs))
            if len(tags) == 2:
                return unite(tags[0], tags[1:], snapshot=snapshot)
            return solid_tools.request("unite_many", {"target": tags[0], "tools": tags[1:]}, snapshot)

    def query(name, first, second):
        validate_inputs(name, dict(tag1=first, tag2=second))
        refs = [first, second]
        with resolve(refs, write=False) as (tags, _):
            checked(tags, 2)
            operation = "distance" if name == DISTANCE else "interference"
            payload = dict(op=operation, a=tags[0], b=tags[1])
            result = app.live_read("query:" + json.dumps(payload, separators=(",", ":")))
            if name == DISTANCE:
                return distance_report(result)
            return interference_report(result, refs)

    @app.tool()
    def nx_min_distance(tag1: StrictInt, tag2: StrictInt) -> dict[str, object]:
        """Minimum distance and nearest points in mm. Use two current listed solid tags only."""
        return query(DISTANCE, tag1, tag2)

    @app.tool()
    def nx_interference(tag1: StrictInt, tag2: StrictInt) -> dict[str, object]:
        """NX face analysis for two listed work-part solids. Cannot verify containment or volume."""
        return query(INTERFERENCE, tag1, tag2)
