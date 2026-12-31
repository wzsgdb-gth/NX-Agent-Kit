"""Local, single-tool migration controller. No SDK or NX dependency."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import parity


NAME = "nx_roller_conveyor_plan"
BASE = HERE if (HERE / "v2/planning.py").is_file() else HERE.parents[1]
SCHEMA = json.loads((HERE / "roller.json").read_bytes())
PARAMS = set(SCHEMA["inputSchema"]["properties"])


def digest(engine):
    paths = [HERE / name for name in ("route.py", "roller.json", "parity.py", "roller_mcp.py")]
    if engine == "v2":
        paths += [HERE / "roller_adapter.py", BASE / "v2/planning.py"]
    elif engine == "v1":
        root = Path(os.environ.get("NXAK_V1_ROOT", str(HERE.parents[1])))
        if not root.is_absolute():
            raise ValueError("absolute legacy checkout required")
        paths += [HERE / "legacy_roller.py", root / "src/nx_bootstrap/nx_ext.py",
                  root / "third_party/nx12bridge/src/nx_mcp/__init__.py",
                  root / "third_party/nx12bridge/src/nx_mcp/runtime.py"]
    else:
        raise ValueError("invalid engine")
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


def invoke(store, arguments, allow_v1=False, *, pinned=None):
    if type(arguments) is not dict or set(arguments) - PARAMS:
        raise ValueError("invalid request")
    engine = selected(store)
    if pinned is not None and pinned.get(engine) != digest(engine):
        raise ValueError("restart after code change")
    if engine == "v1":
        if not allow_v1:
            raise ValueError("legacy disabled")
        import legacy_roller
        return engine, legacy_roller.call(arguments)
    import roller_adapter
    return engine, roller_adapter.call(arguments)


def check():
    import roller_adapter
    import legacy_roller
    inputs = parity.cases()
    if not inputs:
        raise ValueError("empty parity suite")
    for index, args in enumerate(inputs):
        try:
            parity.compare(args, legacy_roller.call(args), roller_adapter.call(args))
        except Exception as exc:
            raise ValueError("comparison failed at case " + str(index)) from exc
    return len(inputs)


def change(store, action):
    if (not store.is_absolute() or store.drive.startswith("\\\\")
            or store.resolve(strict=True) != store or not store.is_dir()):
        raise ValueError("expected an existing local store")
    path = store / "roller-route.json"
    with (store / "roller.lock").open("x") as lock:
        tmp = None
        try:
            if action == "init-v1":
                if os.path.lexists(path):
                    raise ValueError("already initialized")
            elif action not in ("switch-v2", "rollback") or not path.is_file():
                raise ValueError("initialize first")
            target = "v2" if action == "switch-v2" else "v1"
            data = state(target)
            if target == "v2":
                previous = state("v1")
                if path.read_bytes() != previous:
                    raise ValueError("expected verified V1 route")
                count = check()
                if state("v1") != previous or path.read_bytes() != previous:
                    raise ValueError("baseline changed")
            else:
                import legacy_roller
                result = legacy_roller.call({})
                if not result["ok"] or result["result"]["travel_mm"] != 1000:
                    raise ValueError("legacy smoke test failed")
                count = 1
            if data != state(target):
                raise ValueError("implementation changed")
            with tempfile.NamedTemporaryFile(dir=store, delete=False) as f:
                tmp = Path(f.name)
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, path)
            tmp = None
            return {"engine": target, "checked": count}
        finally:
            lock.close()
            (store / "roller.lock").unlink()
            if tmp is not None:
                tmp.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("action", choices=["init-v1", "switch-v2", "rollback", "status", "call", "compare"])
    parser.add_argument("--store", type=Path)
    parser.add_argument("--arguments", default="{}")
    args = parser.parse_args()
    if args.store is None and args.action not in ("call", "status", "compare"):
        parser.error("administration requires --store")
    if args.action == "call":
        engine, reply = invoke(args.store, json.loads(args.arguments), allow_v1=True)
        result = dict(engine=engine, **reply)
    elif args.action == "compare":
        result = {"checked": check()}
    elif args.action == "status":
        result = {"engine": selected(args.store)}
    else:
        result = change(args.store, args.action)
    print(json.dumps(result, allow_nan=False))
    return 0 if result.get("ok", True) else 2


if __name__ == "__main__":
    sys.exit(main())
