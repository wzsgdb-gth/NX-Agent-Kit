"""Create and audit a local NX 1872 evidence checklist. Never certifies hardware."""

import argparse
import json
import math
import os
import re
import sys
from datetime import date
from pathlib import Path

VERSION = "nx1872-v1"
STATES = ("untested", "blocked", "failed", "passed")
META = {
    "source": r"windows_nx1872_live",
    "date": r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
    "commit": r"[a-f0-9]{40}",
    "windows": r"Windows (?:10|11) [0-9]+(?:[.][0-9]+)*",
    "nx_build": r"1872(?:[.][0-9]+){1,5}",
    "external_python": r"3[.][0-9]+[.][0-9]+",
    "embedded_python": r"3[.][0-9]+[.][0-9]+",
    "client": r"[A-Za-z0-9\u4e00-\u9fff][A-Za-z0-9\u4e00-\u9fff ._()-]{0,59}",
}
CHECKS = {
    "A": "fresh_index sample_source_matches",
    "B": "installation_matches work_part_matches ui_counts_match session_cleaned reconnected",
    "C": "job_completed reopened_mm foreground_unchanged",
    "D": "reject_unchanged receipt_matches readback_matches shaft_along_x manual_undo_verified",
    "E": "central_bore uniform_spacing each_step_verified",
    "F": "both_jobs_completed both_reopened_mm shaft_along_x flange_along_z central_bore uniform_spacing",
    "G": "compiled denied_no_endpoint ui_responsive repeated_counts_match revoked_rejected expired_after_15min",
    "H": "read_only_no_writes changed_part_rejected expired_rejected reuse_rejected other_pid_rejected receipt_matches revoked_no_write stop_verified counts_match",
    "I": "serial_execution receipts_match parts_verified stopped_before_next",
    "J": "signature_obtained parameter_order_checked original_unchanged candidate_rollback_verified",
    "K": "installation_selected diagnostics_checked handshake_ok separate_profile original_unchanged preview_volumes_match no_launch_no_submit",
    "L": "serial_execution all_reopened_mm direction_checked hole_counts_checked",
}

# Integer targets are exact. A range specifies a measured count with a lower bound.
TARGETS = {
    "A": {"files": range(1, 10**9), "symbols": range(1, 10**9)},
    "B": {"bodies": range(10**9), "features": range(10**9)},
    "C": {
        "solids": 1,
        "length_mm": 40.0,
        "width_mm": 30.0,
        "height_mm": 20.0,
        "volume_mm3": 24000.0,
    },
    "D": {
        "added_on_reject": 0,
        "solids": 1,
        "length_mm": 30.0,
        "volume_mm3": 1720 * math.pi,
    },
    "E": {
        "solids": 1,
        "bolt_holes": 4,
        "outer_mm": 80.0,
        "bore_mm": 30.0,
        "thickness_mm": 10.0,
        "volume_mm3": 13110 * math.pi,
    },
    "F": {
        "shaft_solids": 1,
        "flange_solids": 1,
        "bolt_holes": 4,
        "shaft_mm3": 1720 * math.pi,
        "flange_mm3": 13110 * math.pi,
    },
    "G": {"successful_queries": range(2, 10**9)},
    "H": {"verified_steps": range(1, 13), "added_after_revoke": 0},
    "I": {"completed_jobs": 3, "jobs_started_after_stop": 0},
    "J": {},
    "K": {"preview_items": 4},
    "L": {
        "plate_solids": 1,
        "extrude_solids": 1,
        "revolve_solids": 1,
        "arc_solids": 1,
        "plate_mm3": 120000 - 1280 * math.pi,
        "extrude_mm3": (2400 - 25 * math.pi) * 15,
        "revolve_mm3": 9000 * math.pi,
        "arc_mm3": 2700 * math.pi,
    },
}


def metric_keys(case):
    fields = list(TARGETS[case])
    for unit in ("mm", "mm3"):
        if any(name.endswith("_" + unit) for name in TARGETS[case]):
            fields.append("resolution_" + unit)
    return fields


def template():
    return {
        "schema": VERSION,
        "environment": dict.fromkeys(META),
        "operator_confirmed_live": False,
        "cases": {
            case: {
                "status": "untested",
                "evidence_ids": [],
                "checks": dict.fromkeys(checks.split()),
                "measurements": dict.fromkeys(metric_keys(case)),
            }
            for case, checks in CHECKS.items()
        },
    }


def require_fields(value, expected):
    if not isinstance(value, dict) or value.keys() != expected.keys():
        raise ValueError("invalid report structure")


def finite(value):
    return type(value) in (int, float) and abs(value) < 1e18 and math.isfinite(value)


def measurement_errors(case, values):
    errors = []
    delta = {}
    for key, actual in values.items():
        target = TARGETS[case].get(key)
        if target is None:
            ok = finite(actual) and actual > 0
        elif isinstance(target, range):
            ok = type(actual) is int and actual in target
        elif type(target) is int:
            ok = type(actual) is int and actual == target
        else:
            unit = key.rsplit("_", 1)[1]
            resolution = values["resolution_" + unit]
            ok = finite(actual) and actual > 0 and finite(resolution) and resolution > 0
            if ok:
                difference = actual - target
                delta[key] = round(difference, 8)
                tolerance = target * 0.001 if unit == "mm3" else min(resolution, 0.1)
                ok = (
                    resolution <= target * 0.001 if unit == "mm3" else resolution <= 0.1
                )
                ok = ok and abs(difference) <= tolerance + 1e-10
        if not ok:
            errors.append("measurements." + key)
    return errors, delta


def validate(data):
    model = template()
    require_fields(data, model)
    if data["schema"] != VERSION:
        raise ValueError("invalid schema")
    env = data["environment"]
    require_fields(env, META)
    gaps = [
        k
        for k, pattern in META.items()
        if not isinstance(env[k], str) or not re.fullmatch(pattern, env[k])
    ]
    if "date" not in gaps:
        try:
            date.fromisoformat(env["date"])
        except ValueError:
            gaps.append("date")
    if data["operator_confirmed_live"] is not True:
        gaps.append("operator_confirmed_live")
    if any(
        os.environ.get(name, "").lower() in ("true", "yes", "1")
        for name in ("CI", "GITHUB_ACTIONS")
    ):
        gaps.append("offline_ci")
    cases = data["cases"]
    require_fields(cases, CHECKS)
    issues = {}
    deviations = {}
    states = {state: [] for state in STATES}
    for case, expected in model["cases"].items():
        item = cases[case]
        require_fields(item, expected)
        for field in ("checks", "measurements"):
            require_fields(item[field], expected[field])
        status = item["status"]
        if status not in STATES:
            raise ValueError("invalid status")
        states[status].append(case)
        ids = item["evidence_ids"]
        if (
            not isinstance(ids, list)
            or len(ids) > 16
            or any(
                not isinstance(i, str)
                or not re.fullmatch(r"EV-[A-Z0-9]{1,12}(?:-[A-Z0-9]{1,12})?", i)
                for i in ids
            )
            or len(set(ids)) != len(ids)
        ):
            raise ValueError("use short redacted evidence ids")
        if any(v is not None and type(v) is not bool for v in item["checks"].values()):
            raise ValueError("checks must be boolean or null")
        if any(v is not None and not finite(v) for v in item["measurements"].values()):
            raise ValueError("measurements must be finite numbers or null")
        errors = []
        if status != "passed":
            errors.append(status)
        if status != "untested" and not ids:
            errors.append("evidence_ids")
        if status == "passed":
            errors.extend(
                "checks." + k for k, v in item["checks"].items() if v is not True
            )
        if status != "untested":
            metrics, delta = measurement_errors(case, item["measurements"])
            if status == "passed":
                errors.extend(metrics)
            if delta:
                deviations[case] = delta
        if errors:
            issues[case] = errors
    return {
        "status": "incomplete" if gaps or issues else "ready_for_review",
        "hardware_verified": False,
        "environment_issues": gaps,
        "reported_states": states,
        "case_issues": issues,
        "deviation_actual_minus_expected": deviations,
    }


def unique(pairs):
    result = {}
    for k, v in pairs:
        if k in result:
            raise ValueError("duplicate key")
        result[k] = v
    return result


def check_file(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected local file")
    with path.open("rb") as stream:
        raw = stream.read(65537)
    if len(raw) > 65536:
        raise ValueError("report too large")
    return validate(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique))


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--init", type=Path)
    action.add_argument("--check", type=Path)
    args = parser.parse_args()
    try:
        if args.init:
            with args.init.open("x", encoding="utf8") as f:
                json.dump(template(), f, indent=2)
                f.write("\n")
            result = {
                "status": "created",
                "untested": len(CHECKS),
                "hardware_verified": False,
            }
        else:
            result = check_file(args.check)
    except (ValueError, TypeError, RecursionError, OSError, OverflowError):
        print(
            json.dumps(
                {
                    "status": "invalid",
                    "hardware_verified": False,
                    "error": "Check file access, schema, duplicate fields and evidence IDs. Existing files are never overwritten.",
                }
            )
        )
        return 2
    print(json.dumps(result, indent=2))
    return 1 if result["status"] == "incomplete" else 0


if __name__ == "__main__":
    sys.exit(main())
