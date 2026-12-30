"""Opt-in MVP-001.1 inputs with V2 outputs, isolated drafts and manual review."""
import argparse
from pathlib import Path
import sys
from typing import Annotated, Literal

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from pydantic import Field, StrictBool, StrictFloat

import serve
import task_journal as tasks
from task_tools import XY
from workshop import DIGEST


class ReleaseMenu(serve.StrictMenu):
    async def call_tool(self, name, arguments):
        # FastMCP can decode JSON inside strings before strict model validation.
        for key, value in (arguments or {}).items():
            if key in ("save", "reverse") and type(value) is not bool:
                raise ValueError("expected a JSON boolean")
            if key in ("distance", "start_offset", "tolerance", "expected_volume"):
                if key == "expected_volume" and value is None:
                    continue
                if type(value) not in (int, float):
                    raise ValueError("expected a JSON number")
        return await super().call_tool(name, arguments)


class Point2D(XY):
    """Keep the original input reference name while retaining strict XY validation."""


def create(root, part=None, snapshot=None):
    root = Path(root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("select an NX installation directory")
    if part is not None and snapshot is not None:
        raise ValueError("bind a filename or a STEP snapshot in separate processes")
    if snapshot is not None and not DIGEST.fullmatch(snapshot):
        raise ValueError("expected nx_measure snapshot")
    binding = tasks.file_binding(dict(op="save", path=part)) if part is not None else None
    app = ReleaseMenu("nxak_v2_mvp001_1")
    app.expected = serve.installation_id(root)
    roles = {}

    def native(role, name):
        if role not in roles:
            roles[role] = serve.create(role, root, None)
        tool = roles[role]._tool_manager.get_tool(name)
        if tool is None:
            raise RuntimeError("missing native tool " + name)
        return tool

    # Only expose explicitly selected functions. All sketch calls share one draft store.
    for role, name in (
        ("runtime", "nx_status"), ("session", "nx_release"),
        ("inspect", "nx_list_bodies"), ("geometry", "nx_check_body"),
        ("files", "nx_open_part"), ("sketch", "nx_finish_sketch"),
    ):
        tool = native(role, name)
        app.add_tool(tool.fn, name=name, description=tool.description)

    new = native("files", "nx_create_part").fn
    sketch = native("sketch", "nx_create_sketch").fn
    rectangle = native("sketch", "nx_sketch_rectangle").fn
    extrude = native("sketch", "nx_extrude").fn
    export = native("exchange", "nx_export_step").fn

    @app.tool()
    def nx_create_part(path: str, units: Literal["mm", "inch"] = "mm") -> dict[str, object]:
        """Stage a new metric test .prt for review. Inch requests are rejected."""
        if units != "mm":
            raise ValueError("only mm is supported, no automatic unit conversion")
        return new(path, units)

    def bound_task(op):
        if binding is None:
            raise ValueError("restart with --part and an explicit test .prt filename")
        expected = dict(binding, operation=op)
        return tasks.stage(dict(op=op, path=part), expected_file=expected)

    @app.tool()
    def nx_save_part() -> dict[str, object]:
        """Stage save for the startup-bound test filename only. Review in NX."""
        return bound_task("save")

    @app.tool()
    def nx_close_part(save: StrictBool = True) -> dict[str, object]:
        """Only explicit false on a bound, saved, unmodified test part. No discard."""
        if save is not False:
            raise ValueError("save first, verify the receipt and rebind before close(save=false)")
        return bound_task("close")

    @app.tool()
    def nx_export_step(path: str) -> dict[str, object]:
        """Stage a new STEP export using the independently supplied live snapshot."""
        if snapshot is None:
            raise ValueError("restart with --snapshot from nx_measure for the selected part")
        return export(path, snapshot)

    @app.tool()
    def nx_create_sketch(
        plane: Literal["XY", "XZ", "YZ"] = "XY", name: str | None = None
    ) -> dict[str, object]:
        """Create an unnamed XY draft in memory. Other planes or names are rejected."""
        if plane != "XY" or name:
            raise ValueError("only unnamed XY drafts are supported")
        return sketch(plane)

    @app.tool()
    def nx_sketch_rectangle(
        sketch_id: str, corner1: Point2D, corner2: Point2D
    ) -> dict[str, object]:
        """Add a rectangle to the local draft using opposite corners in mm."""
        return rectangle(sketch_id, corner1, corner2)

    @app.tool()
    def nx_extrude(
        sketch_id: str,
        distance: Annotated[StrictFloat, Field(gt=0, allow_inf_nan=False)],
        reverse: StrictBool = False,
        start_offset: Annotated[StrictFloat, Field(ge=0, allow_inf_nan=False)] = 0.0,
        operation: Literal["create", "subtract"] = "create",
        target_body_id: str | None = None,
    ) -> dict[str, object]:
        """Stage an independent extrusion for review. No subtraction or target body."""
        if operation != "create" or target_body_id is not None:
            raise ValueError("only create without a target body is supported")
        return extrude(sketch_id, distance, reverse, start_offset)

    return app


async def check_inputs(app, path):
    """Check a complete local tools/list, without invoking any tool or NX."""
    from core_migration import read_catalog
    from migration_schema import compare

    expected, digest = read_catalog(path)
    current = {t.name: t.inputSchema for t in await app.list_tools()}
    shared = sorted(expected.keys() & current.keys())
    changed = [name for name in shared if expected[name] is None
               or not compare(expected[name], current[name])["equal"]]
    return dict(
        catalog_sha256=digest,
        matched=len(shared) - len(changed),
        changed=changed,
        missing=sorted(expected.keys() - current.keys()),
        extra=sorted(current.keys() - expected.keys()),
        inputs_match=not changed and current.keys() == expected.keys() and len(current) == 13,
        behavior_verified=False,
        cutover_allowed=False,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--part")
    parser.add_argument("--snapshot")
    parser.add_argument("--only", action="append")
    parser.add_argument("--check-inputs", type=Path)
    args = parser.parse_args()
    if args.check_inputs and (args.only or args.part is not None or args.snapshot is not None):
        parser.error("check the complete menu without file or snapshot bindings")
    server = create(args.root, args.part, args.snapshot)
    if args.check_inputs:
        import asyncio
        import json

        try:
            report = asyncio.run(check_inputs(server, args.check_inputs))
        except (ValueError, TypeError, OSError, RecursionError, OverflowError):
            parser.error("expected a complete tools/list JSON file")
        print(json.dumps(report, sort_keys=True))
        raise SystemExit(0 if report["inputs_match"] else 2)
    serve.restrict(server, args.only)
    server.run(transport="stdio")
