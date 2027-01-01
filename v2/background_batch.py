"""Preview or authorize a single, bounded sequence of isolated NX jobs."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path

import background
import background_shapes as shapes

LIMIT = 32768
MAX_ITEMS = 12
DEADLINE = 700


def read_input(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError("expected a regular file")
    with path.open("rb") as f:
        raw = f.read(LIMIT + 1)
    if len(raw) > LIMIT:
        raise ValueError("input too large")
    items = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=shapes._unique)
    if not isinstance(items, list) or not 1 <= len(items) <= MAX_ITEMS:
        raise ValueError("use 1..12 jobs")
    return items


def normalize(item):
    if not isinstance(item, dict):
        raise TypeError("expected a job")
    if item.get("shape", "box") == "box":
        if item.keys() - {"shape", "length", "width", "height"}:
            raise ValueError("unknown box fields")
        data = {
            "l": item.get("length", 40),
            "w": item.get("width", 30),
            "h": item.get("height", 20),
        }
        _, _, volume = shapes.recipe(data)
        request = {
            "shape": "box",
            "length": float(data["l"]),
            "width": float(data["w"]),
            "height": float(data["h"]),
        }
    else:
        _, _, volume = shapes.recipe(item)
        request = item
    return {"request": request, "expected_mm3": volume}


def preview(path, root=None):
    entries = []
    for i, item in enumerate(read_input(path), 1):
        try:
            entries.append(normalize(item))
        except (ValueError, TypeError, OverflowError) as err:
            raise ValueError(f"invalid shape at item {i}") from err
    binding = (
        hashlib.sha256(
            os.fsencode(os.path.normcase(str(root.resolve(strict=True))))
        ).hexdigest()
        if root
        else None
    )
    # The desktop manager also previews plans on installations without a runner.
    try:
        pin = background.runner_binding(background.runner(root)) if root else None
    except (ValueError, OSError):
        pin = None
    payload = {
        "version": 2,
        "runner_binding": pin,
        "installation": binding,
        "jobs": [entry["request"] for entry in entries],
    }
    encoded = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("utf8")
    return {
        "fingerprint": hashlib.sha256(encoded).hexdigest(),
        "installation": binding,
        "items": entries,
        "runner_binding": pin,
    }


def location(key):
    if not re.fullmatch(r"[0-9a-f]{64}", key):
        raise ValueError("invalid fingerprint")
    folder = Path.home() / ".nxak-v2" / "batches" / key
    if folder.resolve() != folder.absolute():
        raise ValueError("redirected state directory")
    return folder


def save(folder, record):
    fd, name = tempfile.mkstemp(dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf8") as stream:
            json.dump(record, stream, allow_nan=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, folder / "progress.json")
    finally:
        Path(name).unlink(missing_ok=True)


def status(key, stop=False):
    folder = location(key)
    info = shapes.read_json(folder / "progress.json")
    if info["fingerprint"] != key:
        raise ValueError("batch mismatch")
    if stop and info["state"] in ("running", "submitting", "waiting"):
        try:
            (folder / "stop").touch(exist_ok=False)
        except FileExistsError:
            pass
    return dict(info, stop_requested=(folder / "stop").exists())


def submit(root, request, *, expected_runner=None):
    from mcp.server.fastmcp import FastMCP

    menu = FastMCP("background_batch")
    background.register(menu, root, expected_runner=expected_runner)
    reply = asyncio.run(menu.call_tool("nx_background_submit", request))[1]
    key = reply["task_id"]
    if reply["state"] != "queued" or not re.fullmatch("[0-9a-f]{32}", key):
        raise ValueError("invalid job receipt")
    return key


def wait_for_job(key, request, *, job=None):
    """Record the digest from the same verified status that completes the job."""
    deadline = time.monotonic() + DEADLINE
    while time.monotonic() < deadline:
        result = background.status(key, True)
        if result["task_id"] != key:
            return "unknown"
        state = result["state"]
        if state == "completed":
            if request["shape"] == "box":
                expected = {
                    "l": request["length"],
                    "w": request["width"],
                    "h": request["height"],
                }
            else:
                expected = request["params"]
            digest = result.get("artifact_sha256")
            if (
                result.get("shape") != request["shape"]
                or result.get("dimensions_mm") != expected
                or result.get("artifact_integrity") != "matched"
                or not isinstance(digest, str)
                or not re.fullmatch(r"[0-9a-f]{64}", digest)
            ):
                return "unknown"
            if job is not None:
                job["artifact_sha256"] = digest
            return state
        if state not in ("running", "queued"):
            return state if state in ("failed", "interrupted") else "unknown"
        time.sleep(2)
    return "timeout"


def execute(path, root, approved, *, verify_completed=None):
    if not root or not root.is_absolute():
        raise ValueError("use an absolute NX installation path")
    root = root.resolve(strict=True)
    plan = preview(path, root)
    if not plan["runner_binding"] or approved != plan["fingerprint"]:
        raise ValueError("review the current plan first")
    background.runner(root)
    # Refuse a partially executable batch before creating the first part.
    for item in plan["items"]:
        spec = item["request"]
        if background._channel(root, spec["shape"]) == "csharp":
            import csharp774
            data = (dict(l=spec["length"], w=spec["width"], h=spec["height"])
                    if spec["shape"] == "box" else spec)
            csharp774.validate(data)
    if sys.platform != "win32":
        raise RuntimeError("requires Windows")
    folder = location(approved)
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    record = {
        "fingerprint": approved,
        "state": "running",
        "count": len(plan["items"]),
        "jobs": [],
    }
    save(folder, record)
    for index, item in enumerate(plan["items"], 1):
        if (folder / "stop").exists():
            record["state"] = "stopped"
            break
        job = {"index": index, "shape": item["request"]["shape"], "state": "submitting"}
        record["jobs"].append(job)
        record["state"] = "submitting"
        save(folder, record)
        try:
            key = submit(root, item["request"], expected_runner=plan["runner_binding"])
            job.update(task_id=key, state="waiting")
            record["state"] = "waiting"
            save(folder, record)
            state = wait_for_job(key, item["request"], job=job)
            if state == "completed" and verify_completed is not None:
                verify_completed(dict(job))
        except (Exception, KeyboardInterrupt):  # noqa: BLE001 - uncertain launches must not be repeated
            state = "unknown"
        job["state"] = state
        record["state"] = "running" if state == "completed" else state
        save(folder, record)
        if state != "completed":
            break
    else:
        record["state"] = "completed"
    save(folder, record)
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("jobs", nargs="?", type=Path)
    parser.add_argument("--root", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--approve")
    mode.add_argument("--status")
    mode.add_argument("--stop")
    args = parser.parse_args()
    code = 0
    try:
        if args.status is not None or args.stop is not None:
            if args.jobs or args.root:
                parser.error("use --status or --stop alone")
            result = status(
                args.stop if args.stop is not None else args.status,
                args.stop is not None,
            )
        elif not args.jobs:
            parser.error("provide a local JSON list")
        elif args.approve is not None:
            result = execute(args.jobs, args.root, args.approve)
            if result["state"] != "completed":
                code = 2
        else:
            result = preview(args.jobs, args.root)
    except FileExistsError:
        result = {"error": "batch already claimed; check --status, do not submit again"}
        code = 2
    except (ValueError, TypeError, KeyError, RuntimeError, OSError, OverflowError):
        result = {
            "error": "check input, installation, fingerprint and local state; do not retry an uncertain job"
        }
        code = 2
    print(json.dumps(result, indent=2, allow_nan=False))
    return code


if __name__ == "__main__":
    sys.exit(main())
