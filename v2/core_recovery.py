"""Offline recovery triage. Never contact NX, mutate records or authorize retries."""
import argparse
import json
import math
from pathlib import Path
import re
import stat
import sys

if __name__ == "__main__":
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

import time
from doctor import unique_object
from recovery import read

def _record(path):
    data = json.loads(read(path, 32768).decode("utf8"), object_pairs_hook=unique_object)
    if not isinstance(data, dict):
        raise ValueError("expected object")
    return data

_ID = r"[0-9a-f]{32}"
_ERRORS = (OSError, ValueError, RuntimeError, OverflowError, TypeError, KeyError,
           IndexError, AttributeError, ArithmeticError)
_NORMAL = {"completed", "rolled_back_preview", "undone"}
_ACTIONS = {
    "completed": "inspect_result",
    "undone": "confirm_prior_state",
    "rolled_back_preview": "confirm_prior_state",
    "rolled_back_stopped": "confirm_prior_state",
    "rolled_back_failed": "inspect_failure",
    "running": "wait_and_recheck",
    "queued": "wait_and_recheck",
    "claimed": "wait_and_check_original_part",
    "published": "wait_and_recheck",
    "stop_requested": "wait_and_check_original_part",
    "rollback_uncertain": "stop_and_check_original_part",
    "changed": "stop_and_check_original_part",
    "different_request": "check_winning_request",
    "legacy_unverified": "verify_artifact_manually",
    "completion_reported": "verify_with_full_worker",
    "invalid_input": "check_arguments",
}


def _report(source, state):
    return dict(schema=1, source=source, state=state,
                action=_ACTIONS.get(state, "stop_and_review_records"),
                manual_review=state not in _NORMAL, retry_allowed=False)


def _matches(pattern, value):
    return type(value) is str and re.fullmatch(pattern, value) is not None


def _file(path):
    """Return False only on absence. Do not follow redirected or shared files."""
    try:
        entry = path.lstat()
    except FileNotFoundError:
        return False
    if (not stat.S_ISREG(entry.st_mode) or entry.st_nlink != 1
            or path.resolve(strict=True) != path.absolute()):
        raise ValueError("Unexpected file")
    return True


def _token(path, limit):
    if not _file(path):
        raise ValueError("Missing link")
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    if not 0 < len(raw) <= limit:
        raise ValueError("Invalid link")
    return raw.decode("ascii")


def job(task_id, *, summary=False):
    if not _matches(_ID, task_id):
        raise ValueError("Invalid task ID")
    try:
        path = Path.home() / ".nxak-v2" / "jobs" / task_id
        if path.resolve() != path.absolute():
            raise ValueError("redirected job directory")
        if not _file(path / "status.json"):
            return _report("job", "missing_status")
        record = _record(path / "status.json")
        if record.get("state") in ("queued", "running"):
            stamp = record.get("time")
            if type(stamp) not in (int, float) or not math.isfinite(stamp):
                raise ValueError("Invalid time")
        if summary or not Path(__file__).with_name("background.py").is_file():
            state = record.get("state")
            if state in ("queued", "running"):
                age = time.time() - stamp
                if not 0 <= age <= 660:
                    state = "unknown"
            elif state == "completed":
                state = "completion_reported"
            elif state not in ("failed", "interrupted"):
                state = "unverified"
            return _report("job", state)
        import background
        # The worker's own verifier checks the age, receipt, PRT and volume.
        result = background.status(task_id, details=True)
        state = result["state"]
        if state == "completed" and result.get("artifact_integrity") != "matched":
            state = "legacy_unverified"
        return _report("job", state)
    except _ERRORS:
        return _report("job", "unverified")


def _outcome(record, owner, seq):
    if (record["id"] != owner or type(record["seq"]) is not int or record["seq"] != seq
            or type(record["outcome"]) is not dict):
        raise ValueError("Mismatched receipt")
    outcome = record["outcome"]
    state = outcome["state"]
    if state in ("rollback_uncertain", "changed"):
        return state
    if outcome.get("locked") or outcome.get("manual_review"):
        return "unknown"
    if state in ("expired", "denied", "invalid", "unknown"):
        return state
    if _matches(r"rolled_back_failed_[A-Za-z0-9_]+", state):
        return "rolled_back_failed"
    if state not in _NORMAL and state != "rolled_back_stopped":
        raise ValueError("Invalid outcome")
    count = outcome["bodies"]
    steps = outcome["steps"]
    if (type(count) is not int or not 0 <= count <= 32 or type(steps) is not list
            or len(steps) > 12 or any(type(row) is not dict for row in steps)
            or (state == "undone" and steps)
            or (state in ("completed", "rolled_back_preview") and not steps)
            or (state == "completed" and count < len(steps))):
        raise ValueError("Inconsistent outcome")
    return state


def _batch(folder, seq, request_id):
    if folder.resolve() != folder.absolute():
        raise ValueError("Redirected folder")
    if not folder.is_dir():
        return "missing_session"
    reserved = folder / f"{seq}.reserved"
    receipt = folder / f"{seq}.json"
    claimed = folder / f"{seq}.claimed"
    ready = folder / f"{seq}.ready"  # P9 v1
    if not _file(reserved):
        if any(_file(p) for p in (claimed, ready, receipt, folder / f"{seq}.tmp")):
            return "inconsistent"
        if request_id and _token(folder / f"{request_id}.index", 3) != str(seq):
            return "different_request"
        return "no_publication_seen"
    owner = _token(reserved, 32)
    if not _matches(_ID, owner) or _token(folder / f"{owner}.index", 3) != str(seq):
        return "inconsistent"
    if request_id and request_id != owner:
        return "different_request"
    # Read the final receipt first. Absence is not evidence of non-execution.
    if _file(receipt):
        if not _file(claimed) or _file(ready):
            return "inconsistent"
        return _outcome(_record(receipt), owner, seq)
    if _file(folder / f"{owner}.stop"):
        return "stop_requested"
    if _file(claimed):
        return "claimed"
    if _file(ready) or _file(folder / f"{owner}.payload"):
        return "published"
    return "reservation_only"


def p9(profile, seq, request_id=None):
    if (not _matches(r"res[0-9a-f]{24}", profile) or type(seq) is not int
            or not 0 <= seq < 256 or (request_id is not None and not _matches(_ID, request_id))):
        raise ValueError("Invalid P9 arguments")
    try:
        folder = Path.home() / ".nxak-v2" / ("p9-" + profile)
        return _report("p9", _batch(folder, seq, request_id))
    except _ERRORS:
        return _report("p9", "unverified")


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # Keep user input out of diagnostic reports.
        raise ValueError("Invalid arguments")


def main(argv=None):
    parser = _Parser(prog="core_recovery.py", description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="source", required=True)
    sub.add_parser("job", allow_abbrev=False).add_argument("task_id")
    batch = sub.add_parser("p9", allow_abbrev=False)
    batch.add_argument("profile")
    batch.add_argument("seq")
    batch.add_argument("--request-id")
    try:
        args = parser.parse_args(argv)
        if args.source == "job":
            result = job(args.task_id)
        else:
            if not _matches(r"0|[1-9][0-9]{0,2}", args.seq):
                raise ValueError("Invalid sequence")
            result = p9(args.profile, int(args.seq), args.request_id)
        code = int(result["manual_review"])
    except ValueError:
        result = _report("cli", "invalid_input")
        code = 2
    print(json.dumps(result, allow_nan=False))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
