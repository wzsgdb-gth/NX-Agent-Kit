# SPDX-License-Identifier: LicenseRef-NXAK-Personal-1.1
"""Compare a drawing's occupied pixels to complete orthographic lines.

The caller must supply a fresh server-side section_job receipt bound to the
drawing. No pixel extraction, depth comparison or inference between rays.
"""
import section_matrix776 as matrix
import section_probe776 as probe


def validate(spec):
    """Normalize one scan line of an independently registered orthographic view."""
    if (type(spec) is not dict or set(spec) != {"image_sha256", "frame", "occupied"}
            or not matrix._digest(spec["image_sha256"])):
        raise ValueError("expected drawing SHA-256, frame and occupied")
    frame = probe.validate(spec["frame"])
    if sum(x != 0 for x in spec["frame"]["axis"]) != 1:
        raise ValueError("projection requires rays parallel to X, Y or Z")
    expected = spec["occupied"]
    if (type(expected) is not list or len(expected) != len(frame["offsets"])
            or not all(type(x) is bool for x in expected)
            or not any(expected) or all(expected)):
        raise ValueError("expected one boolean per offset, including both occupied and empty")
    return dict(image_sha256=spec["image_sha256"], frame=frame, occupied=list(expected))


def compare(spec, receipt):
    """Recompute occupancy from measured intervals. Ambiguous rays are never empty."""
    target = validate(spec)
    task, artifact, plan = matrix._identity(receipt, target["image_sha256"])
    section = receipt["section"]
    frame = target["frame"]
    if not probe.verify_report(frame, section) or section["spec"]["axis"] != frame["axis"]:
        raise ValueError("invalid projection report or viewing axis")
    counts = dict(verified=0, mismatch=0, uncertain=0)
    rows = []
    for expected, hit in zip(target["occupied"], section["rows"]):
        actual = None if hit["uncertain"] else bool(hit["intervals"])
        if actual is None:
            status = "uncertain"
        else:
            status = "verified" if actual is expected else "mismatch"
        counts[status] += 1
        rows.append(dict(offset=hit["offset"], expected=expected, measured=actual,
                         status=status, reason=hit["reason"]))
    status = "mismatch" if counts["mismatch"] else "uncertain" if counts["uncertain"] else "verified"
    return dict(scope="sampled_projection_occupancy", task_id=task, artifact_sha256=artifact,
                image_sha256=target["image_sha256"], plan_digest=plan, frame=frame, units="mm",
                status=status, counts=counts, rows=rows, verified=status == "verified",
                uncertain=bool(counts["uncertain"]), whole_drawing_verified=False,
                submitted=False, auto_submit_allowed=False)
