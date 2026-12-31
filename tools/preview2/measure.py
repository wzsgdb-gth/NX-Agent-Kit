"""NXAK 03. Explicit foreground or isolated background single-part measurement."""
import argparse
import json
import math
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import bridge_probe as probe


def normalize(data):
    if not isinstance(data, dict) or set(data) != {"units", "solid_count", "bounds"}:
        raise ValueError("invalid_measurement")
    unit, count, bounds = data["units"], data["solid_count"], data["bounds"]
    if unit not in ("mm", "in") or type(count) is not int or not 0 <= count <= 10000:
        raise ValueError("invalid_measurement")
    base = {"units": unit, "solid_count": count, "axes": "absolute_xyz",
            "method": "UF.AskBoundingBox", "scope": "solid_bodies"}
    if count == 0 and bounds is None:
        return {**base, "bounds_mm": None, "size_mm": None}
    if (not count or not isinstance(bounds, list) or len(bounds) != 6
            or any(type(n) not in (float, int) or not -1e100 < n < 1e100 for n in bounds)):
        raise ValueError("invalid_bounds")
    scale = 25.4 if unit == "in" else 1.0
    mm = [v * scale for v in bounds]
    sizes = [mm[i + 3] - mm[i] for i in range(3)]
    if not all(v > 0 and math.isfinite(v) for v in sizes):
        raise ValueError("invalid_bounds")
    return {**base, "bounds_mm": mm, "size_mm": sizes}


def foreground(root, pid):
    reply = probe.status(root, pid, detail=True, measure=True)
    if (reply.get("connected") is not True or reply.get("work_part") is not True
            or reply.get("next_action") != "read_only_ready"
            or reply.get("bodies_api") != "verified" or reply.get("units_api") != "verified"):
        raise ValueError("check_front_session")
    if not isinstance(reply.get("measurement"), dict):
        raise ValueError("measurement_unavailable")
    result = normalize(reply["measurement"])
    total = reply.get("body_count")
    if (reply.get("units") != result["units"] or type(total) is not int
            or not result["solid_count"] <= total <= 10000):
        raise ValueError("inconsistent_part")
    return result


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--json", action="store_true")
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("foreground").add_argument("--root", type=Path)
    bg = sub.add_parser("background")
    bg.add_argument("--root", type=Path, required=True)
    bg.add_argument("--part", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.root and (not args.root.is_absolute() or args.root.resolve() != args.root):
            raise ValueError("check_explicit_root")
        row, pid, conflict = probe.detect(args.root, separate=args.mode == "background")
        if not row or (args.root and args.root != Path(row["root"])):
            raise ValueError("select_installation")
        if args.mode == "foreground":
            if conflict or not pid:
                raise ValueError("check_front_session")
            result = foreground(Path(row["root"]), pid)
        else:
            import measure_background
            result = normalize(measure_background.measure(args.root, args.part))
        report = {"schema": 1, "mode": args.mode, "version": row["product_version"],
                  "write_allowed": False, **result}
    except (ValueError, TypeError, KeyError, AttributeError, EOFError, OSError,
            RuntimeError, ArithmeticError, subprocess.SubprocessError) as exc:
        public = {"check_explicit_root", "select_installation", "check_front_session",
                  "measurement_unavailable", "measurement_timeout_no_retry", "measurement_runner_failed_no_retry",
                  "measurement_unverified_check_input_and_runner", "inconsistent_part", "invalid_bounds", "invalid_measurement"}
        reason = str(exc) if str(exc) in public else "check_measurement_environment"
        print(json.dumps(dict(error=reason, mode=args.mode, retry_allowed=False)))
        return 2
    if args.json:
        print(json.dumps(report, allow_nan=False))
    else:
        print("NXAK 03 | NX", report["version"], "前台" if args.mode == "foreground" else "后台副本")
        print("原始单位", result["units"], " 实体数", result["solid_count"])
        if result["size_mm"] is not None:
            print("绝对坐标包围盒 X × Y × Z (mm)", " × ".join(f"{v:.6g}" for v in result["size_mm"]))
        else:
            print("无实体，未计算包围盒。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
