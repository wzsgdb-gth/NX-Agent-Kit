"""Cross-check ordered D/E readbacks. A measurement cannot prove user actions."""
import argparse
import json
from pathlib import Path
import sys

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from front_readback import classify
else:
    from .front_readback import classify

STEPS = {"D": ("no_bodies", "no_bodies", "shaft", "no_bodies"),
         "E": ("ring_0", "ring_1", "ring_2", "ring_3", "flange")}


def verify(case, rows):
    expected = STEPS[case]
    if len(rows) != len(expected):
        raise ValueError("missing or extra frames")
    last = -1
    volumes = []
    for row, stage in zip(rows, expected):
        if (row["protocol"] != "nxak.front-readback/1" or row["stage"] != stage
                or type(row["pid"]) is not int or row["pid"] <= 0
                or type(row["part"]) is not str or not row["part"].isascii()
                or not row["part"].isdigit() or int(row["part"]) <= 0
                or (row["pid"], row["part"]) != (rows[0]["pid"], rows[0]["part"])
                or type(row["tick"]) is not int or row["tick"] <= last
                or type(row["features"]) is not int or row["features"] < 0
                or type(row["solids"]) is not int):
            raise ValueError("frame identity or sequence mismatch")
        last = row["tick"]
        if stage == "no_bodies":
            if (row["solids"] or "geometry" in row or "body" in row
                    or row["features"] != rows[0]["features"]):
                raise ValueError("baseline not restored")
        else:
            if row["solids"] != 1 or classify(row["geometry"], row["body"]) != stage:
                raise ValueError("wrong fixture")
            volumes.append(row["body"]["volume_mm3"])
    return dict(status="geometry_consistent", case=case, frames=len(rows),
                volumes_mm3=volumes, interactive_acceptance_verified=False)


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def read(path):
    if not path.is_file() or path.is_symlink():
        raise ValueError("expected file")
    with path.open("rb") as f:
        raw = f.read(65537)
    if len(raw) > 65536:
        raise ValueError("oversize record")
    return json.loads(raw, object_pairs_hook=unique)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=STEPS)
    parser.add_argument("frames", type=Path, nargs="+")
    args = parser.parse_args()
    try:
        report = verify(args.case, [read(path) for path in args.frames])
    except (OSError, KeyError, ValueError, OverflowError, TypeError, RecursionError):
        print(json.dumps({"status": "unverified"}))
        return 2
    print(json.dumps(report, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
