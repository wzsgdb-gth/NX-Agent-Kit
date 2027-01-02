# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Data-only proposals for independent cylindrical cuts and marked linear or mirrored pairs."""

import math

import drawing771
import holes771
import operations771
import plan771


def _sources(steps, batch):
    """Map eligible expanded operations to their source step and seed index."""
    cursor = 1
    result = {}
    for number, step in enumerate(steps, 1):
        if "repeat" in step:
            count = step["repeat"]["count"]
            if batch and "delta" in step["repeat"]:
                for index in range(cursor, cursor + count):
                    result[index] = number, cursor
            cursor += count
        elif "mirror" in step:
            if batch:
                result[cursor] = result[cursor+1] = number, cursor
            cursor += 2
        else:
            result[cursor] = number, cursor
            cursor += 1
    return result


def _mirror_seed(source, first, group, resolve):
    """Require both centers in one annotation, symmetric about the existing plane."""
    mirror = source["mirror"]
    plane = "XYZ".replace(source["axis"], "")
    if mirror["axis"] not in plane:
        raise ValueError("mirror must preserve the cutting depth")
    k = plane.index(mirror["axis"])
    marked = dict(zip(group["indices"], group["centers"]))
    seed, other = marked[first], marked[first+1]
    xy = tuple(map(resolve, seed))
    reflected = list(xy)
    reflected[k] = 2*resolve(mirror["at"]) - xy[k]
    if (abs(reflected[k]-xy[k]) <= holes771._EPS
            or math.dist(reflected, tuple(map(resolve, other))) > holes771._EPS):
        raise ValueError("inconsistent mirrored centers")
    return seed, xy


def _linear(source, first, group, resolve, steps, number):
    """Infer an in-plane linear pattern only from a complete independent group."""
    repeat = source["repeat"]
    count = repeat["count"]
    axis = "XYZ".index(source["axis"])
    if "delta" not in repeat or resolve(repeat["delta"][axis]) != 0:
        raise ValueError("require planar linear pattern")
    marked = dict(zip(group["indices"], group["centers"]))
    centers = [marked[i] for i in range(first, first + count)]
    xy = [tuple(map(resolve, c)) for c in centers]
    pitch = [b-a for a, b in zip(xy[0], xy[1])]
    if any(abs(point[k]-xy[0][k]-i*pitch[k]) > holes771._EPS
           for i, point in enumerate(xy) for k in range(2)):
        raise ValueError("not exactly equally spaced")
    eps = resolve(group["tolerance_mm"]) + holes771._EPS
    changes = []

    def record(field, before, after):
        if before != after:
            changes.append(dict(step=number, expanded_step=first, count=count, field=field,
                                before=before, after=after))

    if any(math.dist(steps[first+i-1][6:8], goal) > eps for i, goal in enumerate(xy)):
        seed = list(source["center"])
        delta = list(repeat["delta"])
        for k, j in enumerate(i for i in range(3) if i != axis):
            if abs(resolve(seed[k])-xy[0][k]) > holes771._EPS:
                if type(seed[k]) not in (float, int):
                    raise ValueError("dimension-linked seed")
                seed[k] = centers[0][k]
            if abs(resolve(delta[j])-pitch[k]) > holes771._EPS:
                if type(delta[j]) not in (float, int):
                    raise ValueError("dimension-linked pitch")
                delta[j] = ["sub", centers[1][k], centers[0][k]]
        record("center", source["center"], seed)
        record("repeat.delta", repeat["delta"], delta)
        source["center"], repeat["delta"] = seed, delta
    if abs(2*resolve(source["radius"])-resolve(group["diameter"])) > eps:
        if type(source["radius"]) not in (float, int):
            raise ValueError("dimension-linked radius")
        after = ["div", group["diameter"], 2]
        record("radius", source["radius"], after)
        source["radius"] = after
    return changes


def _suggest(doc, batch=False):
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
    sources = _sources(copy["steps"], batch)
    changed = set()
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
            if index not in sources:
                return None
            number, first = sources[index]
            if number in changed:
                continue
            if len(changed) >= (8 if batch else 1):
                return None
            changed.add(number)
            source = copy["steps"][number-1]
            if "repeat" in source:
                changes.extend(_linear(source, first, group, resolve, steps, number))
                continue
            pair = {}
            if "mirror" in source:
                # Indices may be listed in reverse order. Always repair the
                # seed, never write the reflected target into its coordinates.
                center, (x, y) = _mirror_seed(source, first, group, resolve)
                index = first
                u, v = steps[first-1][6:8]
                pair = dict(count=2)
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
                                    before=before, after=after, **pair))
            if resize:
                before = source["radius"]
                if type(before) not in (float, int):
                    return None
                after = ["div", group["diameter"], 2]
                source["radius"] = after
                changes.append(dict(step=number, expanded_step=index, field="radius",
                                    before=before, after=after, **pair))
    if not changes:
        return None
    corrected, review = plan771.compile_plan(copy)
    if review["unused"]:
        return None
    # Compilation checks the hole annotation, but does not guarantee that
    # correcting it preserves the material or the requested volume. Apply
    # the same geometric preflight even when only one cut changes.
    import drawing_background775
    checked = drawing_background775.candidate(copy, corrected, review)
    if not checked["ready"]:
        return None
    return dict(candidate_document=copy, candidate_digest=review["digest"], changes=changes,
                requires_review=True, submitted=False, nx_executed=False)


def suggest(doc):
    """Return a separate proposal or None. Never approve, submit or retry a task."""
    try:
        return _suggest(doc)
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
        return None


def suggest_batch(doc):
    """Opt-in atomic repair. Re-review the proposal before any submission."""
    try:
        result = _suggest(doc, batch=True)
        if result:
            return dict(result, scope="reviewed_hole_batch")
    except (ValueError, TypeError, KeyError, IndexError, OverflowError, RecursionError):
        return None
