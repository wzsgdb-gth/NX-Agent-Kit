"""Validate and select measured metric solids without NX, files or external packages."""
import math
import re


def _finite(value):
    try:
        return type(value) in (float, int) and math.isfinite(value)
    except OverflowError:
        return False


FIELDS = {"volume_mm3": 3, "area_mm2": 3, "mass_kg": 6}


def validate(report):
    if (type(report) is not dict or set(report) != {"count", "bodies"}
            or type(report["bodies"]) is not list or type(report["count"]) is not int
            or not 0 <= report["count"] == len(report["bodies"]) <= 32):
        raise ValueError("invalid body count")
    seen = set()
    for body in report["bodies"]:
        if (type(body) is not dict or set(body) != {"tag", "name", "solid", "faces", "edges", *FIELDS}
                or body["solid"] is not True or type(body["name"]) is not str
                or type(body["tag"]) is not str or not re.fullmatch("[1-9][0-9]{0,19}", body["tag"])
                or int(body["tag"]) >= 2**64
                or body["tag"] in seen or type(body["faces"]) is not int or not 1 <= body["faces"] <= 2**63-1
                or type(body["edges"]) is not int or not 0 <= body["edges"] <= 2**63-1
                or any(not _finite(body[k]) or body[k] < 0 for k in FIELDS)
                or not body["area_mm2"] or not body["volume_mm3"]):
            raise ValueError("invalid solid properties")
        body["name"].encode("utf8")
        seen.add(body["tag"])


def select(report, args):
    validate(report)
    if type(args) is not dict or set(args) - {"tags"}:
        raise ValueError("invalid arguments")
    tags = args.get("tags")
    index = {b["tag"]: b for b in report["bodies"]}
    if tags is not None and (type(tags) is not list or len(tags) > 32
                             or any(type(t) is not str or t not in index for t in tags)
                             or len(tags) != len(set(tags))):
        raise ValueError("unknown or repeated snapshot tag")
    rows = [index[t].copy() for t in (tags or index)]
    result = {"count": len(rows), "bodies": rows}
    if len(rows) > 1:
        try:
            total = {k: round(math.fsum(b[k] for b in rows), n) for k, n in FIELDS.items()}
        except OverflowError:
            raise ValueError("solid total overflow") from None
        if not all(map(_finite, total.values())):
            raise ValueError("invalid solid total")
        result["total"] = dict(total, bodies_counted=len(rows), sheets_excluded=0,
                               note="sum of per-body values (overlap counted separately)")
    return result
