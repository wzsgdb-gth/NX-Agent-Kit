"""Read-only multi-installation acceptance. No client edits, NX launch, or live calls."""
import argparse
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory


def require(condition, reason):
    if not condition:
        raise RuntimeError(reason)


def reject(operation, *args, **kwargs):
    try:
        operation(*args, **kwargs)
    except ValueError:
        return
    raise RuntimeError("ambiguous or stale installation accepted")


def check_routes(rows, select):
    require(len(rows) >= 2 and all(r["runner_present"] is True for r in rows),
            "provide two distinct runner installations")
    require(len({r["fingerprint"] for r in rows}) == len(rows), "duplicate pin")
    reject(select, rows)
    stale = next(format(i, "064x") for i in range(len(rows) + 1)
                 if format(i, "064x") not in {r["fingerprint"] for r in rows})
    reject(select, rows, stale)
    for row in rows:
        for order in (rows, list(reversed(rows))):
            require(select(order, row["fingerprint"]) == row, "wrong pinned installation")
        reject(select, [r for r in rows if r != row], row["fingerprint"])


def check_config(config, root):
    servers = config["mcpServers"]
    require({"nxak2_runtime", "nxak2_background", "nxak2_adapt"} <= servers.keys(),
            "incomplete installation configuration")
    for server in servers.values():
        args = server["args"]
        require(args.count("--root") == 1 and args[args.index("--root")+1:][:1] == [str(root)],
                "cross-installation configuration")


def run(package, versions):
    require(len(versions) >= 2 and len(set(versions)) == len(versions), "distinct versions required")
    source = package.resolve(strict=True) / "v2"
    sys.path.insert(0, str(source))
    import adapt
    import adapt_local
    import background_route
    import serve
    import workbuddy_api
    import workbuddy_runtime
    for module in (adapt, adapt_local, background_route, serve, workbuddy_api, workbuddy_runtime):
        require(Path(module.__file__).resolve().parent == source, "mixed engines")
    roots = [adapt.select_build(v) for v in versions]
    require(len(set(roots)) == len(versions), "versions resolve to same installation")
    reject(adapt.config)
    inventory = adapt_local.model.dispatch.compat_inventory
    rows = inventory.scan(roots)
    check_routes(rows, background_route.select)
    by_path = {Path(r["root"]): r for r in rows}
    require(set(by_path) == set(roots), "different inventory")
    results = []
    with TemporaryDirectory(prefix="nxak-route767-") as folder:
        for requested, root in zip(versions, roots):
            row = by_path[root]
            runner = adapt.nx_process.runner(root)
            build = workbuddy_api.build_number(root)
            require(build and build == adapt.dc_mcp._build(runner)
                    and (build == row["version"] or build.startswith(row["version"] + "."))
                    and (build == requested or build.startswith(requested + "."))
                    and adapt.select_build(build) == root, "binary build disagreement")
            key = serve.installation_id(root)
            check_config(adapt.config(root, background=True), root)
            other = next(p for p in roots if p != root)
            reject(adapt.config, root, probe=dict(selection="unique", installations=[
                dict(installation_id=serve.installation_id(other))]))
            db = Path(folder) / (key + ".sqlite")
            api = workbuddy_api.create(root, db)
            env = api._tool_manager.get_tool("dev_environment").fn()
            require(env["selected_id"] == "nx-" + key + "-" + build and env["build"] == build
                    and Path(env["root"]) == root, "wrong API route")
            runtime = workbuddy_runtime.create(root, background=True, live=True, inspect=True, model=True,
                                              queries=True, edit=True, legacy_model=True, constraints=True)
            background = serve.create("background", root, None)
            require(key == runtime.expected == api.expected == background.expected
                    and runtime.pin is not None and runtime.root == root, "server binding disagreement")
            results.append(dict(build=build, selected_id=env["selected_id"], runner_bound=True,
                                api_runtime_background_agree=True))
    require(len({r["selected_id"] for r in results}) == len(results), "shared installation ID")
    require(inventory.scan(roots) == rows, "installation changed during check")
    return dict(installations=results, ambiguous_rejected=True, stale_rejected=True,
                nx_started=False, client_modified=False, live_session_checked=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--package", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--version", action="append")
    args = parser.parse_args()
    print(json.dumps(run(args.package, args.version or ["1872", "2612"]), allow_nan=False))
