"""Check explicit design intent against observed entities in an XY projection."""

import math
from collections import defaultdict, deque
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .dxf import Drawing

Coord = Annotated[float, Field(ge=-1e9, le=1e9)]
Point = tuple[Coord, Coord]
Segment = tuple[Point, Point]
Handle = Annotated[str, Field(pattern="^[0-9A-Fa-f]{1,16}$")]


class Span(BaseModel):
    """A required station pair in model units. Optionally restrict it to a single view."""

    model_config = ConfigDict(extra="forbid")
    axis: Literal["x", "y"]
    start: Coord
    end: Coord
    view: Segment | None = Field(None, description="Lower left and upper right XY of extension origins")
    layer: str | None = None
    allow_chain: bool = False


class Frame(BaseModel):
    """Compare a frame to specified design intent. Code is the raw integer from the export."""

    model_config = ConfigDict(extra="forbid")
    handle: Handle
    code: int | None = None
    value: str | None = None
    datums: list[str] | None = None
    inward: Point | None = None
    target: Segment | None = None

    @model_validator(mode="after")
    def valid_geometry(self):
        if self.inward is not None:
            unit(self.inward)
        if self.target is not None:
            unit(delta(*self.target))
        return self


def delta(a, b):
    return (a[0] - b[0], a[1] - b[1])


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1]


def unit(v):
    length = math.hypot(*v)
    if length < 1e-9:
        raise ValueError("Zero-length vector.")
    return (v[0]/length, v[1]/length)


def on_segment(p, segment, tol):
    a, b = segment
    v = delta(b, a)
    t = max(0.0, min(1.0, dot(delta(p, a), v)/dot(v, v)))
    return math.dist(p, (a[0] + t*v[0], a[1] + t*v[1])) <= tol


def in_view(view, origins):
    if view is None:
        return True
    (x0, y0), (x1, y1) = view
    if not (x0 < x1 and y0 < y1):
        raise ValueError("Expected lower-left, then upper-right view limits.")
    return all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in origins)


def path(edges, start, end):
    """Return a shortest chain of dimension handles, including a direct edge if present."""
    queue = deque([start])
    prev = {start: None}
    while queue:
        node = queue.popleft()
        if node == end:
            result = []
            while node != start:
                node, handle = prev[node]
                result.append(handle)
            return result[::-1]
        for neighbor, handle in edges[node]:
            if neighbor not in prev:
                prev[neighbor] = (node, handle)
                queue.append(neighbor)
    return []


def dimension_graph(drawing: Drawing, requirements: list[Span], tolerance=0.0001) -> dict:
    candidates = [d for d in drawing.objects.values() if d.get("axis")]
    results = []
    for req in requirements:
        if abs(req.start - req.end) <= tolerance:
            raise ValueError("Required stations must be farther apart than tolerance.")
        if req.view is not None:
            in_view(req.view, [])
        selected = [d for d in candidates if req.axis == d["axis"]
                    and (req.layer is None or req.layer == d["layer"])
                    and in_view(req.view, d["origins"])]
        coords = {req.start, req.end}
        for d in selected:
            coords.update(d["span"])
        # Bound each cluster by its first station to prevent drift across long chains.
        stations = {}
        first = -math.inf
        for c in sorted(coords):
            if c - first > tolerance:
                first = c
            stations[c] = first
        edges, skipped = defaultdict(list), []
        for d in selected:
            a, b = d["span"]
            h = d["handle"]
            m = d["measurement"]
            if d["hidden"] or (d["text"] and "<>" not in d["text"]):
                reason = "hidden_or_overridden"
            elif m is None or abs(m - abs(a-b)) > tolerance:
                reason = "measurement_missing_or_mismatch"
            else:
                x, y = stations[a], stations[b]
                edges[x].append((y, h))
                edges[y].append((x, h))
                continue
            skipped.append(dict(handle=h, reason=reason))
        chain = path(edges, stations[req.start], stations[req.end])
        state = "direct" if len(chain) == 1 else "derived" if chain else "missing"
        results.append(dict(requirement=req.model_dump(exclude_none=True), status=state,
                            covered=state == "direct" or (state == "derived" and req.allow_chain),
                            handles=chain, excluded=skipped[:20], excluded_count=len(skipped)))
    return dict(sha256=drawing.sha256, axial_dimensions=len(candidates), results=results,
                warning_count=len(drawing.warnings), uncovered=sum(not r["covered"] for r in results))


def review_frames(drawing: Drawing, rules: list[Frame], tolerance=0.0001) -> dict:
    refs = {r.handle.upper(): r for r in rules}
    if len(refs) != len(rules):
        raise ValueError("Duplicate frame rule.")
    frames = {h: f for h, f in drawing.objects.items() if f["type"] == "ZWMFCFRAME"}
    datums = {o["letter"] for o in drawing.objects.values() if o.get("letter") and not o["hidden"]}
    if len(frames) > 500:
        raise ValueError("Review a smaller export with up to 500 frames.")
    issues, checks = [], []
    for handle in sorted(refs.keys() - frames.keys()):
        issues.append(dict(handle=handle, issue="frame_missing"))
    for handle, f in frames.items():
        rule = refs.get(handle)

        def flag(issue, **details):
            issues.append(dict(handle=handle, issue=issue, **details))

        if f.get("unsupported"):
            flag("unsupported_schema")
            continue
        if f["hidden"]:
            flag("hidden_frame")
        if f["extended"]:
            flag("review_extended_fields")
        if rule:
            for key in ("code", "value", "datums"):
                expected = getattr(rule, key)
                if expected is not None and expected != f[key]:
                    flag(f"mismatch_{key}", expected=expected, actual=f[key])
        for label in f["datums"]:
            if label not in datums:
                flag("unresolved_datum", label=label)
        if not f["leaders"]:
            flag("no_leader")
        for i, pts in enumerate(f["leaders"]):
            if len(pts) < 2 or math.dist(*pts[:2]) < 1e-9:
                flag("degenerate_leader", leader=i)
                continue
            direction = unit(delta(*pts[:2]))
            checks.append(dict(handle=handle, leader=i, tip=pts[0], direction=direction))
            if math.dist(pts[-1], f["base"]) > tolerance:
                flag("detached_leader", leader=i)
            if rule and rule.target and not on_segment(pts[0], rule.target, tolerance):
                flag("off_target", leader=i)
            if rule and rule.inward and dot(direction, unit(rule.inward)) < 0.999999:
                flag("wrong_direction", leader=i)
    return dict(sha256=drawing.sha256, frames=len(frames), rules=len(rules),
                issue_count=len(issues), issues=issues[:100], leaders=checks[:100],
                leader_count=len(checks), warning_count=len(drawing.warnings))


def plan(tip: Point, inward: Point, frame_xy: Point, reach=8.0) -> dict:
    """Plan a surface leader in tip-to-frame order with a horizontal final leg."""
    nx, ny = unit(inward)
    x, y = tip
    fx, fy = frame_xy
    if abs(ny) > 1e-8:
        length = (y-fy)/ny
        if length <= 1e-8:
            raise ValueError("Place the frame outside the material.")
        bend = (x - length*nx, fy)
        pts = [tip, bend]
    elif abs(fy-y) > 1e-8:
        pts = [tip, (x - nx*reach, y), (x - nx*reach, fy)]
    elif (x-fx)*nx > 1e-8:
        pts = [tip]
    else:
        raise ValueError("This connection reverses the arrow.")
    if math.dist(pts[-1], frame_xy) > 1e-8:
        pts.append(frame_xy)
    if any(abs(v) > 1e9 for p in pts for v in p):
        raise ValueError("Bend outside supported range.")
    return dict(points=pts, arrow_direction=unit(delta(*pts[:2])))
