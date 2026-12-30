"""Compare the independent saved-part service against a V1 two-cylinder baseline."""
import argparse
import asyncio
from datetime import timedelta
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def require(ok):
    if not ok:
        raise ValueError("saved inspection acceptance failed")


def compare(readings, baseline):
    require(len(readings) == baseline["count"] == len(baseline["bodies"]) == 2)
    errors = []
    for body, old, radius in zip(readings, baseline["bodies"], (5, 10), strict=True):
        require(body.keys() == old.keys())
        for field in body:
            if field in ("volume_mm3", "area_mm2"):
                require(math.isclose(body[field], old[field], rel_tol=0, abs_tol=1e-8))
            else:
                require(body[field] == old[field])
        require(abs(body["volume_mm3"] - math.pi * radius**2 * 10) <= 1e-8)
        require(body["size_mm"] == [2*radius, 2*radius, 10])
        errors.append(abs(body["volume_mm3"] - old["volume_mm3"]))
    return max(errors)


async def exercise(client, source, digest, baseline):
    await client.initialize()
    require(sorted(tool.name for tool in (await client.list_tools()).tools)
            == ["nx_check_body", "nx_list_bodies", "nx_snapshot_status"])

    async def invoke(name, args, reject=False):
        reply = await client.call_tool(name, args)
        if reject:
            require(reply.isError and reply.structuredContent is None)
            return
        require(not reply.isError and reply.meta["nxak/sha256"] == digest)
        require(reply.structuredContent == json.loads(reply.content[0].text))
        return reply.structuredContent

    status = await invoke("nx_snapshot_status", {})
    require(status["live_session"] is False and status["count"] == 2 and status["units"] == "mm")
    listing = await invoke("nx_list_bodies", {})
    require(listing == await invoke("nx_list_bodies", {}))
    readings = []
    for row in listing["objects"]:
        require(row["part_id"] == status["part_id"] and row["kind"] == "body")
        args = {"body_id": row["id"]}
        result = await invoke("nx_check_body", args)
        readings.append(dict(result, name=row["name"]))
        for expected, match in ((result["volume_mm3"], True), (0, False)):
            checked = await invoke("nx_check_body", dict(args, expected_volume=expected, tolerance=0))
            require(checked["volume_matches"] is match)
    error = compare(readings, baseline)
    for bad in ({"body_id": "foreign"}, dict(args, tolerance=-1), dict(args, expected_volume=True),
                dict(args, part="other.prt")):
        await invoke("nx_check_body", bad, True)
    moved = source.rename(source.with_suffix(".moved"))
    await invoke("nx_list_bodies", {}, True)
    moved.rename(source)
    await invoke("nx_check_body", args, True)
    return dict(status="verified", scope="two_saved_solids", max_volume_error_mm3=error,
                stale_after_restore=True, invalid_calls_rejected=4, cutover_allowed=False)


async def run(args):
    baseline = json.loads(args.baseline.read_bytes())
    with TemporaryDirectory() as tmp:
        source = Path(tmp).resolve() / "sample.prt"
        shutil.copyfile(args.part, source)
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        require(digest == args.sha256.lower())
        params = StdioServerParameters(command=sys.executable, cwd=tmp, args=[
            "-I", "-B", str(args.package.resolve() / "v2/part_inspect.py"), "serve",
            "--root", str(args.root), "--part", str(source), "--sha256", digest])
        async with stdio_client(params) as streams:
            async with ClientSession(*streams, read_timeout_seconds=timedelta(seconds=170)) as client:
                report = await exercise(client, source, digest, baseline)
        require(hashlib.sha256(args.part.read_bytes()).hexdigest() == digest)
        return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(allow_abbrev=False)
    for field in ("package", "root", "part", "baseline"):
        parser.add_argument("--" + field, type=Path, required=True)
    parser.add_argument("--sha256", required=True)
    print(json.dumps(asyncio.run(run(parser.parse_args())), allow_nan=False))
