"""Read a saved metric part without exposing a live NX session."""
import argparse
import asyncio
import json
import math
from pathlib import Path
import secrets
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE))
import measure
import solid_capture


def number(value):
    if type(value) not in (int, float) or value < 0 or not math.isfinite(value):
        raise ValueError("expected finite nonnegative number")
    return value


def check(body, expected_volume=None, tolerance=0.001):
    tolerance = number(tolerance)
    volume = body["uf_volume_mm3"]
    bounds = body["bbox_mm"]
    matches = None if expected_volume is None else abs(volume - number(expected_volume)) <= tolerance
    return dict(volume_mm3=volume, area_mm2=body["uf_area_mm2"], bbox_mm=bounds.copy(),
                size_mm=[hi - lo for lo, hi in zip(bounds[:3], bounds[3:], strict=True)],
                face_count=body["faces"], edge_count=body["edges"],
                expected_volume_mm3=expected_volume, volume_matches=matches,
                scope="mass_and_bounds_only_not_feature_health")


class Snapshot:
    def __init__(self, root, part, sha256):
        before = measure.pinned_part(part, sha256)
        row = measure.local_check.choose(root)
        if not row["runner_present"]:
            raise ValueError("missing runner")
        identity, report = solid_capture.capture(Path(row["root"]), part, inspection=True)
        measure.local_check.assert_same(row)
        if identity != before:
            raise ValueError("changed inspection input")
        solid_capture.validate_inspection(report)
        self.stale = False
        self.part, self.identity = part, before
        self.version = row["version"]
        self.part_id = "snapshot_" + secrets.token_hex(16)
        self.bodies = {"body_" + secrets.token_hex(16): body for body in report["bodies"]}
        if len(self.bodies) != report["count"]:
            raise ValueError("ambiguous snapshot")
        self.validate()

    def validate(self):
        try:
            if not self.stale and measure._snapshot(self.part) == self.identity:
                return
        except (ValueError, OSError, RuntimeError):
            pass
        self.stale = True
        raise ValueError("source changed or unavailable, recapture the part")

    def query(self, name, args):
        self.validate()
        if type(args) is not dict:
            raise ValueError("expected arguments")
        if name == "nx_snapshot_status" and not args:
            return dict(status="ready", source="saved_part", live_session=False,
                        nx_version=self.version, part_id=self.part_id, units="mm",
                        sha256=self.identity[-1], count=len(self.bodies))
        if name == "nx_list_bodies" and not args:
            rows = [dict(id=key, kind="body", name=b["name"], part_id=self.part_id)
                    for key, b in self.bodies.items()]
            return dict(status="success", objects=rows, message=f"Found {len(rows)} body(s).")
        if name == "nx_check_body" and args.keys() <= {"body_id", "expected_volume", "tolerance"}:
            key = args.get("body_id")
            if type(key) is not str or key not in self.bodies:
                raise ValueError("select a body from this snapshot")
            return check(self.bodies[key], args.get("expected_volume"), args.get("tolerance", 0.001))
        raise ValueError("unknown snapshot request")

    def read(self):
        result = self.query("nx_snapshot_status", {})
        result["bodies"] = [dict(name=b["name"], **check(b)) for b in self.bodies.values()]
        del result["part_id"]
        self.validate()
        return result


def declarations():
    empty = {"type": "object", "properties": {}, "additionalProperties": False}
    return {
        "nx_snapshot_status": ("Saved metric part only. No live NX connection.", empty),
        "nx_list_bodies": ("List solids in this saved snapshot. IDs expire with the service.", empty),
        "nx_check_body": ("Check one snapshot solid. Absolute volume tolerance in mm³. No feature checks.",
                          {"type": "object", "required": ["body_id"], "additionalProperties": False,
                           "properties": {"body_id": {"type": "string"},
                                          "expected_volume": {"type": ["number", "null"], "minimum": 0},
                                          "tolerance": {"type": "number", "minimum": 0, "default": 0.001}}}),
    }


async def serve(snapshot):
    from mcp import types
    from mcp.server import Server
    from mcp.server.stdio import stdio_server
    server = Server("nxak-saved-inspection")

    @server.list_tools()
    async def listing():
        return [types.Tool(name=name, description=desc, inputSchema=spec)
                for name, (desc, spec) in declarations().items()]

    @server.call_tool()
    async def call(name, arguments):
        data = snapshot.query(name, arguments)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(data, allow_nan=False))],
            structuredContent=data, _meta={"nxak/source": "saved_part", "nxak/sha256": snapshot.identity[-1]})

    async with stdio_server() as (reader, writer):
        await server.run(reader, writer, server.create_initialization_options())


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("action", choices=["read", "serve"])
    cli.add_argument("--part", type=Path, required=True)
    cli.add_argument("--root", type=Path)
    cli.add_argument("--sha256")
    args = cli.parse_args()
    try:
        if args.action == "serve":
            import mcp.server.stdio  # Check optional transport before acquiring an NX license.
        snapshot = Snapshot(args.root, args.part, args.sha256)
        if args.action == "serve":
            asyncio.run(serve(snapshot))
        else:
            print(json.dumps(snapshot.read(), allow_nan=False))
        return 0
    except (ImportError, OSError, RuntimeError, TypeError, KeyError, ValueError, OverflowError):
        print(json.dumps(dict(status="unverified", retry_allowed=False)),
              file=sys.stderr if args.action == "serve" else sys.stdout)
        return 2


if __name__ == "__main__":
    sys.exit(main())
