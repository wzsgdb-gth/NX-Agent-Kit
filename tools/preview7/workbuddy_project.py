"""Disposable WorkBuddy project with two fixed, read-only stdio checks.

Prepare and retire only a new local project. Never read or edit the global MCP
profile. Receipts report the observed caller, not cryptographic attestation.
"""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import secrets
import stat
import sys
from tempfile import TemporaryDirectory

ROLES = {"api": "dev_environment", "runtime": "nx_toolbox"}
SELF = Path(__file__).resolve()
AUDIT = ".nxak-760"


def require(ok):
    if not ok:
        raise ValueError("unexpected project state")


def local(path, file=False):
    path = Path(path)
    require(path.is_absolute() and not path.drive.startswith("\\")
            and ":" not in str(path)[len(path.drive):] and ".." not in path.parts)
    if os.name == "nt":
        import ctypes
        require(ctypes.windll.kernel32.GetDriveTypeW(path.anchor) in (2, 3, 6))
    for node in [*reversed(path.parents), path]:
        info = node.lstat()
        require(not node.is_symlink() and not (getattr(info, "st_file_attributes", 0)
                                               & stat.FILE_ATTRIBUTE_REPARSE_POINT))
    require(path.resolve(strict=True) == path)
    require((stat.S_ISREG(info.st_mode) and info.st_nlink == 1) if file else stat.S_ISDIR(info.st_mode))
    return path


def read(path):
    path = local(path, True)
    require(path.stat().st_size <= 65536)
    return path.read_bytes()


def write(path, data):
    local(path.parent)
    with path.open("xb") as stream:
        stream.write(data)


def encode(value):
    return (json.dumps(value, sort_keys=True, indent=2) + "\n").encode("ascii")


def names(stage):
    require(stage in (1, 2))
    return {role: "nxak760_" + role + ("_check" if stage == 1 else "_reload") for role in ROLES}


def executable(package):
    return package / "v2/.venv/Scripts/python.exe"


def config(out, meta, stage):
    require(stage in (1, 2))
    return encode({"mcpServers": {
        "nxak760_" + role: {"command": str(executable(Path(meta["package"]))),
                            "args": ["-I", "-B", str(SELF), "host", "--out", str(out),
                                     "--role", role, "--stage", str(stage), "--run", meta["run"]],
                            "env": {}}
        for role in ROLES}})


def prepare(package, root, out):
    package, root = local(package), local(root)
    local(out.parent)
    require(out.name and out.name not in (".", "..") and not out.name.endswith((" ", "."))
            and ":" not in out.name and not out.is_reserved())
    for folder in (package, root, Path.home() / ".workbuddy"):
        require(not out.is_relative_to(folder))
    local(executable(package), True)
    require(read(package / "v2/.venv/.nxak-managed-v2") == b"NXAK2")
    for role in ROLES:
        local(package / "v2" / f"workbuddy_{role}.py", True)
    require(any((root / d / "ugraf.exe").is_file() for d in ("NXBIN", "UGII")))
    meta = dict(package=str(package), root=str(root), run=secrets.token_hex(12))
    out.mkdir(mode=0o700)
    (out / AUDIT).mkdir(mode=0o700)
    (out / ".workbuddy").mkdir(mode=0o700)
    write(out / AUDIT / "project.json", encode(meta))
    write(out / ".workbuddy/mcp.json", config(out, meta, 1))
    return status(out)


def state(out):
    local(out)
    meta = json.loads(read(out / AUDIT / "project.json"))
    require(set(meta) == {"package", "root", "run"} and len(meta["run"]) == 24)
    path = out / ".workbuddy/mcp.json"
    if not os.path.lexists(path):
        saved = read(out / AUDIT / "retired.json")
        require(saved in (config(out, meta, 1), config(out, meta, 2)))
        return meta, 0
    raw = read(path)
    for stage in (1, 2):
        if raw == config(out, meta, stage):
            return meta, stage
    raise ValueError("project configuration changed")


def receipt(meta, stage, role):
    return encode(dict(run=meta["run"], stage=stage, role=role, tool=names(stage)[role],
                       stdio_verified=True, workbuddy_ancestor=True))


def acknowledged(out, meta, stage, role):
    path = out / AUDIT / f"{stage}-{role}.json"
    return os.path.lexists(path) and read(path) == receipt(meta, stage, role)


def status(out):
    meta, stage = state(out)
    verified = [s for s in (1, 2) if all(acknowledged(out, meta, s, r) for r in ROLES)]
    pending = [] if not stage else [name for role, name in names(stage).items()
                                    if not acknowledged(out, meta, stage, role)]
    return dict(stage=stage, pending=pending, verified_rounds=verified, retired=stage == 0,
                client_reload_observed=verified == [1, 2], global_profile_changed=False,
                cutover_allowed=False)


def transition(out, action):
    meta, stage = state(out)
    require(stage in (1, 2))
    src = out / ".workbuddy/mcp.json"
    if action == "reload":
        require(stage == 1 and status(out)["verified_rounds"] == [1])
        tmp = out / AUDIT / "next.json"
        write(tmp, config(out, meta, 2))
        require(read(src) == config(out, meta, 1))
        os.replace(tmp, src)
    else:
        require(action == "retire")
        dst = out / AUDIT / "retired.json"
        require(not os.path.lexists(dst) and read(src) == config(out, meta, stage))
        src.rename(dst)
    return status(out)


def workbuddy_parent():
    import psutil
    try:
        return any(p.name().casefold() in ("workbuddy.exe", "workbuddy-app.exe")
                   for p in psutil.Process().parents())
    except psutil.Error:
        return False


async def probe(code, root, role):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    method = ROLES[role]
    expected = hashlib.sha256(os.path.normcase(str(root)).encode()).hexdigest()[:16]
    with TemporaryDirectory(prefix="nxak760-") as tmp:
        home = Path(tmp).resolve()
        env = dict.fromkeys(("HOME", "USERPROFILE", "TEMP", "TMP", "APPDATA",
                             "LOCALAPPDATA", "UGII_USER_PROFILE_DIR"), str(home))
        env.update(HOMEDRIVE=home.drive, HOMEPATH=str(home)[len(home.drive):])
        entry = local(code / f"workbuddy_{role}.py", True)
        launch = StdioServerParameters(command=sys.executable, cwd=home, env=env,
                                       args=["-I", "-B", str(entry), "--root", str(root), "--only", method])
        with open(os.devnull, "w") as silent:
            async with asyncio.timeout(55), stdio_client(launch, errlog=silent) as pipes:
                async with ClientSession(*pipes) as client:
                    await client.initialize()
                    menu = await client.list_tools()
                    require(not menu.nextCursor and [t.name for t in menu.tools] == [method])
                    reply = await client.call_tool(method, {})
                    data = reply.structuredContent
                    require(not reply.isError and isinstance(data, dict))
                    if role == "api":
                        require(Path(data["root"]) == root and data["build"]
                                and data["selected_id"] == f"nx-{expected}-{data['build']}")
                    else:
                        require(data["installation_id"] == expected and data["visible"] == [method]
                                and data["state"] == "offline" and data["connected"] is False)


def host(out, role, stage, run):
    from mcp.server.fastmcp import FastMCP

    meta, current = state(out)
    require(current == stage and meta["run"] == run)
    code = local(Path(sys.executable).parents[2])
    require(executable(Path(meta["package"])) == Path(sys.executable)
            and code == Path(meta["package"]) / "v2")
    root = local(meta["root"])
    app = FastMCP("nxak760_" + role)
    observed = workbuddy_parent()

    @app.tool(name=names(stage)[role])
    async def check() -> dict[str, object]:
        """Check one local V2 read-only adapter. Does not launch NX or access a model."""
        try:
            require(state(out) == (meta, stage))
            await probe(code, root, role)
            require(state(out) == (meta, stage))
            if observed and not acknowledged(out, meta, stage, role):
                write(out / AUDIT / f"{stage}-{role}.json", receipt(meta, stage, role))
            return dict(ok=True, stage=stage, role=role, workbuddy_observed=observed)
        except Exception:
            raise ValueError("inactive project or adapter verification failed") from None

    app.run(transport="stdio")


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("action", choices=("prepare", "status", "reload", "retire", "host"))
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--package", type=Path)
    parser.add_argument("--root", type=Path)
    parser.add_argument("--role", choices=list(ROLES))
    parser.add_argument("--stage", type=int, choices=(1, 2))
    parser.add_argument("--run")
    opts = parser.parse_args()
    try:
        if opts.action == "prepare":
            require(opts.package and opts.root)
            result = prepare(opts.package, opts.root, opts.out)
        elif opts.action == "host":
            require(opts.role and opts.run and opts.stage)
            return host(opts.out, opts.role, opts.stage, opts.run)
        elif opts.action == "status":
            result = status(opts.out)
        else:
            result = transition(opts.out, opts.action)
        print(json.dumps(result, sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, RuntimeError, ImportError):
        parser.exit(2, "Check the dedicated project and trusted V2 installation. Refusing unexpected state.\n")


if __name__ == "__main__":
    main()
