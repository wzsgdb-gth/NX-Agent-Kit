"""Run the documentation and optional read-only checks, never a modeling tool."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import adapt
import channel
import probe


async def inspect_docs(client, term):
    index = await client.call_tool("dev_api_index", {})
    if index.isError or not index.structuredContent:
        return {"status": "index_failed"}
    info = index.structuredContent
    if any(type(info.get(k)) is not int or info[k] < 1 for k in ("files", "symbols")):
        return {"status": "empty_index"}
    reply = await client.call_tool("dev_api_search", {"query": term, "limit": 3})
    if reply.isError or not reply.structuredContent:
        return {"status": "search_failed"}
    matches = reply.structuredContent["matches"]
    return {
        "status": "review" if matches else "no_match",
        "files": info["files"],
        "symbols": info["symbols"],
        "sample_ids": [row["name"][:180] for row in matches[:3]],
    }


async def run_service(root, role, term):
    with TemporaryDirectory() as tmp, open(os.devnull, "w", encoding="utf8") as err:  # noqa: ASYNC230
        args = [
            str(Path(__file__).resolve().with_name("serve.py")),
            role,
            "--root",
            str(root),
        ]
        if role == "api":
            args += ["--db", str(Path(tmp) / "acceptance.sqlite")]
        params = StdioServerParameters(command=sys.executable, args=args)
        async with (
            stdio_client(params, errlog=err) as streams,
            ClientSession(*streams) as client,
        ):
            await client.initialize()
            if role == "api":
                return await inspect_docs(client, term)
            return await probe.check(client, channel.state_path("default"))


async def assess(root, term, live):
    if not adapt.installed(root):
        raise ValueError("invalid NX installation")
    report = {
        "installation_id": adapt.identifier(root),
        "model_writes": False,
        "acceptance": "manual_review_required",
    }
    for role in ("api", "runtime") if live else ("api",):
        try:
            report[role] = await asyncio.wait_for(
                run_service(root, role, term), timeout=300 if role == "api" else 120
            )
        except TimeoutError:
            report[role] = {"status": "timeout"}
        except Exception:  # noqa: BLE001 - do not print paths or NX data on protocol failures
            report[role] = {"status": "check_failed"}
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--query", default="CreateBlockFeatureBuilder")
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    if not 1 <= len(args.query.strip()) <= 200:
        parser.error("use a 1..200 character search term")
    try:
        report = asyncio.run(
            assess(args.root.resolve(strict=True), args.query, args.live)
        )
    except (OSError, RuntimeError, ValueError):
        parser.exit(2, "Select a valid local NX installation.\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["api"]["status"] != "review" or (
        args.live and report["runtime"]["status"] != "review"
    ):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
