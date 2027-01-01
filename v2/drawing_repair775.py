# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""One data-only correction proposal for a standalone cylindrical cut."""

import math

import drawing771
import holes771
import operations771
import plan771


def _standalone(steps):
    """Map expanded one-based indices to their unpatterned source operations."""
    cursor = 1
    result = {}
    for number, step in enumerate(steps, 1):
        if "repeat" in step:
            cursor += step["repeat"]["count"]
        elif "mirror" in step:
            cursor += 2
        else:
            result[cursor] = number
            cursor += 1
    return result


def _suggest(doc):
    # Roundtrip to detach all aliases. Apply the same limits as a submitted plan.
    copy = plan771.parse(plan771.canonical(doc))
    try:
        plan771.compile_plan(copy)
    except ValueError as exc:
        # A hole diagnostic alone cannot authorize a change. Independently
        # compare values below and recompile the entire resulting plan.
        if not str(exc).startswith("hole group "):
            return None
    else:
        return None

    drawing = copy["drawing"]
    dims = drawing771.validate_drawing(drawing)
    if drawing["assumptions"] or any(
            item["source"] == "estimated" for item in drawing["dimensions"].values()):
        return None
    resolve = operations771._resolver(dims)
    steps = operations771.compile_steps(copy["steps"], dims)
    standalone = _standalone(copy["steps"])
    changes = []
    seen = set()
    for group in copy["hole_groups"]:
        diameter = resolve(group["diameter"])
        tolerance = resolve(group["tolerance_mm"]) + holes771._EPS
        if len(group["indices"]) != len(group["centers"]):
            return None
        for index, center in zip(group["indices"], group["centers"]):
            if type(index) is not int or not 1 <= index <= len(steps) or index in seen:
                return None
            seen.add(index)
            step = steps[index-1]
            if step[1:4] != ("cut", "cyl", group["axis"]):
                return None
            x, y = map(resolve, center)
            u, v, radius = step[6:]
            move = math.hypot(u-x, v-y) > tolerance
            resize = abs(2*radius-diameter) > tolerance
            if not (move or resize):
                continue
            if changes or index not in standalone:
                return None
            number = standalone[index]
            source = copy["steps"][number-1]
            if move:
                before = source["center"]
                # Do not detach an existing dimension link to hide a conflict.
                after = list(before)
                for k, (value, goal) in enumerate(((u,x), (v,y))):
                    if value != goal:
                        if type(before[k]) not in (float, int):
                            return None
                        after[k] = center[k]
                source["center"] = after
                changes.append(dict(step=number, expanded_step=index, field="center",
                                    before=before, after=after))
            if resize:
                before = source["radius"]
                if type(before) not in (float, int):
                    return None
                after = ["div", group["diameter"], 2]
                source["radius"] = after
                changes.append(dict(step=number, expanded_step=index, field="radius",
                                    before=before, after=after))
    if not changes:
        return None
    _, review = plan771.compile_plan(copy)
    if review["unused"]:
        return None
    return dict(candidate_document=copy, candidate_digest=review["digest"], changes=changes,
                requires_review=True, submitted=False, nx_executed=False)


def suggest(doc):
    """Return a separate proposal or None. Never approve, submit or retry a task."""
    try:
        return _suggest(doc)
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
        return None
