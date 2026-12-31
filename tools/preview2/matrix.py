"""Preview 06. Inspect local evidence or explicitly test one trusted NX installation."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import uuid

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import compat_host
import compat_inventory
import compat_records
import dispatch
from measure_background import _local, _snapshot

ENGINES = ("background", "front_host", "interactive")


def bundle():
    # Same identity in a source checkout and an extracted distribution.
    files = {p.name: _snapshot(p)[-1] for p in HERE.glob("*.py")
             if not p.name.startswith("test_") and p.name not in {
                 "package.py", "verify_samples.py", "verify_adapters.py", "verify_standalone.py"}}
    files["flange.json"] = _snapshot(HERE / "flange.json")[-1]
    for name in ("p9/build.ps1", "p9/Writer.cs", "p9/NxModel.cs", "p9/Plugin.cs",
                 "p9/TestHost.cs", "p9/client.py", "resident/session.py", "solid_ops.py"):
        files[name] = _snapshot(dispatch.front.BASE / "v2" / name)[-1]
    return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()


def inventory(roots):
    revision = bundle()
    rows = []
    for item in compat_inventory.scan(roots):
        key = hashlib.sha256((revision + item["fingerprint"]).encode()).hexdigest()
        rows.append({**item, "key": key})
    return rows


def report(store, row):
    states = {name: compat_records.lookup(store, row["key"], name) for name in ENGINES}
    bg, host = states["background"], states["front_host"]
    paired = (bg["status"] == host["status"] == "passed"
              and bool(bg["evidence"].get("job"))
              and bg["evidence"]["job"] == host["evidence"].get("job")
              and bool(bg["evidence"].get("model_sha256"))
              and bg["evidence"]["model_sha256"] == host["evidence"].get("model_sha256"))
    return {**row, "checks": states, "isolated_pair_verified": paired, "write_allowed": False}


def exercise(store, root):
    _local(root)
    _local(store)
    if not store.is_dir() or store.is_relative_to(root):
        raise ValueError("choose a separate existing store")
    row, = inventory([root])
    if Path(row["root"]) != root or not row["runner_present"]:
        raise ValueError("missing exact installation or runner")
    key = row["key"]
    job = uuid.uuid4().hex
    output = store / job
    raw = (HERE / "flange.json").read_bytes()
    engine = "background"

    def save(passed, **data):
        compat_records.record(store, key, engine, passed, {"job": job, **data})

    def unchanged():
        if inventory([root]) != [row]:
            raise ValueError("installation changed")

    save(False, stage="started")
    try:
        draft = dispatch.dispatch(raw, "create", root, output=output)
        if draft["status"] != "prepared":
            raise ValueError("prepare failed")
        result = dispatch.dispatch(raw, "create", root, output=output, approval=draft["fingerprint"])
        if result["status"] != "verified":
            raise ValueError("inspect job before retry")
        receipt = result["receipt"]
        dispatch.batch_audit.verify_item(output, raw, receipt)
        unchanged()
        digest = receipt["model_sha256"]
        save(True, model_sha256=digest, request_sha256=receipt["request_sha256"],
             volume_mm3=receipt["measured"]["volume_mm3"])
        engine = "front_host"
        save(False, stage="started")
        proof = compat_host.run_host(root, output / "model.prt")
        if (proof["status"] != "rolled_back" or proof["compared_front"] is not True
                or proof["hole_count"] != 4 or proof["saved_part"] is not False
                or proof["live_endpoint"] is not False):
            raise ValueError("invalid host result")
        dispatch.batch_audit.verify_item(output, raw, receipt)
        unchanged()
        save(True, model_sha256=digest, comparison=proof)
    except Exception:
        save(False, stage="inspect_job_do_not_replay")
        raise
    return report(store, row)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["scan", "test"])
    parser.add_argument("--store", required=True, type=Path)
    parser.add_argument("--root", type=Path, action="append", default=[])
    parser.add_argument("--allow-test", action="store_true")
    args = parser.parse_args()
    if args.action == "test" and (not args.allow_test or len(args.root) != 1):
        parser.error("test requires one trusted --root and --allow-test")
    if args.action == "scan" and args.allow_test:
        parser.error("scan is read-only")
    try:
        if args.action == "scan":
            items = [report(args.store, row) for row in inventory(args.root)]
        else:
            items = [exercise(args.store, args.root[0])]
        print(json.dumps({"protocol": "nxak.matrix/1", "installations": items}, allow_nan=False))
        return 0 if args.action == "scan" or items[0]["isolated_pair_verified"] else 3
    except Exception as exc:
        print(json.dumps({"error": type(exc).__name__, "retry_allowed": False,
                          "action": "check_installation_store_and_job"}))
        return 3


if __name__ == "__main__":
    sys.exit(main())
