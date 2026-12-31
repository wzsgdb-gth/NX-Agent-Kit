"""One isolated keyed pulley via stdio MCP and an independent reopened-copy measurement."""
import argparse
import asyncio
import json
import math
import os
from pathlib import Path
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PARAMS = dict(pitch_d=140, bore=42, grooves=7, angle=34, hub_d=90, hub_w=150,
              key_w=12, key_h=4.3, light_holes=6, light_r=53, light_d=8)


async def verify(package, root, home, native_jobs=False):
    home = home.resolve()
    home.mkdir(exist_ok=False)
    sys.path.insert(0, str(package / "v2"))
    import nx_process
    env = {k: v for k, v in os.environ.items() if k.upper() in nx_process.INHERIT}
    env.update(TEMP=str(home), TMP=str(home))
    if not native_jobs:
        env["USERPROFILE"] = str(home)
    jobs_home = Path.home() if native_jobs else home
    server = StdioServerParameters(command=sys.executable, env=env, cwd=str(home),
        args=["-I", "-B", str(package / "v2/serve.py"), "background", "--root", str(root)])
    async with stdio_client(server) as streams, ClientSession(*streams) as session:
        await session.initialize()

        async def call(name, **args):
            reply = await session.call_tool("nx_background_" + name, args)
            if reply.isError:
                raise RuntimeError(reply.content[0].text)
            return reply.structuredContent or json.loads(reply.content[0].text)

        submit, = [t for t in (await session.list_tools()).tools if t.name == "nx_background_submit"]
        if "keyed_pulley" not in submit.inputSchema["properties"]["shape"]["enum"]:
            raise RuntimeError("unexpected connector")
        task = (await call("submit", shape="keyed_pulley", params=PARAMS))["task_id"]
        print(task, flush=True)
        deadline = time.monotonic() + 620
        while True:
            state = await call("status", task_id=task)
            if state["state"] == "completed":
                break
            if state["state"] not in ("queued", "running") or time.monotonic() > deadline:
                raise RuntimeError(str(state))
            await asyncio.sleep(2)
        result = await call("result", task_id=task)
        if (result["artifact_integrity"] != "matched" or result["dimensions_mm"] != PARAMS
                or not (jobs_home / ".nxak-v2/jobs" / task / "model.prt").is_file()):
            raise RuntimeError("unexpected artifact")
        audit = await call("inspect", task_id=task)
        if (audit["scope"] != "reopened_copy" or audit["units"] != "mm"
                or (audit["faces"], audit["edges"], audit["cylinders"]) != (45, 58, 24)
                or not math.isclose(audit["volume_mm3"], 1724669.7919766363, abs_tol=.01)):
            raise RuntimeError(str(audit))
        print(json.dumps(dict(audit, sha256=result["artifact_sha256"]), allow_nan=False))


def audit_copy(package, root, home, native_jobs, task):
    """Inspect only an existing fixture, including X bores outside the Z classifier."""
    if not native_jobs:
        os.environ["USERPROFILE"] = str(home.resolve(strict=True))
    sys.path.insert(0, str(package / "v2"))
    import background as bg
    from p9.inspect_job import _read_snapshot, validate_snapshot
    result = bg.status(task, True)
    if (result.get("artifact_integrity") != "matched" or result["shape"] != "keyed_pulley"
            or result["dimensions_mm"] != PARAMS):
        raise RuntimeError("expected a completed seven-groove fixture")
    data = _read_snapshot(root, bg.folder(task) / "model.prt", result["artifact_sha256"])
    snap = validate_snapshot(data["snapshot"])
    holes = []
    for face in snap["faces"]:
        if face["kind"] == "cylinder" and face["internal"] and abs(face["radius_mm"] - 4) < .001:
            if abs(abs(face["axis"][0]) - 1) > .00001:
                raise RuntimeError("unexpected axis")
            b = face["bounds_mm"]
            holes.append([round((b[i] + b[i+3])/2, 3) for i in (1, 2)] + [round(b[3]-b[0], 3)])
    expected = [[round(53*math.cos(i*math.pi/3), 3), round(53*math.sin(i*math.pi/3), 3), 139.]
                for i in range(6)]
    if sorted(holes) != sorted(expected) or bg.status(task, True) != result:
        raise RuntimeError("invalid holes or changed job")
    print(json.dumps(dict(task_id=task, yz_length_mm=sorted(holes))))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    for name in ("package", "root", "home"):
        cli.add_argument("--" + name, type=Path, required=True)
    cli.add_argument("--native-jobs", action="store_true",
                     help="Keep Windows USERPROFILE and create one new task in the normal job store")
    cli.add_argument("--audit-only", help="reopen a verified fixture task ID, never submit")
    args = cli.parse_args()
    options = (args.package.resolve(), args.root.resolve(), args.home, args.native_jobs)
    if args.audit_only is not None:
        audit_copy(*options, args.audit_only)
    else:
        asyncio.run(verify(*options))
