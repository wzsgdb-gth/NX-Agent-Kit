"""Generate isolated local MCP profiles. No profile executes NX writes."""

import argparse
import hashlib
import json
import os
import re
import secrets
import sys
import time
from pathlib import Path

import adapt
import channel
import doctor
import production
import recovery
import solid_ops
import solid_tools
from engineering import installation_id
from resident import client as resident_client
from serve import StrictMenu
from task_journal import bound_installation, stage

MODES = ("read", "confirm", "batch")


def canonical(data):
    return json.dumps(
        data, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode("ascii")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def session(root, resident=None):
    expected = installation_id(root)
    if resident is not None:
        caps = resident_client.ask(root, resident, "nx_status").get("result")
        if not isinstance(caps, dict) or caps.get("connected") is not True:
            raise ValueError("resident session unavailable")
    else:
        caps = channel.query(
            channel.state_path("default"), "nx_live_capabilities", expected=expected
        ).get("result")
        if not isinstance(caps, dict) or caps.get("installation_id") != expected:
            raise ValueError("mismatched installation")
    pid = caps.get("session_pid")
    if caps.get("work_part") is not True or type(pid) is not int or pid <= 0:
        raise ValueError("matching live work part and updated V2 probe required")
    return solid_ops.tag(caps.get("work_part_tag")), pid


def inspect_plan(root, source, resident=None):
    data = json.loads(
        recovery.read(source, 24576).decode("utf-8-sig"),
        object_pairs_hook=doctor.unique_object,
    )
    if not isinstance(data, dict) or set(data) != {"ops"}:
        raise ValueError("expected a single ops list")
    part, pid = session(root, resident)
    params = {"ops": data["ops"], "part": part}
    volumes = production.validate(
        solid_ops, {"op": "production", "kind": "script", "params": params}
    )
    reviewed = {
        "installation_id": installation_id(root),
        "params": params,
        "session_pid": pid,
    }
    if resident is not None:
        reviewed["resident"] = resident
    if len(canonical(reviewed)) > 24576:
        raise ValueError("review data too large")
    return {
        "review": reviewed,
        "expected_volumes_mm3": volumes,
        "digest": digest(canonical(reviewed)),
    }


def grant_path(key):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("invalid approval id")
    directory = Path.home() / ".nxak-v2" / "approvals"
    if directory.resolve() != directory.absolute():
        raise ValueError("redirected approval directory")
    return directory / (key + ".json")


def save_new(path, data):
    fd = os.open(
        path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600
    )
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)


def issue(root, source, approved, resident=None):
    plan = inspect_plan(root, source, resident)
    if approved != plan["digest"]:
        raise ValueError("reviewed steps, part or installation changed")
    raw = canonical(
        {
            "review": plan["review"],
            "session_pid": plan["review"]["session_pid"],
            "created": time.time(),
            "nonce": secrets.token_hex(16),
        }
    )
    key = digest(raw)
    path = grant_path(key)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    save_new(path, raw)
    return key


def submit_once(root, key, resident=None):
    if bound_installation.get() != installation_id(root):
        raise ValueError("unbound session")
    path = grant_path(key)
    raw = recovery.read(path, 32768)
    if digest(raw) != key:
        raise ValueError("changed approval file")
    data = json.loads(raw, object_pairs_hook=doctor.unique_object)
    review = data["review"]
    params = review["params"]
    if (
        review["installation_id"] != installation_id(root)
        or review.get("resident") != resident
        or review.get("session_pid") != data.get("session_pid")
        or session(root, resident) != (params["part"], data["session_pid"])
        or path.with_suffix(".revoked").exists()
    ):
        raise ValueError("wrong installation or work part")
    if not 0 <= time.time() - data["created"] <= 900:
        raise ValueError("approval expired")
    # Only one process can claim this exact grant. A failed stage burns the grant.
    save_new(path.with_suffix(".claimed"), b"")
    path.unlink()
    job = {"op": "production", "kind": "script", "params": params}
    volumes = production.validate(solid_ops, job)
    result = stage(job, approval=(key, raw))
    return {**result, "kind": "script", "expected_volumes_mm3": volumes}


def revoke(key):
    path = grant_path(key)
    if not path.is_file() and not path.with_suffix(".claimed").is_file():
        raise ValueError("unknown grant")
    try:
        save_new(path.with_suffix(".revoked"), b"")
    except FileExistsError:
        pass
    return {"revocation_requested": True}


def create(root, mode="read", key=None, resident=None):
    if mode not in MODES or (mode == "batch") != (key is not None):
        raise ValueError("invalid mode or approval")
    if not adapt.installed(root):
        raise ValueError("select a valid installation")
    server = StrictMenu("nxak2_" + mode)
    server.expected = installation_id(root)

    selected = resident_client.Session(root, resident) if resident is not None else None

    def read(method):
        if selected is not None:
            reply = selected.ask(method)
            if "result" not in reply:
                raise RuntimeError("NX resident read failed")
            return reply["result"]
        reply = channel.query(
            channel.state_path("default"), method, expected=server.expected
        )
        if "result" not in reply:
            raise RuntimeError("NX read failed")
        return reply["result"]

    @server.tool()
    def nx_status() -> dict[str, object]:
        """Read current NX status."""
        return read("nx_status")

    @server.tool()
    def nx_part_info() -> dict[str, object]:
        """Count work-part bodies and features. Only the foreground Journal ends."""
        return read("nx_part_info")

    if mode == "confirm":
        solid_tools.primitives(server)
    elif mode == "batch":
        grant_path(key)

        @server.tool()
        def stage_reviewed_batch() -> dict[str, object]:
            """Consume one reviewed grant and stage its fixed steps for manual approval in NX."""
            return submit_once(root, key, resident)

    return server


def generate(root, mode, output, source=None, approved=None, resident=None):
    if mode not in MODES or not adapt.installed(root):
        raise ValueError("invalid mode or installation")
    if mode == "batch":
        if not source or not approved:
            raise ValueError("preview a plan and explicitly approve its digest")
    elif source is not None or approved is not None:
        raise ValueError("only batch takes a plan")
    args = [
        str(Path(__file__).resolve()),
        "--serve",
        "--root",
        str(root.resolve()),
        "--mode",
        mode,
    ]
    if resident is not None:
        if not re.fullmatch("res[0-9a-f]{24}", resident) or mode == "confirm":
            raise ValueError("use resident with read or batch")
        args.extend(["--resident", resident])
    key = None
    if mode == "batch":
        key = issue(root, source, approved, resident)
        args.extend(["--grant", key])
    profile = {
        "mcpServers": {"nxak2_" + mode: {"command": sys.executable, "args": args}}
    }
    try:
        save_new(output, canonical(profile))
    except OSError:
        if key:
            grant_path(key).unlink(missing_ok=True)
        raise
    return {"mode": mode, "written": True, "model_modified": False}


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--revoke-grant", help="revoke an existing approval by id")
    parser.add_argument("--mode", choices=MODES, default="read")
    parser.add_argument("--write", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--approve")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--grant")
    parser.add_argument(
        "--resident", help="pin a read or batch profile to one resident endpoint"
    )
    args = parser.parse_args()
    if args.revoke_grant is not None:
        if any(
            (
                args.root,
                args.write,
                args.plan,
                args.approve,
                args.serve,
                args.grant,
                args.resident,
                args.mode != "read",
            )
        ):
            parser.error("use --revoke-grant ID alone")
        try:
            print(json.dumps(revoke(args.revoke_grant)))
        except (OSError, ValueError, RuntimeError):
            parser.exit(
                2, "Cannot revoke grant. Check the approval id and local state.\n"
            )
        return
    if args.root is None:
        parser.error("--root is required")
    if args.resident is not None and (
        args.mode == "confirm" or not re.fullmatch("res[0-9a-f]{24}", args.resident)
    ):
        parser.error("resident requires a valid profile in read or batch mode")
    try:
        root = args.root.resolve(strict=True)
        if not adapt.installed(root):
            raise ValueError("invalid installation")
        if args.serve:
            if args.write or args.plan or args.approve is not None:
                parser.error("server cannot create grants")
            create(root, args.mode, args.grant, args.resident).run(transport="stdio")
            return
        if args.grant is not None:
            parser.error("use --grant only with --serve")
        if args.write:
            result = generate(
                root, args.mode, args.write, args.plan, args.approve, args.resident
            )
        elif args.mode == "batch" and args.plan and args.approve is None:
            result = inspect_plan(root, args.plan, args.resident)
        else:
            parser.error("supply --write or preview with --mode batch --plan FILE")
        print(json.dumps(result, indent=2))
    except (
        ValueError,
        TypeError,
        KeyError,
        EOFError,
        OSError,
        RuntimeError,
        ArithmeticError,
    ):
        parser.exit(
            2,
            "Check installation, active Journal, plan, digest and unused output filename.\n",
        )


if __name__ == "__main__":
    main()
