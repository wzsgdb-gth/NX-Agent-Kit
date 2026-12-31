"""Explicit two-version MCP acceptance. Creates two new independent tasks."""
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

PLATE = dict(l=100, w=60, h=20, rows=2, cols=2, pitch_x=76, pitch_y=36,
             hole_d=8, chamfer=1, corner_r=5)
VOLUME = 120000-4*math.pi*(320+4+1/3)-(4-math.pi)*500


async def run(package, pids, jobs_home, plugin=None):
    if len(set(pids)) != 2:
        raise ValueError("select two distinct test processes")
    sys.path.insert(0, str(package / "v2"))
    import nx_process
    env = {k: v for k, v in os.environ.items() if k.upper() in nx_process.INHERIT}
    entry = str(package / "v2/live_agent68.py")
    exe = sys.executable
    args = ["-I", "-B", entry, "--models", "--jobs-home", str(jobs_home)]
    if plugin:
        item = json.loads((plugin / "mcp.json").read_bytes())["mcpServers"]["nxak2-live"]
        if item["args"] != args + ["--loader", "--store", str(package.parent / "bridge-cache")] or item["command"] != "./runtime/venv/Scripts/python.exe":
            raise RuntimeError("unexpected live entry")
        exe, args = str(plugin / item["command"]), item["args"]
    server = StdioServerParameters(command=exe, args=args, env=env)
    async with stdio_client(server) as pipes, ClientSession(*pipes) as client:
        await client.initialize()

        async def call(name, **params):
            response = await client.call_tool("nxak_" + name, params)
            if response.isError:
                raise RuntimeError(response.content[0].text)
            return response.structuredContent or json.loads(response.content[0].text)

        jobs = []
        for pid in pids:
            report = await call("live_select", pid=pid)
            if not report.get("model_ready") or report["process"]["pid"] != pid:
                raise RuntimeError(str(report))
            if jobs and (report["transition"] != "switched" or
                         report["installation"]["version"] == jobs[0]["model_version"]):
                raise RuntimeError("select a different version")
            job = await call("model_submit", epoch=report["epoch"], shape="array_plate", params=PLATE)
            print(json.dumps(job), flush=True)
            jobs.append(job)
            deadline = time.monotonic() + 620
            while True:
                status = await call("model_status", task_id=job["task_id"])
                if status["state"] == "completed":
                    break
                if status["state"] not in ("queued", "running") or time.monotonic() > deadline:
                    raise RuntimeError(str(status))
                await asyncio.sleep(2)
        for job in jobs:
            task = job["task_id"]
            result = await call("model_result", task_id=task)
            audit = await call("model_inspect", task_id=task)
            print(json.dumps(audit), flush=True)
            if (result["artifact_integrity"] != "matched" or result["dimensions_mm"] != PLATE
                    or any(audit[k] != job[k] for k in ("model_epoch","model_version","model_fingerprint"))
                    or not math.isclose(audit["volume_mm3"], VOLUME, abs_tol=.01)
                    or audit["faces"] != 18 or audit["cylinders"] != 8
                    or audit["bore_counts"].get("conical_entry") != 4):
                raise RuntimeError("unexpected reopened geometry or installation")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(allow_abbrev=False)
    cli.add_argument("--package", type=Path, required=True)
    cli.add_argument("--plugin", type=Path)
    cli.add_argument("--pids", type=int, nargs=2, required=True)
    cli.add_argument("--jobs-home", type=Path, required=True)
    a = cli.parse_args()
    asyncio.run(run(a.package.resolve(), a.pids, a.jobs_home, a.plugin))
