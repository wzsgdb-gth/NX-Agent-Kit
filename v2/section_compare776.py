# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compare independent drawing constraints with a read-only UF section report.

The caller binds image_sha256 to the original image and the UF receipt to the
reopened artifact. This function cannot authenticate either, interpret pixels
or verify anything between sampled lines. All distances are millimetres.
"""
import math
import re
from decimal import Decimal

import section_probe776 as probe


def _number(x):
    return type(x) in (int, float) and -4e6 <= x <= 4e6


def validate_expected(spec, expected):
    """Require one drawing row per sampled line, in the same coordinate frame."""
    if (type(expected) is not dict or set(expected) != {"image_sha256", "spec", "tolerance_mm", "rows"}
            or type(expected["image_sha256"]) is not str
            or expected["image_sha256"] in ("0"*64, "f"*64)
            or not re.fullmatch("[0-9a-f]{64}", expected["image_sha256"])):
        raise ValueError("expected section frame, drawing SHA-256, tolerance and rows")
    frame = probe.validate(spec)
    drawing = probe.validate(expected["spec"])
    if (frame["origin"] != drawing["origin"] or frame["offsets"] != drawing["offsets"]
            or any(abs(a-b) > 1e-12 for k in ("axis", "up") for a, b in zip(frame[k], drawing[k]))):
        raise ValueError("drawing and measured section frames differ")
    tol = expected["tolerance_mm"]
    if not _number(tol) or not 0 < tol <= 1:
        raise ValueError("expected drawing tolerance in (0,1] mm")
    rows = expected["rows"]
    if type(rows) is not list or len(rows) != len(frame["offsets"]):
        raise ValueError("expected exactly one drawing row per sampled line")
    count = 0
    for offset, row in zip(frame["offsets"], rows):
        required = {"offset", "intervals", "evidence_id", "estimated"}
        if (type(row) is not dict or set(row)-{"tolerance_mm"} != required
                or not _number(row["offset"]) or offset != row["offset"]
                or type(row["estimated"]) is not bool or type(row["evidence_id"]) is not str
                or not re.fullmatch(r"[\w][\w.:-]{0,63}", row["evidence_id"])
                or type(row["intervals"]) is not list or len(row["intervals"]) > 32):
            raise ValueError("invalid drawing row or evidence ID")
        local = row.get("tolerance_mm", tol)
        if not _number(local) or not 0 < local <= tol:
            raise ValueError("row tolerance must not exceed drawing tolerance")
        count += len(row["intervals"])
        if count > 512:
            raise ValueError("too many drawing intervals")
        end = -math.inf
        for span in row["intervals"]:
            if (type(span) is not list or len(span) != 2 or not all(map(_number, span))
                    or not end < span[0] < span[1]):
                raise ValueError("expected disjoint ordered positive-length material intervals")
            end = span[1]
    return True


def _difference(left, right):
    """Exact signed-coordinate set difference of ordered spans, before tolerance."""
    result = []
    for a, b in left:
        for c, d in right:
            if c >= b:
                break
            if d <= a:
                continue
            if c > a:
                result.append([a, c])
            a = max(a, d)
            if a >= b:
                break
        if a < b:
            result.append([a, b])
    return result


def _compare_row(target, measured, tol):
    row = dict(offset=target["offset"], evidence_id=target["evidence_id"],
               estimated=target["estimated"], tolerance_mm=tol, probe_error_mm=measured["error_mm"])
    if measured["uncertain"]:
        # In particular, a tangent with [] does not mean the line is empty.
        row.update(status="uncertain", reason=measured["reason"], verified=False,
                   missing_intervals=None, extra_intervals=None, missing_mm=None, extra_mm=None,
                   boundary_errors_mm=None, max_boundary_error_mm=None)
        return row

    nominal, actual = target["intervals"], measured["intervals"]
    missing = _difference(nominal, actual)
    extra = _difference(actual, nominal)
    row.update(missing_intervals=missing, extra_intervals=extra,
               missing_mm=math.fsum(b-a for a, b in missing),
               extra_mm=math.fsum(b-a for a, b in extra))
    errors = worst = None
    if len(nominal) == len(actual):
        # Preserve decimal drawing endpoints exactly at inclusive tolerance limits.
        errors = [[float(Decimal(str(a))-Decimal(str(c))) for a, c in zip(pair, target_pair)]
                  for pair, target_pair in zip(actual, nominal)]
        worst = max((abs(x) for pair in errors for x in pair), default=0.)
    if target["estimated"]:
        status, reason = "uncertain", "estimated"
    elif errors is None:
        status, reason = "mismatch", "interval_count"
    elif Decimal(str(worst)) > Decimal(str(tol))+Decimal(str(measured["error_mm"])):
        status, reason = "mismatch", "boundary_error"
    elif Decimal(str(worst))+Decimal(str(measured["error_mm"])) > Decimal(str(tol)):
        status, reason = "uncertain", "probe_error_at_limit"
    else:
        status, reason = "verified", ""
    row.update(status=status, reason=reason, verified=status == "verified",
               boundary_errors_mm=errors, max_boundary_error_mm=worst)
    return row


def compare(spec, result, expected):
    """Return sampled-line agreement only, never whole-drawing acceptance.

    Missing/extra material spans are raw differences even inside tolerance.
    Boundary deltas are actual minus nominal left and right ends. They are
    undefined if a row has changed topology or has ambiguous ray evidence.
    """
    validate_expected(spec, expected)
    probe.verify_report(spec, result)
    tol = expected["tolerance_mm"]
    rows = [_compare_row(target, measured, target.get("tolerance_mm", tol))
            for target, measured in zip(expected["rows"], result["rows"])]
    counts = {s: sum(row["status"] == s for row in rows)
              for s in ("verified", "uncertain", "mismatch")}
    # Matching empty lines alone do not establish that the section hit the part.
    material = any(not row["uncertain"] and row["intervals"] for row in result["rows"])
    uncertain = bool(counts["uncertain"]) or (not material and not counts["mismatch"])
    status = "mismatch" if counts["mismatch"] else "uncertain" if uncertain else "verified"
    return dict(scope="sampled_material_intervals", units="mm", image_sha256=expected["image_sha256"],
                spec=probe.validate(spec), tolerance_mm=tol, rows=rows, counts=counts,
                verified=status == "verified", uncertain=uncertain, status=status,
                any_material_evidence=material,
                max_boundary_error_mm=max((row["max_boundary_error_mm"] for row in rows
                                           if row["max_boundary_error_mm"] is not None), default=None))
