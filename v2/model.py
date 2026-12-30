"""One-shot local modelling. No engine fallback, job replay or implicit approval."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tools/preview2")]
import dispatch
import dispatch_receipt
from measure_background import _local, _regular, _snapshot
from plan_receipt import _unique

PROTOCOL = "nxak.model/1"


def encode(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def result(state, **fields):
    return dict(protocol=PROTOCOL, status=state, retry_allowed=False, **fields)


def offline(raw, intent):
    route = dispatch.route_plan.resolve(raw, intent)
    doc = dispatch.plan.plan_receipt.parse(raw)
    items = [raw] if doc["protocol"] == "nxak.plan/1" else dispatch.route_plan.batch_plan.decode(raw)
    normalized = [dispatch.plan.evaluate(item)["plan"] for item in items]
    estimates = [entry["expected"]["volume_mm3"] for entry in normalized]
    route["operations"] = [entry["operation"] for entry in normalized]
    return result("validated", **route, expected_mm3=estimates, execution_authorized=False)


def location(key):
    if not isinstance(key, str) or not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("invalid approval")
    folder = Path.home() / ".nxak-v2" / "dispatch" / key
    # While another process creates the claim directory, Windows realpath can
    # retain the extended-length prefix on an otherwise identical local path.
    resolved = folder.resolve()
    absolute = folder.absolute()
    extended = os.name == "nt" and str(resolved) == "\\\\?\\" + str(absolute)
    if folder.drive.startswith(chr(92)) or (resolved != absolute and not extended):
        raise ValueError("redirected records")
    return folder


def persist(path, data):
    raw = encode(data)
    with path.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    if _snapshot(path)[-1] != digest(raw):
        raise ValueError("record changed")


def read(path):
    if _regular(path).st_size > 131072:
        raise ValueError("oversized record")
    with path.open("rb") as stream:
        raw = stream.read(131073)
    if len(raw) > 131072:
        raise ValueError("oversized record")
    return json.loads(raw, object_pairs_hook=_unique)


def uncertain(key):
    return result("uncertain", approval=key, next_action="inspect_target_do_not_replay")


def status(key):
    folder = location(key)
    if not os.path.lexists(folder):
        return result("no_local_record", approval=key)
    try:
        claim = read(folder / "claim.json")
        if digest(encode(claim)) != key:
            raise ValueError()
        saved = read(folder / "outcome.json")
        record = saved["record"]
        if (saved["sha256"] != digest(encode(record)) or record["approval"] != key
                or record["protocol"] != PROTOCOL or record["retry_allowed"] is not False
                or record["engine"] != claim["engine"]):
            raise ValueError()
        return result("recorded", approval=key, historical_only=True, outcome=record)
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return uncertain(key)


def binding(raw, prepared):
    code = {name: _snapshot(HERE / name)[-1] for name in ("model.py", "dispatch_receipt.py")}
    return dict(protocol=PROTOCOL, engine=prepared["engine"], intent=prepared["intent"],
                target=prepared["fingerprint"], source_sha256=digest(raw), code=code,
                output=prepared.get("output"), request_ids=prepared["request_ids"])


def submit(raw, intent, root, *, output=None, profile=None, approval=None, preview_key=None):
    if approval is not None and os.path.lexists(location(approval)):
        return result("already_claimed", approval=approval, next_action="status")
    options = dict(output=output, profile=profile)
    if preview_key is not None:
        options['preview_key'] = preview_key
    plan = dispatch.dispatch(raw, intent, root, **options)
    if plan["status"] != "prepared":
        return result("rejected", error=plan["error"])
    claim = binding(raw, plan)
    key = digest(encode(claim))
    if approval is None:
        if os.path.lexists(location(key)):
            return result("already_claimed", approval=key, next_action="status")
        visible = {k: v for k, v in plan.items() if k != "fingerprint"}
        return result("prepared", approval=key, plan=visible, execution_authorized=False)
    if approval != key:
        return result("rejected", error="approval_mismatch")
    folder = location(key)
    try:
        folder.mkdir(mode=0o700, parents=True)
    except FileExistsError:
        return result("already_claimed", approval=key, next_action="status")
    try:
        _local(folder)
        persist(folder / "claim.json", claim)
        reply = dispatch.dispatch(raw, intent, root, approval=claim["target"], **options)
        state = reply["status"]
        if state not in ("verified", "rolled_back", "stopped", "uncertain", "rejected"):
            raise ValueError()
        if state != "rejected" and (reply.get("fingerprint") != claim["target"]
                                   or reply.get("engine") != claim["engine"]
                                   or reply.get("retry_allowed") is not False):
            raise ValueError()
        record = result(state, approval=key, engine=claim["engine"], dispatch=reply)
        if state == "verified":
            if intent != "create":
                raise ValueError()
            record["audit"] = dispatch_receipt.verify(Path(output), raw)
        if state == "rolled_back" and intent != "preview":
            raise ValueError()
        persist(folder / "outcome.json", dict(record=record, sha256=digest(encode(record))))
        return record
    except (Exception, KeyboardInterrupt):
        return uncertain(key)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = cli.add_subparsers(dest="action", required=True)
    for action in ("plan", "create", "preview", "audit", "status", "inspect"):
        p = sub.add_parser(action, allow_abbrev=False)
        if action == "status":
            p.add_argument("approval")
            continue
        p.add_argument("source", type=Path)
        if action == "inspect":
            p.add_argument("--root", type=Path, required=True)
            p.add_argument("--part", type=Path, required=True)
        if action == "plan":
            p.add_argument("--intent", required=True, choices=["preview", "create"])
        if action in ("create", "audit"):
            p.add_argument("--output", type=Path, required=True)
        if action == "preview":
            p.add_argument("--profile")
            p.add_argument("--preview-key", help="Expected build_key from agent_local.py preview")
        if action in ("preview", "create"):
            p.add_argument("--root", type=Path)
            p.add_argument("--approve")
    args = cli.parse_args()
    try:
        if args.action == "status":
            answer = status(args.approval)
        else:
            source = Path(os.path.abspath(args.source))
            if _regular(source).st_size > 16384:
                raise ValueError()
            raw = dispatch.plan.read_source(source)
            if args.action == "plan":
                answer = offline(raw, args.intent)
            elif args.action == "inspect":
                import check_part
                checked = check_part.check(raw, args.root, args.part)
                answer = result(checked["status"], inspection=checked)
            elif args.action == "audit":
                answer = dispatch_receipt.verify(args.output, raw)
            else:
                answer = submit(raw, args.action, args.root, output=getattr(args, "output", None),
                                profile=getattr(args, "profile", None), approval=args.approve,
                                preview_key=getattr(args, "preview_key", None))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, OverflowError):
        answer = result("rejected", error="check_input_or_local_records")
    print(encode(answer).decode())
    return {"validated": 0, "prepared": 0, "verified": 0, "rolled_back": 0,
            "recorded": 0, "uncertain": 3, "stopped": 4}.get(answer["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
