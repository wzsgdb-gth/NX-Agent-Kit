"""WorkBuddy 07.67. Run with the client closed. Keep the private backup and pin locally.

Only the named V1 aliases and the V1 enable flag are owned. Leave V1 installed.
A plugin archive is an optional local code snapshot, never extracted or run here.
"""
import argparse
import hashlib
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import stat
import sys
from tempfile import NamedTemporaryFile
from zipfile import ZipFile, ZIP_DEFLATED

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rehearse_workbuddy as wb
from workbuddy_project import local, require

V1 = "nx-agent-kit@workbuddy-plugins-local"
V2 = "nx-agent-kit-v2@workbuddy-plugins-local"
ALIASES = ("nx_api", "nx_runtime")
PLAN = "private-rollback.json"
ARCHIVE = "nx-agent-kit-v1.zip"
TARGETS = (("mcp.json", "mcpServers", ALIASES), ("settings.json", "enabledPlugins", (V1,)))
DEC = json.JSONDecoder(object_pairs_hook=wb.unique, parse_constant=wb.finite, parse_float=wb.finite)


def encode(obj):
    return json.dumps(obj, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def parse(raw):
    text = raw.decode("utf-8-sig")
    obj = DEC.decode(text)
    require(type(obj) is dict)
    return text, obj


def read(path):
    return wb.read(local(path, True))


def members(text, start):
    """Locate value tokens without reserializing any unowned JSON field."""
    def skip(pos):
        return re.compile(r"[ \r\n\t]*").match(text, pos).end()
    offset = skip(start)
    require(text[offset] == "{")
    offset = skip(offset + 1)
    spans = {}
    while text[offset] != "}":
        key, offset = DEC.raw_decode(text, offset)
        offset = skip(offset)
        require(text[offset] == ":")
        begin = skip(offset + 1)
        _, end = DEC.raw_decode(text, begin)
        spans[key] = (begin, end)
        offset = skip(end)
        if text[offset] == "}":
            break
        require(text[offset] == ",")
        offset = skip(offset + 1)
    return spans


def inspect(raw, section, keys):
    text, obj = parse(raw)
    group = obj[section]
    require(type(group) is dict and len({k.casefold() for k in group}) == len(group))
    spans = members(text, members(text, 0)[section][0])
    return text, group, {k: spans[k] for k in keys}


def check_launches(values):
    require(set(values) == set(ALIASES))
    for item in values.values():
        require(type(item) is dict and type(item.get("command")) is str)
        local(Path(item["command"]), True)
        args = item.get("args")
        require(type(args) is list and all(type(arg) is str for arg in args))


def archive(profile, folder):
    installed = parse(read(profile / "plugins/installed_plugins.json")[1])[1]["plugins"][V1]
    entry, = installed
    require(entry["scope"] == "user" and re.fullmatch(r"\d+\.\d+\.\d+", entry["version"]))
    source = local(Path(entry["installPath"]))
    require(source == profile / "plugins/cache/workbuddy-plugins-local/nx-agent-kit" / entry["version"])
    local(source / "mcp.json", True)
    path = folder / ARCHIVE
    total = 0
    with ZipFile(path, "x", compression=ZIP_DEFLATED) as output:
        for root, dirs, files in os.walk(source, onerror=raise_error):
            rel = Path(root).relative_to(source)
            dirs[:] = [d for d in dirs if d != "__pycache__" and (rel / d).as_posix() != "runtime/workspace"]
            for name in dirs + files:
                info = (Path(root) / name).lstat()
                require(not stat.S_ISLNK(info.st_mode) and not (
                    getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT))
            for name in files:
                item = Path(root) / name
                info = item.stat()
                total += info.st_size
                require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and total <= 512 * 1024**2)
                output.write(item, (rel / name).as_posix())
    with ZipFile(path) as z:
        require(z.testzip() is None and "mcp.json" in z.namelist())
    return filehash(path)


def raise_error(exc):
    raise exc


def filehash(path):
    with local(path, True).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def prepare(profile, folder, candidate, archive_plugin=False):
    local(profile)
    local(folder.parent)
    require(not folder.is_relative_to(profile) and not folder.exists())
    candidate_obj = parse(read(candidate)[1])[1]
    require(set(candidate_obj) == {"mcpServers"})
    new = candidate_obj["mcpServers"]
    check_launches(new)
    old = {}
    for filename, section, keys in TARGETS:
        raw = read(profile / filename)[1]
        text, group, spans = inspect(raw, section, keys)
        if section == "enabledPlugins":
            require(group[V1] is True and group[V2] is True)
        else:
            check_launches({k: group[k] for k in keys})
            require(all(group[k] != new[k] for k in keys))
            require(any(v.replace("\\", "/").endswith("/src/api_service.py") for v in group["nx_api"]["args"]))
            require(any(v.replace("\\", "/").endswith("/agent.py") for v in group["nx_runtime"]["args"]))
        old.update({k: text[i:j] for k, (i,j) in spans.items()})
    folder.mkdir(mode=0o700)
    plan = dict(schema=1, profile=str(profile), old=old, new={**new, V1: False},
                archive=archive(profile, folder) if archive_plugin else None)
    payload = encode(plan).encode()
    with (folder / PLAN).open("xb") as stream:
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    require(read(folder / PLAN)[1] == payload)
    return dict(pin=sha256(payload).hexdigest(), archive=plan["archive"], changed=False)


def replace(path, expected, payload):
    with NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        tmp = Path(stream.name)
        stream.write(payload)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        require(read(tmp)[1] == payload and read(path) == expected)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
    require(read(path)[1] == payload)


def transition(profile, folder, action, pin):
    local(profile)
    local(folder)
    require(action in ("switch", "rollback", "status") and not folder.is_relative_to(profile))
    payload = read(folder / PLAN)[1]
    require(sha256(payload).hexdigest() == pin)
    plan = parse(payload)[1]
    require(plan["schema"] == 1 and plan["profile"] == str(profile))
    if plan["archive"]:
        require(filehash(folder / ARCHIVE) == plan["archive"])
    old, new = plan["old"], plan["new"]
    check_launches({k: new[k] if action == "switch" else DEC.decode(old[k]) for k in ALIASES})
    lock = folder / "transaction.lock"
    with lock.open("xb"):
        pass
    try:
        pending = []
        states = {}
        for filename, section, keys in TARGETS:
            path = profile / filename
            before = read(path)
            text, group, spans = inspect(before[1], section, keys)
            if section == "enabledPlugins" and action == "switch":
                require(group[V2] is True)
            for k in sorted(keys, key=spans.get, reverse=True):
                current = encode(group[k])
                if current == encode(DEC.decode(old[k])):
                    states[k] = "v1"
                elif current == encode(new[k]):
                    states[k] = "v2"
                else:
                    raise ValueError("owned setting changed")
                desired = "v2" if action == "switch" else "v1"
                if action != "status" and states[k] != desired:
                    start, stop = spans[k]
                    text = text[:start] + (old[k] if desired == "v1" else encode(new[k])) + text[stop:]
                    states[k] = desired
            bom = b"\xef\xbb\xbf" if before[1].startswith(b"\xef\xbb\xbf") else b""
            after = bom + text.encode()
            if before[1] != after:
                parse(after)
                pending.append((path, before, after))
        done = []
        try:
            for path, before, after in pending:
                replace(path, before, after)
                done.append((path, before[1], after))
        except BaseException:
            for path, original, active in reversed(done):
                now = read(path)
                require(now[1] == active)
                replace(path, now, original)
            raise
        return dict(action=action, changed=bool(done), states=states)
    finally:
        lock.unlink()


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("action", choices=("prepare", "switch", "rollback", "status"))
    parser.add_argument("--profile", type=Path, default=Path.home() / ".workbuddy")
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--candidate", type=Path)
    parser.add_argument("--archive-plugin", action="store_true")
    parser.add_argument("--pin")
    args = parser.parse_args()
    try:
        if args.action == "prepare":
            require(args.candidate is not None and args.pin is None)
            result = prepare(args.profile, args.folder, args.candidate, args.archive_plugin)
        else:
            require(args.pin and not args.candidate and not args.archive_plugin)
            result = transition(args.profile, args.folder, args.action, args.pin)
    except Exception:
        parser.exit(2, "Check local paths, profile, pin and transaction state. Inspect before retrying.\n")
    print(encode(result))


if __name__ == "__main__":
    main()
