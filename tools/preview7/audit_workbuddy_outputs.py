"""Audit WorkBuddy runtime result declarations. Never treat a queued write as V1 success."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import sys


def compare_outputs(old, new, normalize):
    if old is None or new is None:
        return "undeclared"
    left, right = normalize(old), normalize(new)
    if not isinstance(left, dict) or not isinstance(right, dict):
        raise ValueError("expected object schemas")
    if left != right:
        return "different"
    if (left.get("type") == ["object"] and not left.get("properties")
            and left.get("additionalProperties", True) is True
            and set(left) <= {"type", "properties", "additionalProperties"}):
        return "generic_object"
    return "same_structure"


def audit(package, catalog):
    code = package.resolve(strict=True) / "v2"
    if not code.is_dir() or code.resolve() != code:
        raise ValueError("unexpected package")
    sys.path.insert(0, str(code))
    import core_migration as migration
    import migration_schema as schema
    import workbuddy_runtime as runtime
    for module in (migration, schema, runtime):
        if Path(module.__file__).resolve().parent != code:
            raise ValueError("mixed packages")
    with catalog.open("rb") as stream:
        raw = stream.read(4194305)
    if len(raw) > 4194304:
        raise ValueError("oversize catalog")
    rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=migration.unique,
                      parse_float=migration.finite, parse_constant=migration.finite)
    if not isinstance(rows, list) or any(not isinstance(r, dict) or "name" not in r for r in rows):
        raise ValueError("expected V1 tool records")
    inputs = migration.parse(rows)
    app = runtime.create(code, live=True, inspect=True, model=True, edit=True, queries=True)
    # Registrations only. No discovery, NX process or user session.
    tools = {t.name: t for t in app._tool_manager.list_tools()}
    records = {}
    for row in rows:
        name = row["name"]
        tool = tools.get(name)
        if tool is None or not inputs[name] or not schema.compare(inputs[name], tool.parameters)["equal"]:
            continue
        old = row.get("outputSchema")
        state = compare_outputs(old, tool.output_schema, schema._schema)
        records[name] = dict(classification=state, v1_required=(old or {}).get("required", []),
                             v1_closed=(old or {}).get("additionalProperties") is False)
    return dict(scope="registered_runtime_input_matches_only", input_matches=len(records),
                catalog_sha256=hashlib.sha256(raw).hexdigest(), tools=records,
                counts=dict(Counter(r["classification"] for r in records.values())),
                behavior_verified=False, cutover_allowed=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--catalog", type=Path, required=True)
    print(json.dumps(audit(**vars(parser.parse_args())), sort_keys=True, allow_nan=False))
