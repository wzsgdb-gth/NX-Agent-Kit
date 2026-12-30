"""Diff a local V1 catalog against actual V2 registrations, without loading a V1 service."""
import argparse
import asyncio
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))


def names(values):
    if any(not isinstance(v, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,127}", v)
           for v in values):
        raise ValueError("invalid field name")
    return set(values)


def fields(spec):
    if not isinstance(spec, dict) or spec.get("type", "object") != "object":
        raise ValueError("expected object input")
    props, required = spec.get("properties"), spec.get("required", [])
    if not isinstance(props, dict) or not isinstance(required, list):
        raise ValueError("invalid input schema")
    keys, needs = names(props), names(required)
    if not needs <= keys or len(needs) != len(required):
        raise ValueError("inconsistent required fields")
    return keys, needs


def compare(rows, contract):
    if not contract["ok"] or type(rows) is not list or not 1 <= len(rows) <= 4096:
        raise ValueError("invalid catalog")
    current = {k: (role, schema) for role, tools in contract["roles"].items()
               for k, schema in tools.items()}
    results = {}
    for row in rows:
        if type(row) is not dict or ("name" in row) == ("tool_id" in row):
            raise ValueError("ambiguous source entry")
        key = row.get("name", row.get("tool_id"))
        names([key])
        if key in results:
            raise ValueError("duplicate tool")
        old = row.get("inputSchema") if "name" in row else row.get("input_schema")
        if key not in current:
            results[key] = {"status": "no_exact_name"}
        else:
            role, new = current[key]
            if old is None:
                results[key] = {"status": "schema_unknown", "role": role}
                continue
            prev, req = fields(old)
            now, must = fields(new)
            results[key] = {
                "role": role, "status": "fields_differ" if (prev, req) != (now, must)
                else "same_fields_only",
                "added": sorted(now - prev), "removed": sorted(prev - now),
                "newly_required": sorted(must - req), "no_longer_required": sorted(req - must),
            }
    return {
        "schema": 1, "cutover_allowed": False, "behavior_verified": False,
        "count": len(results), "same_name": sum(key in current for key in results),
        "tools": results,
    }


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def main():
    import core_contract
    import serve

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    args = parser.parse_args()
    try:
        with args.catalog.open("rb") as stream:
            raw = stream.read(4194305)
        if len(raw) > 4194304:
            raise ValueError("oversize catalog")
        rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
        contract = asyncio.run(core_contract.audit(
            serve.ROLES, serve.create, (HERE / "README.md").read_text(encoding="utf-8-sig"),
            (HERE / "MIGRATION.md").read_text(encoding="utf-8-sig")))
        print(json.dumps(compare(rows, contract), sort_keys=True, indent=2))
    except (OSError, ValueError, RecursionError, TypeError, KeyError):
        parser.exit(2, "Invalid catalog or V2 registration mismatch\n")


if __name__ == "__main__":
    main()
