"""Local driving dimensions for closed XY profiles. No native constraints or NX edits."""
from copy import deepcopy
import secrets
from typing import Any

from pydantic import StrictFloat, StrictInt, StrictStr

from task_journal import number


CONSTRAINT = "nx_sketch_add_constraint"
DIMENSION = "nx_sketch_add_dimension"
NAMES = frozenset((CONSTRAINT, DIMENSION))
Ref = StrictInt | dict[str, Any]


def reference(value):
    if type(value) is dict and set(value) == {"tag"}:
        value = value["tag"]
    if type(value) is not int:
        raise ValueError("use one whole-curve tag from nx_sketch_status")
    return value


def validate_inputs(name, args):
    # Reject JSON strings before MCP parses them into a reference or number.
    if name not in NAMES or not isinstance(args, dict):
        raise ValueError("invalid draft request")
    reference(args.get("ref1"))
    if not isinstance(args.get("sketch"), str) or not args["sketch"]:
        raise ValueError("explicit local sketch ID required")
    if any(args.get(key) is not None for key in ("ref2", "at", "help_point")):
        raise ValueError("second curves, attachment points and annotations are unsupported")
    if name == DIMENSION:
        number(args.get("value"), 0.01)


def register(app, native, ready):
    """The most recently inspected draft owns the only active tag set."""
    current = {}
    counter = (1 << 51) + secrets.randbits(49)

    def issue(state):
        nonlocal counter
        current.clear()
        editable = not state["finished"] and "pending_arc" not in state and "arc" not in state
        if editable:
            current["geometry"] = deepcopy(state)
        for key in ("line", "circle"):
            count = state[key + "s"] if editable else 0
            tags = list(range(counter, counter + count))
            counter += count
            current[key] = tags
            state[key + "_tags"] = tags.copy()
        return state

    def index(sketch, ref, curve):
        status = native("nx_sketch_status")(ready(sketch))
        if current.get("geometry") != status:
            raise ValueError("refresh nx_sketch_status for this editable draft")
        tag = reference(ref)
        if tag not in current[curve]:
            raise ValueError("unknown, stale or mismatched curve tag")
        return current[curve].index(tag)

    @app.tool()
    def nx_sketch_add_constraint(
        kind: StrictStr, ref1: Ref, ref2: Ref | None = None,
        help_point: list[StrictFloat] | None = None, sketch: StrictStr | None = None,
    ) -> dict[str, object]:
        """Align a closed XY line horizontally or vertically in the local draft.
        Use kind horizontal or vertical, explicit sketch and one latest line_tags integer.
        Returns fresh tags. No native constraints, DOF estimate or NX changes.
        """
        validate_inputs(CONSTRAINT, locals())
        if kind not in ("horizontal", "vertical"):
            raise ValueError("only horizontal and vertical line constraints are supported")
        return issue(native(CONSTRAINT)(sketch, kind, index(sketch, ref1, "line")))

    @app.tool()
    def nx_sketch_add_dimension(
        kind: StrictStr, ref1: Ref, ref2: Ref | None = None, value: StrictFloat | None = None,
        at: list[StrictFloat] | None = None, sketch: StrictStr | None = None,
    ) -> dict[str, object]:
        """Set a local XY line span (horizontal/vertical) or circle diameter/radius in mm.
        Supply explicit sketch, positive value and one latest line_tags or circle_tags integer.
        Returns fresh tags. No NX expression or annotation is created.
        """
        validate_inputs(DIMENSION, locals())
        if kind not in ("horizontal", "vertical", "radius", "diameter"):
            raise ValueError("unsupported local dimension kind")
        if kind == "radius":
            kind, value = "diameter", number(2 * value, 0.02)
        curve = "circle" if kind == "diameter" else "line"
        return issue(native(DIMENSION)(sketch, kind, index(sketch, ref1, curve), value))

    return issue
