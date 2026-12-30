"""Fixed sample trial or read-only verification of a past modelling task."""
import argparse
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import model
import local_check
import background_binding
import background_progress

SAMPLE = HERE.parent / "tools/preview2/mixed.json"
SAMPLE_SHA = "5f19cf249e8dbcbc27f2946552acfa604cf83511b6ac233485b895426905e22e"
ERRORS = (ValueError, TypeError, OSError, KeyError, RuntimeError, IndexError, OverflowError)


def source(output):
    model.dispatch_receipt._directory(output)
    names = [p for p in (output / "batch.json", output / "request.json") if os.path.lexists(p)]
    path, = names
    return model.dispatch.batch_audit._small(path)


def match(actual, expected):
    if model.encode(actual) != model.encode(expected):
        raise ValueError("record mismatch")


def corroborate(row, output, approval, claim, raw):
    history = model.status(approval)
    if history["status"] != "recorded":
        raise ValueError("missing final result")
    audit = model.dispatch_receipt.verify(output, raw)
    route = model.dispatch.route_plan.resolve(raw, "create")
    receipt = model.read(output / ("batch-receipt.json" if audit["batch"] else "receipt.json"))
    dispatch = dict(route, protocol="nxak.dispatch/1", root=row["root"], batch=audit["batch"],
                    output=str(output), retry_allowed=False, error=None, status="verified",
                    fingerprint=claim["target"], receipt=receipt)
    expected = model.result("verified", approval=approval, engine="background", dispatch=dispatch, audit=audit)
    match(history["outcome"], expected)
    checked = model.offline(raw, "create")
    match(model.status(approval), history)
    return dict(status="historical_verified", items=audit["items"], operations=checked["operations"],
                sample_batch=model.digest(raw) == SAMPLE_SHA, next_action="review_scope_before_new_plan")


def review(row, output, approval):
    """Never execute NX or repair a claim. Evidence is only for this installation and code."""
    return _review(row, output, approval, background_binding.reconstruct)


def _review(row, output, approval, reconstruct):
    flags = dict(protocol="nxak.background-evidence/1", historical_only=True, retry_allowed=False,
                 nx_started=False, execution_authorized=False, license_checked=False)
    try:
        folder = model.location(approval)
        claim = model.read(folder / "claim.json")
        if (model.digest(model.encode(claim)) != approval or claim["engine"] != "background"
                or claim["intent"] != "create" or claim["output"] != str(output)):
            raise ValueError("different task")
        raw = source(output)
        if model.digest(raw) != claim["source_sha256"]:
            raise ValueError("different source")
        match(reconstruct(raw, row, output), claim)
        try:
            data = corroborate(row, output, approval, claim, raw)
        except ERRORS:
            progress = background_progress.describe(raw, output)
            data = dict(status="incomplete", progress=progress, next_action="inspect_target_do_not_replay")
        match(model.read(folder / "claim.json"), claim)
        match(reconstruct(raw, row, output), claim)
        if source(output) != raw:
            raise ValueError("changed source")
        return dict(data, **flags)
    except ERRORS:
        return dict(flags, status="unverified", next_action="check_installation_code_and_records")


def trial(row, output, approval=None):
    root = Path(row["root"])
    if not row["runner_present"] or output.is_relative_to(root) or output.is_relative_to(HERE.parent):
        raise ValueError("choose a separate test output")
    raw = model.dispatch.batch_audit._small(SAMPLE).replace(b"\r\n", b"\n")
    if model.digest(raw) != SAMPLE_SHA:
        raise ValueError("unexpected test plan")
    ready = model.submit(raw, "create", root, output=output, approval=approval)
    if ready["status"] == "verified":
        checked = review(row, output, approval)
        if checked["status"] != "historical_verified":
            return model.uncertain(approval)
        ready["evidence"] = checked
    return ready


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--root", type=Path)
    cli.add_argument("--output", type=Path, required=True)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--approve", help="execute the exact prepared three-part trial once")
    mode.add_argument("--review", help="only inspect a past background approval")
    args = cli.parse_args()
    try:
        row = local_check.choose(args.root)
        if args.review is not None:
            result = review(row, args.output, args.review)
        else:
            result = trial(row, args.output, args.approve)
    except ERRORS:
        result = model.result("unverified", next_action="inspect_target_do_not_replay")
    print(json.dumps(result, allow_nan=False))
    return {"prepared": 0, "verified": 0, "historical_verified": 0,
            "uncertain": 3, "incomplete": 3, "stopped": 4}.get(result["status"], 2)


if __name__ == "__main__":
    sys.exit(main())
