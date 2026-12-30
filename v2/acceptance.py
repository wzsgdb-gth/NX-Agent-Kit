"""Run the documentation and optional read-only checks, never a modeling tool."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

import adapt
import catalog
import nx_process
import channel
import probe


def check_samples(root, term, matches):
    """Verify index hits against the selected installation, without returning paths."""
    if not isinstance(matches, list) or len(matches) > 3:
        raise ValueError("invalid sample count")
    groups = {}
    ids = []
    counts = {"xml": 0, "hxx": 0}
    for row in matches:
        name, source, kind = row["name"], row["source"], row["kind"]
        if not isinstance(name, str) or term.strip().lower() not in name.lower():
            raise ValueError("unexpected symbol")
        path = Path(source)
        if (
            path.anchor
            or ".." in path.parts
            or ":" in source
            or path.as_posix() != source
            or len(path.parts) < 3
        ):
            raise ValueError("invalid document path")
        xml = (
            kind == "dotnet-member"
            and path.parts[:2] == ("NXBIN", "Managed")
            and path.name.lower().startswith("nxopen")
            and path.suffix.lower() == ".xml"
        )
        if not xml and not (
            kind == "cpp-type-hint"
            and path.parts[:2] == ("UGOPEN", "NXOpen")
            and path.suffix.lower() == ".hxx"
        ):
            raise ValueError("unexpected document kind")
        file = root / path
        if file.resolve(strict=True) != file or not file.is_file():
            raise ValueError("redirected document")
        groups.setdefault((file, xml), set()).add(name)
        counts["xml" if xml else "hxx"] += 1
        ids.append(hashlib.sha256(name.encode()).hexdigest()[:16])
    for (file, xml), wanted in groups.items():
        with file.open("rb") as stream:
            raw = stream.read(catalog.MAX_DOC + 1)
        if len(raw) > catalog.MAX_DOC:
            raise ValueError("oversized document")
        found = catalog.xml_members(raw, wanted.__contains__) if xml else catalog.cpp_types(raw)
        if not wanted.issubset(found):
            raise ValueError("symbol not in document")
    return {"sample_ids": ids, "verified_samples": counts}


async def inspect_docs(client, root, term):
    env = await client.call_tool("dev_environment", {})
    if env.isError or not isinstance(env.structuredContent, dict):
        return {"status": "environment_failed"}
    details = env.structuredContent
    runner = nx_process.runner_available(root)
    if (
        details.get("installation") != str(root)
        or details.get("runner") is not runner
        or details.get("index_exists") is not False
        or details.get("source_scope") != "documentation only"
    ):
        return {"status": "environment_mismatch"}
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
    try:
        evidence = check_samples(root, term, matches)
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        return {"status": "source_mismatch"}
    return {
        "status": "review" if matches else "no_match",
        "environment_verified": True,
        "runner": runner,
        "files": info["files"],
        "symbols": info["symbols"],
        **evidence,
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
                return await inspect_docs(client, root, term)
            async with probe.adaptation(root, errlog=err) as adapter:
                return await probe.check(
                    client,
                    channel.state_path("default"),
                    adapt_client=adapter,
                    expected=adapt.identifier(root),
                )


async def assess(root, term, live, *, live_only=False):
    if not adapt.installed(root):
        raise ValueError("invalid NX installation")
    report = {
        "installation_id": adapt.identifier(root),
        "model_writes": False,
        "acceptance": "manual_review_required",
    }
    roles = ("api", "runtime") if live else ("api",)
    for role in ("runtime",) if live_only else roles:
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
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--live", action="store_true")
    mode.add_argument("--live-only", action="store_true", help="run B without API indexing")
    args = parser.parse_args()
    if not 1 <= len(args.query.strip()) <= 200:
        parser.error("use a 1..200 character search term")
    try:
        report = asyncio.run(
            assess(
                args.root.resolve(strict=True), args.query, args.live,
                live_only=args.live_only,
            )
        )
    except (OSError, RuntimeError, ValueError):
        parser.exit(2, "Select a valid local NX installation.\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if any(
        report[role]["status"] != "review"
        for role in ("api", "runtime")
        if role in report
    ):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
