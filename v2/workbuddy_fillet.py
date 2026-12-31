"""V1 nx_fillet over explicitly listed, short-lived WorkBuddy edge references."""
import secrets

from pydantic import StrictFloat, StrictStr

import serve
from solid_ops import scalar, tag
import task_journal as tasks
from workshop import DIGEST


FILLET = "nx_fillet"
CHAMFER = "nx_legacy_chamfer"
NAMES = frozenset((FILLET, CHAMFER))


def validate_inputs(name, args):
    key = "r" if name == FILLET else "offset"
    if name not in NAMES or type(args) is not dict or set(args) != {"edges", key}:
        raise ValueError("expected explicit edges and a single size")
    edges = args["edges"]
    if (type(edges) is not list or not 1 <= len(edges) <= 32
            or any(type(ref) is not str or not ref.strip() for ref in edges)
            or len(set(edges)) != len(edges)):
        raise ValueError("select 1..32 distinct edge references from the latest nx_edges")
    scalar(args[key], 0.01)


def remember_edges(app, rows):
    """Replace tags in the final visible ranked slice only. Keep nx_list_edges independent."""
    app.fillet_refs.clear()
    if not app.selection or type(rows) is not list or len(rows) > 80:
        raise ValueError("list current bodies and edges")
    stamp = app.selection[1]
    if type(stamp) is not str or not DIGEST.fullmatch(stamp):
        raise ValueError("missing geometry snapshot")
    refs, visible = {}, []
    pairs, native_tags = set(), set()
    for row in rows:
        body, index, native = row["body_id"], row["index"], tag(row["tag"])
        ref = "edge_" + secrets.token_hex(16)
        if (type(body) is not str or body not in app.references
                or type(index) is not int or not 0 <= index < 80
                or (body, index) in pairs or native in native_tags or ref in refs):
            raise ValueError("ambiguous edge list")
        pairs.add((body, index))
        native_tags.add(native)
        refs[ref] = (body, stamp, index, native)
        visible.append(dict(row, tag=ref))
    app.fillet_refs = refs
    return visible


def _match(fresh, target, stamp, selected):
    rows = fresh.get("edges")
    if (fresh.get("body_id") != target or fresh.get("snapshot") != stamp
            or type(rows) is not list or len(rows) > 80):
        return False
    found = {}
    for i, row in enumerate(rows):
        if (type(row) is not dict or type(row.get("index")) is not int or row["index"] != i
                or type(row.get("tag")) is not str or row["tag"] in found.values()):
            return False
        found[i] = row["tag"]
    return all(stamp == prior and found.get(index) == native
               for _, prior, index, native in selected)


def register(app, service, root, select):
    """select is the same live and file-bound context manager used by WorkBuddy edits."""
    native = serve.create("edit", root, None)
    operations = {FILLET: "nx_edge_blend", CHAMFER: "nx_chamfer"}

    @service.tool()
    def nx_fillet(edges: list[StrictStr], r: StrictFloat) -> dict[str, object]:
        """Stage a constant radius in mm on 1..32 latest nx_edges tags of one solid. Manual review."""
        return finish(FILLET, edges, r)

    @service.tool()
    def nx_legacy_chamfer(edges: list[StrictStr], offset: StrictFloat) -> dict[str, object]:
        """Review an equal-distance chamfer in mm on 1..32 current nx_edges tags of one solid."""
        return finish(CHAMFER, edges, offset)

    def finish(name, edges, size):
        validate_inputs(name, {"edges": edges, "r" if name == FILLET else "offset": size})
        if any(ref not in app.fillet_refs for ref in edges):
            raise ValueError("use tag strings from the latest nx_edges, not native tags or indices")
        selected = [app.fillet_refs[ref] for ref in edges]
        body = selected[0][0]
        if any(row[0] != body for row in selected):
            raise ValueError("select edges from one solid")
        with select(app, [body], write=True) as (tags, stamp, _):
            if (not native.expected or tasks.bound_installation.get() != native.expected
                    or not tasks.bound_work.get()):
                raise ValueError("expected a confirmed work part for this installation")
            target, = tags
            fresh = app.live_read("nx_list_edges:" + tag(target))
            if not _match(fresh, target, stamp, selected):
                app.invalidate()
                raise ValueError("edges changed; refresh nx_list_bodies and nx_edges")
            # V2 solid_ops.finish uses the body's native zero-based edge order,
            # not the length-ranked order shown to the caller.
            return native._tool_manager.get_tool(operations[name]).fn(target, size, [row[2] for row in selected], snapshot=stamp)
