"""One-shot local stdio client. No discovery of unselected servers."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
import uuid

HOME = Path(__file__).resolve().parents[2] / ".local" / "mcp-manager"
CATALOG = {
    "dimsift": "公差 配合 尺寸链 间隙 tolerance",
    "cadproof": "STEP 几何 孔位 孔径",
    "partspec": "在线 标准件 螺栓 轴承 BOM",
    "zwcad": "中望 DXF 标注 形位公差",
    "freecad": "FreeCAD 跨CAD FEM",
}


def emit(data, limit=1200):
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    if len(text) <= limit:
        print(text)
        return
    HOME.mkdir(parents=True, exist_ok=True)
    path = HOME / (uuid.uuid4().hex + ".json")
    path.write_text(text, encoding="utf-8")
    print(json.dumps({"preview": text[:limit], "full_local_file": str(path)}, ensure_ascii=False))


async def request(args, config):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    command = Path(config["command"])
    if not command.is_absolute() or not command.is_file():
        raise ValueError("Invalid executable")
    params = StdioServerParameters(command=str(command), args=config.get("args", []),
                                   cwd=config.get("cwd"), env=config.get("env", {}))
    with open(os.devnull, "w") as sink:
        return await exchange(args, config, params, sink, ClientSession, stdio_client)


async def exchange(args, config, params, sink, ClientSession, stdio_client):
    async with stdio_client(params, errlog=sink) as (reader, writer):
        async with ClientSession(reader, writer) as session:
            await session.initialize()
            cursor = None
            found = []
            for _ in range(40):
                page = await session.list_tools(cursor=cursor)
                for tool in page.tools:
                    if tool.name not in config["allow"]:
                        continue
                    if args.action == "tools":
                        if args.query.lower() in (tool.name + " " + (tool.description or "")).lower():
                            found.append(tool.name)
                    elif tool.name == args.tool:
                        if args.action == "schema":
                            return {"name": tool.name, "description": tool.description,
                                    "inputSchema": tool.inputSchema}, 0
                        values = json.loads(Path(args.input).read_text(encoding="utf-8-sig"))
                        if not isinstance(values, dict):
                            raise ValueError("Expected a JSON object")
                        result = await session.call_tool(tool.name, values)
                        return result.model_dump(mode="json", exclude_none=True), int(result.isError)
                cursor = page.nextCursor
                if not cursor:
                    break
            if args.action != "tools":
                raise ValueError("Missing tool")
            start = args.offset
            return {"tools": found[start:start+5], "more": len(found)>start+5 or bool(cursor)}, 0


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("find").add_argument("query", nargs="?", default="")
    for action in ("tools", "schema", "call"):
        p = sub.add_parser(action)
        p.add_argument("server")
        if action == "tools":
            p.add_argument("query", nargs="?", default="")
            p.add_argument("--offset", type=int, default=0)
        else:
            p.add_argument("tool")
        if action == "call":
            p.add_argument("--input", required=True)
    args = parser.parse_args()
    file = HOME / "servers.json"
    configs = json.loads(file.read_text(encoding="utf-8-sig")) if file.exists() else {}
    if args.action == "find":
        tags = {**CATALOG, **{k:v.get("tags", CATALOG.get(k,"")) for k,v in configs.items()}}
        q = args.query.strip().casefold()
        hits = {k:{"tags":v,"enabled":configs.get(k,{}).get("enabled") is True}
                for k,v in tags.items() if q in (k+" "+v).casefold()}
        emit(dict(list(hits.items())[:5]))
        return 0
    config = configs.get(args.server, {})
    if config.get("enabled") is not True or args.server in ("nx_api", "nx_runtime"):
        parser.error("External service disabled or missing. See tools/mcp-manager/README.md")
    allowed = config.get("allow")
    if not isinstance(allowed,list) or not allowed or not all(isinstance(k,str) for k in allowed):
        parser.error("An explicit allow list is required.")
    if args.action != "tools" and args.tool not in allowed:
        parser.error("Tool not allowed.")
    async def run():
        return await asyncio.wait_for(request(args, config), timeout=90)
    data, status = asyncio.run(run())
    emit(data)
    return status


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        print(type(exc).__name__ + ": check local config, environment and service. Do not retry writes automatically.", file=sys.stderr)
        sys.exit(1)
