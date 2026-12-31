"""Shared CPython and embedded NX Python 3.7 drawing plan contract."""
import hashlib
import json
import math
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


def _envelope(step):
    """Conservative XYZ intervals. Arcs may extend beyond all supplied vertices."""
    _, _, shape, axis, start, end, *args = step
    if shape == "cyl":
        u, v, r = args
        spans = [(u-r, u+r), (v-r, v+r)]
    elif any(len(p) == 4 for p in args[0]):
        spans = [(-math.inf, math.inf)] * 2
    else:
        spans = [(min(coords), max(coords)) for coords in zip(*args[0])]
    spans.insert("XYZ".index(axis), (start, end))
    return tuple(spans)


def _possible_contact(step, spans, prior, previous):
    # Touching faces can unite, but cannot remove material. Leave near-contact
    # decisions to NX for additive operands. Never infer a hit from this check.
    cut = step[1] == "cut"
    for (lo, hi), (a, b) in zip(spans, previous):
        overlap = min(hi, b) - max(lo, a)
        if (cut and overlap <= 0) or (not cut and overlap < -.001):
            return False
    if step[2] == prior[2] == "cyl" and step[3] == prior[3]:
        separation = math.hypot(step[6]-prior[6], step[7]-prior[7])
        radius_sum = step[8]+prior[8]
        return separation < radius_sum if cut else separation <= radius_sum+.001
    for tool, box in ((step, previous), (prior, spans)):
        if tool[2] == "cyl":
            plane = [pair for i, pair in enumerate(box) if i != "XYZ".index(tool[3])]
            gaps = [max(lo-c, 0, c-hi) for (lo, hi), c in zip(plane, tool[6:8])]
            dist = math.hypot(*gaps)
            if (cut and dist >= tool[8]) or (not cut and dist > tool[8]+.001):
                return False
    return True


def _check_layout(steps, size):
    # A union of additive bounds contains every possible intermediate solid.
    # Keeping individual bounds catches a cutter passing between separate ribs.
    additions = []
    cuts = set()
    for index, step in enumerate(steps, 1):
        spans = _envelope(step)
        label = "expanded step %d (%s)" % (index, step[0])
        if additions and not any(_possible_contact(step, spans, other, box)
                                 for other, box in additions):
            reason = "cut misses material" if step[1] == "cut" else "detached addition"
            raise ValueError("%s: %s; check axis, origin and extent" % (label, reason))
        if step[1] == "add":
            additions.append((step, spans))
            cuts.clear()
        else:
            key = json.dumps(step[2:], separators=(",", ":"), allow_nan=False)
            if key in cuts:
                raise ValueError("%s: repeated cut without new material" % label)
            cuts.add(key)
    for k, dimension in enumerate(size):
        span = max(box[k][1] for _, box in additions) - min(box[k][0] for _, box in additions)
        if span + .01 + 1e-11 < dimension:
            raise ValueError("target exceeds additive envelope on " + "XYZ"[k])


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
    _check_layout(steps, target["size_mm"])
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
