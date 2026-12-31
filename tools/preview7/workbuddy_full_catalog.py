"""Read only WorkBuddy capability count markers, without printing chat text or identifiers."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re

EXPECTED = {"nxak2-api": 7, "nxak2-runtime": 40, "nxak2-background": 7}
ROW = re.compile(
    rb'^\[(\d{4}/\d\d/\d\d \d\d:\d\d:\d\d\.\d{3})\] \[Info\] \[pid=(\d+)\] '
    rb'\[CapabilityPreparation\] catalog session=(\S{1,180}) '
    rb'\{"server":"(nxak2-(?:api|runtime|background|live))","tools":(\d{1,5})\}$'
)


def latest(lines):
    """Require one recent snapshot, never union different client preparations."""
    groups = {}
    for raw in lines:
        match = ROW.fullmatch(raw.rstrip(b"\r\n"))
        if not match:
            continue
        stamp, pid, session, role, count = match.groups()
        try:
            when = datetime.strptime(stamp.decode("ascii"), "%Y/%m/%d %H:%M:%S.%f")
        except ValueError:
            continue
        groups.setdefault((pid, session), []).append((when, role.decode("ascii"), int(count)))
    if not groups:
        return dict(observed=False, menu_matches=False, counts={})
    rows = max(groups.values(), key=max)
    last = max(rows)[0]
    counts = {}
    for when, name, count in sorted(rows):
        if (last - when).total_seconds() <= 2:
            counts[name] = count
    return dict(observed=True, menu_matches=counts == EXPECTED, counts=counts,
                observed_local=last.isoformat(timespec="milliseconds"))


def tail(folder, since):
    for path in folder.rglob("*.log"):
        if path.is_symlink() or not path.is_file() or path.stat().st_mtime < since:
            continue
        with path.open("rb") as stream:
            stream.seek(max(0, path.stat().st_size - 2_000_000))
            for line in stream:
                if b"[CapabilityPreparation] catalog session=" in line and b'"nxak2-' in line:
                    yield line


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--since", type=datetime.fromisoformat, required=True,
                        help="Local start time, YYYY-MM-DDTHH:MM:SS")
    args = parser.parse_args()
    if args.since.tzinfo is not None:
        parser.error("use local time without an offset")
    report = latest(tail(Path.home() / ".workbuddy/logs", args.since.timestamp()))
    if report["observed"] and datetime.fromisoformat(report["observed_local"]) < args.since:
        report = latest([])
    print(json.dumps(report, sort_keys=True))
    raise SystemExit(0 if report["menu_matches"] else 2)
