"""Offline consistency check for historical G/H logs. Never load the archived DLL."""
import argparse
import ast
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import re
import stat


def require(ok):
    if not ok:
        raise ValueError("inconsistent historical evidence")


def read(path):
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and path.resolve() == path)
    with path.open("rb") as stream:
        data = stream.read(262145)
    require(len(data) <= 262144)
    return data


def lines(path):
    return read(path).decode("utf-8-sig").splitlines()


def unique(items):
    obj = dict(items)
    require(len(items) == len(obj))
    return obj


def parse(text):
    result = json.loads(text, object_pairs_hook=unique)
    json.dumps(result, allow_nan=False)
    return result


def literal(text):
    tree = ast.parse(text, mode="eval")
    for node in ast.walk(tree):
        if isinstance(node, ast.Dict):
            keys = [ast.literal_eval(key) for key in node.keys]
            require(len(keys) == len(set(keys)))
    return ast.literal_eval(tree)


def same(a, b):
    require(json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True))


def number(x):
    require(type(x) in (float, int) and math.isfinite(x))
    return x


def child(root, recorded, prefix):
    # Archives may be relocated. Never open a path from the log directly.
    name = PureWindowsPath(recorded).name
    require(re.fullmatch(prefix + r"-[a-zA-Z0-9_-]+", name))
    path = root / name
    require(path.is_dir() and path.resolve() == path)
    return path


def resident(root):
    denied = parse(read(root / "denied.json"))
    require(denied["candidates"] == [] and denied["partial"] is False
            and re.fullmatch("[a-f0-9]{16}", denied["installation_id"]))
    dll = read(root / "NxakReadOnly.dll")
    pe = int.from_bytes(dll[60:64], "little")
    require(dll.startswith(b"MZ") and dll[pe:pe+4] == b"PE\0\0" and b"BSJB" in dll)
    before, after = lines(root / "boundary.log")
    start, status, active, pid = before.split()
    end, missing, reason = after.split()
    require((status, active, missing, reason) == ("available", "True", "unavailable", "FileNotFoundError"))
    require(0 < number(float(start)) < 900 <= number(float(end)) and int(pid) > 0)
    samples = []
    for source in ("resident-release.log", "expiry.log"):
        session, first, second, event, rejected, left = lines(root / source)
        info = literal(session.removeprefix("nx_status "))
        require(session.startswith("nx_status ") and info["connected"] is True
                and info["work_part"] is True and info["work_part_tag"])
        same(info["session_pid"], int(pid))
        for line in (first, second):
            require(line.startswith("nx_part_info "))
            row = literal(line[13:])
            same(row, dict(connected=True, work_part=True, body_count=1, feature_count=11))
            samples.append((info["work_part_tag"], row))
        if source == "resident-release.log":
            require(event.startswith("nx_release "))
            same(literal(event[11:]), dict(release_requested=True, model_modified=False))
        else:
            require(event.startswith("elapsed ") and 0 < number(float(event[8:])) <= float(end))
        require(rejected == "rejected FileNotFoundError" and left == "remaining []")
    require(all(row == samples[0] for row in samples))
    return denied["installation_id"], dict(queries_per_grant=2, denied_no_endpoint=True,
        release_rejected=True, last_available_s=float(start), first_unavailable_s=float(end),
        archived_dll_sha256=hashlib.sha256(dll).hexdigest())


STATES = {
    "normal": dict(state="completed", verified_steps=2),
    "revoke": dict(state="cancelled", reason="revoked"),
    "change": dict(state="failed", reason="wrong_part"),
    "stop": dict(state="rolled_back", reason="stopped", failed_item=1),
    "foreign": dict(state="failed", reason="wrong_session"),
    "case": dict(state="expired", reason="expired"),
}
EMPTY = dict(connected=True, work_part=True, body_count=0, feature_count=0)


def receipts(folder, cases, installation, pid=None):
    home = folder / ".nxak-v2"
    directory = home / "receipts"
    require(directory.resolve() == directory and directory.is_dir())
    ids, grants = {}, set()
    for file in directory.glob("*.json"):
        key = file.stem
        require(re.fullmatch("[a-f0-9]{32}", key))
        receipt = parse(read(file))
        case, = [k for k in cases if receipt == STATES[k]]
        same(receipt, STATES[case])
        require(case not in ids)
        ids[case] = key
        approvals = home / "approvals"
        stamp = parse(read(approvals / (key + ".staged")))
        grant = hashlib.sha256(stamp["raw"].encode("ascii")).hexdigest()
        require(stamp["grant"] == grant and stamp["task_id"] == key and grant not in grants)
        grants.add(grant)
        for suffix in (".claimed", ".executed"):
            require(read(approvals / (grant + suffix)) == b"")
        if case == "revoke":
            require(read(approvals / (grant + ".revoked")) == b"")
        if case == "stop":
            require(read(approvals / (key + ".stop")) == b"")
        approval = parse(stamp["raw"])
        review = approval["review"]
        require(review["installation_id"] == installation and review["params"]["part"])
        same(approval["session_pid"], review["session_pid"])
        if pid is not None:
            same(approval["session_pid"], pid)
        ops = review["params"]["ops"]
        def box(x):
            return dict(op="box", params=dict(l=3, w=4, h=5, origin=[x, 0, 0]))
        plan = [dict(op="sphere", params=dict(d=20, center=[0, 0, 0])), box(30)]
        if case == "stop":
            plan.extend(box(x) for x in range(40, 140, 10))
        same(ops, [box(0)] if case == "case" else plan)
        same({"ops": ops}, parse(read(folder / (case + ".json"))))
    require(set(ids) == set(cases))
    return ids


def batches(root, installation):
    log = lines(root / "batchlab2.log")
    folder = child(root, log[0], "H")
    require(log[1] == "read tools ['nx_status', 'nx_part_info']" and log[-1] == "finished")
    normal, measured, revoke, change, stop = map(parse, lines(folder / "first.log"))
    foreign = parse(read(folder / "second.log"))
    pid = normal[4]
    require(type(pid) is int and pid > 0 and type(foreign[4]) is int and foreign[4] > 0 and foreign[4] != pid)
    cases = ("normal", "revoke", "change", "stop", "foreign")
    ids = receipts(folder, cases, installation, pid)
    events = iter(log[2:-1])
    for case, row in zip(cases, [normal, revoke, change, stop, foreign]):
        n = 2 if case == "normal" else 0
        same(row, [case, STATES[case], n, n, foreign[4] if case == "foreign" else pid])
        require(next(events) == case + " reuse denied")
        if case == "revoke":
            same(literal(next(events)), dict(task_id=ids[case], requested=case))
        same(literal(next(events)), EMPTY)
        if case == "stop":
            request = next(events)
            require(request.startswith("stop "))
            same(literal(request[5:]), dict(task_id=ids[case], requested=case))
        label, result = next(events).split(" ", 1)
        require(label == case)
        same(literal(result), STATES[case])
    require(next(events, None) is None and read(folder / "started") == b"1")
    require(read(folder / "stopped") == b"")
    sample, = measured
    sphere, box = sorted(sample["bodies"], key=lambda x: x["face_count"])
    require(sphere["id"] != box["id"])
    for body, bounds, volume, area, faces, edges in (
        (sphere, [-10]*3 + [10]*3, 4000*math.pi/3, 400*math.pi, 1, 0),
        (box, [30, 0, 0, 33, 4, 5], 60, 94, 6, 12),
    ):
        require(body["bounds_mm"] == bounds)
        same([body["face_count"], body["edge_count"]], [faces, edges])
        require(math.isclose(number(body["volume_mm3"]), volume, rel_tol=1e-6))
        require(math.isclose(number(body["area_mm2"]), area, rel_tol=1e-6))

    recorded, staged, empty, elapsed, outcome = lines(root / "lease.log")
    expiry = child(root, recorded, "Expiry")
    receipts(expiry, ["case"], installation)
    require(staged.startswith("staged ") and number(float(staged[7:])) > 0)
    require(elapsed.startswith("elapsed ") and number(float(elapsed[8:])) >= 900)
    same(literal(empty), EMPTY)
    same(literal(outcome), STATES["case"])
    require(lines(expiry / "verified") == ["expired before review, 0 bodies"])
    return dict(verified_steps=2, measured_solids=2, read_only_tools=2, reuse_denied=5,
                changed_part_rejected=True, other_pid_rejected=True, added_after_revoke=0,
                bodies_before_stop=1, bodies_after_rollback=0, expired_s=float(elapsed[8:]))


def audit(folder):
    try:
        root = Path(folder).resolve(strict=True)
        report = parse(read(root / "validation.json"))
        env = report["environment"]
        require(report["schema"] == "nx1872-v1" and report["operator_confirmed_live"] is True
                and env["source"] == "windows_nx1872_live" and re.fullmatch("[a-f0-9]{40}", env["commit"])
                and re.fullmatch(r"1872(?:\.\d+)+", env["nx_build"]))
        for key, ids, checks, measurements in (
            ("G", ["EV-DLL", "EV-RESIDENT", "EV-EXPIRY"],
             "compiled denied_no_endpoint ui_responsive repeated_counts_match revoked_rejected expired_after_15min",
             dict(successful_queries=2)),
            ("H", ["EV-BATCHLAB", "EV-LEASE"],
             "read_only_no_writes changed_part_rejected expired_rejected reuse_rejected other_pid_rejected receipt_matches revoked_no_write stop_verified counts_match",
             dict(verified_steps=2, added_after_revoke=0)),
        ):
            case = report["cases"][key]
            require(case["status"] == "passed" and case["evidence_ids"] == ids)
            same(case["checks"], dict.fromkeys(checks.split(), True))
            same(case["measurements"], measurements)
        installation, g = resident(root)
        h = batches(root, installation)
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, IndexError, OverflowError,
            SyntaxError, StopIteration, AttributeError):
        raise ValueError("historical G/H evidence missing or inconsistent") from None
    return dict(scope="historical_logs_only", current_release_verified=False, nx_started=False,
                historical_commit=env["commit"], nx_build=env["nx_build"], G=g, H=h,
                limitations=["UI responsiveness and build provenance rely on historical declarations",
                             "G expiry sampled on either side of 900 seconds",
                             "H used isolated journals with a synthetic review callback",
                             "H expiry was checked in a second process"])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--folder", required=True, type=Path)
    try:
        print(json.dumps(audit(cli.parse_args().folder), allow_nan=False, indent=2))
    except ValueError as exc:
        cli.exit(2, str(exc) + "\n")
