"""Run a vision agent's supplied plan once, using the reviewed stdio tools."""
import argparse
import asyncio
import base64
import hashlib
import json
from pathlib import Path
import sys
import time

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def run(plan, image=None, submit=None, pid=None):
    path = Path(__file__).resolve().with_name("drawing_mcp771.py")
    args = ["-I", "-B", str(path)]
    if image:
        args.extend(["--image", str(image.resolve(strict=True))])
    async with stdio_client(StdioServerParameters(command=sys.executable, args=args)) as streams, ClientSession(*streams) as c:
        await c.initialize()

        async def call(action, **params):
            reply = await c.call_tool("nxak_drawing_"+action, params)
            if reply.isError:
                raise RuntimeError(reply.content[0].text)
            if action == "read":
                return reply.content
            return reply.structuredContent or json.loads(reply.content[0].text)

        info = await call("read")
        if image:
            original = hashlib.sha256(image.read_bytes()).hexdigest()
            received = [hashlib.sha256(base64.b64decode(item.data)).hexdigest()
                        for item in info if item.type == "image"]
            if received != [original]:
                raise RuntimeError("MCP drawing did not match input")
            print("image verified", original)
        review = await call("review", document_json=plan.read_text("utf-8-sig"))
        print(json.dumps(review, ensure_ascii=True), flush=True)
        if submit is None:
            return
        if type(pid) is not int or pid <= 0:
            raise ValueError("--pid must identify the intended NX process")
        if review.get("background_only") or submit != review["digest"]:
            raise ValueError("plan changed, review again")
        print("Waiting for UG Alt+F8", path.with_name("drawing_live771.py"), flush=True)
        deadline = time.monotonic()+300
        endpoint = Path.home()/".nxak-v2"/"live-drawing771.json"
        while not endpoint.exists():
            if time.monotonic() >= deadline:
                raise TimeoutError("expired before submit")
            await asyncio.sleep(.4)
        await asyncio.sleep(.4)
        prepared = await call("prepare", digest=submit, expected_pid=pid)
        print(json.dumps(prepared), flush=True)
        if (prepared.get("state") != "prepared" or prepared.get("pid") != pid
                or prepared.get("digest") != submit):
            raise RuntimeError("target was not prepared, nothing sent to NX")
        task = prepared["task_id"]
        ack = await call("submit", digest=submit, task_id=task, pid=pid)
        print(json.dumps(ack), flush=True)
        if (ack.get("state") not in ("awaiting_nx_confirmation", "uncertain")
                or ack.get("digest") != submit or ack.get("task_id") != task or ack.get("pid") != pid):
            raise RuntimeError("no valid acknowledgement, do not retry")
        deadline = time.monotonic()+320
        last = None
        while time.monotonic() < deadline:
            await asyncio.sleep(.7)
            data = await call("status", task_id=ack["task_id"])
            if data.get("task_id") != task or data.get("state") == "unknown":
                continue
            if data.get("digest") != submit or data.get("pid") != pid:
                raise RuntimeError("wrong result")
            if data != last:
                print(json.dumps(data), flush=True)
                last = data
            if data.get("state") == "completed":
                if data.get("review_matched") is not True:
                    raise RuntimeError("unverified completion, check original review, do not retry")
                return
            if data.get("state") not in ("awaiting_nx_confirmation", "running"):
                raise RuntimeError("check NX receipt, do not retry")
        raise TimeoutError("check NX, do not retry")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("plan", type=Path)
    cli.add_argument("--image", type=Path)
    cli.add_argument("--submit", help="digest of a previously inspected plan")
    cli.add_argument("--pid", type=int, help="target NX process ID for --submit")
    opts = cli.parse_args()
    asyncio.run(run(opts.plan, opts.image, opts.submit, opts.pid))
