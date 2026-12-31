"""Exercise real background MCP and isolated PRT copy edits. No user model paths."""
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
    "bearing": ({"length":128, "foot":14, "web":36, "bore":36, "bolt":12}, [120,60,76], [128,60,78]),
    "sketch": ({"length":100, "width":56, "height":16}, [80,50,12], [100,56,16]),
    "pattern": ({"length":140, "width":72, "pitch":44, "margin":14, "d":10, "height":12},
                [120,64,10], [140,72,12])
}


CASES["nodes"] = CASES["pattern"]


def volume(case, p):
    l, w = p["length"], p["width"]
    if case == "sketch":
        return l*w*p["height"]
    if case in ("pattern", "nodes"):
        return (l*w - 6*math.pi*(p["d"]/2)**2)*p["height"]
    return (l*w*p["foot"] + p["span"]**2*p["web"] +
            math.pi*(10*p["boss"]**2-(p["web"]+10)*p["bore"]**2-4*p["foot"]*p["bolt"]**2)/4)


async def run(package, root, home, case):
    code = package / "v2"
    sys.path.insert(0, str(code))
    import nx_process
    import background_shapes
    home.mkdir(parents=True, exist_ok=False)
    env = {k: v for k, v in os.environ.items() if k.upper() in nx_process.INHERIT}
    env.update(TEMP=str(home), TMP=str(home))
    entries = json.loads((code / "examples/native-parts703.json").read_bytes())
    item, = [e for e in entries if e["shape"] == "native_" + case]
    changes, initial, final = CASES[case]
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

        for phase in ("original", "edited"):
            if phase == "original":
                request, dims, size = item, item["params"], initial
            else:
                request = dict(shape="native_edit", params=dict(source_task_id=key,
                    source_sha256=sha, kind=item["shape"], base=item["params"], changes=changes))
                dims, size = dict(item["params"], **changes), final
            expected = volume(case, dims)
            if not math.isclose(background_shapes.recipe(request)[2], expected, abs_tol=.001):
                raise ValueError("design mismatch")
            key = (await call("submit", **request))["task_id"]
            print(case, phase, key, flush=True)
            folder = home / ".nxak-v2/jobs" / key
            until = time.monotonic() + 630
            while True:
                status = await call("status", task_id=key)
                if status["state"] == "completed":
                    break
                if status["state"] not in ("queued", "running") or time.monotonic() >= until:
                    raise RuntimeError(status)
                await asyncio.sleep(2)
            result = await call("result", task_id=key)
            path = folder / "model.prt"
            sha = hashlib.sha256(path.read_bytes()).hexdigest()
            if (result["artifact_integrity"] != "matched" or sha != result["artifact_sha256"]
                    or result["dimensions_mm"] != request["params"] or result["shape"] != request["shape"]):
                raise RuntimeError("wrong artifact")
            if phase == "original":
                source, original = path, sha
            audit = await call("inspect", task_id=key)
            if (audit["scope"] != "reopened_copy" or audit["units"] != "mm"
                    or not all(math.isclose(v, expected, rel_tol=1e-6, abs_tol=.001)
                               for v in [result["volume_mm3"], audit["volume_mm3"]])
                    or not all(abs(a-b) <= .002 for a,b in zip(audit["bounds_mm"], [0,0,0]+size, strict=True))
                    or any(not math.isclose(audit["expressions"]["nxak_"+k]["mm"],v) for k,v in dims.items())
                    or hashlib.sha256(path.read_bytes()).hexdigest() != sha
                    or hashlib.sha256(source.read_bytes()).hexdigest() != original):
                raise RuntimeError(audit)
            with (home / (phase+".json")).open("x", encoding="utf8") as stream:
                json.dump(dict(audit, sha256=sha, expected_mm3=expected), stream, allow_nan=False)
            print("reopened", case, phase, audit["volume_mm3"], audit["bounds_mm"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    for name in ("package", "root", "home"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--case", choices=CASES, required=True)
    opts = cli.parse_args()
    asyncio.run(run(opts.package.resolve(strict=True), opts.root.resolve(strict=True),
                    opts.home.resolve(), opts.case))
