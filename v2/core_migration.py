"""Diff a local V1 catalog against actual V2 registrations, without loading a V1 service."""
import argparse
import asyncio
from collections import Counter
import hashlib
import math
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))


import migration_schema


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


def parse(rows):
    if type(rows) is not list or not 1 <= len(rows) <= 4096:
        raise ValueError("invalid catalog")
    if all(type(row) is str for row in rows):
        rows = [{"name": key} for key in rows]
    result = {}
    for row in rows:
        if type(row) is not dict or ("name" in row) == ("tool_id" in row):
            raise ValueError("ambiguous source entry")
        key = row.get("name", row.get("tool_id"))
        names([key])
        schema, other = ("inputSchema", "input_schema")
        if "tool_id" in row:
            schema, other = other, schema
        if key in result or other in row:
            raise ValueError("ambiguous tool")
        old = row.get(schema)
        if old is not None:
            migration_schema.compare(old, old)
        result[key] = old
    return result


def adapters():
    result = {}
    for stem, key in (("roller", "nx_roller_conveyor_plan"),
                      ("sorting", "nx_sorting_cycle_plan"), ("measure", "nx_measure")):
        row = json.loads((HERE.parent / "tools" / "preview7" / (stem + ".json")).read_bytes(),
                         object_pairs_hook=unique)
        if row["name"] != key or row["inputSchema"] is None:
            raise ValueError("wrong adapter")
        result.update(parse([row]))
    return result


def diff(old, new, role):
    if old is None:
        return {"status": "schema_unknown", "role": role}
    prev, req = fields(old)
    now, must = fields(new)
    return {
        "role": role, "status": "fields_differ" if (prev, req) != (now, must)
        else "same_fields_only",
        "added": sorted(now - prev), "removed": sorted(prev - now),
        "newly_required": sorted(must - req), "no_longer_required": sorted(req - must),
        "structure": migration_schema.compare(old, new),
    }


def compare(rows, contract):
    return report(parse(rows), contract, {})


def report(source, contract, standalone):
    current = {}
    if contract is not None:
        if contract["ok"] is not True:
            raise ValueError("registration mismatch")
        for role, tools in contract["roles"].items():
            for key, schema in tools.items():
                if key in current:
                    raise ValueError("duplicate registration")
                current[key] = (role, schema)
    results = {}
    for key, old in source.items():
        item = {"status": "no_exact_name"}
        if key in current:
            role, new = current[key]
            item = diff(old, new, role)
        adapter = None
        if key in standalone:
            adapter = diff(old, standalone[key], "measure" if key == "nx_measure" else "planners")
            if contract is None:
                item = adapter
            else:
                item["adapter"] = adapter
        if old is None:
            action = "capture_input_schema"
        elif adapter and adapter["structure"]["equal"]:
            action = "trial_saved_metric_snapshot" if key == "nx_measure" else "trial_compatible_planner"
        elif item.get("structure", {}).get("equal"):
            action = "verify_behavior"
        elif key in current or key in standalone:
            action = "review_input_changes"
        else:
            action = "retain_v1_missing"
        results[key] = dict(item, next_step=action)
    return {
        "schema": 1, "cutover_allowed": False, "behavior_verified": False,
        "scope": "standalone_adapters" if contract is None else "native",
        "count": len(results), "same_name": sum(key in (standalone if contract is None else current)
                                                for key in results),
        "next_steps": dict(Counter(row["next_step"] for row in results.values())),
        "tools": results,
    }


def finite(token):
    value = float(token)
    if not math.isfinite(value):
        raise ValueError("invalid number")
    return value


def audit(paths, contract):
    if not 1 <= len(paths) <= 8:
        raise ValueError("expected 1 to 8 catalogs")
    standalone = adapters()
    reports, known, conflicts, incomplete = [], {}, set(), set()
    for index, path in enumerate(paths, 1):
        with path.open("rb") as stream:
            raw = stream.read(4194305)
        if len(raw) > 4194304:
            raise ValueError("oversize catalog")
        source = parse(json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                                  parse_float=finite, parse_constant=finite))
        for key, old in source.items():
            if old is None:
                incomplete.add(key)
            elif not migration_schema.compare(known.setdefault(key, old), old)["equal"]:
                conflicts.add(key)
        reports.append(dict(report(source, contract, standalone), catalog_index=index,
                            sha256=hashlib.sha256(raw).hexdigest()))
    if len(reports) == 1:
        return reports[0]
    return dict(schema=2, cutover_allowed=False, behavior_verified=False,
                unique_names=len(set(known) | incomplete), schema_conflicts=sorted(conflicts),
                missing_schema_in_any=sorted(incomplete), catalogs=reports)


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path, nargs="+")
    parser.add_argument("--adapters-only", action="store_true",
                        help="compare only bundled standalone inputs, without MCP")
    args = parser.parse_args()
    try:
        contract = None
        if not args.adapters_only:
            import core_contract
            import serve
            contract = asyncio.run(core_contract.audit(
                serve.ROLES, serve.create, (HERE / "README.md").read_text(encoding="utf-8-sig"),
                (HERE / "MIGRATION.md").read_text(encoding="utf-8-sig")))
        print(json.dumps(audit(args.catalog, contract), sort_keys=True, indent=2))
    except ImportError:
        parser.exit(2, "Native audit requires full V2 and SDK. Try --adapters-only.\n")
    except (OSError, ValueError, RecursionError, TypeError, KeyError):
        parser.exit(2, "Invalid catalog or V2 registration mismatch\n")


if __name__ == "__main__":
    main()
