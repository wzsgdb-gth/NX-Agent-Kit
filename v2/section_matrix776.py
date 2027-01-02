# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Read-only cross-section diagnosis. No action is submitted or authorized.

The server must obtain fresh section_job receipts itself. Matching identity
fields detect mixed receipts, not fabricated ones. Ignore cached comparisons.
Hypotheses are local to each sampling frame and never change acceptance.
"""
import json
import math
import re

import section_compare776 as comparison
import section_probe776 as probe


def _digest(value):
    return (type(value) is str and re.fullmatch("[0-9a-f]{64}", value)
            and value not in ("0"*64, "f"*64))


def _lines(frame):
    # Unoriented world-space lines, invariant to offset order, axis sign,
    # and moving the origin along a ray. Rounding only rejects near duplicates.
    axis = frame["axis"]
    sign = 1 if max(axis, key=abs) > 0 else -1
    direction = tuple(round(sign*x, 10) for x in axis)
    for offset in frame["offsets"]:
        point = [o+offset*u for o, u in zip(frame["origin"], frame["up"])]
        t = math.fsum(a*b for a, b in zip(point, axis))
        yield direction + tuple(round(x-t*y, 7) for x, y in zip(point, axis))


def validate_expectations(expectations):
    """Validate all independent drawing rows before requesting NX reads."""
    if type(expectations) is not list or not 2 <= len(expectations) <= 8:
        raise ValueError("expected 2..8 drawing sections")
    images, groups = set(), set()
    total_rows = 0
    for target in expectations:
        if type(target) is not dict or "spec" not in target:
            raise ValueError("missing section frame")
        comparison.validate_expected(target["spec"], target)
        total_rows += len(target["rows"])
        if total_rows > 64:
            raise ValueError("expected at most 64 total section rows")
        images.add(target["image_sha256"])
        key = frozenset(_lines(probe.validate(target["spec"])))
        if key in groups:
            raise ValueError("duplicate sampled section")
        groups.add(key)
    if len(images) != 1:
        raise ValueError("mixed source drawings")
    return True


def _identity(receipt, image):
    if type(receipt) is not dict:
        raise ValueError("missing section receipt")
    binding = receipt.get("drawing_binding")
    task = receipt.get("task_id")
    digest = receipt.get("artifact_sha256")
    if (type(task) is not str or not re.fullmatch("[0-9a-f]{32}", task)
            or not _digest(digest) or receipt.get("artifact_integrity") != "matched"
            or receipt.get("scope") != "sampled_material_intervals"
            or type(binding) is not dict or binding.get("image_sha256") != image
            or not _digest(binding.get("plan_digest")) or "section" not in receipt):
        raise ValueError("expected bound task, drawing, plan and intact artifact")
    return task, digest, binding["plan_digest"]


def _alignment(report, target, measured):
    """Test restricted frame mistakes, never infer a full 3D transformation."""
    if report["status"] != "mismatch" or report["uncertain"]:
        return []
    low, high = -math.inf, math.inf
    mirror = True
    for row, ref, hit in zip(report["rows"], target["rows"], measured["rows"]):
        if row["boundary_errors_mm"] is None:
            return []
        budget = row["tolerance_mm"] - row["probe_error_mm"]
        if budget < 0:
            return []
        for left, right in row["boundary_errors_mm"]:
            low = max(low, left-budget, right-budget)
            high = min(high, left+budget, right+budget)
        for (a, b), (c, d) in zip(hit["intervals"], reversed(ref["intervals"])):
            mirror &= max(abs(a+d), abs(b+c)) <= budget
    candidates = []
    if low <= high and (low > 0 or high < 0):
        candidates.append(dict(kind="possible_axis_translation", measured_minus_nominal_mm=(low+high)/2,
                               feasible_range_mm=[low, high]))
    if mirror:
        candidates.append(dict(kind="possible_axis_reflection", about_t_mm=0.))
    return candidates


def _issue(row):
    item = {k: row[k] for k in ("offset", "evidence_id", "reason", "estimated",
                                "missing_mm", "extra_mm", "max_boundary_error_mm")}
    if row["status"] == "uncertain":
        item["review"] = "confirm_drawing_dimension" if row["estimated"] else "repeat_independent_measurement"
        return item
    item["review"] = "check_interval_count_and_feature" if row["boundary_errors_mm"] is None else "check_datum_and_size"
    for side in ("missing", "extra"):
        spans = row[side+"_intervals"]
        item[side+"_count"] = len(spans)
        item[side+"_largest_mm"] = max(spans, key=lambda x: x[1]-x[0], default=None)
    if row["boundary_errors_mm"]:
        errors = row["boundary_errors_mm"]
        widths = [b-a for a, b in errors]
        gaps = [b[0]-a[1] for a, b in zip(errors, errors[1:])]
        item.update(worst_width_delta_mm=max(widths, key=abs),
                    worst_gap_delta_mm=max(gaps, key=abs, default=None))
    return item


def summarize(observations, expectations):
    """Recompute each section and diagnose sampled evidence, never the entire drawing.

    Signed width and gap deltas are measured minus nominal. Reported missing
    and extra spans are raw line differences, not area or volume estimates.
    """
    validate_expectations(expectations)
    if type(observations) is not list or len(observations) != len(expectations):
        raise ValueError("one fresh receipt required per section")
    image = expectations[0]["image_sha256"]
    keys = {_identity(o, image) for o in observations}
    if len(keys) != 1:
        raise ValueError("mixed task, model or plan")
    task, artifact, plan = keys.pop()
    sections = []
    for index, (obs, target) in enumerate(zip(observations, expectations)):
        measured = obs["section"]
        report = comparison.compare(target["spec"], measured, target)
        issues = [_issue(row) for row in report["rows"] if not row["verified"]]
        # At most 24 detailed issues per matrix. Retain counts even when clipped.
        sections.append(dict(index=index, spec=report["spec"], status=report["status"],
                             uncertain=report["uncertain"], counts=report["counts"],
                             any_material_evidence=report["any_material_evidence"],
                             max_boundary_error_mm=report["max_boundary_error_mm"],
                             hypotheses=_alignment(report, target, measured), issues=issues[:3],
                             omitted_issues=max(0, len(issues)-3),
                             review_sampling_location=not report["any_material_evidence"]))
    counts = {s: sum(section["status"] == s for section in sections)
              for s in ("verified", "uncertain", "mismatch")}
    status = "mismatch" if counts["mismatch"] else "uncertain" if counts["uncertain"] else "verified"
    summary = dict(task_id=task, artifact_sha256=artifact, image_sha256=image, plan_digest=plan,
                   scope="sampled_section_matrix", units="mm", status=status,
                   verified=status == "verified", whole_drawing_verified=False,
                   uncertain=any(section["uncertain"] for section in sections),
                   counts=counts, sections=sections, manual_review_required=status != "verified",
                   auto_submit_allowed=False, submitted=False)
    # Bound even ASCII-escaped supplementary characters in measurement IDs.
    # Never drop a section, change the verdict or omit clipping counts.
    while len(json.dumps(summary, ensure_ascii=True, allow_nan=False)) > 49152:
        largest = max(sections, key=lambda s: len(s["issues"]))
        if not largest["issues"]:
            raise ValueError("oversize section summary")
        largest["issues"].pop()
        largest["omitted_issues"] += 1
    return summary
