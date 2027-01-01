# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Atomic review proposals for multiple through bores. Never submit to NX."""
import math

import angled775
import drawing_review775 as review
import plan771
import views775

_MAX_MM = 5.0


def _unique(choices):
    """Peel forced assignments. A remaining alternating cycle is ambiguous."""
    result = {}
    while choices:
        i = min(choices, key=lambda key: len(choices[key]))
        if len(choices[i]) != 1:
            return None
        result[i] = choices.pop(i).pop()
        for remaining in choices.values():
            remaining.discard(result[i])
    return result


def _fits(bore, goal):
    vertical = math.dist(bore["bottom"], bore["top"]) <= 1e-7
    return (vertical == (goal["bottom"] == goal["top"])
            and abs(bore["diameter"] - goal["diameter"]) <= _MAX_MM
            and all(math.dist(bore[k], goal[k]) <= _MAX_MM for k in ("bottom", "top")))


def _edit(raw, actual, expected):
    if abs(actual - expected) <= 1e-9:
        return raw
    if type(raw) not in (int, float):
        raise ValueError("dimension or expression conflict")
    return expected


def _suggest(doc):
    fixed = plan771.parse(plan771.canonical(doc))
    model, _ = review.split(fixed)
    holes = model["angled"]["holes"]
    if not 2 <= len(holes) <= 31 or any("depth" in hole for hole in holes):
        return None
    if any(d["source"] == "estimated" for d in model["drawing"]["dimensions"].values()):
        return None
    views = fixed["reference_views"]
    top = views["top"]
    axes = top.get("axes_mm", [])
    if len(axes) + len(top["circles_mm"]) != len(holes):
        return None
    # A shared side projection cannot independently identify each inclined axis.
    if any(len(views[k].get("axes_mm", [])) != len(axes) for k in ("front", "right")):
        return None
    original = angled775.candidate(model)
    if review.projected_check(fixed, original)["verified"]:
        return None
    goals = [dict(bottom=[x, y], top=[u, v], diameter=d) for x, y, u, v, d in axes]
    goals.extend(dict(bottom=[x, y], top=[x, y], diameter=d)
                 for x, y, d in top["circles_mm"])
    assignment = _unique({i: {j for j, g in enumerate(goals) if _fits(b, g)}
                          for i, b in enumerate(original["bores"])})
    if assignment is None:
        return None
    changes = []
    for i, hole in enumerate(holes):
        bore, goal = original["bores"][i], goals[assignment[i]]
        for key in ("bottom", "top", "diameter"):
            before = hole[key]
            if key == "diameter":
                after = _edit(before, bore[key], goal[key])
            else:
                after = [_edit(*args) for args in zip(before, bore[key], goal[key])]
            if before != after:
                changes.append(dict(hole=i+1, field=key, before=before, after=after))
                hole[key] = after
    if not changes:
        return None
    model, digest = review.split(fixed)
    corrected = angled775.candidate(model)
    if not review.projected_check(fixed, corrected)["verified"]:
        return None
    # Require a unique correspondence even within the view tolerance.
    projected = views775._project(review.projected_geometry(corrected), views)
    for side in ("front", "right"):
        observed = views[side].get("axes_mm", [])
        choices = {i: {j for j, p in enumerate(observed)
                       if views775._distance(axis, p) <= views775._TOL + views775._EPS}
                   for i, axis in enumerate(projected[side]["axes_mm"])}
        if _unique(choices) is None:
            return None
    return dict(candidate_document=fixed, candidate_digest=digest, changes=changes,
                requires_review=True, submitted=False, nx_executed=False,
                scope="projected_through_bores",
                evidence_scope="inclined_axes_three_views_vertical_circles_top_only")


def suggest(doc):
    """Return a separate proposal only for a unique, bounded, fully checked batch."""
    try:
        return _suggest(doc)
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, ArithmeticError, RecursionError):
        return None

def outline(doc):
    """Literal XY slips only. Require independent, connected segments and all projected views."""
    try:
        fixed = plan771.parse(plan771.canonical(doc))
        model, _ = review.split(fixed)
        spec = model["angled"]
        views = fixed["reference_views"]
        top = views["top"]
        if spec.get("edges") or spec.get("cuts") or not top.get("segments_mm"):
            return None
        candidate = angled775.candidate(model)
        raw = spec["vertices"]
        actual = candidate["submit_arguments"]["params"]
        actual = actual.get("steps",[actual])[0]["vertices"]
        goal = top["points_mm"]
        if len(goal) != len(raw) or len(top["segments_mm"]) != len(raw):
            return None
        matched = _unique({i:{j for j,b in enumerate(goal) if math.dist(a,b) <= _MAX_MM}
                           for i,a in enumerate(actual)})
        if matched is None:
            return None
        changes = []
        for i,j in sorted(matched.items()):
            if math.dist(actual[i],goal[j]) <= views775._TOL:
                continue
            after = [_edit(*args) for args in zip(raw[i], actual[i], goal[j])]
            changes.append(dict(vertex=i,field="xy",before=raw[i],after=after))
            raw[i] = after
        if not 1 <= len(changes) <= 8:
            return None
        model,digest = review.split(fixed)
        if not review.projected_check(fixed, angled775.candidate(model))["verified"]:
            return None
        return dict(candidate_document=fixed,candidate_digest=digest,changes=changes,
                    requires_review=True,submitted=False,nx_executed=False,
                    scope="projected_outline",evidence_scope="three_views_and_top_segments")
    except (ValueError, IndexError, TypeError, KeyError, ArithmeticError):
        return None
