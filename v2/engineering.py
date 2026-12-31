"""Read-only binding probes and fixed model edits for embedded NX Python."""

import hashlib
import json
import os
import re
import sys
from pathlib import Path


def installation_id(root=None):
    if root is None:
        root = os.environ.get("UGII_BASE_DIR")
    return (
        None
        if not root
        else hashlib.sha256(
            os.path.normcase(str(Path(root).resolve())).encode()
        ).hexdigest()[:16]
    )


def require_installation(expected):
    if not expected or expected != installation_id():
        raise ValueError("NX installation does not match this task")


def capabilities(session):
    part = session.Parts.Work
    ident = installation_id()
    paths = [
        "Features.CreateBlockFeatureBuilder",
        "Features.CreateExtrudeBuilder",
        "Features.CreateMoveFaceBuilder",
        "Features.CreateDeleteBodyBuilder",
        "Features.CreateDeleteFaceBuilder",
        "DraftingViews.CreateProjectedViewBuilder",
        "Features.CreateDatumPlaneBuilder",
        "Sketches.CreateNewSketchInPlaceBuilder",
        "ComponentAssembly",
        "MotionManager",
        "GetUserAttributes",
        "SetUserAttribute",
        "Dimensions.CreateRapidDimensionBuilder",
    ]
    checks = {}
    for path in paths:
        obj = part
        try:
            for attr in path.split("."):
                obj = getattr(obj, attr)
            checks[path] = obj is not None
        except AttributeError:
            checks[path] = False if part is not None else None
        except Exception:  # noqa: BLE001 - a module may require an unavailable license
            checks[path] = None
    return {
        "installation_id": ident,
        "session_pid": os.getpid(),
        "version_env": next(
            (
                v
                for v in (
                    os.environ.get("UGII_FULL_VERSION", ""),
                    os.environ.get("UGII_VERSION", ""),
                )
                if re.fullmatch("[0-9.]{1,32}", v)
            ),
            None,
        ),
        "embedded_python": sys.version.split()[0],
        "work_part": part is not None,
        "work_part_tag": str(part.Tag) if part is not None else None,
        "members_present": checks,
        "execution_verified": False,
    }


def tree(part, depth):
    if not 0 <= depth <= 12:
        raise ValueError("depth must be 0..12")
    root = part.ComponentAssembly.RootComponent
    stack = [(root, None, 0)] if root is not None else []
    rows = []
    truncated = False
    while stack and len(rows) < 60:
        obj, parent, level = stack.pop()
        rows.append(
            {
                "id": str(obj.Tag),
                "parent": parent,
                "level": level,
                "name": str(obj.DisplayName)[:52],
            }
        )
        children = list(obj.GetChildren())
        if level < depth:
            stack.extend((c, str(obj.Tag), level + 1) for c in reversed(children))
        elif children:
            truncated = True
    return {"components": rows, "partial": truncated or bool(stack)}


def attributes(nx, part):
    rows = {}
    # NX 1872 can report an empty collection as (None,).
    for item in (part.GetUserAttributes() or ()):
        if item is None:
            continue
        if item.Type == nx.NXObject.AttributeType.String and not item.Array:
            rows[item.Title] = str(item.StringValue)
    signature = hashlib.sha256(
        json.dumps([os.getpid(), str(part.Tag), rows], sort_keys=True).encode()
    ).hexdigest()
    return {
        "attributes": [
            {"name": n[:40], "value": v[:80]} for n, v in sorted(rows.items())[:30]
        ],
        "partial": len(rows) > 30,
        "snapshot": signature,
    }


def read(nx, session, method):
    if method == "nx_live_capabilities":
        return capabilities(session)
    part = session.Parts.Work
    if part is None:
        raise ValueError("no work part")
    if method.startswith("nx_tree:"):
        return tree(part, int(method.split(":", 1)[1]))
    if method == "nx_list_attributes":
        return attributes(nx, part)
    if method == "nx_motion_status" or method == "nx_motion_preflight":
        manager = part.MotionManager
        groups = {
            "links": "Links",
            "joints": "Joints",
            "drivers": "JointDrivers",
            "solutions": "MotionSolutions",
        }
        result = {}
        unavailable = []
        for name, member in groups.items():
            try:
                result[name] = sum(1 for _ in getattr(manager, member))
            except Exception:  # noqa: BLE001 - missing binding or license is not an empty collection
                result[name] = None
                unavailable.append(name)
        result["unavailable"] = unavailable
        if method == "nx_motion_preflight":
            result["missing"] = [
                key for key in ("links", "joints", "drivers") if result[key] == 0
            ]
            result["solver_verified"] = False
        return result
    if method == "nx_list_planes":
        planes = [obj for obj in part.Datums if isinstance(obj, nx.DatumPlane)]
        return {
            "planes": [
                {
                    "tag": str(obj.Tag),
                    "normal": [obj.Normal.X, obj.Normal.Y, obj.Normal.Z],
                    "origin": [obj.Origin.X, obj.Origin.Y, obj.Origin.Z],
                }
                for obj in planes[:32]
            ],
            "partial": len(planes) > 32,
        }
    raise ValueError("unsupported query")


def validate(ops, job):
    if set(job) != {"op", "kind", "params", "snapshot"} or job["op"] != "engineering":
        raise ValueError("invalid task")
    k, p = job["kind"], job["params"]
    fields = {
        "datum": "origin normal",
        "delete_body": "target",
        "delete_face": "target faces",
        "attribute": "name value",
        "move": "target faces start end",
        "trim": "target tool keep",
    }
    if k == "trim" and isinstance(p, dict) and "plane" in p:
        fields["trim"] += " plane"
        plane = p["plane"]
        if not isinstance(plane, dict) or set(plane) != {"origin", "normal"}:
            raise ValueError("expected an explicit datum origin and normal")
        ops.vector(plane["origin"])
        ops.axis(plane["normal"])
    if k not in fields or not isinstance(p, dict) or set(p) != set(fields[k].split()):
        raise ValueError("invalid task arguments")
    if k == "datum":
        ops.vector(p["origin"])
        ops.axis(p["normal"])
        if job["snapshot"] is not None:
            raise ValueError("unexpected snapshot")
        return
    if not isinstance(job["snapshot"], str) or not re.fullmatch(
        "[a-f0-9]{64}", job["snapshot"]
    ):
        raise ValueError("snapshot required")
    if k == "attribute":
        if (
            not re.fullmatch(r"[A-Za-z0-9_\-\u4e00-\u9fff]{1,40}", p["name"])
            or not 1 <= len(p["value"]) <= 80
            or not p["value"].isprintable()
        ):
            raise ValueError("invalid attribute")
        return
    ops.tag(p["target"])
    if k == "delete_body":
        return
    if k == "trim":
        ops.tag(p["tool"])
        if p["keep"] not in ("front", "back"):
            raise ValueError("invalid side")
    else:
        if (
            not isinstance(p["faces"], list)
            or not 1 <= len(p["faces"]) <= 16
            or len(set(map(ops.tag, p["faces"]))) != len(p["faces"])
        ):
            raise ValueError("select 1..16 distinct face tags")
        if k == "delete_face":
            if len(p["faces"]) > 8:
                raise ValueError("at most eight faces")
            return
        if (
            sum(
                (a - b) ** 2
                for a, b in zip(ops.vector(p["start"]), ops.vector(p["end"]))
            )
            < 1e-8
        ):
            raise ValueError("translation too small")


def independent_owner(body):
    """Only one independent feature producing exactly the selected body may be removed."""
    features = [f for f in body.GetFeatures() if f is not None]
    if len(features) != 1:
        raise ValueError("delete requires a single owning feature")
    owner = features[0]
    children = getattr(owner, "GetAllChildren", None)
    if not callable(children):
        raise ValueError("cannot verify complete child feature list")
    if (any(f is not None for f in children())
            or [b.Tag for b in owner.GetBodies() if b is not None] != [body.Tag]
            # NX 1872 can list a block only in GetBodies(), with no extra entities.
            or any(obj.Tag != body.Tag for obj in owner.GetEntities() if obj is not None)):
        raise ValueError("cannot delete a shared or dependent feature")
    return owner


def check(ops, nx, session, job):
    validate(ops, job)
    part = session.Parts.Work
    if (
        part is None
        or part.Tag != session.Parts.Display.Tag
        or part.PartUnits != nx.BasePart.Units.Millimeters
    ):
        raise ValueError("use displayed metric part")
    k, p = job["kind"], job["params"]
    if k == "datum":
        return part.Tag
    tool_state = None
    if k == "attribute":
        digest = attributes(nx, part)["snapshot"]
    else:
        bodies = ops.bodies(part)
        digest = ops.snapshot(part, nx.UF.UFSession.GetUFSession(), bodies)
        target = bodies[p["target"]]
        if k == "delete_body":
            if len(bodies) < 2:
                raise ValueError("cannot remove the last solid")
            tool_state = independent_owner(target).Tag
        elif k in ("move", "delete_face"):
            tags = {str(f.Tag) for f in target.GetFaces()}
            if k == "delete_face" and len(p["faces"]) >= len(tags):
                raise ValueError("cannot remove all faces")
            if not set(p["faces"]) <= tags:
                raise ValueError("foreign face")
        else:
            planes = read(nx, session, "nx_list_planes")["planes"]
            tool_state = next((obj for obj in planes if obj["tag"] == p["tool"]), None)
            if tool_state is None:
                raise ValueError("select a current datum plane")
            if "plane" in p and any(
                tool_state[field] != p["plane"][field] for field in ("origin", "normal")
            ):
                raise ValueError("selected datum plane changed; refresh nx_list_planes")
    if digest != job["snapshot"]:
        raise ValueError("selection changed")
    return part.Tag, digest, tool_state


def apply(ops, nx, session, job):
    check(ops, nx, session, job)
    part = session.Parts.Work
    k, p = job["kind"], job["params"]
    if k == "attribute":
        part.SetUserAttribute(p["name"], -1, p["value"], nx.Update.Option.Now)
        if part.GetStringUserAttribute(p["name"], -1) != p["value"]:
            raise RuntimeError("attribute readback failed")
        return
    if k == "datum":
        origin = nx.Point3d(*p["origin"])
        normal = nx.Vector3d(*ops.axis(p["normal"]))
        b = part.Features.CreateDatumPlaneBuilder(nx.Features.DatumPlaneFeature.Null)
        try:
            b.SetPointAndDirection(
                part.Points.CreatePoint(origin),
                part.Directions.CreateDirection(
                    origin, normal, nx.SmartObject.UpdateOption.WithinModeling
                ),
            )
            if not any(isinstance(d, nx.DatumPlane) for d in b.Commit().GetEntities()):
                raise RuntimeError("plane not created")
        finally:
            b.Destroy()
        return
    uf = nx.UF.UFSession.GetUFSession()
    before = ops.bodies(part)
    body = before[p["target"]]
    if k in ("delete_body", "delete_face"):
        remove(ops, nx, part, uf, before, body, job)
        return
    old = ops.measure(uf, body)["volume_mm3"]
    if k == "trim":
        uf.Modeling.TrimBody(body.Tag, int(p["tool"]), int(p["keep"] == "front"))
    else:
        selected = [f for f in body.GetFaces() if str(f.Tag) in p["faces"]]
        b = part.Features.CreateMoveFaceBuilder(nx.Features.MoveObject.Null)
        try:
            b.Type = b.Types.TranslateBetweenTwoPoints
            b.FromPoint = part.Points.CreatePoint(nx.Point3d(*p["start"]))
            b.ToPoint = part.Points.CreatePoint(nx.Point3d(*p["end"]))
            b.MoveFaceCollector.ReplaceRules(
                [part.ScRuleFactory.CreateRuleFaceDumb(selected)], False
            )
            b.CommitFeature()
        finally:
            b.Destroy()
    after = ops.bodies(part)
    other = set(before) - {p["target"]}
    if len(after) != len(before) or not other < after.keys():
        raise RuntimeError("unexpected body count")
    new = ops.measure(uf, after[next(iter(after.keys() - other))])["volume_mm3"]
    if k == "trim" and not 0 < new < old:
        raise RuntimeError("trim did not reduce volume")
    if k == "move" and ops.snapshot(part, uf, after) == job["snapshot"]:
        raise RuntimeError("no detectable change")


def remove(ops, nx, part, uf, before, body, job):
    p = job["params"]
    rest = {key: value for key, value in before.items() if key != p["target"]}
    unchanged = ops.snapshot(part, uf, rest)
    sheets = {str(b.Tag) for b in part.Bodies if b.IsSheetBody}
    deleting_body = job["kind"] == "delete_body"
    if deleting_body:
        owner = independent_owner(body)
        features = {f.Tag for f in part.Features}
        if owner.Tag not in features:
            raise ValueError("owner not in current feature collection")
        remaining = features - {owner.Tag}
        uf.Modeling.DeleteFeature([owner.Tag])
        if {f.Tag for f in part.Features} != remaining:
            raise RuntimeError("unexpected feature changes after deletion")
    else:
        selected = [f for f in body.GetFaces() if str(f.Tag) in p["faces"]]
        rule = part.ScRuleFactory.CreateRuleFaceDumb(selected)
        builder = part.Features.CreateDeleteFaceBuilder(nx.Features.Feature.Null)
        try:
            builder.Heal = True
            builder.FaceCollector.ReplaceRules([rule], False)
            builder.CommitFeature()
        finally:
            builder.Destroy()
    after = ops.bodies(part)
    expected = rest if deleting_body else before
    if set(after) != set(expected) or sheets != {
        str(b.Tag) for b in part.Bodies if b.IsSheetBody
    }:
        raise RuntimeError("unexpected bodies after deletion")
    if ops.snapshot(part, uf, {key: after[key] for key in rest}) != unchanged:
        raise RuntimeError("another solid changed")
    if not deleting_body:
        faces = {str(f.Tag) for f in after[p["target"]].GetFaces()}
        if not faces or faces.intersection(p["faces"]):
            raise RuntimeError("face deletion not confirmed")
        ops.measure(uf, after[p["target"]])
