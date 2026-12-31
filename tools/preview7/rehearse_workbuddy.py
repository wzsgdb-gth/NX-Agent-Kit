"""Offline, no-apply rehearsal for the two NXAK WorkBuddy stdio services.

Only a private scratch copy is changed and rolled back. The client configuration
is never opened for writing. By default no commands run.
--verify-stdio starts only the current interpreter and the two fixed scripts
from a trusted --package. It never runs old commands or probes GUI windows.
"""
import argparse
import asyncio
import hashlib
from copy import deepcopy
import json
import math
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory

TARGETS = {"nx_api": "workbuddy_api.py", "nx_runtime": "workbuddy_runtime.py"}
LIMIT = 4 * 1024 * 1024


def require(ok):
    if not ok:
        raise ValueError("unsupported or changed configuration")


def unique(pairs):
    obj = dict(pairs)
    require(len(obj) == len(pairs))
    return obj


def finite(value):
    result = float(value)
    require(math.isfinite(result))
    return result


def decode(raw):
    require(0 < len(raw) <= LIMIT)
    obj = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique,
                     parse_constant=finite, parse_float=finite)
    require(isinstance(obj, dict) and isinstance(obj.get("mcpServers"), dict))
    return obj


def local(path):
    require(path.is_absolute() and not path.drive.startswith(chr(92))
            and not path.is_symlink() and path.resolve(strict=True) == path)
    return path


def regular(path):
    info = local(path).stat()
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns


def read(path):
    before = regular(path)
    require(0 < before[2] <= LIMIT)
    with path.open("rb") as stream:
        raw = stream.read(LIMIT + 1)
    require(len(raw) == before[2] and regular(path) == before)
    return before, raw


def launch_args(package, root, key, live):
    script = package / "v2" / TARGETS[key]
    regular(script)
    args = ["-I", "-B", str(script), "--root", str(root)]
    if key == "nx_runtime":
        args += ["--background", "--gui"]
        if live:
            args.append("--live")
    return args


def checked_launches(observed, package, root, live):
    """Validate both entries before launching either. Ignore all other fields."""
    require(local(package).is_dir() and local(package / "v2").is_dir() and local(root).is_dir())
    require(local(Path(sys.executable)).is_file())
    launches = {}
    for key in TARGETS:
        entry = observed["mcpServers"][key]
        fixed = launch_args(package, root, key, live)
        require(entry["command"] == sys.executable and entry["args"] == fixed and entry["env"] == {})
        launches[key] = fixed
    return launches


async def probe_stdio(launches, root, scratch):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    # Load the developer checks from this checkout, never from a client setting.
    here = Path(__file__).resolve().parent
    sys.path[:0] = [str(here), str(here.parents[1] / "v2")]
    try:
        from verify_workbuddy import API, RUNTIME, call, check_menu
        import migration_schema  # preload the local schema checker for check_menu
    finally:
        del sys.path[:2]

    expected = hashlib.sha256(os.path.normcase(str(root.resolve())).encode()).hexdigest()[:16]
    total = 0
    for key, args in launches.items():
        folder = scratch / key
        folder.mkdir(mode=0o700)
        home = dict.fromkeys(("HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
                              "UGII_USER_PROFILE_DIR"), str(folder))
        home.update(HOMEDRIVE=folder.drive, HOMEPATH=str(folder)[len(folder.drive):])
        params = StdioServerParameters(command=sys.executable, args=args, cwd=folder, env=home)
        with open(os.devnull, "w") as silent:
            async with asyncio.timeout(45), stdio_client(params, errlog=silent) as pipes:
                async with ClientSession(*pipes) as client:
                    await client.initialize()
                    names = await check_menu(client, API if key == "nx_api" else RUNTIME)
                    total += len(names)
                    if key == "nx_api":
                        env = await call(client, "dev_environment")
                        build = env["build"]
                        selected = f"nx-{expected}-{build}" if build else expected
                        require(Path(env["root"]) == root and env["selected_id"] == selected
                                and env["index_exists"] is False)
                    else:
                        status = await call(client, "nx_status")
                        toolbox = await call(client, "nx_toolbox")
                        for data in (status, toolbox):
                            require(data["connected"] is False and data["state"] == "offline"
                                    and data["work_part"] is None)
                        require(toolbox["visible"] == names and toolbox["installation_id"] == expected)
    require(total == 14)
    return dict(stdio_verified=True, schemas_matched=total, listener="offline",
                selected_id_verified=True, gui_calls=0)


def candidate(original, package, python, root, live=False):
    """Only replace the known launch commands. Never pass old env to a new service."""
    require(local(package).is_dir() and local(root).is_dir() and local(python).is_file())
    require(python.name.lower() in ("python.exe", "python", "python3"))
    servers = original["mcpServers"]
    result = deepcopy(original)
    scripts = {}
    for key in TARGETS:
        old = servers.get(key)
        require(isinstance(old, dict) and old.get("disabled", False) is False)
        require(old.get("type", "stdio") == "stdio" and "url" not in old)
        command = old.get("command")
        require(isinstance(command, str) and Path(command).is_absolute()
                and Path(command).name.lower() == "python.exe")
        args = old.get("args")
        require(isinstance(args, list) and len(args) >= 2 and all(type(s) is str for s in args))
        require(args[0] == "-B" and args[2:] == (["serve"] if key == "nx_runtime" else []))
        scripts[key] = Path(args[1])
        require(scripts[key].is_absolute())
        env = old.get("env")
        require(isinstance(env, dict) and isinstance(env.get("UGII_BASE_DIR"), str)
                and Path(env["UGII_BASE_DIR"]) == root)
        new_args = launch_args(package, root, key, live)
        result["mcpServers"][key].update(command=str(python), args=new_args, env={})
    legacy = scripts["nx_runtime"]
    require(legacy.name == "agent.py" and scripts["nx_api"] == legacy.parent / "src/api_service.py")
    return result


def rehearse(config, package, python, root, *, live=False, verify_stdio=False):
    details = dict(live_requested=True) if live else {}
    before = read(config)
    try:
        with TemporaryDirectory(prefix="nxak-rehearsal-") as temp:
            folder = Path(temp).resolve(strict=True)
            require(folder != config.parent and config.parent not in folder.parents)
            copy = folder / "mcp.json"
            with copy.open("xb") as stream:
                stream.write(before[1])
            raw = read(copy)[1]
            require(raw == before[1])
            original = decode(raw)
            prepared = candidate(original, package, python, root, live)
            # Keep the exact initial bytes in memory only. Never persist a backup
            # beside the real configuration, and never touch any client cache.
            trial = folder / "trial.json"
            with trial.open("x", encoding="utf8") as stream:
                json.dump(prepared, stream, allow_nan=False)
            os.replace(trial, copy)
            observed = decode(read(copy)[1])
            require(observed == prepared)
            if verify_stdio:
                launches = checked_launches(observed, package, root, live)
            for key in TARGETS:
                new = observed["mcpServers"][key]
                previous = original["mcpServers"][key]
                require(new["env"] == {} and new["args"] != previous["args"])
                for field in ("command", "args", "env"):
                    new[field] = previous[field]
            require(observed == original)
            with trial.open("xb") as stream:
                stream.write(raw)
            os.replace(trial, copy)
            require(read(copy)[1] == before[1])
            if verify_stdio:
                try:
                    details.update(asyncio.run(probe_stdio(launches, root, folder)))
                except Exception:
                    raise ValueError('stdio verification failed') from None
        require(not folder.exists())
    finally:
        require(read(config) == before)
    return dict(mode="temporary_copy", targets=sorted(TARGETS), source_unchanged=True,
                unrelated_preserved=True, rollback_byte_exact=True, scratch_removed=True,
                client_changed=False, nx_started=False, commands_executed=verify_stdio,
                runtime_verified=False, cutover_allowed=False, **details)


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid rehearsal arguments. Use --help.\n")


def main(argv=None):
    parser = PrivateParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--config", type=Path, default=Path.home() / ".workbuddy/mcp.json")
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--live", action="store_true", help="enable live discovery in the trial only")
    parser.add_argument("--verify-stdio", action="store_true",
                        help="check the two offline menus from a trusted local package using this Python")
    args = parser.parse_args(argv)
    try:
        report = rehearse(args.config.absolute(), args.package.absolute(),
                           args.python.absolute(), args.root.absolute(),
                           live=args.live, verify_stdio=args.verify_stdio)
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        print(json.dumps(dict(mode="temporary_copy", verified=False, cutover_allowed=False)))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
