"""Compare pinned V1 signatures and V2 registrations without launching NX or clients."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))

import audit_workbuddy_inputs as registry
import replacement_inventory as legacy


def compare(source, menus, previous, compact, diff):
    by_name = {}
    for role, tools in menus.items():
        for name, schema in tools.items():
            if name in by_name:
                raise ValueError("ambiguous native registration: " + name)
            by_name[name] = role, schema
    if not source.keys() <= by_name.keys():
        raise ValueError("missing native registration")
    selected = set()
    for server, names in compact.items():
        role = server.removeprefix("nxak2_")
        if role not in menus or not set(names) <= menus[role].keys() or len(set(names)) != len(names):
            raise ValueError("invalid compact menu")
        selected.update(names)

    rows = {}
    for name, old in sorted(source.items()):
        role, schema = by_name[name]
        delta = diff(old, schema, role)
        match = delta["structure"]["equal"]
        item = previous.get(name)
        # Standalone adapters are declarations. Do not count them as registered MCP tools.
        paths = [] if not item else [p for p in item["matching_inputs"] if p != "standalone_adapter"]
        if item and match != ("native" in paths):
            raise ValueError("native audit mismatch: " + name)
        rows[name] = dict(role=role, compact=name in selected, native_input_equal=match,
                          native_diff=None if match else delta, runtime_matching_paths=paths,
                          v1_scope=item["scope"] if item else "api",
                          semantic_review=item["semantic_review"] if item else None)
    return rows


def run():
    return _audit_catalog(legacy.ROOT / "docs/tools.json")


def _audit_catalog(catalog):
    root = legacy.ROOT
    prior = legacy.run(catalog)
    import core_migration
    import nx_profile_candidate
    import serve
    import workbuddy_runtime
    from verify_workbuddy import API

    code = root / "v2"
    if Path(nx_profile_candidate.__file__).resolve().parent != code:
        raise ValueError("mixed profile module")
    runtime, digest = core_migration.read_catalog(catalog)
    if (digest not in legacy.BASELINE_DIGESTS or digest != prior["baseline_sha256"]
            or runtime.keys() & API.keys()):
        raise ValueError("V1 catalog mismatch")
    menus = {role: registry.registered(serve.create(role, code, code / "unused.sqlite"))
             for role in serve.ROLES}
    rows = compare(runtime | API, menus, prior["tools"], nx_profile_candidate.COMPACT,
                   core_migration.diff)
    unmatched = [name for name in sorted(runtime) if not rows[name]["runtime_matching_paths"]]
    summary = dict(
        schema="nxak.registration-audit/1", scope="offline_input_contracts",
        catalog_sha256=digest, v1_runtime=len(runtime), v1_api=len(API),
        native_roles=len(menus), native_registrations=sum(map(len, menus.values())),
        compact_tools=sum(map(len, nx_profile_candidate.COMPACT.values())),
        compact_v1_runtime_names=sum(rows[n]["compact"] for n in runtime),
        native_runtime_equal=sum(rows[n]["native_input_equal"] for n in runtime),
        native_api_equal=sum(rows[n]["native_input_equal"] for n in API),
        workbuddy_runtime_equal=sum("workbuddy_runtime" in rows[n]["runtime_matching_paths"]
                                    for n in runtime),
        workbuddy_api_equal=len(prior["offline_api_matches"]),
        runtime_equal_any=len(runtime) - len(unmatched),
        unmatched=unmatched, unmatched_by_role=dict(Counter(rows[n]["role"] for n in unmatched)),
        visible_verified=False, behavior_verified=False)
    # Inspect the two same-name submit functions independently. Never call either.
    key = "nx_background_submit"
    background = menus["background"][key]["properties"]
    wb = registry.registered(workbuddy_runtime.create(code, live=True))[key]["properties"]
    summary["submit"] = dict(background_fields=sorted(background), shapes=background["shape"]["enum"],
                             workbuddy_runtime_fields=sorted(wb))
    # Report compatibility separately from the unchanged native and WorkBuddy contracts.
    import migration_schema
    matched = set()
    for role in serve.LEGACY_ROLES:
        adapter = registry.registered(serve.create(role, code, code / "unused.sqlite"))
        for key in adapter.keys() & runtime.keys():
            if key not in unmatched or key in matched:
                raise ValueError("unexpected adapter overlap: " + key)
            if not migration_schema.compare(runtime[key], adapter[key])["equal"]:
                raise ValueError("V1 adapter input drift: " + key)
            rows[key]["optional_input_adapter"] = role
            matched.add(key)
    summary.update(optional_matches=len(matched), remaining_after_adapters=sorted(set(unmatched)-matched),
                   runtime_equal_including_optional=len(runtime)-len(unmatched)+len(matched))
    return dict(summary=summary, tools=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--full", action="store_true", help="include per-tool input differences")
    args = parser.parse_args()
    report = run()
    print(json.dumps(report if args.full else report["summary"], sort_keys=True, indent=2))
