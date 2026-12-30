"""Reopen an existing C/F acceptance job. Never submit or retry modeling."""
import argparse
import json
import math
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import measure_part as mp

EXAMPLES = (HERE / "v2" if (HERE / "v2").is_dir() else HERE.parents[1] / "v2") / "examples"
FIXTURES = {
    **{row["shape"]: row["params"] for row in json.loads((EXAMPLES / "profile-parts.json").read_bytes())},
    "serial_box": {"l": 48, "w": 32, "h": 16},
    "block": {"l": 40, "w": 30, "h": 20},
    "shaft": {"segments": [{"d": 20, "l": 10}, {"d": 12, "l": 20}]},
    "flange": {"od": 80, "id": 30, "h": 10, "pcd": 60, "hole_d": 8, "count": 4},
}


def record(folder, name):
    path = folder / (name + ".json")
    if mp._regular(path).st_size > 16384:
        raise ValueError("oversized receipt")
    return json.loads(path.read_bytes(), object_pairs_hook=mp._unique)


def evidence(folder, fixture, digest):
    shape = "box" if fixture in ("block", "serial_box") else fixture
    params = FIXTURES[fixture]
    expected = params if shape == "box" else {"shape": shape, "params": params}
    status = record(folder, "status")
    saved = record(folder, "saved")
    if (status["state"] != "completed" or status["shape"] != shape
            or status["dimensions_mm"] != params or status["artifact_sha256"] != digest
            or record(folder, "request") != expected or saved["request"] != expected):
        raise ValueError("job does not match fixture")
    if shape != "box":
        volume = saved["volume_mm3"]
        if (type(volume) not in (float, int) or not math.isfinite(volume)
                or volume <= 0 or volume != status["volume_mm3"]):
            raise ValueError("invalid saved volume")
    return status, saved


def verify(root, task, fixture, digest):
    if not re.fullmatch("[a-f0-9]{32}", task) or not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("invalid task or digest")
    folder = Path.home() / ".nxak-v2" / "jobs" / task
    source = folder / ("block.prt" if fixture in ("block", "serial_box") else "model.prt")
    before = evidence(folder, fixture, digest)
    if mp._snapshot(source)[-1] != digest:
        raise ValueError("different PRT")
    identity, data = mp.capture(root, source, fixture=fixture)
    if (identity[-1] != digest or evidence(folder, fixture, digest) != before
            or mp._snapshot(source) != identity):
        raise ValueError("job changed")
    body = data["body"]
    if fixture not in ("block", "serial_box") and not math.isclose(
            body["volume_mm3"], before[0]["volume_mm3"], rel_tol=1e-6, abs_tol=0.00051):
        raise ValueError("volume changed")
    geom = data["geometry"]
    return dict(fixture=fixture, verified=True, sha256=digest, units="mm", solid_count=1,
                volume_mm3=body["volume_mm3"], area_mm2=body["area_mm2"],
                bounds=geom["bounds"], cylinders=len(geom["cylinders"]), planes=geom["planes"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--task", required=True)
    parser.add_argument("--fixture", choices=FIXTURES, required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.root, args.task, args.fixture, args.sha256), allow_nan=False))
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "retry_allowed": False}))
        sys.exit(2)
