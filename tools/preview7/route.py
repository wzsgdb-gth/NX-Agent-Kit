"""Standalone V2 roller planner. No SDK or NX dependency."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import parity
import nxak_contracts


NAME = "nx_roller_conveyor_plan"
BASE = HERE if (HERE / "v2/planning.py").is_file() else HERE.parents[1]
SCHEMA = nxak_contracts.roller()
PARAMS = set(SCHEMA["inputSchema"]["properties"])


def digest(engine):
    if engine != "v2":
        raise ValueError("only V2 is supported")
    paths = [HERE / name for name in ("route.py", "nxak_contracts.py", "parity.py",
                                      "roller_mcp.py", "roller_adapter.py")]
    paths.append(BASE / "v2/planning.py")
    return hashlib.sha256(b"".join(hashlib.sha256(p.read_bytes()).digest() for p in paths)).hexdigest()


def selected(store):
    if store is None:
        return "v2"
    if not store.is_absolute() or store.resolve(strict=True) != store or not store.is_dir():
        raise ValueError("expected an existing local store")
    data = (store / "roller-route.json").read_bytes()
    engine = json.loads(data)["engine"]
    if data != state(engine):
        raise ValueError("route damaged or implementation changed")
    return engine


def state(engine):
    return json.dumps(dict(tool=NAME, engine=engine, digest=digest(engine)), sort_keys=True).encode()


def invoke(store, arguments, *, pinned=None):
    if type(arguments) is not dict or set(arguments) - PARAMS:
        raise ValueError("invalid request")
    engine = selected(store)
    if pinned is not None and pinned.get(engine) != digest(engine):
        raise ValueError("restart after code change")
    import roller_adapter
    return engine, roller_adapter.call(arguments)


def check():
    import roller_adapter
    inputs = parity.cases()
    if not inputs:
        raise ValueError("empty parity suite")
    for index, args in enumerate(inputs):
        try:
            reply = roller_adapter.call(args)
            parity.compare(args, reply, reply)
        except Exception as exc:
            raise ValueError("comparison failed at case " + str(index)) from exc
    return len(inputs)


def initialize(store):
    if (not store.is_absolute() or store.drive.startswith("\\\\")
            or store.resolve(strict=True) != store or not store.is_dir()):
        raise ValueError("expected an existing local store")
    data = state("v2")
    count = check()
    if state("v2") != data:
        raise ValueError("implementation changed")
    with (store / "roller-route.json").open("xb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    return {"engine": "v2", "checked": count}


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("action", choices=["init-v2", "status", "call", "compare"])
    parser.add_argument("--store", type=Path)
    parser.add_argument("--arguments", default="{}")
    args = parser.parse_args()
    if args.store is None and args.action not in ("call", "status", "compare"):
        parser.error("administration requires --store")
    if args.action == "call":
        engine, reply = invoke(args.store, json.loads(args.arguments))
        result = dict(engine=engine, **reply)
    elif args.action == "compare":
        result = {"checked": check()}
    elif args.action == "status":
        result = {"engine": selected(args.store)}
    else:
        result = initialize(args.store)
    print(json.dumps(result, allow_nan=False))
    return 0 if result.get("ok", True) else 2


if __name__ == "__main__":
    sys.exit(main())
