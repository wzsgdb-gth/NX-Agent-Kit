"""Read-only consistency check of a specific historical D/E run. No live acceptance."""
import argparse
import json
import math
from pathlib import Path
import re
import stat
import sys


def _require(condition):
    if not condition:
        raise ValueError("inconsistent historical evidence")


def _read(path):
    _require(path.is_absolute() and not path.drive.startswith("\\\\")
             and path.resolve(strict=True) == path)
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= 65536)
    with path.open("rb") as stream:
        raw = stream.read(65537)
    _require(len(raw) == info.st_size)
    return raw.decode("utf-8-sig")


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _json(raw):
    data = json.loads(raw, object_pairs_hook=_unique)
    json.dumps(data, allow_nan=False)
    return data


def _near(value, target):
    return type(value) in (int, float) and abs(value - target) <= 0.001


def _count(value, target):
    return type(value) is int and value == target


def _tag(value):
    return type(value) is str and re.fullmatch("[1-9][0-9]{0,19}", value) and int(value) < 2**64


def _step(line, receipts, seen, operation, state):
    row = _json(line)
    _require(type(row) is list and len(row) == 3)
    request, reply, reading = row
    key = request["task_id"]
    _require(type(key) is str and re.fullmatch("[0-9a-f]{32}", key) and key not in seen)
    seen.add(key)
    _require(request == dict(state="pending_manual_review", task_id=key, operation=operation,
                             model_modified=False, journal="task_journal.py")
             and request["model_modified"] is False)
    _require(reply == {"state": state} == _json(_read(receipts / (key + ".json"))))
    return reading


def _geometry(reading, holes, snapshots):
    _require(set(reading) == {"part_id", "snapshot", "bodies"} and _tag(reading["part_id"]))
    snapshot = reading["snapshot"]
    _require(type(snapshot) is str and re.fullmatch("[0-9a-f]{64}", snapshot)
             and snapshot not in snapshots)
    snapshots.add(snapshot)
    _require(type(reading["bodies"]) is list and len(reading["bodies"]) == 1)
    body = reading["bodies"][0]
    _require(set(body) == {"id", "bounds_mm", "area_mm2", "volume_mm3", "face_count", "edge_count"}
             and _tag(body["id"]))
    if holes is None:
        bounds, volume, area, faces, edges = [0, -10, -10, 30, 10, 10], 1720, 640, 5, 4
    else:
        bounds = [-40, -40, 0, 40, 40, 10]
        volume, area = 13750 - 160*holes, 3850 + 48*holes
        faces, edges = 4 + holes, 4 + 2*holes
    values = body["bounds_mm"]
    _require(type(values) is list and len(values) == 6
             and all(_near(a, b) for a, b in zip(values, bounds))
             and _near(body["volume_mm3"], volume*math.pi)
             and _near(body["area_mm2"], area*math.pi)
             and _count(body["face_count"], faces) and _count(body["edge_count"], edges))
    return body


def _bridges(folder, final):
    data = _json(_read(folder / "de-bridge.json"))
    geo = data["geo"]
    _require(data["a"]["ok"] is True and data["a"]["units"] == "Millimeters"
             and geo["ok"] is True and _count(geo["count"], 1) and len(geo["bodies"]) == 1)
    body = geo["bodies"][0]
    bounds = body["bbox_mm"]
    _require(body["tag"] == final["id"] and type(bounds) is list and len(bounds) == 6
             and all(_near(a, b) for a, b in zip(bounds, final["bounds_mm"]))
             and _near(body["volume_mm3"], final["volume_mm3"]))
    edges = body["edges"]
    _require(len(edges) == 12 and all(e["type"] == "Circular" and _tag(e["tag"]) for e in edges)
             and len({e["tag"] for e in edges}) == 12)
    resident = _json(_read(folder / "de-resident.json"))["result"]
    _require(resident["connected"] is True and resident["work_part"] is True
             and _count(resident["body_count"], 1) and _count(resident["feature_count"], 9))


def _audit(folder, receipts):
    # The earlier run includes failed attempts. Never treat it as a clean run.
    early = _read(folder / "steps.log").splitlines()
    rows = [line for line in early if line.lstrip().startswith("[")]
    _require(len(rows) == 3)
    seen, snapshots = set(), set()
    for line in rows[:2]:
        _require(_step(line, receipts, seen, "production", "cancelled") == {"bodies": []})
    prior = _step(rows[2], receipts, seen, "production", "completed")
    _geometry(prior, None, snapshots)

    lines = _read(folder / "approval_DE.log").splitlines()
    _require(len(lines) == 8 and lines[1] == "Undo verified 0 0" and lines[-1] == "Flange verified")
    reading = _step(lines[0], receipts, seen, "production", "completed")
    shaft = _geometry(reading, None, snapshots)
    volumes = []
    for holes, line in enumerate(lines[2:-1]):
        step = _step(line, receipts, seen, "solid" if holes else "production", "completed")
        body = _geometry(step, holes, snapshots)
        if holes == 0:
            identity = (step["part_id"], body["id"])
            _require(step["part_id"] != reading["part_id"])
        else:
            _require((step["part_id"], body["id"]) == identity)
            _require(_near(volumes[-1] - body["volume_mm3"], 160*math.pi))
        volumes.append(body["volume_mm3"])
    _bridges(folder, body)
    return {
        "status": "historical_partial",
        "scope": "D_E_log_consistency_only",
        "current_acceptance_verified": False,
        "matched_receipts": len(seen),
        "early_tracebacks": sum(line.startswith("Traceback ") for line in early),
        "D": {"cancelled_empty_readings": 2, "confirmed_undo_log": {"bodies": 0, "features": 0},
              "length_mm": shaft["bounds_mm"][3] - shaft["bounds_mm"][0],
              "volume_mm3": shaft["volume_mm3"]},
        "E": {"step_volumes_mm3": volumes, "final_faces": body["face_count"],
              "final_edges": body["edge_count"], "bridge_summary_consistent": True},
        "not_verified": ["current_build", "role_mcp_roundtrip", "manual_ui_undo",
                         "cylinder_centres_diameters_and_depths", "snapshot_reconstruction",
                         "log_authenticity"],
    }


def audit(folder, receipts):
    try:
        return _audit(Path(folder), Path(receipts))
    except (ValueError, OSError, TypeError, KeyError, RuntimeError, IndexError, OverflowError):
        raise ValueError("invalid historical evidence") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2] / "local-check")
    parser.add_argument("--receipts", type=Path, default=Path.home() / ".nxak-v2/receipts")
    args = parser.parse_args()
    try:
        report = audit(args.source, args.receipts)
    except ValueError:
        print(json.dumps({"status": "evidence_rejected", "current_acceptance_verified": False}))
        return 2
    print(json.dumps(report, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
