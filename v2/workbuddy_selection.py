"""Display and attribute selections for the WorkBuddy review queue."""
from contextlib import contextmanager
import secrets

from solid_ops import tag
import workbuddy_display
import workbuddy_attribute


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

    workbuddy_display.register(service, app.root, resolve, faces, work)
    workbuddy_attribute.register(service, app.root, attributes)
