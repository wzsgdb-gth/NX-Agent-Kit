"""WorkBuddy direct edits. Resolve the current selection and stage one review ticket."""
import re

from pydantic import StrictBool, StrictFloat, StrictInt

import serve
import solid_ops
import task_journal as tasks


DELETE_BODY = "nx_delete_body"
DELETE_FACE = "nx_delete_face"
MOVE_FACE = "nx_move_face"
FACE_NAMES = frozenset((DELETE_FACE, MOVE_FACE))
NAMES = FACE_NAMES | {DELETE_BODY}


def validate_inputs(name, args):
    """Check JSON values before any conversions or selection lookup."""
    if name not in NAMES or type(args) is not dict:
        raise ValueError("unknown direct operation")
    if name == DELETE_BODY:
        field, limit = "body_tags", 1
        if set(args) != {field}:
            raise ValueError("provide only body_tags")
    elif name == DELETE_FACE:
        field, limit = "face_tags", 8
        if set(args) not in ({field}, {field, "heal"}) or args.get("heal", True) is not True:
            raise ValueError("provide face_tags and keep heal=true")
    else:
        field, limit = "face_tags", 16
        if set(args) != {field, "from_point", "to_point"}:
            raise ValueError("expected face_tags, from_point and to_point")
        start = solid_ops.vector(args["from_point"])
        end = solid_ops.vector(args["to_point"])
        if sum((a - b) ** 2 for a, b in zip(start, end)) < 1e-8:
            raise ValueError("move faces by at least 0.0001 mm")
    refs = args[field]
    if (type(refs) is not list or not 1 <= len(refs) <= limit
            or any(type(ref) is not int or not 0 < ref < 2**53 for ref in refs)
            or len(set(refs)) != len(refs)):
        raise ValueError("expected 1..%d distinct current %s references" % (limit, field))


def _check(expected, snapshot, tags, count):
    if not expected or tasks.bound_installation.get() != expected:
        raise ValueError("wrong installation")
    work = tasks.bound_work.get()
    if type(work) is not dict or set(work) != {"name", "id", "binding"}:
        raise ValueError("confirmed work part required")
    identity = work["id"]
    if (type(identity) is not list or len(identity) != 2 or type(identity[0]) is not int
            or identity[0] <= 0 or type(work["name"]) is not str
            or work["binding"] != tasks.file_binding(dict(op="save", path=work["name"]))):
        raise ValueError("stale file or invalid work identity")
    solid_ops.tag(identity[1])
    if type(snapshot) is not str or not re.fullmatch("[a-f0-9]{64}", snapshot):
        raise ValueError("current measurement snapshot required")
    if (type(tags) is not list or len(tags) != count
            or len(set(map(solid_ops.tag, tags))) != count):
        raise ValueError("each selected reference must resolve to one distinct object")


def register(service, root, resolve_faces, resolve_bodies):
    """Both resolvers must enter a verified write selection for the live file session."""
    native = serve.create("direct", root, None)

    def submit_faces(name, refs, **kwargs):
        validate_inputs(name, dict(face_tags=refs, **kwargs))
        count = len(refs)
        with resolve_faces(refs) as (body, snapshot, tags):
            _check(native.expected, snapshot, tags, count)
            if solid_ops.tag(body) in tags:
                raise ValueError("body reference cannot also be a face")
            return native._tool_manager.get_tool(name).fn(
                body_id=body, face_tags=tags, snapshot=snapshot, **kwargs)

    @service.tool()
    def nx_delete_face(face_tags: list[StrictInt], heal: StrictBool = True) -> dict[str, object]:
        """Stage removal of 1..8 listed faces from one solid with healing. Manual review required."""
        return submit_faces(DELETE_FACE, face_tags, heal=heal)

    @service.tool()
    def nx_move_face(
        face_tags: list[StrictInt], from_point: list[StrictFloat], to_point: list[StrictFloat],
    ) -> dict[str, object]:
        """Stage translation of 1..16 listed faces using two XYZ points in mm. Manual review required."""
        return submit_faces(MOVE_FACE, face_tags, from_point=from_point, to_point=to_point)

    @service.tool()
    def nx_delete_body(body_tags: list[StrictInt]) -> dict[str, object]:
        """Stage removal of one solid and its sole independent feature. Keep at least one other solid. Manual review required."""
        validate_inputs(DELETE_BODY, dict(body_tags=body_tags))
        with resolve_bodies(body_tags) as (tags, snapshot):
            _check(native.expected, snapshot, tags, 1)
            return native._tool_manager.get_tool(DELETE_BODY).fn(body_tags=tags, snapshot=snapshot)
