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
            or request["protocol"] != "nxak.plan/1" or request["operation"] not in ("flange", "shaft")
            or request["scope"] != "validate" or request["preview"] is not True
            or target != {"kind": "new_part", "revision": 0}
            or type(target["revision"]) is not int):
        return plan_receipt.receipt(key if plan_receipt.valid_id(key) else None,
                                    "rejected", error="invalid_request")
    try:
        spec = flange_spec
        if request["operation"] == "shaft":
            if __package__:
                from . import shaft_spec as spec
            else:
                import shaft_spec as spec
        params = spec.normalize(request["params"], request["units"])
    except ValueError:
        return plan_receipt.receipt(key, "rejected", error="invalid_params")
    plan = {**request, "units": "mm", "params": params,
            "expected": spec.expected(params)}
    return plan_receipt.receipt(key, "validated", plan=plan)


def read_source(source):
    if source == "-":
        return sys.stdin.buffer.read(16385)
    with open(source, "rb") as stream:
        return stream.read(16385)


def main():
    cli = argparse.ArgumentParser(description="Validate a flange or shaft plan offline. Does not start NX.")
    cli.add_argument("source", help="UTF-8 JSON file or - for stdin")
    source = cli.parse_args().source
    try:
        raw = read_source(source)
    except OSError:
        print("Cannot read input", file=sys.stderr)
        return 1
    result = evaluate(raw)
    print(json.dumps(result, allow_nan=False, separators=(",", ":")))
    return 0 if result["status"] == "validated" else 2


if __name__ == "__main__":
    sys.exit(main())
