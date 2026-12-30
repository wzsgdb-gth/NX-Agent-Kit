"""Opt-in development check of a trusted unpacked V2 build against a local V1 checkout."""
import argparse
import asyncio
from datetime import timedelta
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import measure_part as mp


def require(ok, check):
    if not ok:
        raise ValueError(check)


def canonical(result):
    """The two fixture volumes are distinct. Never compare tags across NX sessions."""
    snapshot = {field: result[field] for field in ("count", "bodies")}
    mp.validate(snapshot)
    require(snapshot["count"] == 2, "two solids required")
    require(result == mp.select(snapshot, {}), "inconsistent totals")
    bodies = sorted(snapshot["bodies"], key=lambda row: row["volume_mm3"])
    for row, radius in zip(bodies, (5, 10), strict=True):
        require((row["faces"], row["edges"]) == (3, 2), "cylinder topology")
        require(abs(row["volume_mm3"] - math.pi * radius**2 * 10) <= 0.00051, "cylinder volume")
        require(abs(row["area_mm2"] - math.tau * radius * (radius + 10)) <= 0.00051, "cylinder area")
    require(abs(result["total"]["volume_mm3"] - 1250 * math.pi) <= 0.001, "combined volume")
    return {"bodies": [{k: v for k, v in row.items() if k != "tag"} for row in bodies],
            "total": result["total"]}


async def exercise(client, schema, source, snapshot, baseline):
    await client.initialize()
    tools = (await client.list_tools()).tools
    require(len(tools) == 1 and tools[0].name == schema["name"] == "nx_measure"
            and tools[0].inputSchema == schema["inputSchema"]
            and tools[0].outputSchema == schema["outputSchema"], "MCP tool schema")

    async def query(args):
        response = await client.call_tool("nx_measure", args)
        require(not response.isError and response.meta
                and response.meta.get("nxak/sha256") == snapshot[-1], "MCP source hash")
        return response.structuredContent

    async def rejected(args):
        response = await client.call_tool("nx_measure", args)
        require(response.isError and response.structuredContent is None, "expected refusal")

    result = await query({})
    require(canonical(result) == baseline, "packaged and reference measurements differ")
    rows = result["bodies"]
    tags = [row["tag"] for row in rows]
    require(await query({"tags": tags[::-1]}) == dict(result, bodies=rows[::-1]), "reverse order")
    for row in rows:
        require(await query({"tags": [row["tag"]]}) == dict(count=1, bodies=[row]), "individual solid")
    for bad in ({"tags": ["missing"]}, {"tags": tags * 2}, {"part": "other.prt"}):
        await rejected(bad)
    require(await query({"tags": None}) == result, "snapshot after invalid calls")
    require(mp._snapshot(source) == snapshot, "private input changed")
    source.rename(source.with_suffix(".moved"))
    await rejected({})


async def session(entry, root, source, snapshot, schema, baseline):
    args = ["-I", "-B", str(entry), "serve", "--root", str(root), "--part", str(source)]
    params = StdioServerParameters(command=sys.executable, args=args, cwd=str(source.parent))
    async with stdio_client(params) as (reader, writer):
        async with ClientSession(reader, writer, read_timeout_seconds=timedelta(seconds=180)) as client:
            await exercise(client, schema, source, snapshot, baseline)


def run(package, root, fixture):
    mp._local(package)
    mp._local(root)
    entry = package / "v2/measure.py"
    declaration = package / "tools/preview7/measure.json"
    mp._regular(entry)
    mp._regular(declaration)
    schema = json.loads(declaration.read_bytes(), object_pairs_hook=mp._unique)
    require(fixture.suffix.lower() == ".prt", "expected a PRT fixture")
    original = mp._snapshot(fixture)
    try:
        with tempfile.TemporaryDirectory(prefix="nxak-measure-check-") as tmp:
            source = Path(tmp).resolve() / "input.prt"
            shutil.copyfile(fixture, source)
            snapshot = mp._snapshot(source)
            require(snapshot[-1] == original[-1], "fixture copy mismatch")
            # capture() checks V1 against the development probe in the same NX
            # process, including tags. Only its validated V2 snapshot is returned.
            identity, report = mp.capture(root, source, baseline=True)
            require(identity == snapshot and mp._snapshot(source) == snapshot, "baseline source changed")
            baseline = canonical(mp.select(report, {}))
            asyncio.run(session(entry, root, source, snapshot, schema, baseline))
    finally:
        require(mp._snapshot(fixture) == original, "original fixture changed")
    return dict(status="verified", schema_matched=True, v1_compared=True, count=2,
                volume_mm3=baseline["total"]["volume_mm3"], reversed_selection=True,
                individual_selections=2, invalid_requests_rejected=3,
                stale_snapshot_rejected=True, original_unchanged=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("package", "root", "fixture"):
        cli.add_argument("--" + name, type=Path, required=True)
    args = cli.parse_args()
    print(json.dumps(run(args.package, args.root, args.fixture), allow_nan=False))


if __name__ == "__main__":
    main()
