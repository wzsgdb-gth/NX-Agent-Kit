"""One pure local MCP tool. Each JSON-RPC message occupies a single UTF-8 line."""
import json
import math
import sys


TOOL = {
    "name": "cylinder_volume",
    "description": "Calculate the volume of a solid cylinder in cubic millimetres.",
    "inputSchema": {
        "type": "object",
        "properties": {
            "diameter_mm": {"type": "number", "exclusiveMinimum": 0},
            "height_mm": {"type": "number", "exclusiveMinimum": 0}
        },
        "required": ["diameter_mm", "height_mm"],
        "additionalProperties": False
    }
}


def volume(args):
    if type(args) is not dict or set(args) != {"diameter_mm", "height_mm"}:
        raise ValueError
    for value in args.values():
        if type(value) not in (float, int) or not math.isfinite(value) or value <= 0:
            raise ValueError
    radius = args["diameter_mm"] / 2.0
    result = math.pi * radius * radius * args["height_mm"]
    if not math.isfinite(result) or result <= 0:
        raise ValueError
    text = json.dumps({"volume_mm3": result}, allow_nan=False)
    return {"content": [{"type": "text", "text": text}], "isError": False}


def unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


def handle(request, phase):
    reply = {"jsonrpc": "2.0", "id": None}
    if (type(request) is not dict or request.get("jsonrpc") != "2.0"
            or type(request.get("method")) is not str):
        reply["error"] = {"code": -32600, "message": "Invalid request"}
        return reply, phase
    method = request["method"]
    params = request.get("params", {})
    if "id" not in request:
        if phase == "starting" and method == "notifications/initialized" and type(params) is dict:
            phase = "ready"
        return None, phase
    if type(request["id"]) not in (int, str):
        reply["error"] = {"code": -32600, "message": "Invalid request"}
        return reply, phase
    reply["id"] = request["id"]
    try:
        if type(params) is not dict:
            raise ValueError
        if method == "initialize" and phase == "new":
            reply["result"] = {"protocolVersion": "2025-06-18", "capabilities": {"tools": {}},
                               "serverInfo": {"name": "volume", "version": "1.0.0"}}
            phase = "starting"
        elif method == "ping":
            reply["result"] = {}
        elif phase != "ready":
            reply["error"] = {"code": -32002, "message": "Not initialized"}
        elif method == "tools/list":
            reply["result"] = {"tools": [TOOL]}
        elif method == "tools/call":
            if params.get("name") != TOOL["name"] or set(params) - {"name", "arguments", "_meta"}:
                raise ValueError
            reply["result"] = volume(params.get("arguments"))
        else:
            reply["error"] = {"code": -32601, "message": "Method not found"}
    except (ValueError, OverflowError):
        reply["error"] = {"code": -32602, "message": "Invalid parameters"}
    return reply, phase


def main():
    phase = "new"
    stream = sys.stdin.buffer
    while True:
        line = stream.readline(65537)
        if not line:
            return
        try:
            if len(line) > 65536:
                while line and not line.endswith(b"\n"):
                    line = stream.readline(65537)
                raise ValueError
            request = json.loads(line.decode("utf-8"), object_pairs_hook=unique)
            reply, phase = handle(request, phase)
        except (ValueError, RecursionError):
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        if reply is not None:
            print(json.dumps(reply, ensure_ascii=True, allow_nan=False), flush=True)


if __name__ == "__main__":
    main()
