"""Shared CPython and embedded NX Python 3.7 drawing plan contract."""
import hashlib
import json
import re

import drawing771
import feature_plan
import operations771


def unique(pairs):
    out = {}
    for key, val in pairs:
        if key in out:
            raise ValueError("duplicate field")
        out[key] = val
    return out


def _invalid(value):
    raise ValueError("non-finite number")


def parse(raw):
    if type(raw) is not str or len(raw.encode("utf8")) > 26000:
        raise ValueError("require JSON within 26000 bytes")
    try:
        obj = json.loads(raw, object_pairs_hook=unique, parse_constant=_invalid)
    except RecursionError:
        raise ValueError("document too deep")
    if type(obj) is not dict:
        raise ValueError("drawing document required")
    return obj


def canonical(document):
    s = json.dumps(document, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    if len(json.dumps(s)) > 26000:
        raise ValueError("reduce drawing plan to fit the single reviewed request")
    return s


def _refs(obj, depth=0):
    if depth > 18:
        raise ValueError("dimension expressions too deep")
    if type(obj) is str and obj.startswith("$"):
        yield obj[1:]
    elif type(obj) in (list, dict):
        for value in (obj.values() if type(obj) is dict else obj):
            yield from _refs(value, depth+1)


def compile_plan(document):
    if type(document) is not dict or set(document) - {"image_sha256"} != {"drawing", "steps", "target"}:
        raise ValueError("expected drawing, steps, target and optional image_sha256")
    image = document.get("image_sha256", "")
    if "image_sha256" in document and (type(image) is not str or not re.fullmatch("[0-9a-f]{64}", image)):
        raise ValueError("invalid image digest")
    d = document["drawing"]
    dims = drawing771.validate_drawing(d)
    target = document["target"]
    drawing771.check_target(target)
    steps = operations771.compile_steps(document["steps"], dims)
    feature_plan.validate(steps)
    refs = set(_refs([{k: v for k, v in op.items() if k != "stage"} for op in document["steps"]]))
    if not refs.intersection(dims):
        raise ValueError("link at least one model input to a drawing dimension using $name")
    stages = [s[0] for i,s in enumerate(steps) if not i or steps[i-1][0] != s[0]]
    if len(stages) > 40:
        raise ValueError("limit to 40 display stages")
    # Upper bound from all additive operands. Circular arcs can extend past
    # their listed endpoints, so defer those bounds to the exact NX model.
    ranges = [[] for _ in range(3)]
    for _, mode, shape, axis, a, b, *args in steps:
        if mode != "add":
            continue
        idx = "XYZ".index(axis)
        ranges[idx].extend([a, b])
        i, j = [k for k in range(3) if k != idx]
        if shape == "cyl":
            u,v,r = args
            ranges[i].extend([u-r,u+r])
            ranges[j].extend([v-r,v+r])
        elif any(len(p)>2 for p in args[0]):
            ranges[i].append(None)
            ranges[j].append(None)
        else:
            for u,v in args[0]:
                ranges[i].append(u)
                ranges[j].append(v)
    for k, values in enumerate(ranges):
        if None not in values and max(values)-min(values)+.01 < target["size_mm"][k]:
            raise ValueError("target exceeds additive envelope on " + "XYZ"[k])
    return steps, dict(title=d["title"], image_sha256=image,
                       digest=hashlib.sha256(canonical(document).encode("ascii")).hexdigest(),
                       operations=len(steps), stages=stages, assumptions=d["assumptions"],
                       size_mm=target["size_mm"], linked=sorted(refs & set(dims)),
                       unused=sorted(set(dims)-refs), volume_checked="volume_mm3" in target)


def exact_bounds(nx, session):
    body, = list(session.Parts.Work.Bodies)
    uf = nx.UF.UFSession.GetUFSession()
    low, axes, spans = uf.ModlGeneral.AskBoundingBoxExact(body.Tag, 0)
    if any(abs(axes[i][j]-int(i == j)) > 1e-8 for i in range(3) for j in range(3)):
        raise ValueError("expected absolute XYZ axes")
    return list(low) + [low[i]+spans[i] for i in range(3)]


def execute(nx, session, document, progress):
    steps, summary = compile_plan(document)
    result = feature_plan.execute(nx, session, steps, progress)
    result["bounds_mm"] = exact_bounds(nx, session)
    drawing771.check_target(document["target"], result)
    return dict(result, digest=summary["digest"])
