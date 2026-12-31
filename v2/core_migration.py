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
import release_scope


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


def read_catalog(path):
    with path.open("rb") as stream:
        raw = stream.read(4194305)
    if len(raw) > 4194304:
        raise ValueError("oversize catalog")
    rows = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                      parse_float=finite, parse_constant=finite)
    if type(rows) is dict:
        if (set(rows) - {"tools", "_meta", "nextCursor"} or "tools" not in rows
                or rows.get("nextCursor") is not None):
            raise ValueError("expected a complete tools list")
        rows = rows["tools"]
    return parse(rows), hashlib.sha256(raw).hexdigest()


def release_audit(inventory, allowed, observed, contract):
    catalog, catalog_hash = read_catalog(inventory)
    policy, policy_hash = read_catalog(allowed)
    listing, listing_hash = read_catalog(observed)
    scope = release_scope.compare(catalog, policy, listing)
    result = dict(schema=3, cutover_allowed=False, behavior_verified=False, release=scope,
                  sha256=dict(inventory=catalog_hash, allowed=policy_hash, observed=listing_hash))
    if not scope["ready_for_review"] or contract is None:
        return result
    native = report(listing, contract, adapters())
    result["native"] = native
    roles = {}
    for role, tools in contract["roles"].items():
        selected = sorted(tools.keys() & policy.keys())
        if selected:
            roles[role] = dict(selected=selected, excluded=sorted(tools.keys() - policy.keys()),
                               only_args=[arg for name in selected for arg in ("--only", name)])
    result["roles"] = roles
    result["no_native_match"] = sorted(name for name, row in native["tools"].items()
                                       if row["status"] == "no_exact_name")
    return result


def audit(paths, contract):
    if not 1 <= len(paths) <= 8:
        raise ValueError("expected 1 to 8 catalogs")
    standalone = adapters()
    reports, known, conflicts, incomplete = [], {}, set(), set()
    for index, path in enumerate(paths, 1):
        source, digest = read_catalog(path)
        for key, old in source.items():
            if old is None:
                incomplete.add(key)
            elif not migration_schema.compare(known.setdefault(key, old), old)["equal"]:
                conflicts.add(key)
        reports.append(dict(report(source, contract, standalone), catalog_index=index,
                            sha256=digest))
    if len(reports) == 1:
        return reports[0]
    return dict(schema=2, cutover_allowed=False, behavior_verified=False,
                unique_names=len(set(known) | incomplete), schema_conflicts=sorted(conflicts),
                missing_schema_in_any=sorted(incomplete), catalogs=reports)


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("duplicate key")
    return dict(pairs)


async def verify_menus(result, contract):
    """Check the generated selections on fresh stdio servers. Never call tools."""
    from datetime import timedelta
    from tempfile import TemporaryDirectory
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    if not result["release"]["ready_for_review"] or result["no_native_match"]:
        return False
    verified = []
    for role, selection in result["roles"].items():
        if role == "api":  # This role needs an explicit installation. Never guess one.
            return False
        args = ["-I", "-B", str(HERE / "serve.py"), role, *selection["only_args"]]
        try:
            with TemporaryDirectory(prefix="nxak-menu-") as home:
                env = {k: home for k in ("HOME", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "TEMP", "TMP")}
                params = StdioServerParameters(command=sys.executable, cwd=home, args=args, env=env)
                async with asyncio.timeout(35):
                    async with stdio_client(params) as streams:
                        async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=20)) as client:
                            await client.initialize()
                            page = await client.list_tools()
                            if (page.nextCursor is not None or
                                    sorted(t.name for t in page.tools) != selection["selected"]):
                                return False
                            for tool in page.tools:
                                expected = contract["roles"][role][tool.name]
                                if not migration_schema.compare(expected, tool.inputSchema)["equal"]:
                                    return False
                            verified.extend(selection["selected"])
        except Exception:
            return False
    return sorted(verified) == sorted(result["native"]["tools"])


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("catalog", type=Path, nargs="+")
    parser.add_argument("--adapters-only", action="store_true",
                        help="compare only bundled standalone inputs, without MCP")
    parser.add_argument("--release", action="store_true",
                        help="expect inventory, release allowlist and complete observed listing")
    parser.add_argument("--scope-only", action="store_true", help="check release names without MCP")
    parser.add_argument("--verify-menus", action="store_true",
                        help="start selected native roles and compare stdio listings only")
    args = parser.parse_args()
    if args.verify_menus and (not args.release or args.scope_only):
        parser.error("--verify-menus needs --release and the full package")
    if args.release and (len(args.catalog) != 3 or args.adapters_only):
        parser.error("--release requires inventory, allowed and observed files, without --adapters-only")
    if args.scope_only and not args.release:
        parser.error("--scope-only requires --release")
    try:
        contract = None
        if not args.adapters_only and not args.scope_only:
            import core_contract
            import serve
            contract = asyncio.run(core_contract.audit(
                serve.ROLES, serve.create, (HERE / "README.md").read_text(encoding="utf-8-sig"),
                (HERE / "MIGRATION.md").read_text(encoding="utf-8-sig")))
        result = release_audit(*args.catalog, contract) if args.release else audit(args.catalog, contract)
        if args.verify_menus:
            result["menus_verified"] = asyncio.run(verify_menus(result, contract))
        print(json.dumps(result, sort_keys=True, indent=2))
        if args.verify_menus and not result["menus_verified"]:
            parser.exit(2)
        if args.release and not result["release"]["ready_for_review"]:
            parser.exit(2)
    except ImportError:
        hint = "--scope-only" if args.release else "--adapters-only"
        parser.exit(2, f"Native audit requires full V2 and SDK. Try {hint}.\n")
    except (OSError, ValueError, RecursionError, TypeError, KeyError):
        parser.exit(2, "Invalid catalog or V2 registration mismatch\n")


if __name__ == "__main__":
    main()
