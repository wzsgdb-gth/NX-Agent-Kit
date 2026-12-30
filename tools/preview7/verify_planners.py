"""Development-only comparison of two trusted checkouts. Never launch NX or MCP."""
import argparse
import ast
from functools import lru_cache
import importlib.util
import inspect
import json
import math
import random
from pathlib import Path
import sys


_TOOLS = {"nx_roller_conveyor_plan": "roller", "nx_sorting_cycle_plan": "sorting"}


def _module(path):
    spec = importlib.util.spec_from_file_location("_compare_" + path.stem, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@lru_cache(maxsize=1)
def _legacy(root):
    # Only these two pure functions are needed. The module initializer imports
    # NXOpen, which must never be run by this verifier.
    src = root / "src/nx_bootstrap/nx_ext.py"
    tree = ast.parse(src.read_bytes(), filename=str(src))
    names = {"_" + name for name in _TOOLS}
    tree.body = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    if (len(tree.body) != len(names) or {node.name for node in tree.body} != names
            or any(node.decorator_list for node in tree.body)):
        raise ValueError("unexpected V1 definitions")
    scope = {"__name__": "nx_bootstrap.nx_ext", "__file__": str(src)}
    exec(compile(tree, str(src), "exec", dont_inherit=True), scope)
    base = root / "third_party/nx12bridge/src"
    sys.path.insert(0, str(base))
    try:
        from nx_mcp import runtime
    finally:
        sys.path.pop(0)
    if Path(runtime.__file__).resolve() != base / "nx_mcp/runtime.py":
        raise ValueError("unexpected V1 runtime")
    return {name: scope["_" + name] for name in _TOOLS}, runtime.NXToolError


def legacy_call(legacy: Path, name: str, arguments: dict) -> dict:
    """Call an original planner, preserving its native argument errors."""
    planners, error = _legacy(Path(legacy).resolve(strict=True))
    planner = planners[name]
    try:
        result = planner(None, **arguments)
    except error as exc:
        return {"ok": False, "error": {"code": exc.code, "message": exc.message}}
    return {"ok": True, "result": result}


def _sorting_cases():
    cases = [{}, {"package_count": 1}, {"package_count": 100}, {"package_count": 101},
             {"package_count": 1000}, {"sensor_distance_mm": 0}, {"gap_mm": 0},
             dict(sensor_distance_mm=0, gap_mm=0, latency_s=1),
             dict(stroke_mm="1e2", return_speed_mm_s="900", latency_s="0", gap_mm="0.5"),
             dict(belt_speed_mm_s=125.25, package_length_mm=22.5, gap_mm=34, stroke_mm=5,
                  extend_speed_mm_s=75, return_speed_mm_s=130, hold_s=0.031, package_count=13),
             dict(belt_speed_mm_s=1e120, package_length_mm=1e121, stroke_mm=1e120,
                  extend_speed_mm_s=1e120, return_speed_mm_s=1e120, package_count=4),
             dict(belt_speed_mm_s=1e-120, package_length_mm=1e-119, gap_mm=0, sensor_distance_mm=0),
             dict(package_length_mm=1e308, gap_mm=1e308),
             dict(belt_speed_mm_s=1e-308), dict(extend_speed_mm_s=1e-308),
             dict(stroke_mm=1e-310, latency_s=0, hold_s=0),
             dict(hold_s=1e308, latency_s=1e308), dict(belt_speed_mm_s=1e308),
             dict(package_length_mm=1e-307, gap_mm=0),
             dict(package_length_mm=1e308, belt_speed_mm_s=1, package_count=1,
                  sensor_distance_mm=4e307),
             dict(package_count=0, hold_s=-1), dict(package_count=0, hold_s="bad")]
    # Integer-representable thresholds let both margins hit zero independently.
    for gap in (1.999, 2, 2.001):
        for distance in (0.999, 1, 1.001):
            cases.append(dict(belt_speed_mm_s=2, package_length_mm=2, gap_mm=gap,
                              sensor_distance_mm=distance, stroke_mm=1, extend_speed_mm_s=1,
                              return_speed_mm_s=1, latency_s=0, hold_s=0, package_count=3))
    for name in ("belt_speed_mm_s", "package_length_mm", "gap_mm", "sensor_distance_mm",
                 "stroke_mm", "extend_speed_mm_s", "return_speed_mm_s", "latency_s", "hold_s"):
        cases.extend({name: value} for value in (0, -1, True, None, [], "bad", "NaN", "-Infinity", "1e999"))
    cases.extend({"package_count": v} for v in (0, -1, 1001, True, 5.0, "5", None))
    return cases


def _timing(args, result):
    count = args.get("package_count", 5)
    rows = result["schedule"]
    if (result["physical_sorting_verified"] is not False or len(rows) != count
            or result["timing_feasible"] is not (not result["warnings"])):
        raise ValueError("unexpected sorting scope")
    for i, row in enumerate(rows):
        if (type(row["package"]) is not int or row["package"] != i+1
                or not math.isclose(row["sensor_front_time_s"], i*result["arrival_interval_s"],
                                    rel_tol=1e-12)):
            raise ValueError("unexpected sorting schedule")


def _unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError("duplicate key")
    return value


def _schemas(legacy, folder):
    tools = json.loads((legacy / "docs/tools.json").read_bytes(), object_pairs_hook=_unique)
    planners, _ = _legacy(legacy)
    for name, stem in _TOOLS.items():
        old, = [item for item in tools if item["name"] == name]
        current = json.loads((folder / (stem + ".json")).read_bytes(), object_pairs_hook=_unique)
        if json.dumps(old, sort_keys=True, allow_nan=False) != json.dumps(current, sort_keys=True, allow_nan=False):
            raise ValueError("schema drift " + name)
        properties = current["inputSchema"]["properties"]
        defaults = {key: param.default for key, param in inspect.signature(planners[name]).parameters.items()
                    if key != "self"}
        if defaults != {key: spec["default"] for key, spec in properties.items()}:
            raise ValueError("source defaults differ " + name)


def _generated(stem, seed):
    rng = random.Random(seed)
    if stem == "roller":
        dimensions = ["roller_diameter_mm", "surface_speed_mm_s", "duration_s", "reduction_ratio"]
        count = "sample_count"
    else:
        dimensions = ["belt_speed_mm_s", "package_length_mm", "gap_mm", "sensor_distance_mm",
                      "stroke_mm", "extend_speed_mm_s", "return_speed_mm_s", "latency_s", "hold_s"]
        count = "package_count"
    for _ in range(300):
        values = {key: rng.uniform(.001, 2000 if "speed" in key else 500) for key in dimensions}
        values[count] = rng.randint(2, 100)
        if stem == "roller":
            values["surface_speed_mm_s"] *= rng.choice([-1, 1])
            values["transmission"] = rng.choice(["open_belt", "crossed_belt", "chain", "external_gear_pair"])
        yield values


def verify(legacy, package):
    legacy = Path(legacy).resolve(strict=True)
    package = Path(package).resolve(strict=True)
    folder = package / "tools/preview7"
    parity = _module(Path(__file__).resolve().with_name("parity.py"))
    _schemas(legacy, folder)
    summaries = {}
    for name, stem in _TOOLS.items():
        adapter = _module(folder / (stem + "_adapter.py"))
        if Path(sys.modules["planning"].__file__).resolve() != package / "v2/planning.py":
            raise ValueError("unexpected V2 planning module")
        cases = parity.cases() if stem == "roller" else _sorting_cases()
        valid = errors = 0
        for index, args in enumerate(cases):
            try:
                old = legacy_call(legacy, name, args)
                new = adapter.call(args.copy())
                json.dumps(new, allow_nan=False)
                if stem == "roller":
                    parity.compare(args, old, new)
                else:
                    parity._same(old, new, "reply")
                    if old["ok"]:
                        _timing(args, new["result"])
                if old["ok"]:
                    valid += 1
                else:
                    errors += 1
            except Exception as exc:
                raise ValueError("comparison failed %s case %d" % (name, index)) from exc
        if not valid or not errors:
            raise ValueError("missing coverage")
        generated = 0
        for args in _generated(stem, 713):
            old = legacy_call(legacy, name, args)
            if not old["ok"] or adapter.call(args.copy()) != old:
                raise ValueError("comparison failed %s generated %d" % (name, generated))
            generated += 1
        summaries[name] = dict(cases=len(cases), valid=valid, argument_errors=errors,
                               generated_exact=generated, schema_match=True)
    return dict(status="matched", tools=summaries, nx_started=False, scope="offline_planner_parity")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--legacy", required=True, type=Path)
    cli.add_argument("--package", required=True, type=Path)
    args = cli.parse_args()
    try:
        print(json.dumps(verify(args.legacy, args.package), allow_nan=False))
    except Exception as error:
        reason = str(error) if type(error) is ValueError and str(error).startswith(
            ("comparison failed ", "schema drift ", "source defaults differ ")) else "check_sources"
        print(json.dumps(dict(status="unconfirmed", error=reason)))
        sys.exit(2)
