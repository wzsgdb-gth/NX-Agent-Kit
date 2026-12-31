"""V1 nx_shell limited to one listed face and inward walls, for manual review."""
from typing import Annotated

from pydantic import Field, StrictBool, StrictFloat, StrictInt, StrictStr

import serve
import task_journal as tasks
import workshop


SHELL = "nx_shell"
NAMES = frozenset((SHELL,))
Thickness = Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False)]


def validate_inputs(name, args):
    required = {"body_id", "thickness", "remove_face_index"}
    if name != SHELL or type(args) is not dict or not required <= args.keys() <= required | {"inward"}:
        raise ValueError("expected body_id, thickness, remove_face_index and optional inward")
    if type(args["body_id"]) is not str or not args["body_id"].strip():
        raise ValueError("use the latest nx_list_bodies reference")
    if args.get("inward", True) is not True:
        raise ValueError("only inward=true is available")
    index = args["remove_face_index"]
    if type(index) is not int or not 0 <= index < 80:
        raise ValueError("expected one listed zero-based face index")
    workshop.number(args["thickness"], 0.01)
    if args["thickness"] <= 0.01:
        raise ValueError("wall must exceed 0.01 mm")


def register(app, service, root, resolve_faces):
    """resolve_faces re-reads face indices and tags inside the bound work session."""
    native = serve.create("surface", root, None)
    shell = native._tool_manager.get_tool(SHELL).fn

    @service.tool()
    def nx_shell(
        body_id: StrictStr, thickness: Thickness, remove_face_index: StrictInt,
        inward: StrictBool = True,
    ) -> dict[str, object]:
        """Stage an inward shell on an axis-aligned box with wall > 0.01 mm. Choose a current nx_list_faces index and thickness in mm."""
        validate_inputs(SHELL, dict(body_id=body_id, thickness=thickness,
                                    remove_face_index=remove_face_index, inward=inward))
        matches = [(key, row) for key, row in app.face_refs.items()
                   if row[0] == body_id and type(row[2]) is int and row[2] == remove_face_index]
        if len(matches) != 1:
            raise ValueError("select one index from the latest nx_list_faces on the same body")
        key, row = matches[0]
        with resolve_faces([key]) as (target, snapshot, tags):
            if (not native.expected or tasks.bound_installation.get() != native.expected
                    or not tasks.bound_work.get()):
                raise ValueError("expected a confirmed work part for this installation")
            if (app.face_refs.get(key) != row or app.references.get(body_id) != target
                    or not app.selection or snapshot != app.selection[1]
                    or snapshot != row[1] or tags != [row[3]]):
                app.invalidate()
                raise ValueError("selection changed; list bodies and faces again")
            return shell(target, thickness, remove_face_index, snapshot=snapshot, inward=inward)
