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
import production_tools
import recovery
import solid_ops
import solid_tools
from engineering import installation_id
from serve import StrictMenu
from task_journal import bound_installation

MODES = ("read", "confirm", "batch")


def canonical(data):
    return json.dumps(
        data, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode("ascii")


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def current_part(root):
    expected = installation_id(root)
    caps = channel.query(
        channel.state_path("default"), "nx_live_capabilities", expected=expected
    ).get("result")
    if (
        not isinstance(caps, dict)
        or caps.get("installation_id") != expected
        or caps.get("work_part") is not True
    ):
        raise ValueError("matching live work part required")
    return solid_ops.tag(caps.get("work_part_tag"))


def inspect_plan(root, source):
    data = json.loads(
        recovery.read(source, 24576).decode("utf-8-sig"),
        object_pairs_hook=doctor.unique_object,
    )
    if not isinstance(data, dict) or set(data) != {"ops"}:
        raise ValueError("expected a single ops list")
    params = {"ops": data["ops"], "part": current_part(root)}
    volumes = production.validate(
        solid_ops, {"op": "production", "kind": "script", "params": params}
    )
    reviewed = {"installation_id": installation_id(root), "params": params}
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


def issue(root, source, approved):
    plan = inspect_plan(root, source)
    if approved != plan["digest"]:
        raise ValueError("reviewed steps, part or installation changed")
    raw = canonical(
        {
            "review": plan["review"],
            "created": time.time(),
            "nonce": secrets.token_hex(16),
        }
    )
    key = digest(raw)
    path = grant_path(key)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    save_new(path, raw)
    return key


def submit_once(root, key):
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
        or current_part(root) != params["part"]
    ):
        raise ValueError("wrong installation or work part")
    if not 0 <= time.time() - data["created"] <= 900:
        raise ValueError("approval expired")
    # Only one process can claim this exact grant. A failed stage burns the grant.
    save_new(path.with_suffix(".claimed"), b"")
    path.unlink()
    return production_tools.submit("script", params)


def create(root, mode="read", key=None):
    if mode not in MODES or (mode == "batch") != (key is not None):
        raise ValueError("invalid mode or approval")
    if not adapt.installed(root):
        raise ValueError("select a valid installation")
    server = StrictMenu("nxak2_" + mode)
    server.expected = installation_id(root)

    def read(method):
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
        """Count work-part bodies and features and end the Journal window."""
        return read("nx_part_info")

    if mode == "confirm":
        solid_tools.primitives(server)
    elif mode == "batch":
        grant_path(key)

        @server.tool()
        def stage_reviewed_batch() -> dict[str, object]:
            """Consume one reviewed grant and stage its fixed steps for manual approval in NX."""
            return submit_once(root, key)

    return server


def generate(root, mode, output, source=None, approved=None):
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
    key = None
    if mode == "batch":
        key = issue(root, source, approved)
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
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--mode", choices=MODES, default="read")
    parser.add_argument("--write", type=Path)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--approve")
    parser.add_argument("--serve", action="store_true")
    parser.add_argument("--grant")
    args = parser.parse_args()
    try:
        root = args.root.resolve(strict=True)
        if not adapt.installed(root):
            raise ValueError("invalid installation")
        if args.serve:
            if args.write or args.plan or args.approve is not None:
                parser.error("server cannot create grants")
            create(root, args.mode, args.grant).run(transport="stdio")
            return
        if args.grant is not None:
            parser.error("use --grant only with --serve")
        if args.write:
            result = generate(root, args.mode, args.write, args.plan, args.approve)
        elif args.mode == "batch" and args.plan and args.approve is None:
            result = inspect_plan(root, args.plan)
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
