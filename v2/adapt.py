"""Local NX installation discovery and minimal, non-destructive MCP configuration."""

import argparse
import asyncio
import json
import os
import re
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import api_diagnostics
import doctor
import nx_process
import recovery
from catalog import documents
from channel import query, state_path
from engineering import installation_id as identifier

REQUIRED = {
    "model": ["Features.CreateBlockFeatureBuilder"],
    "sketch": [
        "Features.CreateExtrudeBuilder",
        "Sketches.CreateNewSketchInPlaceBuilder",
    ],
    "direct": ["Features.CreateMoveFaceBuilder", "Features.CreateDatumPlaneBuilder"],
    "assembly": ["ComponentAssembly", "GetUserAttributes", "SetUserAttribute"],
}


def installed(path):
    path = Path(path).resolve()
    return any(
        (path / s).is_file()
        for s in ("NXBIN/ugraf.exe", "UGII/ugraf.exe", "NXBIN/run_journal.exe", "UGII/run_journal.exe")
    )


def discover(root=None, env=None):
    env = os.environ if env is None else env
    candidates = []
    if root:
        candidates.append(Path(root))
    else:
        for name in ("UGII_BASE_DIR", "UGII_ROOT_DIR"):
            if env.get(name):
                path = Path(env[name].strip('"'))
                candidates.extend([path, path.parent])
        for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
            if env.get(var):
                parent = Path(env[var]) / "Siemens"
                if parent.is_dir():
                    candidates.extend(parent.glob("NX*"))
    return sorted({path.resolve() for path in candidates if installed(path)})


def describe(root):
    docs = {p.suffix.lower() for p in documents(root)}
    hint = re.fullmatch(r"NX[ _-]?(\d+(?:[.]\d+)*)", root.name, re.IGNORECASE)
    return {
        "installation_id": identifier(root),
        "directory_version_hint": hint.group(1) if hint else None,
        "runner": nx_process.runner_available(root),
        "xml": ".xml" in docs,
        "hxx": ".hxx" in docs,
    }


def report(root=None, live=False, diagnose_role=None, compare_root=None):
    choices = discover(root)
    selected = choices[0] if len(choices) == 1 else None
    reference = None
    if diagnose_role is not None or compare_root is not None:
        if diagnose_role not in REQUIRED or not selected:
            raise ValueError(
                "API diagnosis requires a role and one selected installation"
            )
        if compare_root is not None:
            refs = discover(compare_root)
            if len(refs) != 1 or refs[0] == selected:
                raise ValueError("choose a different valid reference installation")
            reference = refs[0]
    try:
        mcp_version = version("mcp")
    except PackageNotFoundError:
        mcp_version = None
    result = {
        "python": sys.version.split()[0],
        "mcp": mcp_version,
        "installations": [describe(r) for r in choices],
        "selection": "unique" if selected else "ambiguous" if choices else "missing",
        "live": "not_requested",
        "verified_actions": [],
    }
    if live:
        try:
            envelope = query(state_path("default"), "nx_live_capabilities")
            caps = envelope["result"]
            if not isinstance(caps, dict) or not isinstance(
                caps.get("members_present"), dict
            ):
                raise TypeError("invalid probe")
            result["live"] = caps
            result["session_matches_selection"] = bool(
                selected and caps.get("installation_id") == identifier(selected)
            )
            if result["session_matches_selection"] and caps.get("work_part") is True:
                result["candidate_roles"] = [
                    role
                    for role, members in REQUIRED.items()
                    if all(
                        caps["members_present"].get(member) is True
                        for member in members
                    )
                ]
        except (KeyError, ValueError, OSError, EOFError, TypeError, AttributeError):
            result["live"] = "unavailable"
    result["plan"] = doctor.plan(result, REQUIRED)
    if diagnose_role:
        result["api_diagnostics"] = api_diagnostics.diagnose(
            result, selected, diagnose_role, REQUIRED[diagnose_role], reference
        )
    return result


def config(root=None, background=False, enable=(), probe=None, *, guide=False):
    choices = discover(root)
    if len(choices) != 1:
        raise ValueError("select exactly one valid NX installation with --root")
    path = choices[0]
    if (
        probe
        and "installations" in probe
        and (
            probe["selection"] != "unique"
            or probe["installations"][0]["installation_id"] != identifier(path)
        )
    ):
        raise ValueError("installation selection changed, rescan before configuring")
    script = str(Path(__file__).resolve().with_name("serve.py"))
    roles = ["adapt", "runtime"]
    if guide:
        roles.append("guide")
    if next(documents(path), None):
        roles.append("api")
    for role in dict.fromkeys(enable):
        if (
            role not in REQUIRED
            or not probe
            or role not in probe.get("candidate_roles", [])
            or probe["live"].get("installation_id") != identifier(path)
        ):
            raise ValueError("requested service needs a matching live capability check")
        roles.append(role)
    if background:
        if not root:
            raise ValueError("background requires an explicit trusted --root")
        if not nx_process.runner_available(path):
            raise ValueError("run_journal.exe unavailable")
        roles.append("background")
    servers = {}
    for role in roles:
        args = [script, role]
        if role != "guide":
            args.extend(["--root", str(path)])
        if role == "api":
            db = Path.home() / ".nxak-v2" / ("docs-" + identifier(path) + ".sqlite")
            args.extend(["--db", str(db)])
        servers["nxak2_" + role] = {"command": sys.executable, "args": args}
    return {"mcpServers": servers}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path)
    parser.add_argument("--live", action="store_true")
    parser.add_argument("--write", type=Path)
    parser.add_argument(
        "--check",
        type=Path,
        help="compare selected V2 entries without executing the supplied file",
    )
    parser.add_argument(
        "--verify",
        action="store_true",
        help="initialize generated MCP servers and list tools without invoking them",
    )
    parser.add_argument(
        "--guide", action="store_true", help="include local V2 examples and error hints"
    )
    parser.add_argument("--background", action="store_true")
    parser.add_argument(
        "--enable", choices=sorted(REQUIRED), action="append", default=[]
    )
    parser.add_argument(
        "--repair",
        type=Path,
        help="preview selected entries in an existing mixed JSON profile",
    )
    parser.add_argument(
        "--apply", action="store_true", help="verify, back up and apply the repair"
    )
    parser.add_argument(
        "--rollback", type=Path, help="restore an unchanged repaired profile"
    )
    parser.add_argument("--backup-id")
    parser.add_argument(
        "--diagnose-api",
        choices=sorted(REQUIRED),
        help="inspect selected .NET member IDs and optional live Python evidence",
    )
    parser.add_argument(
        "--compare-root", type=Path, help="reference NX installation for --diagnose-api"
    )
    args = parser.parse_args()
    if args.compare_root and not args.diagnose_api:
        parser.error("--compare-root requires --diagnose-api")
    if args.diagnose_api and any(
        (
            args.write,
            args.repair,
            args.check,
            args.enable,
            args.background,
            args.verify,
            args.guide,
            args.rollback,
        )
    ):
        parser.error(
            "use --diagnose-api independently with optional --root, --live and --compare-root"
        )
    if args.apply and not args.repair:
        parser.error("--apply requires --repair")
    if args.repair and (args.write or args.check):
        parser.error("--repair cannot be combined with --write or --check")
    if args.rollback or args.backup_id is not None:
        if (
            not args.rollback
            or not args.backup_id
            or any(
                (
                    args.root,
                    args.live,
                    args.write,
                    args.check,
                    args.verify,
                    args.guide,
                    args.background,
                    args.enable,
                    args.repair,
                )
            )
        ):
            parser.error("use --rollback FILE --backup-id ID alone")
        try:
            print(json.dumps(recovery.rollback(args.rollback, args.backup_id)))
        except (ValueError, OSError, RuntimeError):
            print(
                json.dumps(
                    {
                        "error": "rollback failed, check backup id, file changes and permissions"
                    }
                )
            )
            raise SystemExit(2)
        return
    result = {}
    failed = False
    try:
        result = report(
            args.root,
            args.live or bool(args.enable),
            args.diagnose_api,
            args.compare_root,
        )
        if (
            args.repair
            or args.write
            or args.check
            or args.verify
            or args.enable
            or args.background
        ):
            if args.live and result.get("session_matches_selection") is not True:
                raise ValueError("NX session missing or installation mismatch")
            if result["mcp"] is None:
                raise ValueError(
                    "install V2 requirements in the external Python environment"
                )
            data = config(
                args.root, args.background, args.enable, result, guide=args.guide
            )
            if args.check:
                result["audit"] = doctor.audit(args.check, data)
                failed = result["audit"]["status"] != "match" and not args.write
            if args.repair:
                result["repair"], transaction = recovery.plan(args.repair, data)
            if (
                args.verify
                or (args.check and args.write)
                or (args.apply and result["repair"]["status"] == "planned")
            ):
                result["verification"] = asyncio.run(doctor.verify(data))
                if not result["verification"]["ok"]:
                    raise ValueError(
                        "generated profile failed MCP handshake, nothing written"
                    )
            if args.apply:
                recovery.apply(result["repair"], transaction)
            if args.write:
                with args.write.open("x", encoding="utf8") as f:
                    json.dump(data, f, ensure_ascii=False, indent=2)
                result["output_check"] = doctor.audit(args.write, data)["status"]
                failed = result["output_check"] != "match"
    except FileExistsError:
        result["error"] = "output exists, choose a new filename"
        failed = True
    except (OSError, RuntimeError):
        result["error"] = "cannot access local profile, check directory and permissions"
        failed = True
    except ValueError as exc:
        result["error"] = str(exc)
        failed = True
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if failed:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
