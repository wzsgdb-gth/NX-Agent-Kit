"""Compare V1 input schemas with separate entry points in a trusted unpacked V2 package.

Run in a fresh Python process with -I -B. This imports V2 registration code.
The V1 catalog is data only. No listener probe, GUI, client edits or tool calls.
"""
import argparse
import asyncio
from collections import Counter
import importlib
import json
from pathlib import Path
import sys


PRIORITY = ("native", "workbuddy_runtime", "release_mcp", "workbuddy_sketch",
            "standalone_adapter")


def registered(app):
    # Deliberately bypass Runtime.list_tools: it would contact the live Journal.
    schemas = {}
    for tool in app._tool_manager.list_tools():
        if tool.name in schemas or not isinstance(tool.parameters, dict):
            raise ValueError("invalid registration")
        schemas[tool.name] = tool.parameters
    return schemas


def optional_sketch(code):
    script = code / "workbuddy_sketch.py"
    if not script.exists():
        return {}
    if not script.is_file() or script.resolve() != script:
        raise ValueError("invalid sketch entry point")
    module = importlib.import_module("workbuddy_sketch")
    if Path(module.__file__).resolve() != script:
        raise ValueError("mixed sketch registration")
    return {"workbuddy_sketch": registered(module.create(code))}


def difference(item):
    if item["added"] or item["removed"]:
        return "fields"
    if item["newly_required"] or item["no_longer_required"]:
        return "required"
    if item["structure"]["default_changes"]:
        return "defaults"
    return "structure"


def summarize(source, roles, menus, diff):
    priority = [path for path in PRIORITY if path in menus]
    rows = {}
    chosen = Counter()
    reasons = Counter()
    pending_roles = Counter()
    for name, old in sorted(source.items()):
        role = roles.get(name)
        matches = []
        changes = {}
        reason = None
        if old is None:
            reason = "schema_unknown"
        else:
            for path in priority:
                if name not in menus[path]:
                    continue
                change = diff(old, menus[path][name], role if path == "native" else path)
                if change["structure"]["equal"]:
                    matches.append(path)
                else:
                    changes[path] = change
            if not matches:
                reason = difference(next(iter(changes.values()))) if changes else "no_exact_name"
        preferred = matches[0] if matches else None
        if preferred:
            chosen[preferred] += 1
        else:
            reasons[reason] += 1
            pending_roles[role or "unassigned"] += 1
        rows[name] = dict(native_role=role, preferred=preferred, matching_paths=matches,
                          remaining_reason=reason, differences=changes)
    return dict(schema=1, scope="registered_input_schemas_only", priority=priority,
                cutover_allowed=False, behavior_verified=False, visibility_verified=False,
                catalog_count=len(source), preferred_counts={k: chosen[k] for k in priority},
                remaining_count=sum(reasons.values()), remaining_by_reason=dict(reasons),
                remaining_by_role=dict(pending_roles), tools=rows)


def run(package, catalog):
    package = package.resolve(strict=True)
    code = package / "v2"
    if not code.is_dir() or code.resolve() != code:
        raise ValueError("invalid package root")
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(code))
    import core_contract
    import core_migration
    import migration_schema
    import release_mcp
    import serve
    import workbuddy_runtime

    for module in (core_contract, core_migration, migration_schema, release_mcp,
                   serve, workbuddy_runtime):
        if Path(module.__file__).resolve().parent != code:
            raise ValueError("mixed package modules")

    source, digest = core_migration.read_catalog(catalog)
    contract = asyncio.run(core_contract.audit(
        serve.ROLES, serve.create, (code / "README.md").read_text(encoding="utf-8-sig"),
        (code / "MIGRATION.md").read_text(encoding="utf-8-sig")))
    if contract["ok"] is not True:
        raise ValueError("invalid native registrations")
    roles, native = {}, {}
    for role, tools in contract["roles"].items():
        for name, schema in tools.items():
            if name in roles:
                raise ValueError("duplicate native tool")
            roles[name], native[name] = role, schema
    extra = {}
    if (code / "workbuddy_inspect.py").is_file():
        extra["inspect"] = True
    if (code / "workbuddy_shapes.py").is_file():
        extra["model"] = True
    if (code / "workbuddy_queries.py").is_file():
        extra["queries"] = True
    if (code / "workbuddy_edit.py").is_file():
        extra["edit"] = True
    if (code / "sketch_constraints66.py").is_file():
        extra["constraints"] = True
    if (code / "workbuddy_profile663.py").is_file():
        extra["legacy_model"] = True
    runtime = workbuddy_runtime.create(code, live=True, background=False, gui=False, **extra)
    menus = dict(native=native, workbuddy_runtime=registered(runtime),
                 release_mcp=registered(release_mcp.create(code)),
                 standalone_adapter=core_migration.adapters())
    menus.update(optional_sketch(code))
    result = summarize(source, roles, menus, core_migration.diff)
    result["catalog_sha256"] = digest
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--package", required=True, type=Path)
    parser.add_argument("--catalog", required=True, type=Path)
    args = parser.parse_args()
    try:
        result = run(args.package, args.catalog)
        print(json.dumps(result, allow_nan=False, sort_keys=True, indent=2))
    except (ImportError, OSError, ValueError, RecursionError, TypeError, KeyError,
            AttributeError, RuntimeError) as exc:
        parser.exit(2, f"Input audit failed ({type(exc).__name__}). Check package and catalog.\n")


if __name__ == "__main__":
    main()
