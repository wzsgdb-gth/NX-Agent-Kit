"""Offline, no-apply rehearsal for the two NXAK WorkBuddy stdio services.

Only a private scratch copy is changed and rolled back. The client configuration
is never opened for writing. No interpreter or configured command is executed.
"""
import argparse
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


def candidate(original, package, python, root):
    """Only replace the known launch commands. Never pass old env to a new service."""
    require(local(package).is_dir() and local(root).is_dir() and local(python).is_file())
    require(python.name.lower() in ("python.exe", "python", "python3"))
    servers = original["mcpServers"]
    result = deepcopy(original)
    scripts = {}
    for key, filename in TARGETS.items():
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
        script = package / "v2" / filename
        regular(script)
        new_args = ["-I", "-B", str(script), "--root", str(root)]
        if key == "nx_runtime":
            new_args += ["--background", "--gui"]
        result["mcpServers"][key].update(command=str(python), args=new_args, env={})
    legacy = scripts["nx_runtime"]
    require(legacy.name == "agent.py" and scripts["nx_api"] == legacy.parent / "src/api_service.py")
    return result


def rehearse(config, package, python, root):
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
            prepared = candidate(original, package, python, root)
            # Keep the exact initial bytes in memory only. Never persist a backup
            # beside the real configuration, and never touch any client cache.
            trial = folder / "trial.json"
            with trial.open("x", encoding="utf8") as stream:
                json.dump(prepared, stream, allow_nan=False)
            os.replace(trial, copy)
            observed = decode(read(copy)[1])
            require(observed == prepared)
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
        require(not folder.exists())
    finally:
        require(read(config) == before)
    return dict(mode="temporary_copy", targets=sorted(TARGETS), source_unchanged=True,
                unrelated_preserved=True, rollback_byte_exact=True, scratch_removed=True,
                client_changed=False, nx_started=False, commands_executed=False,
                runtime_verified=False, cutover_allowed=False)


class PrivateParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Invalid rehearsal arguments. Use --help.\n")


def main(argv=None):
    parser = PrivateParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--config", type=Path, default=Path.home() / ".workbuddy/mcp.json")
    parser.add_argument("--package", type=Path, required=True)
    parser.add_argument("--python", type=Path, default=Path(sys.executable))
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        report = rehearse(args.config.absolute(), args.package.absolute(),
                           args.python.absolute(), args.root.absolute())
    except (OSError, ValueError, TypeError, RuntimeError, OverflowError):
        print(json.dumps(dict(mode="temporary_copy", verified=False, cutover_allowed=False)))
        return 2
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
