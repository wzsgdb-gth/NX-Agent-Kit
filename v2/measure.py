"""Measure an isolated copy of one trusted saved metric NX part."""
import argparse
import asyncio
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
TOOLS = HERE.parent / "tools"
sys.path[:0] = [str(HERE), str(TOOLS / "preview2"), str(TOOLS / "preview7")]
import local_check
import solid_capture
import solid_values
import runner_path
import solid_compare
from measure_background import _snapshot


def pinned_part(part, sha256):
    if part.suffix.lower() != ".prt":
        raise ValueError("expected PRT")
    before = _snapshot(part)
    if sha256 is not None and (not re.fullmatch("[0-9a-fA-F]{64}", sha256)
                               or before[-1] != sha256.lower()):
        raise ValueError("different part")
    return before


def capture(root, part, sha256=None):
    before = pinned_part(part, sha256)
    row = local_check.choose(root)
    if not row["runner_present"]:
        raise ValueError("missing runner")
    identity, report = solid_capture.capture(Path(row["root"]), part)
    local_check.assert_same(row)
    if identity != before or _snapshot(part) != before:
        raise ValueError("changed during capture")
    solid_values.validate(report)
    return row, identity, report


def compare_saved(root, part, sha256=None, *, other_root=None, repeat=False):
    """Two independent launches. A failed capture never triggers another attempt."""
    if repeat == (other_root is not None) or (not repeat and root is None):
        raise ValueError("choose a repeat or two explicit installations")
    before = pinned_part(part, sha256)
    first = local_check.choose(root)
    second = first if repeat else local_check.choose(other_root)
    if not repeat and Path(first["root"]).samefile(Path(second["root"])):
        raise ValueError("same installation")
    installations = [first] if repeat else [first, second]
    for row in installations:
        if not row["runner_present"]:
            raise ValueError("missing runner")
        runner_path.select(Path(row["root"]))
    samples = []
    for row in (first, second):
        local_check.assert_same(row)
        if _snapshot(part) != before:
            raise ValueError("part changed before measurement")
        identity, report = solid_capture.capture(Path(row["root"]), part)
        if identity != before or _snapshot(part) != before:
            raise ValueError("part changed during measurement")
        solid_values.validate(report)
        local_check.assert_same(row)
        samples.append(report)
    if not repeat:
        local_check.assert_same(first)
    if _snapshot(part) != before:
        raise ValueError("part changed after measurement")
    result = solid_compare.compare(*samples)
    scope = ("repeat" if repeat else "different_installations_same_version"
             if first["version"] == second["version"] else "different_versions")
    status = "different"
    if result["equal"]:
        status = "matched" if result["left_count"] else "empty"
    return dict(protocol="nxak.measure-compare/1", status=status, scope=scope,
                installations=[dict(version=r["version"], fingerprint=r["fingerprint"])
                               for r in (first, second)],
                sha256=before[-1], units="mm", comparison=result,
                cutover_allowed=False, retry_allowed=False)


def query(part, identity, report, arguments):
    try:
        if _snapshot(part) != identity:
            raise ValueError()
    except (ValueError, RuntimeError, OSError):
        raise ValueError("snapshot unavailable, restart with a verified part") from None
    return solid_values.select(report, arguments)


async def serve(root, part, sha256):
    from mcp import types
    from mcp.server import Server
    from mcp.server.stdio import stdio_server

    schema = json.loads((TOOLS / "preview7/measure.json").read_bytes())
    if schema["name"] != "nx_measure":
        raise ValueError("unexpected tool")
    schema["description"] = (
        "测量服务启动时指定的毫米零件快照。省略 tags 取全部实体，只能使用本次快照的编号。"
        "体积 mm³、表面积 mm²、NX 返回的质量 kg、面数和边数。多体相加会重复计算重叠部分。")
    server = Server("nxak-part-measure")
    row, identity, report = capture(root, part, sha256)

    @server.list_tools()
    async def listing():
        return [types.Tool(**schema)]

    @server.call_tool()
    async def call(name, arguments):
        if name != "nx_measure":
            raise ValueError("unknown tool")
        data = query(part, identity, report, arguments)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(data, allow_nan=False))],
            structuredContent=data,
            _meta={"nxak/sha256": identity[-1], "nxak/units": "mm", "nxak/version": row["version"]})

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("action", choices=["read", "serve", "compare"])
    cli.add_argument("--root", type=Path)
    cli.add_argument("--part", type=Path, required=True)
    cli.add_argument("--sha256")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--other-root", type=Path, help="compare against another local NX installation")
    mode.add_argument("--repeat", action="store_true", help="measure twice with one installation")
    args = cli.parse_args()
    if (args.action == "compare") != (args.repeat or args.other_root is not None):
        cli.error("compare requires --repeat or --other-root, read and serve accept neither")
    if args.other_root is not None and args.root is None:
        cli.error("--other-root requires --root")
    try:
        if args.action == "compare":
            result = compare_saved(args.root, args.part, args.sha256,
                                   other_root=args.other_root, repeat=args.repeat)
            print(json.dumps(result, allow_nan=False))
            return 0 if result["status"] == "matched" else 2
        if args.action == "serve":
            asyncio.run(serve(args.root, args.part, args.sha256))
        else:
            row, identity, report = capture(args.root, args.part, args.sha256)
            print(json.dumps(dict(protocol="nxak.part-measure/1", status="measured", units="mm",
                                  version=row["version"], fingerprint=row["fingerprint"],
                                  sha256=identity[-1], result=query(args.part, identity, report, {})),
                             allow_nan=False))
        return 0
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, OverflowError,
            ImportError, subprocess.SubprocessError):
        print(json.dumps(dict(status="unverified", retry_allowed=False,
                              next_action="check_runtime_installation_and_metric_part")),
              file=sys.stderr if args.action == "serve" else sys.stdout)
        return 2


if __name__ == "__main__":
    sys.exit(main())
