"""Two V1 cylinder inputs backed by measured V2 features and reviewed edits."""
from typing import Any

from pydantic import StrictFloat, StrictStr

import serve
import task_journal as tasks
import workshop
import workshop_tools


READ = "nx_params"
WRITE = "nx_set_param"
NAMES = frozenset((WRITE,))
DIMENSIONS = {"d", "h"}


def _dimensions(values, *, request=False):
    if type(values) is not dict or not values or not values.keys() <= DIMENSIONS:
        raise ValueError("provide cylinder diameter d and/or height h")
    for value in values.values():
        workshop.number(value, 0.01)
        if request and round(value, 6) != value:
            raise ValueError("use at most six decimal places in mm")


def validate_inputs(name, args):
    if name not in (READ, WRITE) or type(args) is not dict:
        raise ValueError("expected a cylinder request")
    feature = args.get("feature")
    if type(feature) is not str or not feature.strip():
        raise ValueError("use a current nx_list_features reference")
    if name == READ:
        if set(args) != {"feature"}:
            raise ValueError("provide only the feature reference")
        return
    if not {"feature", "values"} <= args.keys() <= {"feature", "values", "origin", "dir"}:
        raise ValueError("unexpected or missing cylinder argument")
    if args.get("origin") is not None or args.get("dir") is not None:
        raise ValueError("changing the cylinder origin or direction is unsupported")
    _dimensions(args["values"], request=True)


def _measure(app, feature):
    native = workshop.tag(app.feature_refs.get(feature))
    data = app.live_read("nx_dimensions:" + native)
    fields = {"feature", "values", "snapshot", "body_id", "expressions"}
    if (type(data) is not dict or not fields <= data.keys() or data["feature"] != native
            or app.feature_refs.get(feature) != native):
        raise ValueError("feature changed during inspection")
    stamp = data["snapshot"]
    if type(stamp) is not str or not workshop.DIGEST.fullmatch(stamp):
        raise ValueError("missing cylinder snapshot")
    body = workshop.tag(data["body_id"])
    values, names = data["values"], data["expressions"]
    _dimensions(values)
    if (values.keys() != DIMENSIONS or type(names) is not dict or names.keys() != DIMENSIONS
            or any(type(n) is not str or not n.strip() for n in names.values())
            or names["d"] == names["h"]):
        raise ValueError("expected two distinct measured cylinder dimensions")
    return dict(feature=native, body_id=body, snapshot=stamp,
                values=dict(values), expressions=dict(names))


def register(app, service, root, resolve_work):
    """The app expires both dictionaries on session changes and feature refresh."""
    expected = serve.installation_id(root)

    @app.tool()
    def nx_params(feature: StrictStr) -> dict[str, object]:
        """Read d and h in mm on a simple cylinder listed by nx_list_features."""
        validate_inputs(READ, {"feature": feature})
        app.dimension_state.pop(feature, None)
        state = _measure(app, feature)
        app.dimension_state[feature] = state
        return dict(feature=feature, type="CYLINDER", type_label="\u5706\u67f1",
                    values=dict(state["values"]), expressions=dict(state["expressions"]),
                    snapshot=state["snapshot"], units="mm", geometry={})

    @service.tool()
    def nx_set_param(
        feature: StrictStr, values: dict[str, Any], origin: list[StrictFloat] | None = None,
        dir: list[StrictFloat] | None = None,
    ) -> dict[str, object]:
        """Stage d and/or h in mm after nx_params. No origin or direction changes. Manual review."""
        validate_inputs(WRITE, dict(feature=feature, values=values, origin=origin, dir=dir))
        prior = app.dimension_state.pop(feature, None)
        if prior is None:
            raise ValueError("call nx_params on the listed cylinder first")
        with resolve_work():
            if not expected or tasks.bound_installation.get() != expected or not tasks.bound_work.get():
                raise ValueError("expected a confirmed work part for this installation")
            current = _measure(app, feature)
            if current != prior:
                raise ValueError("cylinder changed; refresh nx_params")
            if any(abs(current["values"][key] - value) < 1e-9 for key, value in values.items()):
                raise ValueError("provide only dimensions that change the cylinder")
            return workshop_tools.submit("dimensions", {"target": current["feature"],
                                                         "values": dict(values)}, current["snapshot"])
