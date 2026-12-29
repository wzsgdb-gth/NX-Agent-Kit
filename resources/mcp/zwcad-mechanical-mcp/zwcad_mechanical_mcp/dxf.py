"""Parse selected model-space records without loading an object enabler."""

import hashlib
import io
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

from .files import read

Tag = tuple[int, str]
Tags = list[Tag]
KINDS = {0: "linear", 1: "aligned", 2: "angular", 3: "diameter", 4: "radius",
         5: "angular_3pt", 6: "ordinate", 8: "arc_length"}


def records(data: bytes):
    stream = io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig")
    row = []
    for index, code in enumerate(stream):
        value = stream.readline()
        if not value or len(code) > 32 or len(value) > 65536 or not code.strip().isdigit():
            raise ValueError(f"Malformed DXF pair at line {2*index+1}.")
        tag = int(code)
        if tag == 0:
            if row:
                yield row
            row = [(0, value.strip().upper())]
        elif tag != 999 and row:
            row.append((tag, value.rstrip("\r\n")))
        if len(row) > 200000:
            raise ValueError("Record too large.")
    if row:
        yield row


def values(tags: Tags, code: int) -> list[str]:
    return [v for k, v in tags if k == code]


def number(value: str) -> float:
    x = float(value)
    if not math.isfinite(x) or abs(x) > 1e12:
        raise ValueError("Invalid DXF number.")
    return x


def points(tags: Tags, code=10) -> list[list[float]]:
    return [[number(x), number(y)] for x, y in
            zip(values(tags, code), values(tags, code+10), strict=True)]


def leaders(tags: Tags) -> list:
    markers = [i for i, (key, _) in enumerate(tags) if key == 100] + [len(tags)]
    paths = []
    for start, stop in zip(markers, markers[1:]):
        if tags[start][1].upper() != "ZWMLEADER":
            continue
        group = tags[start+1:stop]
        n = int(values(group, 70)[0])
        pts = points(group)
        if len(pts) != n or n > 128:
            raise ValueError("Invalid leader count.")
        if n:
            paths.append(pts)
    return paths


def dimension(tags: Tags) -> dict:
    t = dict(tags)
    kind = KINDS.get(int(t[70]) & 15, "unknown")
    result = dict(kind=kind, text=t.get(1, ""), style=t.get(3, ""),
                  measurement=number(t[42]) if 42 in t else None)
    if kind not in ("linear", "aligned"):
        return result

    a, b = ([number(t[k]), number(t[k+10])] for k in (13, 14))
    angle = (math.radians(number(t.get(50, "0"))) if kind == "linear"
             else math.atan2(b[1] - a[1], b[0] - a[0]))
    result.update(origins=[a, b], angle_deg=round(math.degrees(angle), 8))
    normal = [number(t.get(k, default)) for k, default in zip((210, 220, 230), ("0", "0", "1"))]
    if normal == [0, 0, 1] and number(t.get(33, "0")) == number(t.get(34, "0")):
        if abs(math.sin(angle)) < 1e-8:
            result.update(axis="x", span=[a[0], b[0]])
        elif abs(math.cos(angle)) < 1e-8:
            result.update(axis="y", span=[a[1], b[1]])
    return result


def decode(kind: str, tags: Tags) -> dict:
    if kind == "DIMENSION":
        return dimension(tags)
    if kind == "LINE":
        return dict(segment=[points(tags)[0], points(tags, 11)[0]])
    if kind == "INSERT":
        return dict(block=dict(tags).get(2, ""))

    start = next(i for i, (c, v) in enumerate(tags) if c == 100 and v.upper() == kind)
    tail = tags[start+1:]
    if kind == "ZWMFCFRAME":
        # The final attachment coordinate separates the frame fields from leader metadata.
        anchor = max(i for i, (k, _) in enumerate(tail) if k == 10)
        payload = tail[anchor:]
        fields, flags = values(payload, 1), [int(n) for n in values(payload, 70)]
        if len(fields) != 19 or len(flags) != 4:
            raise ValueError("Unsupported frame format.")
        return dict(base=points(payload)[0], leaders=leaders(tail), code=flags[1],
                    value=fields[0], datums=[d for d in fields[6:9] if d],
                    fields=fields, flags=flags,
                    extended=flags[2:] != [0, 0] or any(fields[1:6] + fields[9:]))
    if kind == "ZWMDATUMID":
        tip, base = points(tail)[:2]
        return dict(letter=values(tail, 1)[0], tip=tip, base=base)
    if kind == "ZWMSURFSYM":
        return dict(anchor=points(tail)[-1],
                    parameters=[dict(slot=i, value=v) for i, v in
                                enumerate(values(tail, 1), 1) if v.strip()])
    if kind == "ZWMNOTE":
        return dict(text=[v for v in values(tail, 1) if v], leaders=leaders(tail))
    if kind in ("ZWMSECTIONSYM", "ZWMDETAILSYM"):
        refs = values(tail, 330)
        data = dict(names=values(tail, 1), label=refs[0], points=points(tail))
        if kind == "ZWMDETAILSYM":
            data.update(insert=refs[1])
        return data
    if kind.endswith("SYMLABEL"):
        return dict(parent=values(tail, 330)[0], points=points(tail))
    return dict(fields=[v for v in values(tail, 1) if v])


@dataclass
class Drawing:
    sha256: str
    counts: dict
    objects: dict[str, dict]
    warnings: list[dict]

    def inventory(self, kind: str | None = None, offset: int = 0, limit: int = 20) -> dict:
        if kind:
            matches = [obj for obj in self.objects.values() if obj["type"] == kind.upper()]
        else:
            matches = [obj for obj in self.objects.values() if obj["type"] not in ("LINE", "INSERT")]
        return dict(sha256=self.sha256, counts=self.counts, warning_count=len(self.warnings),
                    warnings=self.warnings[:30], matched=len(matches),
                    objects=matches[offset:offset+limit], offset=offset)


SUPPORTED = {"LINE", "INSERT", "DIMENSION", "ZWMNOTE", "ZWMSURFSYM", "ZWMFCFRAME",
             "ZWMDATUMID", "ZWMSECTIONSYM", "ZWMDETAILSYM", "ZWMSECTIONSYMLABEL",
             "ZWMDETAILSYMLABEL", "ZWMCHAMFER"}


def load(root: Path, name: str) -> Drawing:
    data = read(root, name, {".dxf"})
    counts, objects, warnings = Counter(), {}, []
    area = ""
    seen = eof = False
    for tags in records(data):
        kind = tags[0][1]
        if eof:
            raise ValueError("Unexpected record after EOF.")
        if kind == "SECTION":
            if area:
                raise ValueError("Nested section.")
            area = next((v.strip().upper() for k, v in tags if k == 2), "")
            seen |= area == "ENTITIES"
        elif kind == "ENDSEC":
            area = ""
        elif kind == "EOF":
            eof = True
        elif area == "ENTITIES":
            t = dict(tags)
            if t.get(67, "0").strip() != "0":
                continue
            handle = t.get(5, "").strip().upper()
            if not re.fullmatch("[A-Z0-9_$.-]{1,96}", kind):
                raise ValueError("Invalid entity type.")
            counts[kind] += 1
            if kind not in SUPPORTED:
                continue
            if not re.fullmatch("[A-F0-9]{1,16}", handle) or handle in objects:
                raise ValueError("Missing, invalid or duplicate entity handle.")
            if len(objects) >= 100000:
                raise ValueError("Too many supported records.")
            obj = dict(handle=handle, type=kind, layer=t.get(8, "0"), hidden=t.get(60, "0").strip() == "1")
            try:
                if len(tags) > 5000 or sum(len(v) for _, v in tags) > 16384:
                    raise ValueError("Large record.")
                obj.update(decode(kind, tags))
            except (IndexError, KeyError, ValueError, StopIteration):
                warnings.append(dict(handle=handle, type=kind, issue="unsupported_schema"))
                obj.update(unsupported=True)
            objects[handle] = obj
    if area or not seen or not eof:
        raise ValueError("Expected a complete text DXF with ENTITIES and EOF.")
    for h, obj in objects.items():
        if "label" in obj:
            label = objects.get(obj["label"], {})
            obj["reciprocal"] = label.get("type") == obj["type"] + "LABEL" and label.get("parent") == h
            if not obj["reciprocal"]:
                warnings.append(dict(handle=h, issue="label_link"))
        if "insert" in obj and objects.get(obj["insert"], {}).get("type") != "INSERT":
            warnings.append(dict(handle=h, issue="insert_link"))
    if not any(k.startswith("ZWM") for k in counts):
        warnings.append(dict(issue="no_native_zwm_entities"))
    return Drawing(hashlib.sha256(data).hexdigest(), dict(counts), objects, warnings)


def compare(before: Drawing, after: Drawing) -> dict:
    a, b = before.objects, after.objects
    changes = []
    for h in sorted(a.keys() | b.keys()):
        if h in a and h in b:
            fields = sorted(k for k in a[h].keys() | b[h].keys() if a[h].get(k) != b[h].get(k))
            if fields:
                changes.append(dict(handle=h, change="modified", fields=fields, type=b[h]["type"]))
        else:
            changes.append(dict(handle=h, change="added" if h in b else "removed",
                                type=(b.get(h) or a[h])["type"]))
    return dict(before=before.sha256, after=after.sha256, count=len(changes), changes=changes[:100],
                warning_counts=[len(before.warnings), len(after.warnings)])
