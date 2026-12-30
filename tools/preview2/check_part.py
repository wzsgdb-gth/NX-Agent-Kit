"""03.7 Independently reopen a metric flange or shaft copy and compare its measured geometry."""
import argparse
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
import hole_check
import plan


def _reply(evaluated):
    return {"request_id": evaluated["request_id"], "status": "rejected",
            "retry_allowed": False, "error": evaluated["error"]}


def check(raw, root, source, *, front=None):
    evaluated = plan.evaluate(raw)
    if evaluated["status"] != "validated":
        return _reply(evaluated)
    try:
        shaft = evaluated["plan"].get("operation") == "shaft"
        measured = build.reopen(root, source, shaft=True) if shaft else build.reopen(root, source)
    except (ValueError, OSError):
        return {**_reply(evaluated), "error": "reopen_failed"}
    return _compare(evaluated, measured, front)


def compare(raw, measured, *, front=None):
    """Compare supplied measurements only. Never open a part or start NX."""
    return _compare(plan.evaluate(raw), measured, front)


def _compare(evaluated, measured, front):
    reply = _reply(evaluated)
    if evaluated["status"] != "validated":
        return reply
    normalized = evaluated["plan"]
    shaft = normalized.get("operation") == "shaft"
    params, expected = normalized["params"], normalized["expected"]
    if type(measured) is not dict or not build.matches(measured, expected, params, measured.get("volume_mm3")):
        return {**reply, "status": "mismatch", "error": "geometry_mismatch", "measured": measured}
    if shaft:
        import shaft_spec
        rows = shaft_spec.verify(measured["cylinders"], params)
        if front is not None:
            try:
                others = shaft_spec.verify(front["cylinders"], params)
                if (not build.close_number(front["volume_mm3"], measured["volume_mm3"], relative=1e-6)
                        or any(not build.close_number(a, b, absolute=.001)
                               for a, b in zip(front["bounds_mm"], measured["bounds"], strict=True))
                        or any(abs(a[i] - b[i]) > .001 for a, b in zip(rows, others, strict=True)
                               for i in range(5))):
                    raise ValueError("shaft measurements differ")
            except (KeyError, ValueError, TypeError, OverflowError):
                return {**reply, "status": "mismatch", "error": "front_mismatch"}
        return {**reply, "status": "verified", "compared_front": front is not None,
                "measured": measured, "segments": [
                    dict(start_mm=r[3], end_mm=r[4], diameter_mm=r[2]) for r in rows]}
    rows = hole_check.verify(measured["cylinders"], params)
    if front is not None:
        try:
            other = hole_check.verify(front["cylinders"], params)
            bounds = front["bounds_mm"]
            if (len(bounds) != 6
                    or not build.close_number(front["volume_mm3"], measured["volume_mm3"], relative=1e-6)
                    or not all(build.close_number(a, b, absolute=.001)
                               for a, b in zip(bounds, measured["bounds"]))
                    or any(math.dist(a[:2], b[:2]) > .001 or a[5] != b[5]
                           or any(abs(a[i] - b[i]) > .001 for i in (2, 3, 4))
                           or abs(2 * math.hypot(*a[:2]) - 2 * math.hypot(*b[:2])) > .001
                           for a, b in zip(rows, other, strict=True))):
                raise ValueError("different geometry")
        except (KeyError, ValueError, TypeError, OverflowError):
            return {**reply, "status": "mismatch", "error": "front_mismatch"}
    return {**reply, "status": "verified", "compared_front": front is not None,
            "measured": measured, "od_mm": rows[0][2], "bore_mm": rows[1][2],
            "holes": [{"center_mm": row[:2], "diameter_mm": row[2],
                       "pcd_mm": 2 * math.hypot(*row[:2])} for row in rows[2:]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("plan")
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--part", type=Path, required=True)
    args = parser.parse_args()
    try:
        result = check(plan.read_source(args.plan), args.root, args.part)
    except OSError:
        print("Cannot read input", file=sys.stderr)
        return 1
    print(json.dumps(result, allow_nan=False))
    return {"verified": 0, "rejected": 2, "mismatch": 3}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
