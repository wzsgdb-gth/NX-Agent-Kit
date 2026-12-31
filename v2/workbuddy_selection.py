"""Display and attribute selections for the WorkBuddy review queue."""
from contextlib import contextmanager
import secrets

from solid_ops import tag, vector, axis
import workbuddy_display
import workbuddy_attribute
import workbuddy_parameters
import workbuddy_datum
import workbuddy_direct
import workbuddy_fillet
import workbuddy_shell

ADAPTERS = (workbuddy_display, workbuddy_attribute, workbuddy_datum, workbuddy_direct,
            workbuddy_parameters, workbuddy_fillet, workbuddy_shell)


def planes(app):
    data = app.live_read("nx_list_planes")
    rows = data.get("planes")
    if not isinstance(rows, list) or len(rows) > 32 or type(data.get("partial")) is not bool:
        raise ValueError("invalid plane list")
    found = {}
    for row in rows:
        key = tag(row["tag"])
        if key in found:
            raise ValueError("ambiguous datum")
        vector(row["origin"])
        axis(row["normal"])
        found[key] = row
    return found, data["partial"]


def remember_faces(app, body, data):
    """Issue fresh JSON-safe references. Never accept a raw NX face tag on input."""
    app.face_refs.clear()
    stamp = data["snapshot"]
    if not app.selection or stamp != app.selection[1]:
        app.invalidate()
        raise ValueError("geometry changed; list bodies again")
    refs = {}
    rows = []
    seen = set()
    for row in data["faces"]:
        native = tag(row["tag"])
        key = (1 << 50) + secrets.randbits(48)
        if native in seen or key in refs:
            raise ValueError("ambiguous face list")
        refs[key] = (body, stamp, row["index"], native)
        seen.add(native)
        rows.append(dict(row, tag=key))
    app.face_refs = refs
    return dict(data, faces=rows)


def register(app, service, select):
    @contextmanager
    def resolve(body_id):
        if not body_id and len(app.references) != 1:
            raise ValueError("choose one explicit body")
        ref = body_id or next(iter(app.references))
        with select(app, [ref], write=True) as (tags, stamp, by_id):
            if not body_id and len(by_id) != 1:
                raise ValueError("cannot apply implicit color to multiple bodies")
            yield tags[0], stamp, by_id[tags[0]]["bounds_mm"]

    @contextmanager
    def faces(numbers):
        if not numbers or any(type(n) is not int or n not in app.face_refs for n in numbers):
            raise ValueError("use integer tags from the latest nx_list_faces")
        rows = [app.face_refs[n] for n in numbers]
        ref = rows[0][0]
        with resolve(ref) as (target, stamp, _):
            current = app.live_read("nx_list_faces:" + target)
            found = {item["index"]: item["tag"] for item in current["faces"]}
            if (current.get("body_id") != target or current.get("snapshot") != stamp
                    or len(found) != len(current["faces"])
                    or any(body != ref or sig != stamp or found.get(index) != native
                           for body, sig, index, native in rows)):
                app.invalidate()
                raise ValueError("faces changed; refresh the selection")
            yield target, stamp, [row[3] for row in rows]

    @contextmanager
    def work():
        with app.tracker.selected():
            identity = app.live_read("nx_status")
            pid, key = identity.get("work_pid"), identity.get("work_id")
            if (type(pid) is not int or pid <= 0 or not key or key != app.binding[2]
                    or [pid, key] != app.tracker.work_id):
                app.invalidate()
                raise ValueError("listener is not the bound work part")
            yield

    @contextmanager
    def attributes():
        with work():
            stamp = app.attribute_snapshot
            if not stamp:
                raise ValueError("list part attributes first")
            latest = app.live_read("nx_list_attributes")
            if latest.get("snapshot") != stamp:
                app.attribute_snapshot = None
                raise ValueError("attributes changed; list again")
            yield stamp

    @contextmanager
    def bodies(numbers):
        if any(type(n) is not int or n not in app.numeric_refs for n in numbers):
            raise ValueError("use the current listed body tags")
        refs = [app.numeric_refs[n] for n in numbers]
        with select(app, refs, write=True) as (tags, stamp, by_id):
            if len(by_id) <= len(tags):
                raise ValueError("cannot delete the last solid")
            yield tags, stamp

    @app.tool()
    def nx_list_planes() -> dict[str, object]:
        """List up to 32 datum planes after nx_list_bodies. Refresh before trimming."""
        app.plane_refs.clear()
        if not app.selection:
            raise ValueError("list a solid before selecting a trim plane")
        found, partial = planes(app)
        refs = {}
        for row in found.values():
            number = (1 << 51) + secrets.randbits(48)
            if number in refs:
                raise ValueError("refresh plane list")
            refs[number] = row
        app.plane_refs = refs
        return dict(planes=[dict(row, tag=n) for n, row in refs.items()], partial=partial)

    app.names |= {"nx_list_planes"}
    app.inspect_names |= {"nx_list_planes"}
    app.needs_body |= {"nx_list_planes"}

    @contextmanager
    def trim(number, *, plane):
        ref = app.numeric_refs.get(number)
        row = app.plane_refs.get(plane)
        if not ref or not row:
            raise ValueError("list current bodies then planes before trim")
        with resolve(ref) as (target, snapshot, _):
            latest, _ = planes(app)
            if latest.get(row["tag"]) != row:
                app.plane_refs.clear()
                raise ValueError("datum plane changed; refresh nx_list_planes")
            yield target, snapshot, row

    workbuddy_fillet.register(app, service, app.root, select)
    workbuddy_shell.register(app, service, app.root, faces)
    workbuddy_direct.register(service, app.root, faces, bodies)
    workbuddy_datum.register(service, app.root, work, trim)
    workbuddy_parameters.register(app, service, app.root, work)
    workbuddy_display.register(service, app.root, resolve, faces, work)
    workbuddy_attribute.register(service, app.root, attributes)
