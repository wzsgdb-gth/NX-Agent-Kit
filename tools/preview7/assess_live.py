"""Compare local preview receipts with both builds and the packaged reference geometry."""
import argparse
import hashlib
import json
import math
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from workbuddy_project import read, require, status
import assess_cutover as baseline

PACKAGE = "NXAK-07.60-V2.zip"
DIGEST = "c0f604ee1be80d9dc93d0412a04f05c8a87bd02045db3f955fd2c04dfde50804"



def evidence(folder, name):
    return baseline.decode(read(folder / name))


def front(folder, pid, version):
    def load(kind, suffix):
        return evidence(folder, f"{kind}-{pid}-{suffix}.json")

    identity = None
    for kind in ("readonly", "preview"):
        ready = load(kind, "ready")
        end = load(kind, "verify-and-release")
        require(ready["installation"]["version"] == version and ready["process"]["pid"] == pid)
        require(ready["status"] == "prepared" and ready["channel"] == end["channel"] == kind)
        current = (ready["installation"]["root"], ready["process"]["started"])
        require(identity is None or current == identity)
        identity = current
        artifact = Path(ready["artifact"]["dll"])
        require(artifact.is_relative_to(folder / "cache"))
        require(hashlib.sha256(baseline.read(artifact)).hexdigest() == ready["artifact"]["dll_sha256"])
        require(end["binding"] == ready["binding"] and end["build_verified"] is True)
        require(end["status"] == kind + "_released" and ready["artifact"]["dll_sha256"] == end["dll_sha256"])
        final = end["observation"]
        require(final["consistent_reads"] == 2 and final["endpoint_removed"] is True
                and final["new_request_rejected"] is True)
        if kind == "readonly":
            require(final["work_part"] is False)
    require(final["sequence"] == 2 and final["bodies"] == 0)
    hb = load("preview", "heartbeat")
    require(hb["binding"] == ready["binding"] and hb["status"] == "preview_verified"
            and hb["dll_sha256"] == end["dll_sha256"] and hb["build_verified"] is True)
    volumes = {}
    fixtures = [("flange", "flange-80", math.pi * (40**2 - 15**2 - 4*4**2) * 10),
                ("shaft", "shaft-30", math.pi * (10**2 * 10 + 6**2 * 20))]
    for index, (part, request, expected) in enumerate(fixtures):
        plan = load("preview", part + "-plan")
        result = load("preview", part + "-receipt")
        review = load("preview", part + "-review")
        dispatch = result["dispatch"]
        receipt = dispatch["receipt"]
        require(plan["approval"] == result["approval"] and plan["status"] == "prepared")
        for item in (plan["plan"], dispatch):
            require(item["engine"] == "foreground" and item["intent"] == "preview"
                    and item["pid"] == pid and item["sequence"] == index and item["root"] == identity[0]
                    and item["preview_key"] == ready["build_key"] and item["request_ids"] == [request])
        require(result["status"] == dispatch["status"] == receipt["status"] == "rolled_back")
        require(receipt["changes"] == [] and receipt["seq"] == index and receipt["request_id"] == request)
        source = read(folder / "release/tools/preview2" / (part + ".json"))
        require(review["source_sha256"] == hashlib.sha256(source).hexdigest()
                and review["sequence"] == index and review["operation"] == part
                and review["status"] == "preview_record_verified")
        for value in (review["preview_mm3"], review["expected_mm3"], receipt["measured"]["volume_mm3"]):
            require(math.isclose(value, expected, rel_tol=0, abs_tol=0.001))
        volumes[part] = round(review["preview_mm3"], 6)
    return dict(volume_mm3=volumes, final_bodies=0, grants_released=True, previews_rolled_back=2)

def assess(folder, old_pid, new_pid):
    require(old_pid != new_pid)
    require(hashlib.sha256(baseline.read(folder / PACKAGE, 8*1024*1024)).hexdigest() == DIGEST)
    report = baseline.decode(baseline.read(folder / "offline.json"))
    baseline.check_fields(report, offline_passed=True, package_sha256=DIGEST, v1_cutover=False)
    baseline.check_fields(report["suite"], total=1507, skipped=3, skipped_tests=baseline.SKIPS)
    for key, count in (("core", 325), ("plugins", 82)):
        baseline.check_fields(report["standalone_" + key]["suite"], status="passed", total=count, skipped=0)
    setup = baseline.setup(folder)
    background = {name: baseline.background(folder, name) for name in baseline.BUILDS}
    require(len({r.pop("prt_sha256") for r in background.values()}) == len(background))
    baseline.migration(folder)
    results = {"1872.1500": front(folder, old_pid, "1872.1500"),
               "2612.1700": front(folder, new_pid, "2612.1700")}
    matrix = evidence(folder, "matrix.log")
    require(matrix["existing_copy"] == matrix["alternate_synthetic"] == 47
            and matrix["mismatched_root_rejected"] is True and matrix["rollback_byte_exact"] is True
            and matrix["client_changed"] is False)
    current = status(folder / "wb-project")
    return dict(schema="nxak.live-review/1", package_sha256=DIGEST, offline=report["suite"],
                setup=setup, background=background, foreground=results, migration=matrix,
                project_rounds=current["verified_rounds"], project_retired=current["retired"],
                project_verified=current["client_reload_observed"] and current["retired"],
                global_cutover_tested=False, cutover_allowed=False)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--evidence", required=True, type=Path)
    cli.add_argument("--pid1872", required=True, type=int)
    cli.add_argument("--pid2612", required=True, type=int)
    args = cli.parse_args()
    try:
        summary = assess(args.evidence, args.pid1872, args.pid2612)
    except (ValueError, KeyError, OSError, TypeError, RuntimeError, OverflowError):
        cli.exit(3, "Missing or inconsistent acceptance receipts. Review locally. Do not retry modeling.\n")
    print(json.dumps(summary, sort_keys=True))
    sys.exit(0 if summary["project_verified"] else 2)
