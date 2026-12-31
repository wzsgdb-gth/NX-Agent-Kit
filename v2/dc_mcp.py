"""Offline optional Designcenter MCP configuration. Never runs or installs a server.

Use only trusted local NX installations. A detected package does not establish
that .NET, licensing or a matching Designcenter session is available. Official
tools have their own permissions, independent of NXAK's reviewed Journal path.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys


SERVER = "UGII/dcmcpserver"
FILES = (
    "DcMcpServer.exe", "DcMcpServer.dll", "DcMcpServerProfiles.json",
    "DcMcpServer.runtimeconfig.json", "DcMcpServer.deps.json",
    "ModelContextProtocol.Core.dll",
    "Microsoft.Extensions.AI.Abstractions.dll",
    "Microsoft.Extensions.DependencyInjection.Abstractions.dll",
    "Microsoft.Extensions.Logging.Abstractions.dll",
)


def _local(path, *, directory=True):
    if not isinstance(path, (Path, str)):
        raise ValueError("explicit absolute local path required")
    p = Path(path)
    if (not p.is_absolute() or p.anchor.startswith(("\\\\", "//")) or ".." in p.parts
            or any(ch in str(p) for ch in ("\r", "\n", "\0", "$", "%"))
            or any(":" in item for item in p.parts[1:])):
        raise ValueError("explicit absolute local path required")
    if p.resolve(strict=True) != p:
        raise ValueError("redirected path")
    for item in (p, *p.parents):
        info = item.lstat()
        if (stat.S_ISLNK(info.st_mode)
                or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("linked or redirected path")
    if directory:
        if not p.is_dir():
            raise ValueError("expected directory")
    elif not p.is_file() or p.stat().st_nlink != 1:
        raise ValueError("expected regular single-link file")
    return p


def _build(file):
    """Read version resources via the system library without loading NX."""
    if sys.platform != "win32":
        return None
    import ctypes as c
    dll = c.WinDLL("version.dll", winmode=0x800)
    size = dll.GetFileVersionInfoSizeW(str(file), None)
    if not 0 < size <= 16 * 1024 * 1024:
        return None
    buf = c.create_string_buffer(size)
    if not dll.GetFileVersionInfoW(str(file), 0, size, buf):
        return None
    ptr, length = c.POINTER(c.c_uint32)(), c.c_uint32()
    if not dll.VerQueryValueW(buf, "\\", c.byref(ptr), c.byref(length)):
        return None
    if length.value < 16 or ptr[0] != 0xFEEF04BD:
        return None
    return ".".join(str(n) for word in ptr[2:4] for n in (word >> 16, word & 65535))


def _unique(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate metadata keys")
    return data


def _package(root, build):
    digest = hashlib.sha256(build.encode("ascii"))
    meta = {}
    for name in FILES:
        file = _local(root / SERVER / name, directory=False)
        limit = 1024 * 1024 if name.endswith(".json") else 32 * 1024 * 1024
        with file.open("rb") as stream:
            raw = stream.read(limit + 1)
        if not raw or len(raw) > limit:
            raise ValueError("unexpected component size")
        if name.endswith(".json"):
            meta[name] = json.loads(raw, object_pairs_hook=_unique)
        elif not raw.startswith(b"MZ"):
            raise ValueError("expected Windows component")
        digest.update(hashlib.sha256(raw).digest())
    profile = meta["DcMcpServerProfiles.json"]["designcenter"]
    options = meta["DcMcpServer.runtimeconfig.json"]["runtimeOptions"]
    deps = meta["DcMcpServer.deps.json"]["runtimeTarget"]
    if (profile["serverName"] != "designcenter" or options["tfm"] != "net10.0"
            or options["framework"]["name"] != "Microsoft.NETCore.App"
            or options["framework"]["version"] != "10.0.0"
            or deps["name"] != ".NETCoreApp,Version=v10.0"):
        raise ValueError("unsupported official server profile")
    return digest.hexdigest()


def describe(root):
    """Return offline package status only. Do not infer that a server is running."""
    path = _local(root)
    identifier = hashlib.sha256(os.path.normcase(str(path)).encode()).hexdigest()[:16]
    result = dict(installation_id=identifier, enabled=False, available=False,
                  build=None, runtime=None, server_id=None)
    try:
        build = _build(_local(path / "NXBIN/ugraf.exe", directory=False))
        result["build"] = build
        if not build or build.split(".")[0] != "2612":
            return dict(result, reason="unsupported_or_unknown_build")
        stamp = _package(path, build)
    except FileNotFoundError:
        return dict(result, reason="missing_component")
    except (OSError, ValueError, KeyError, TypeError, RecursionError):
        return dict(result, reason="invalid_component")
    return dict(result, available=True, runtime="Microsoft.NETCore.App 10.0.0",
                server_id="nxak_dc_" + identifier + "_" + stamp[:12])


def scan(roots):
    """Inspect explicit installation candidates independently, without discovery or activation."""
    if isinstance(roots, (str, Path)):
        raise ValueError("supply a sequence of installation roots")
    results = []
    for root in roots:
        try:
            results.append(describe(root))
        except (OSError, ValueError, RuntimeError):
            results.append(dict(enabled=False, available=False, reason="invalid_root"))
    return results


def config(root, workspace=None, *, enable=False):
    """Return only this optional fragment. Does not modify any client or directory."""
    path = _local(root)
    if type(enable) is not bool:
        raise ValueError("explicit boolean enable required")
    if not enable:
        return {"mcpServers": {}}
    status = describe(path)
    if not status["available"]:
        raise ValueError(status["reason"])
    folder = _local(workspace)
    if folder == path or path in folder.parents:
        raise ValueError("use a workspace outside the installation")
    name = status["server_id"]
    logs = folder / "logs" / name
    for item in (logs.parent, logs):
        try:
            item.lstat()
        except FileNotFoundError:
            continue
        _local(item)
    env = {
        "MCP_SERVER": "designcenter",
        "DC_TOOL_TIMEOUT": "60",
        "DC_LOG_FILE_PATH": str(logs),
        "UGII_BASE_DIR": str(path),
        "UGII_ROOT_DIR": str(path / "UGII") + os.sep,
    }
    server = dict(type="stdio", command=str(path / SERVER / FILES[0]), args=[], env=env)
    return {"mcpServers": {name: server}}


def validate(root, workspace, data, *, enable=False):
    """Recalculate the exact fragment before use. Reject stale and merged entries."""
    expected = config(root, workspace, enable=enable)
    if type(data) is not dict or data != expected:
        raise ValueError("configuration does not match selected official installation")
    return True


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--enable", action="store_true")
    parser.add_argument("--describe", action="store_true")
    args = parser.parse_args()
    if args.describe and args.enable:
        parser.error("describe is offline only")
    try:
        result = (describe(args.root) if args.describe else
                  config(args.root, args.workspace, enable=args.enable))
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
