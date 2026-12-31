"""One-shot isolated NX acceptance. Never import live client state or retry a submission."""
import argparse
import asyncio
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

CASES = {
    "bracket": [0, 0, 0, 60, 40, 30],
    "plate": [0, 0, 0, 80, 60, 12],
    "shaft": [-15, -15, 0, 15, 15, 60],
    "flange": [-40, -40, 0, 40, 40, 10],
    "slot": [5, 0, 0, 55, 32, 20],
    "sleeve": [0, -20, -20, 42, 20, 20],
}


PARAMETRIC = {
    "ribbed": ([0, 0, 0, 100, 60, 46], 81859.82333323482),
    "hub": ([-50, -50, 0, 50, 50, 28], 107844.59261243042),
    "grooved": ([0, -25, -25, 88, 25, 25], 57315.21637209219),
    "hub112": ([-56, -56, 0, 56, 56, 28], 131821.22774462771),
}


COMPLEX = {
    "bearing": ([0, 0, 0, 120, 60, 76], 202825.89504896442),
    "housing": ([0, 0, 0, 160, 100, 62], 251981.16850866046),
}
NATIVE = {"native_hub": ([-50, -50, 0, 50, 50, 28], math.pi / 4 * (100**2*12 + 48**2*16 - 20**2*28))}


SHAFT = {"native_shaft": ([-32, -32, 0, 32, 32, 80],
                           math.pi / 4 * (64**2*12 + 48**2*28 + 32**2*40 - 16**2*74 - 26**2*6))}
SUITES = {
    "compound": ("compound", "compound-parts.json", {}),
    "parametric": ("parametric", "parametric-parts.json", PARAMETRIC),
    "complex": ("parametric", "complex-parts702.json", COMPLEX),
    "native_hub": ("native_hub", "native-hub.json", NATIVE),
    "native_shaft": ("native_shaft", "native-shaft.json", SHAFT),
}


async def run(package, root, home, only, suite="compound"):
    code = package / "v2"
    sys.path.insert(0, str(code))
    import nx_process
    import background_shapes
    home.mkdir(parents=True, exist_ok=False)
    env = {k: v for k, v in os.environ.items() if k.upper() in nx_process.INHERIT}
    env.update(TEMP=str(home), TMP=str(home))
    shape, file, checks = SUITES[suite]
    fixtures = json.loads((code / "examples" / file).read_bytes())
    if suite == "parametric":
        import family70
        fixtures.extend(json.loads(family70.family(fixtures[1], [{"od": 112}])))
    bounds = {k: v[0] for k, v in checks.items()} if checks else CASES
    cases = dict(zip(bounds, fixtures, strict=True))
    targets = {}
    for key in only or cases:
        item = cases[key]
        targets[key] = background_shapes.recipe(item)[2]
        if checks and not math.isclose(targets[key], checks[key][1], abs_tol=.001):
            raise ValueError("fixture volume mismatch " + key)
    params = StdioServerParameters(command=sys.executable, env=env, cwd=str(home),
        args=["-I", "-B", str(code / "serve.py"), "background", "--root", str(root),
              "--jobs-home", str(home)])
    async with stdio_client(params) as streams, ClientSession(*streams) as client:
        await client.initialize()

        async def call(name, **args):
            reply = await client.call_tool("nx_background_" + name, args)
            if reply.isError:
                raise RuntimeError(reply.content[0].text)
            return reply.structuredContent or json.loads(reply.content[0].text)

        submit, = [t for t in (await client.list_tools()).tools if t.name == "nx_background_submit"]
        if shape not in submit.inputSchema["properties"]["shape"]["enum"]:
            raise RuntimeError("missing requested capability")
        for key in only or cases:
            item = cases[key]
            job = (await call("submit", **item))["task_id"]
            print(key, job, flush=True)
            folder = home / ".nxak-v2/jobs" / job
            until = time.monotonic() + 630
            while True:
                status = await call("status", task_id=job)
                if status["state"] == "completed":
                    break
                if status["state"] not in ("queued", "running") or time.monotonic() >= until:
                    failure = folder / "geometry_failure.json"
                    raise RuntimeError((key, status, failure.read_text() if failure.exists() else ""))
                await asyncio.sleep(1)
            result = await call("result", task_id=job)
            path = folder / "model.prt"
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if (result["artifact_integrity"] != "matched" or digest != result["artifact_sha256"]
                    or result["dimensions_mm"] != item["params"] or result["shape"] != shape):
                raise RuntimeError("wrong artifact")
            audit = await call("inspect", task_id=job)
            if shape in ("native_hub", "native_shaft") and not audit.get("expressions"):
                raise RuntimeError("native expression readback missing")
            target = targets[key]
            if (audit["scope"] != "reopened_copy" or audit["units"] != "mm"
                    or not all(math.isclose(v, target, rel_tol=1e-6, abs_tol=.001)
                               for v in [result["volume_mm3"], audit["volume_mm3"]])
                    or not all(abs(a-b) <= .002 for a,b in zip(audit["bounds_mm"], bounds[key], strict=True))
                    or hashlib.sha256(path.read_bytes()).hexdigest() != digest):
                raise RuntimeError(audit)
            evidence = dict(audit, case=key, sha256=digest, expected_mm3=target)
            with (home / (key + ".json")).open("x", encoding="utf8") as stream:
                json.dump(evidence, stream, allow_nan=False)
            print("reopened", key, audit["volume_mm3"], audit["bounds_mm"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ("package", "root", "home"):
        cli.add_argument("--" + name, type=Path, required=True)
    group = cli.add_mutually_exclusive_group()
    for option, suite in (("--parametric", "parametric"), ("--native", "native_hub"),
                          ("--native-shaft", "native_shaft"), ("--complex-parts", "complex")):
        group.add_argument(option, dest="suite", action="store_const", const=suite)
    cli.set_defaults(suite="compound")
    cli.add_argument("--only", action="append")
    options = cli.parse_args()
    if options.only and set(options.only).difference(SUITES[options.suite][2] or CASES):
        cli.error("case does not belong to selected suite")
    if options.only and len(set(options.only)) != len(options.only):
        cli.error("duplicate case")
    asyncio.run(run(options.package.resolve(strict=True), options.root.resolve(strict=True),
                    options.home.resolve(), options.only, options.suite))
