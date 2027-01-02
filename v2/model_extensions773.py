# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Optional 07.73 MCP menus. No Journal, NX process, staging or disk writes."""

from typing import Literal

from pydantic import StrictFloat

from background_shapes import digest, recipe
from solid_ops import circular_points, linear_points
from task_tools import sketches


# Map only known in-memory functions. In particular never forward the old
# nx_extrude/nx_revolve functions: those stage a pending foreground write.
_DRAFT = {
    "nx_create_sketch": "nxak_draft_create",
    "nx_sketch_line": "nxak_draft_line",
    "nx_sketch_rectangle": "nxak_draft_rectangle",
    "nx_sketch_circle": "nxak_draft_circle",
    "nx_sketch_arc": "nxak_draft_arc",
    "nx_sketch_status": "nxak_draft_status",
    "nx_sketch_add_constraint": "nxak_draft_constraint",
    "nx_sketch_add_dimension": "nxak_draft_dimension",
    "nx_sketch_solve": "nxak_draft_solve",
    "nx_finish_sketch": "nxak_draft_finish",
    "discard_draft": "nxak_draft_discard",
}

MENUS = {
    "draft773": (*_DRAFT.values(), "nxak_draft_plan"),
    "preflight773": ("nxak_check_model", "nxak_check_holes"),
}


def _recipe_route(shape, plan, managed):
    """Describe the validated recipe only, never infer an installed runtime."""
    import runtime774
    if shape in ("compound", "parametric"):
        import compound69
        ops = [row["op"] for row in plan["steps"]]
        for engine, exclusive in (("python", compound69.PYTHON_OPS),
                                  ("csharp", runtime774.CSHARP_ONLY_STEPS)):
            needs = list(dict.fromkeys(op for op in ops if op in exclusive))
            if needs:
                return dict(required_engine=engine, engine_reason=engine + "_only_steps",
                            engine_operations=needs, minimum_python="3.7" if engine == "python" else None)
    if shape not in runtime774.CSHARP_SHAPES:
        return dict(required_engine="python", engine_reason="python_only_shape",
                    engine_operations=[shape], minimum_python="3.7")
    if not managed:
        return dict(required_engine="python", engine_reason="csharp_recipe_unavailable",
                    engine_operations=[shape], minimum_python=None)
    return dict(required_engine="auto", engine_reason="choose_by_local_runtime",
                engine_operations=[], minimum_python=None)


def nxak_check_model(
    shape: Literal[
        "box", "sphere", "cylinder", "cone", "shaft", "tube", "vpulley",
        "keyed_pulley", "flange", "plate", "array_plate", "extrude", "revolve",
        "arc_extrude", "compound", "parametric", "native_hub", "native_shaft",
        "native_sketch", "native_bearing", "native_pattern", "native_nodes", "native_edit", "surface_patch", "face_offset", "heal_hole", "surface_thicken", "surface_trim", "surface_sew",
    ],
    params: dict[str, object],
) -> dict[str, object]:
    """Validate a background recipe offline and estimate volume. No job is submitted.

    For box supply length,width,height in params (mm). For other shapes use
    nx_background_submit params. Only use submit_arguments with the dedicated
    V2 background connector after review. Does not verify runner, source file,
    license or NX execution. required_engine=auto permits runtime selection.
    Check dev_discover_nx(shape) for the required engine before submitting.
    When C# is required but csharp_recipe_supported is false, stop.
    minimum_python applies to the embedded NX interpreter when specified.
    """
    if shape == "box":
        if set(params) != {"length", "width", "height"}:
            raise ValueError("box requires length, width and height in mm")
        request = {"l": params["length"], "w": params["width"], "h": params["height"]}
        submit = {"shape": shape, **params}
    else:
        request = submit = {"shape": shape, "params": params}
    digest(request)
    plan, _, expected = recipe(request)
    # Check the exact numeric protocol too. This is independent of local NX
    # discovery and cannot confer execution permission or start a worker.
    import csharp774
    managed = shape in csharp774.SHAPES
    if managed:
        try:
            csharp774.validate(request)
        except ValueError:
            managed = False
    return {
        **_recipe_route(shape, plan, managed),
        "csharp_recipe_supported": managed,
        "execution_verified": False,
        "expected_mm3": expected,
        "submit_arguments": submit,
        "scope": "recipe_only",
        "model_modified": False,
        "submitted": False,
    }


def nxak_check_holes(
    pattern: Literal["linear", "circular"],
    params: dict[str, object],
    bounds_mm: list[StrictFloat],
) -> dict[str, object]:
    """Check XY hole spacing and rectangular bounds in mm. No model access.

    Supply bounds_mm=[xmin,ymin,zmin,xmax,ymax,zmax]. Both patterns require
    x,y,count,d. Linear adds dx,dy from the first center. Circular adds pcd
    and start_angle in degrees around x,y. Does not check existing features.
    """
    if "target" in params:
        raise ValueError("no model references allowed")
    # The shared shape validator expects a syntactically valid body tag even
    # for offline calculations. It never resolves or returns the placeholder.
    points = circular_points if pattern == "circular" else linear_points
    centers = points({**params, "target": "1"}, bounds_mm)
    return {
        "holes_xy_d": [[x, y, params["d"]] for x, y in centers],
        "scope": "spacing_and_rectangular_bounds_only",
        "model_modified": False,
    }


class _LocalSketch:
    """Collect just the offline subset of one fresh sketch engine per server."""

    def __init__(self):
        self.functions = {}
        sketches(self)
        if self.functions.keys() != _DRAFT.keys():
            raise ValueError("incomplete draft extension")

    def tool(self):
        def collect(fn):
            key = fn.__name__
            if key in _DRAFT:
                if key in self.functions:
                    raise ValueError("duplicate sketch operation")
                self.functions[key] = fn
            return fn

        return collect

    def nxak_draft_plan(self, sketch_id: str, distance: StrictFloat) -> dict[str, object]:
        """Plan +Z extrusion of a finished draft (mm). No NX call or job submission.

        Accepts polygons with optional through holes, arcs, or an origin-centered
        disk or annulus. Review submit_arguments before using the dedicated V2
        background connector. Discard the draft when done.
        """
        status = self.functions["nx_sketch_status"](sketch_id)
        if not status["finished"]:
            raise ValueError("run nxak_draft_finish first")

        def xy(point):
            return [point["x"], point["y"]]

        if "arc" in status:
            arc = status["arc"]
            return nxak_check_model("arc_extrude", {
                **arc, "center": xy(arc["center"]), "distance": distance
            })
        circles = status["circles_xy_d"]
        if status["vertices"]:
            return nxak_check_model("extrude", {
                "vertices": [xy(v) for v in status["vertices"]],
                "holes": [[*xy(c), d] for c, d in circles],
                "distance": distance,
            })
        if len(circles) not in (1, 2) or any(xy(c) != [0, 0] for c, _ in circles):
            raise ValueError("disk or annulus requires concentric circles at the origin")
        outer = circles[0][1]
        if len(circles) == 1:
            return nxak_check_model("cylinder", {"d": outer, "h": distance})
        return nxak_check_model("tube", {"od": outer, "id": circles[1][1], "h": distance})


def register(server, role):
    if role == "preflight773":
        server.add_tool(nxak_check_model)
        server.add_tool(nxak_check_holes)
    elif role == "draft773":
        engine = _LocalSketch()
        for key, name in _DRAFT.items():
            description = engine.functions[key].__doc__
            if key == "nx_finish_sketch":
                description = "Freeze a closed XY draft, then call nxak_draft_plan. No NX write."
            server.add_tool(engine.functions[key], name=name, description=description)
        server.add_tool(engine.nxak_draft_plan)
    else:
        raise ValueError("unknown model extension")
