# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Validate one private drawing Journal receipt, never authorizing another run."""
import json
import math
import os
from pathlib import Path
import re
import stat
import time


_FAILURES = ("failed", "rolled_back", "rollback_uncertain")
_INITIAL = ("awaiting_nx_confirmation", "cancelled", "expired", "plan_changed")
_RETRY = {"extend_through": ("boolean", "flush_boolean_cut"),
          "reverse_profile": ("create", "section_construction")}
_NO_RETRY = ("unclassified", "boolean_not_subtractive", "unknown_stock_extent",
             "through_cut_unproven", "already_clear", "overtravel_out_of_bounds",
             "section_not_profile", "non_nx_error", "unrecognized_nx_error")


def _require(condition):
    if not condition:
        raise ValueError("invalid drawing receipt")


def _integer(value, low, high):
    return type(value) is int and low <= value <= high


def _number(value):
    return type(value) in (int, float) and math.isfinite(value)


def _error(value):
    return isinstance(value, str) and re.fullmatch("[A-Za-z][A-Za-z0-9_]{0,63}", value)


def _unique(pairs):
    result = dict(pairs)
    _require(len(result) == len(pairs))
    return result


def _load(path, task_id):
    path = Path(path)
    _require(path.is_absolute() and path.name == "drawing771-" + task_id + ".json"
             and path.resolve(strict=True) == path)
    for parent in path.parents:
        _require(not getattr(parent.lstat(), "st_file_attributes", 0) & 0x400)
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 65536
             and not getattr(info, "st_file_attributes", 0) & 0x400)
    with path.open("rb") as stream:
        _require(os.path.samestat(info, os.fstat(stream.fileno())))
        raw = stream.read(info.st_size + 1)
        after = path.lstat()
        _require(len(raw) == info.st_size == after.st_size and after.st_nlink == 1
                 and os.path.samestat(info, after) and info.st_mtime_ns == after.st_mtime_ns)
    return json.loads(raw.decode("ascii"), object_pairs_hook=_unique)


def _repairs(events, operations, state):
    _require(type(events) is list and len(events) <= 4)
    last = 0
    for pos, event in enumerate(events, 1):
        _require(type(event) is dict)
        fields = {"index", "phase", "error", "reason", "strategy", "outcome"}
        phase, outcome, strategy = event["phase"], event["outcome"], event["strategy"]
        _require(_integer(event["index"], last + 1, operations)
                 and phase in ("create", "boolean", "verify") and _error(event["error"]))
        last = event["index"]
        if strategy == "none":
            _require(event["reason"] in _NO_RETRY and outcome in ("no_retry", "rollback_uncertain"))
        else:
            _require(_RETRY[strategy] == (phase, event["reason"]) and event["error"] == "NXException")
            if outcome in ("retry_failed", "rollback_uncertain"):
                fields.update(("retry_error", "retry_phase"))
                _require(_error(event["retry_error"]) and event["retry_phase"] in ("create", "boolean", "verify"))
            else:
                _require(outcome in ("budget_exhausted", "recovered"))
            _require((pos == 4) == (outcome == "budget_exhausted"))
        if outcome != "recovered":
            _require(pos == len(events) and state in _FAILURES)
        if outcome == "rollback_uncertain":
            _require(state == outcome)
        _require(event.keys() == fields)


def _cut_coverage(data):
    missing = data["unchecked_cuts"]
    _require(type(missing) is list and len(missing) + data["hole_count"] < data["operations"]
             and all(_integer(i, 2, data["operations"]) for i in missing)
             and missing == sorted(set(missing)))
    if data["state"] != "completed":
        return
    rows = data["hole_readings"]
    _require(type(rows) is list and len(rows) == data["measured_holes"])
    seen = set(missing)
    for row in rows:
        _require(type(row) is dict
                 and row.keys() == {"index", "axis", "center", "diameter", "surfaces", "spans"}
                 and _integer(row["index"], 2, data["operations"]) and row["index"] not in seen
                 and row["axis"] in ("X", "Y", "Z")
                 and _integer(row["surfaces"], 1, 2**31-1)
                 and type(row["center"]) is list and len(row["center"]) == 2
                 and all(_number(n) for n in row["center"])
                 and _number(row["diameter"]) and row["diameter"] > 0)
        spans = row["spans"]
        _require(type(spans) is list and len(spans) == row["surfaces"])
        k = "XYZ".index(row["axis"])
        bounds = data["bounds_mm"]
        previous = None
        for span in spans:
            _require(type(span) is list and len(span) == 2 and all(map(_number, span))
                     and bounds[k]-.01 <= span[0] < span[1] <= bounds[k+3]+.01
                     and (previous is None or previous < span[0]))
            previous = span[1]
        for axis, coord in zip((i for i in range(3) if i != k), row["center"]):
            radius = row["diameter"] / 2
            _require(bounds[axis]-.01 <= coord-radius and coord+radius <= bounds[axis+3]+.01)
        seen.add(row["index"])


def _completed(data):
    bounds, volume = data["bounds_mm"], data["volume_mm3"]
    _require(data["stages"] == data["stage_count"]
             and _integer(data["completed_operations"], data["operations"], data["operations"])
             and _integer(data["measured_holes"], data["hole_count"], data["hole_count"])
             and _integer(data["solid_count"], 1, 1) and _integer(data["feature_count"], 1, 2**31-1)
             and _number(volume) and volume > 0 and type(bounds) is list and len(bounds) == 6
             and all(_number(n) for n in bounds))
    spans = [bounds[i+3] - bounds[i] for i in range(3)]
    box = spans[0] * spans[1] * spans[2]
    _require(all(n > 0 for n in spans) and _number(box) and box > 0
             and (volume <= box or math.isclose(volume, box, rel_tol=1e-6)))


def _checked(data, task_id, binding):
    _require(type(data) is dict and data.pop("binding") == binding and data["task_id"] == task_id)
    return _validate(data)


def _validate(data):
    _require(re.fullmatch("[0-9a-f]{32}", data["task_id"]))
    fields = {"task_id", "pid", "stages", "repairs", "state", "updated", "digest", "operations",
              "image_sha256", "volume_checked", "chain_count", "hole_count", "stage_count",
              "retry_allowed", "saved", "unchecked_cuts"}
    state, ops, stages = data["state"], data["operations"], data["stages"]
    _require(state in _INITIAL + _FAILURES + ("running", "completed")
             and data["retry_allowed"] is False and data["saved"] is False
             and _integer(data["pid"], 1, 2**32-1)
             and _integer(ops, 1, 200) and _integer(data["stage_count"], 1, min(40, ops))
             and _integer(stages, 0, data["stage_count"]) and _integer(data["chain_count"], 0, 64)
             and _integer(data["hole_count"], 0, ops-1) and type(data["volume_checked"]) is bool
             and re.fullmatch("[0-9a-f]{64}", data["digest"])
             and (data["image_sha256"] == "" or re.fullmatch("[0-9a-f]{64}", data["image_sha256"]))
             and _number(data["updated"]) and data["updated"] > 0)
    age = time.time() - data["updated"]
    _require(age >= -5 and (state not in ("awaiting_nx_confirmation", "running") or age < 300))
    _repairs(data["repairs"], ops, state)
    if state in _INITIAL or state == "failed":
        _require(not stages and not data["repairs"])
    if stages:
        fields.add("stage")
        name = data["stage"]
        _require(type(name) is str and name.strip() and name.isprintable() and len(name) <= 64)
    if state == "completed":
        fields.update(("completed_operations", "hole_readings", "measured_holes", "solid_count", "volume_mm3",
                       "bounds_mm", "feature_count"))
        _completed(data)
    elif state in _FAILURES:
        fields.update(("error", "step_index"))
        _require(_error(data["error"]) and (data["step_index"] is None
                                          or _integer(data["step_index"], 1, ops)))
    _require(data.keys() == fields)
    _cut_coverage(data)
    return data


def _review_walls(data, document, steps):
    from drawing_verify775 import verify_wall_spans

    declared = [i for group in document.get("hole_groups", []) for i in group["indices"]]
    _require([row["index"] for row in data["hole_readings"]] == declared)
    faces, owners = [], []
    for row in data["hole_readings"]:
        index = row["index"]
        op = steps[index-1]
        x, y = row["center"]
        _require(row["axis"] == op[3] and math.hypot(x-op[6], y-op[7]) <= .001
                 and abs(row["diameter"]-2*op[8]) <= .001)
        for start, end in row["spans"]:
            faces.append(dict(axis=row["axis"], start=start, end=end,
                              center=row["center"], diameter=row["diameter"]))
            owners.append(index)
    report = verify_wall_spans(document, steps, faces)
    # Only declared wall rows are stored. Every one must be accounted for, even
    # in a partial plan with other cuts explicitly left unmeasured.
    missing = data["unchecked_cuts"]
    allowed = [dict(code="missing_hole_dimensions", indices=missing)] if missing else []
    _require(report["issues"] == allowed and report["expected_walls"] == len(faces)
             and len(report["matches"]) == len(faces)
             and all(owners[m["row"]] == m["index"] for m in report["matches"]))


def verify_review(data, document, pid):
    """Compare a read() result with the caller's original review, without NX.

    True means consistency, not completion. read() must first bind the expected
    task and implementation. Undeclared cuts and absent volume targets remain
    unverified. The caller must never derive the plan or PID from the receipt.
    """
    import drawing771
    import plan771

    try:
        _require(type(data) is dict and type(document) is dict and _integer(pid, 1, 2**32-1))
        _validate(data)
        _require(data["pid"] == pid)
        steps, summary = plan771.compile_plan(document)
        import repair771
        for event in data["repairs"]:
            if event["strategy"] == "none":
                continue
            i = event["index"]
            op = steps[i - 1]
            retry = (repair771._through(steps, i, op) if event["strategy"] == "extend_through"
                     else repair771._reversed(op))
            _require(retry["strategy"] == event["strategy"] and retry["candidate"] != op)
        for key in ("digest", "operations", "image_sha256", "volume_checked",
                    "chain_count", "hole_count", "unchecked_cuts"):
            _require(data[key] == summary[key])
        _require(data["stage_count"] == len(summary["stages"]))
        if data["stages"]:
            _require(data["stage"] == summary["stages"][data["stages"]-1])
        if data["state"] == "completed":
            drawing771.check_target(document["target"], data)
            _review_walls(data, document, steps)
        return True
    except (ValueError, TypeError, LookupError, ArithmeticError, RuntimeError, AttributeError):
        raise ValueError("drawing receipt does not match the review") from None


def read(path, task_id, binding):
    """Return only structurally consistent evidence. This does not authenticate the file owner."""
    try:
        _require(re.fullmatch("[0-9a-f]{32}", task_id) and re.fullmatch("drawing771-[0-9a-f]{64}", binding))
        return _checked(_load(path, task_id), task_id, binding)
    except (OSError, ValueError, TypeError, KeyError, RuntimeError, OverflowError):
        return dict(state="unknown", task_id=task_id, retry_allowed=False)
