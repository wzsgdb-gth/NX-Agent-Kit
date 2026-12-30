"""Axis-aligned distance constraints for local, closed XY line loops."""

import math
from copy import deepcopy
from typing import Literal

from task_journal import number, profile, signed_area


def solve(item, rule=None):
    if "arc" in item:
        raise ValueError("arc profile is fixed, constraints are unsupported")
    lines = item["lines"]
    rings = deepcopy(item["circles"])
    before, _ = profile(lines, rings)
    rules = dict(item.get("rules", {}))
    if rule:
        index, kind, value = rule
        if type(index) is not int or kind not in (
            "diameter", "horizontal", "vertical", "horizontal_line", "vertical_line"
        ):
            raise ValueError("invalid constraint")
        if not 0 <= index < (len(rings) if kind == "diameter" else len(lines)):
            raise ValueError("index outside draft")
        rules[index, kind] = value
    vertices = [dict(a) for a, b in lines]
    n = len(vertices)
    for axis, dim, aligned in (
        ("x", "horizontal", "vertical"),
        ("y", "vertical", "horizontal"),
    ):
        graph = [[] for _ in vertices]
        for (i, kind), value in rules.items():
            if kind == "diameter":
                rings[i][1] = number(value, 0.02)
                continue
            if kind == aligned + "_line":
                delta = 0.0
            elif kind == dim:
                a, b = lines[i]
                delta = math.copysign(number(value, 0.01), b[axis] - a[axis])
            else:
                continue
            j = (i + 1) % n
            graph[i].append((j, delta))
            graph[j].append((i, -delta))
        placed = {}
        for root in range(n):
            if root in placed:
                continue
            placed[root] = vertices[root][axis]
            pending = [root]
            while pending:
                a = pending.pop()
                for b, delta in graph[a]:
                    target = number(placed[a] + delta)
                    if b not in placed:
                        placed[b] = target
                        pending.append(b)
                    elif not math.isclose(placed[b], target, abs_tol=1e-8, rel_tol=0):
                        raise ValueError("conflicting constraints")
        for i, v in placed.items():
            vertices[i][axis] = v
    updated = [[v, vertices[(i + 1) % n]] for i, v in enumerate(vertices)]
    after, _ = profile(updated, rings)
    if before and signed_area(before) * signed_area(after) <= 0:
        raise ValueError("constraint would reverse profile orientation")
    item.update(lines=updated, circles=rings, rules=rules)


def attach(server, drafts, draft, summary):
    from pydantic import StrictFloat, StrictInt

    def status(key):
        if key not in drafts:
            raise ValueError("unknown draft")
        item = drafts[key]
        return {
            **summary(key),
            "vertices": [a for a, _ in item["lines"]],
            "circles_xy_d": item["circles"],
            "rules": [
                {"index": i, "kind": k, "value": v}
                for (i, k), v in item.get("rules", {}).items()
            ],
            "native_constraints": False,
        }

    @server.tool()
    def nx_sketch_status(sketch: str) -> dict[str, object]:
        """Read local draft geometry and constraints. Indices start at 0."""
        return status(sketch)

    @server.tool()
    def nx_sketch_add_constraint(
        sketch: str, kind: Literal["horizontal", "vertical"], ref1: StrictInt
    ) -> dict[str, object]:
        """Align a line of a closed XY loop locally. ref1 is its zero-based index."""
        solve(draft(sketch), (ref1, kind + "_line", 0.0))
        return status(sketch)

    @server.tool()
    def nx_sketch_add_dimension(
        sketch: str,
        kind: Literal["horizontal", "vertical", "diameter"],
        ref1: StrictInt,
        value: StrictFloat,
    ) -> dict[str, object]:
        """Set line X/Y span or circle diameter in mm, by index in the corresponding list."""
        solve(draft(sketch), (ref1, kind, value))
        return status(sketch)

    @server.tool()
    def nx_sketch_solve(sketch: str) -> dict[str, object]:
        """Recompute the closed XY draft. No NX session edit or native DOF calculation."""
        solve(draft(sketch))
        return status(sketch)
