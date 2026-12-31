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


async def run(package, root, home, only, parametric=False):
    code = package / "v2"
    sys.path.insert(0, str(code))
    import nx_process
    import background_shapes
    home.mkdir(parents=True, exist_ok=False)
    env = {k: v for k, v in os.environ.items() if k.upper() in nx_process.INHERIT}
    env.update(TEMP=str(home), TMP=str(home))
    shape = "parametric" if parametric else "compound"
    fixtures = json.loads((code / "examples" / (shape + "-parts.json")).read_bytes())
    if parametric:
        import family70
        fixtures.extend(json.loads(family70.family(fixtures[1], [{"od": 112}])))
    bounds = {k: v[0] for k, v in PARAMETRIC.items()} if parametric else CASES
    cases = dict(zip(bounds, fixtures, strict=True))
    targets = {}
    for key in only or cases:
        item = cases[key]
        targets[key] = background_shapes.recipe(item)[2]
        if parametric and not math.isclose(targets[key], PARAMETRIC[key][1], abs_tol=.001):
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
    cli.add_argument("--parametric", action="store_true")
    cli.add_argument("--only", action="append")
    options = cli.parse_args()
    if options.only and set(options.only).difference(PARAMETRIC if options.parametric else CASES):
        cli.error("case does not belong to selected suite")
    if options.only and len(set(options.only)) != len(options.only):
        cli.error("duplicate case")
    asyncio.run(run(options.package.resolve(strict=True), options.root.resolve(strict=True),
                    options.home.resolve(), options.only, options.parametric))
