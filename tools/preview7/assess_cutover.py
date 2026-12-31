"""Summarize the existing 07.59.1 trial evidence. Never authorize a client switch.

Only this specific local baseline is supported. A valid summary is still blocked
pending separate live evidence. No NX, plugin, bridge or client code is loaded.
"""
import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import stat


ZIP = "NXAK-07.59.1-V2.zip"
DIGEST = "e562c291cb4cc01e2ef7ece44200060e7cd504ea9a7a4a0bd5ca258ede6d9b56"
BUILDS = {"NX1872": "1872.1500", "Designcenter2612": "2612.1700"}
SKIPS = ["test_bundled_catalog", "test_manager_with_local_stub", "test_symbolic_link_note"]
STEPS = "new box save close open export_step save_close open close".split()
REQUESTS = ["foreground_read_release", "foreground_preview_undo_release",
            "actual_client_load_tasks_rollback", "review_required_external_extensions"]


def require(value):
    if not value:
        raise ValueError("unconfirmed evidence")


def check_fields(row, **expected):
    require(type(row) is dict)
    for key, value in expected.items():
        require(type(row.get(key)) is type(value) and row[key] == value)


def local(path):
    # Reject redirected evidence, including junctions and reparse points.
    require(path.is_absolute() and not path.drive.startswith("\\") and ".." not in path.parts)
    for component in (*reversed(path.parents), path):
        info = component.lstat()
        require(not stat.S_ISLNK(info.st_mode) and
                not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return info


def read(path, maximum=1024**2):
    info = local(path)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= maximum)
    with path.open("rb") as stream:
        require(os.path.samestat(info, os.fstat(stream.fileno())))
        data = stream.read(maximum + 1)
    after = local(path)
    require(os.path.samestat(info, after) and info.st_mtime_ns == after.st_mtime_ns
            and len(data) == after.st_size == info.st_size)
    return data


def unique(pairs):
    row = dict(pairs)
    require(len(pairs) == len(row))
    return row


def number(value):
    n = float(value)
    require(math.isfinite(n))
    return n


def decode(data):
    row = json.loads(data.decode("utf-8-sig"), object_pairs_hook=unique,
                     parse_constant=number, parse_float=number)
    require(type(row) is dict)
    return row


def package(folder):
    require(hashlib.sha256(read(folder / ZIP, 8 * 1024**2)).hexdigest() == DIGEST)
    require(read(folder / (ZIP + ".sha256")).decode("ascii").split() == [DIGEST, ZIP])
    return DIGEST


def offline(folder):
    report = decode(read(folder / "offline.json"))
    check_fields(report, schema=1, package_sha256=DIGEST, offline_passed=True, production_ready=False,
                 v1_cutover=False, nx_actions_executed=False)
    check_fields(report["suite"], total=1506, skipped=3, skipped_tests=SKIPS)
    gate = decode(read(folder / "gate.log"))
    check_fields(gate, offline_passed=True, sha256=DIGEST, suite=report["suite"])
    for name, count in (("core", 325), ("plugins", 82)):
        sub = report["standalone_" + name]
        check_fields(sub, edition=name, offline_passed=True, production_ready=False, v1_cutover=False)
        check_fields(sub["suite"], total=count, skipped=0, status="passed")
    check_fields(report["standalone_plugins"]["suite"], default_denied=True, hot_switch=True,
                 digest_pinning=True, worker_start_gate=True, windows_job_verified=True)
    return dict(total=1506, passed=1503, skipped=SKIPS, standalone_core=325, standalone_plugins=82)


def setup(folder):
    install = read(folder / "install.log").splitlines()
    require(b"No broken requirements found." in install and
            b"WorkBuddy Windows modules verified. Client configuration unchanged." in install)
    data = decode(read(folder / "fresh-profile.log"))
    check_fields(data, client_changed=False, nx_started=False, drift_detected=True, repair_verified=True,
                 original_preserved=True, builds=[v + ".0.0" for v in BUILDS.values()],
                 examples=["plate", "extrude", "revolve", "arc_extrude"],
                 services=["nxak2_adapt", "nxak2_api", "nxak2_background", "nxak2_runtime"])
    return dict(services=data["services"], isolated_repair=True, nx_started=False)


def migration(folder):
    data = decode(read(folder / "matrix.log"))
    check_fields(data, existing_copy=47, alternate_synthetic=47, mismatched_root_rejected=True,
                 rollback_byte_exact=True, client_changed=False, cutover_allowed=False)
    return dict(existing_profile_copy=47, synthetic_profile=47, actual_client_verified=False,
                copy_rollback_byte_exact=True, mismatched_root_rejected=True)


def near(value, target):
    return type(value) in (int, float) and abs(value - target) < 0.001


def geometry(row, step=False):
    check_fields(row, face_count=6, edge_count=12)
    require(near(row["volume_mm3"], 1200) and near(row["area_mm2"], 800))
    coords = row["vertex_bounds_mm" if step else "bounds_mm"]
    require(type(coords) is list and len(coords) == 6 and
            all(near(value, target) for value, target in zip(coords, [0, 0, 0, 20, 12, 5])))


def background(folder, name):
    data = decode(read(folder / ("step" + name + ".log")).splitlines()[-1])
    check_fields(data, operations=STEPS, empty_after_close=True, file_session=True,
                 step_solid_records=1, verified_session_receipts=9, mcp_status_pairs=9,
                 foreground_tickets_used=0)
    geometry(data["before_save"])
    geometry(data["after_reopen"])
    step = data["step_reopen"]
    check_fields(step, step_unchanged=True, solid_count=1, units="mm", reference=False, ap214_api=True)
    geometry(step["measurement"], step=True)
    for kind in ("step", "prt"):
        require(re.fullmatch("[0-9a-f]{64}", data[kind + "_sha256"]))
        require(type(data[kind + "_bytes"]) is int and data[kind + "_bytes"] > 0)
    return dict(volume_mm3=1200, operations=9, foreground_tickets_used=0,
                version_source="log_filename_only", prt_sha256=data["prt_sha256"])


def bridges(folder, name):
    rows = [decode(line) for line in read(folder / "bridge-results.log").splitlines()]
    require(len(rows) == 2 and {row["version"] for row in rows} == set(BUILDS.values()))
    row, = [item for item in rows if item["version"] == BUILDS[name]]
    check_fields(row, loaded=False)
    base = folder / "bridges" / name
    local(base / "readonly")
    child, = list((base / "readonly").iterdir())
    local(child)
    stamp = decode(read(child / "build.json"))
    require(re.fullmatch("[0-9a-f]{32}", stamp["build_id"]))
    check_fields(stamp, measure=False, version=BUILDS[name], dll_sha256=row["readonly"])
    files = {"readonly": child / ("NxakReadOnly_" + stamp["build_id"] + ".dll"),
             "preview": base / "preview" / "NxakPreview079.dll"}
    for kind, path in files.items():
        require(hashlib.sha256(read(path)).hexdigest() == row[kind])
    return dict(dll_digests_matched=True, version=BUILDS[name], loaded=False, foreground_verified=False)


def assess(folder):
    checks = {}
    invalid = []

    def collect(label, fn, *args):
        try:
            checks[label] = fn(folder, *args)
        except (OSError, ValueError, KeyError, TypeError, OverflowError, IndexError, RecursionError):
            invalid.append(label)

    collect("package", package)
    collect("offline", offline)
    collect("setup", setup)
    collect("migration", migration)
    for name in BUILDS:
        collect("background_" + name, background, name)
        collect("bridges_" + name, bridges, name)
    if all("background_" + name in checks for name in BUILDS):
        # Reject a single recorded run copied into two differently named logs.
        if len({checks["background_" + name]["prt_sha256"] for name in BUILDS}) != len(BUILDS):
            invalid.append("distinct_background_runs")
    for name in BUILDS:
        checks.get("background_" + name, {}).pop("prt_sha256", None)
    return dict(schema="nxak.cutover-baseline/1", baseline="07.59.1", scope="historical_only",
                decision="invalid_evidence" if invalid else "live_review_required",
                checks=checks, missing_or_invalid=invalid, additional_evidence_needed=REQUESTS,
                client_changed=False, cutover_allowed=False, production_ready=False)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--evidence", type=Path, required=True, help="absolute path to 07.59.1 reports")
    report = assess(cli.parse_args(argv).evidence)
    print(json.dumps(report, sort_keys=True, allow_nan=False))
    return 3 if report["missing_or_invalid"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
