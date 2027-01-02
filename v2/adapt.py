"""Local NX installation discovery and minimal, non-destructive MCP configuration."""

import argparse
import asyncio
import json
import os
import re
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import dc_mcp
import api_diagnostics
import doctor
import nx_process
import runtime774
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


_PRODUCT = re.compile(r"(?:NX|Designcenter)[ _-]*(\d+(?:\.\d+)*)", re.IGNORECASE)


def _windows_roots(reg):
    """Read only product install locations, in both Windows registry views."""
    for hive in (reg.HKEY_LOCAL_MACHINE, reg.HKEY_CURRENT_USER):
        for view in (reg.KEY_WOW64_64KEY, reg.KEY_WOW64_32KEY):
            access = reg.KEY_READ | view
            try:
                with reg.OpenKey(hive, r"SOFTWARE\Siemens", 0, access) as vendor:
                    for i in range(reg.QueryInfoKey(vendor)[0]):
                        try:
                            name = reg.EnumKey(vendor, i)
                            if not _PRODUCT.fullmatch(name):
                                continue
                            with reg.OpenKey(vendor, name, 0, access) as product:
                                for field in ("UGII_BASE_DIR", "INSTALLDIR"):
                                    try:
                                        value, kind = reg.QueryValueEx(product, field)
                                        if not isinstance(value, str):
                                            continue
                                        if kind == reg.REG_EXPAND_SZ:
                                            value = reg.ExpandEnvironmentStrings(value)
                                        elif kind != reg.REG_SZ:
                                            continue
                                        yield value
                                    except (OSError, ValueError):
                                        continue
                        except OSError:
                            continue
            except OSError:
                continue


def _registry_roots():
    if os.name == "nt":
        import winreg
        yield from _windows_roots(winreg)


def _local_path(value):
    if not value:
        return None
    path = Path(os.fspath(value).strip().strip('"'))
    if (not path.is_absolute() or str(path).startswith(("//", "\\"))
            or ".." in path.parts or "\0" in str(path)):
        return None
    if os.name == "nt":
        import ctypes
        if (":" in str(path)[len(path.drive):]
                or ctypes.windll.kernel32.GetDriveTypeW(path.anchor) not in (2, 3, 5, 6)):
            return None
    return path


def _automatic_candidates(env, registry):
    for value in (env.get("UGII_BASE_DIR"), env.get("UGII_ROOT_DIR"), *registry):
        path = _local_path(value)
        if path:
            yield path.parent if path.name.upper() in ("NXBIN", "UGII") else path
    for var in ("ProgramFiles", "ProgramW6432", "ProgramFiles(x86)"):
        base = _local_path(env.get(var))
        if base:
            try:
                for path in (base / "Siemens").iterdir():
                    if path.name.upper().startswith("NX") or _PRODUCT.fullmatch(path.name):
                        yield path
            except OSError:
                continue


def discover(root=None, env=None):
    """Explicit roots never fall back. Injecting an environment isolates host registry state."""
    if root is not None:
        candidates = [Path(root)] if root else []
    elif env is not None:
        candidates = _automatic_candidates(env, ())
    else:
        candidates = _automatic_candidates(os.environ, _registry_roots())
    choices = set()
    for path in candidates:
        try:
            if installed(path):
                choices.add(path.resolve())
        except (OSError, RuntimeError, ValueError):
            continue
    return sorted(choices)


def additional_docs(root):
    for relative in ("UGOPEN/uf.h", "UGOPEN/uf_modl.h", "UGOPEN/pythonStubs/NXOpen/__init__.pyi"):
        path = root / relative
        if path.is_file() and path.resolve() == path and path.stat().st_nlink == 1:
            return True
    return False


def has_docs(root):
    return bool(next(documents(root), None) or additional_docs(root))


def describe(root, shape="box"):
    docs = {p.suffix.lower() for p in documents(root)}
    hint = _PRODUCT.fullmatch(root.name)
    official, = dc_mcp.scan([root])
    return {
        "installation_id": identifier(root),
        "directory_version_hint": hint.group(1) if hint else None,
        "build": official.get("build"),
        "official_mcp": {k: v for k, v in official.items() if k not in ("installation_id", "build")},
        "runner": nx_process.runner_available(root),
        "box_runtime": runtime774.select(root),
        "requested_runtime": dict(runtime774.select(root, shape), shape=shape),
        "xml": ".xml" in docs,
        "hxx": ".hxx" in docs,
        "additional_docs": additional_docs(root),
    }


def select_build(version):
    """Use local executable version resources only. Never pick the first of several installs."""
    if not isinstance(version, str) or not re.fullmatch(r"[0-9]{1,5}(?:[.][0-9]{1,6}){0,3}", version):
        raise ValueError("expected a numeric NX release or build")
    matches = []
    for root in discover():
        row, = dc_mcp.scan([root])
        build = row.get("build")
        if build and (build == version or build.startswith(version + ".")):
            matches.append(root)
    if len(matches) != 1:
        raise ValueError("expected one matching binary build, use --root to disambiguate")
    return matches[0]


def report(root=None, live=False, diagnose_role=None, compare_root=None, *, shape="box"):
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
        "installations": [describe(r, shape) for r in choices],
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
    if has_docs(path):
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
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--root", type=Path)
    selection.add_argument("--version", help="select a unique local executable build, e.g. 2612 or 2612.1700")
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
                    args.version,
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
        if args.version is not None:
            args.root = select_build(args.version)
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
