"""NXAK 03.1. Offline plan validation. No engine selection or execution."""
import argparse
import json
from pathlib import Path
import sys

if __package__:
    from . import flange_spec, plan_receipt
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import flange_spec
    import plan_receipt


FIELDS = frozenset("protocol request_id operation target units params scope preview".split())


def evaluate(raw: bytes) -> dict:
    try:
        request = plan_receipt.parse(raw)
    except ValueError:
        return plan_receipt.receipt(None, "rejected", error="invalid_json")
    key = request.get("request_id")
    target = request.get("target")
    if (set(request) != FIELDS or not plan_receipt.valid_id(key)
            or request["protocol"] != "nxak.plan/1" or request["operation"] != "flange"
            or request["scope"] != "validate" or request["preview"] is not True
            or target != {"kind": "new_part", "revision": 0}
            or type(target["revision"]) is not int):
        return plan_receipt.receipt(key if plan_receipt.valid_id(key) else None,
                                    "rejected", error="invalid_request")
    try:
        params = flange_spec.normalize(request["params"], request["units"])
    except ValueError:
        return plan_receipt.receipt(key, "rejected", error="invalid_params")
    plan = {**request, "units": "mm", "params": params,
            "expected": flange_spec.expected(params)}
    return plan_receipt.receipt(key, "validated", plan=plan)


def main():
    cli = argparse.ArgumentParser(description="Validate a flange plan offline. Does not start NX.")
    cli.add_argument("source", help="UTF-8 JSON file or - for stdin")
    source = cli.parse_args().source
    try:
        if source == "-":
            raw = sys.stdin.buffer.read(16385)
        else:
            with open(source, "rb") as stream:
                raw = stream.read(16385)
    except OSError:
        print("Cannot read input", file=sys.stderr)
        return 1
    result = evaluate(raw)
    print(json.dumps(result, allow_nan=False, separators=(",", ":")))
    return 0 if result["status"] == "validated" else 2


if __name__ == "__main__":
    sys.exit(main())
